import json
import logging
import re
from datetime import date

import yaml
import anthropic

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"

SECTION_DELIMITER = "<!-- SECTION: {} -->"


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
    # Format summary as section-delimited text for readability
    summary_text = ""
    for key, value in summary.items():
        summary_text += f"<!-- SECTION: {key} -->\n{value}\n\n"

    rules_text = ""
    if rules:
        rules_text = "\n## 過去に発見された修正パターン（同じ問題が残っていないか確認してください）\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    keys_list = list(summary.keys())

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
{summary_text}

## 出力形式
以下の3パートに分けて出力してください。

### パート1: 修正済み要約
元の要約と同じセクション区切り「<!-- SECTION: キー名 -->」を使って修正版を出力。
修正不要なセクションもそのまま含めてください。
セクションキーは: {', '.join(keys_list)}

### パート2: 修正メモ
<!-- REVIEW_NOTES -->
- 修正点1の説明
- 修正点2の説明

### パート3: 新規ルール（汎用的なものがあれば）
<!-- NEW_RULES -->
- pattern: 問題パターン | fix: 修正方法

汎用的なルールがなければ「なし」と記載してください。"""


def parse_review_response(response_text: str) -> dict | None:
    """レビューレスポンスをパースして修正済み要約・メモ・新ルールを返す"""
    # Extract revised summary sections
    section_pattern = r"<!-- SECTION: (\w+) -->\s*\n(.*?)(?=<!-- SECTION:|\Z|<!-- REVIEW_NOTES|<!-- NEW_RULES)"
    matches = re.findall(section_pattern, response_text, re.DOTALL)

    if not matches:
        logger.error("No section delimiters found in review response")
        return None

    revised_summary = {}
    for key, content in matches:
        revised_summary[key] = content.strip()

    # Extract review notes
    review_notes = []
    notes_match = re.search(r"<!-- REVIEW_NOTES -->\s*\n(.*?)(?=<!-- NEW_RULES|\Z)", response_text, re.DOTALL)
    if notes_match:
        for line in notes_match.group(1).strip().split("\n"):
            line = line.strip().lstrip("- ").strip()
            if line:
                review_notes.append(line)

    # Extract new rules
    new_rules = []
    rules_match = re.search(r"<!-- NEW_RULES -->\s*\n(.*?)$", response_text, re.DOTALL)
    if rules_match:
        rules_text = rules_match.group(1).strip()
        if rules_text != "なし":
            for line in rules_text.split("\n"):
                line = line.strip().lstrip("- ").strip()
                if "pattern:" in line and "fix:" in line:
                    parts = line.split("|")
                    pattern = parts[0].replace("pattern:", "").strip()
                    fix = parts[1].replace("fix:", "").strip() if len(parts) > 1 else ""
                    if pattern and fix:
                        new_rules.append({"pattern": pattern, "fix": fix})

    return {
        "revised_summary": revised_summary,
        "review_notes": review_notes,
        "new_rules": new_rules,
    }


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
                    prompt += "\n\n前回の出力でセクション区切りが見つかりませんでした。必ず<!-- SECTION: キー名 -->を使ってください。"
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
