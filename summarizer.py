import json
import logging
import re

import yaml
import anthropic

logger = logging.getLogger(__name__)

REQUIRED_SECTIONS = ["title", "overview", "background", "purpose"]
MAX_BODY_LENGTH = 50_000
MODEL = "claude-sonnet-4-6"


def load_template(template_path: str) -> dict:
    with open(template_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_prompt(title: str, author: str, body: str,
                 template_path: str, rules: list[dict]) -> str:
    template = load_template(template_path)
    sections = template["sections"]
    settings = template["settings"]

    if len(body) > MAX_BODY_LENGTH:
        logger.warning(f"Article body truncated from {len(body)} to {MAX_BODY_LENGTH} chars")
        body = body[:MAX_BODY_LENGTH]

    section_instructions = "\n".join(
        f'- "{s["key"]}": {s["instruction"]}'
        for s in sections
    )

    keys = [s["key"] for s in sections]
    json_skeleton = ", ".join(f'"{k}": "..."' for k in keys)

    rules_text = ""
    if rules:
        rules_text = "\n\n## 過去のレビューで発見された修正ルール（必ず従ってください）\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    return f"""あなたは技術記事を日本語で要約する専門家です。

## 出力要件
- 言語: {settings["language"]}
- 対象読者: {settings["audience"]}
- スタイル: {settings["style"]}
- 参考文献: {settings["references"]}
- 図: {settings["diagrams"]}
{rules_text}

## 記事情報
- タイトル: {title}
- 著者: {author}

## 記事本文
{body}

## 各セクションの指示
{section_instructions}

## 出力形式
以下のJSON形式で出力してください。各セクションの値はMarkdown形式の文字列です。
見出し（##, ###）、箇条書き（-）、Mermaidコードブロック、太字（**）、リンク（[text](url)）を適宜使用してください。

```json
{{{json_skeleton}}}
```"""


def parse_response(response_text: str) -> dict | None:
    pattern = r"```json\s*\n?(.*?)\n?\s*```"
    match = re.search(pattern, response_text, re.DOTALL)
    if not match:
        logger.error("No JSON block found in response")
        return None

    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}")
        return None

    missing = [k for k in REQUIRED_SECTIONS if k not in data]
    if missing:
        logger.error(f"Missing required sections: {missing}")
        return None

    return data


def summarize(api_key: str, article_title: str, author: str, body: str,
              template_path: str = "template.yaml",
              rules: list[dict] | None = None) -> dict | None:
    rules = rules or []
    prompt = build_prompt(article_title, author, body, template_path, rules)

    client = anthropic.Anthropic(api_key=api_key)

    for attempt in range(2):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            )
            response_text = message.content[0].text
            result = parse_response(response_text)
            if result is not None:
                return result
            if attempt == 0:
                logger.warning("Parse failed, retrying with error context")
                prompt += "\n\n前回の出力がJSONとしてパースできませんでした。正しいJSON形式で再出力してください。"
        except anthropic.RateLimitError as e:
            retry_after = int(e.response.headers.get("retry-after", 60))
            logger.warning(f"Rate limited, waiting {retry_after}s")
            import time
            time.sleep(retry_after)
        except anthropic.APIError as e:
            logger.error(f"Claude API error: {e}")
            return None

    logger.error("Failed to get valid summary after retries")
    return None
