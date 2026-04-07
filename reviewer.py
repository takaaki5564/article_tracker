import json
import logging
import re
from datetime import date

import yaml
import anthropic

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"


def load_rules(rules_path: str = "review_rules.yaml") -> list[dict]:
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data.get("rules", []) if data else []
    except FileNotFoundError:
        return []


def save_new_rules(new_rules: list[dict], rules_path: str = "review_rules.yaml") -> None:
    if not new_rules:
        return
    existing = load_rules(rules_path)
    existing_patterns = {r["pattern"] for r in existing}
    added = []
    for rule in new_rules:
        if rule["pattern"] not in existing_patterns:
            existing.append({
                "pattern": rule["pattern"],
                "fix": rule["fix"],
                "added": str(date.today()),
                "source": "reviewer.py自動追加",
            })
            added.append(rule["pattern"])
    if added:
        with open(rules_path, "w", encoding="utf-8") as f:
            yaml.dump({"rules": existing}, f, allow_unicode=True, default_flow_style=False)
        logger.info(f"Added {len(added)} new review rules: {added}")


def build_review_prompt(summary: dict, rules: list[dict]) -> str:
    summary_json = json.dumps(summary, ensure_ascii=False, indent=2)

    rules_text = ""
    if rules:
        rules_text = "\n## 過去に発見された修正パターン（同じ問題が残っていないか確認してください）\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    return f"""あなたは技術記事の日本語要約をレビューする専門家です。
以下の要約を5つの観点でレビューし、修正版を出力してください。

## レビュー観点
1. **表現**: 非技術者にわかりにくい用語が残っていないか。未定義の専門用語は初出時に説明があるか
2. **内容**: 背景→目的→結果の論理的なつながり。行間の補足が十分か。事実と推測が区別されているか
3. **フォーマット**: 各セクションの長さのバランス。Mermaid図が適切か（構文エラーがないか）。参考文献が各セクション末尾にあるか
4. **質疑応答**: 素朴な疑問と専門的な質問の両方があるか。回答が具体的か。質問の多様性（重複していないか）
5. **概要**: 100字程度で簡潔にまとまっているか。背景や詳細に踏み込みすぎていないか
{rules_text}

## レビュー対象の要約
```json
{summary_json}
```

## 出力形式
以下のJSON形式で出力してください。

```json
{{
  "revised_summary": {{修正済みの要約。元の要約と同じキー構成}},
  "review_notes": ["修正点1の説明", "修正点2の説明", ...],
  "new_rules": [
    {{"pattern": "今回発見した汎用的な問題パターン", "fix": "修正方法"}},
    ...
  ]
}}
```

修正不要なセクションもrevised_summaryにそのまま含めてください。
new_rulesには今回の記事固有でない、汎用的に適用できる修正パターンのみ記載してください。修正がなければ空配列にしてください。"""


def parse_review_response(response_text: str) -> dict | None:
    pattern = r"```json\s*\n?(.*?)\n?\s*```"
    match = re.search(pattern, response_text, re.DOTALL)
    if not match:
        logger.error("No JSON block found in review response")
        return None
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        logger.error(f"Review JSON parse error: {e}")
        return None
    if "revised_summary" not in data:
        logger.error("Review response missing 'revised_summary'")
        return None
    return data


def review_summary(api_key: str, summary: dict,
                   rules_path: str = "review_rules.yaml") -> dict:
    rules = load_rules(rules_path)
    prompt = build_review_prompt(summary, rules)

    client = anthropic.Anthropic(api_key=api_key)

    for attempt in range(2):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            )
            response_text = message.content[0].text
            result = parse_review_response(response_text)
            if result is None:
                if attempt == 0:
                    logger.warning("Review parse failed, retrying")
                    prompt += "\n\n前回の出力がJSONとしてパースできませんでした。正しいJSON形式で再出力してください。"
                    continue
                logger.warning("Review parse failed after retry, using original summary")
                return summary

            for note in result.get("review_notes", []):
                logger.info(f"Review: {note}")

            save_new_rules(result.get("new_rules", []), rules_path)

            return result["revised_summary"]
        except anthropic.RateLimitError as e:
            retry_after = int(e.response.headers.get("retry-after", 60))
            logger.warning(f"Rate limited during review, waiting {retry_after}s")
            import time
            time.sleep(retry_after)
        except anthropic.APIError as e:
            logger.error(f"Claude API error during review: {e}")
            return summary

    logger.warning("Review failed after retries, using original summary")
    return summary
