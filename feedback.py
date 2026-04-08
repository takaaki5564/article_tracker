"""
フィードバックスクリプト
Notionページの要約に対してフィードバックを反映し、review_rules.yamlにも蓄積する。

使い方:
  python feedback.py --page-id <notion-page-id> --feedback "フィードバック内容"
  python feedback.py --page-id <notion-page-id> --feedback-file feedback.txt
"""
import argparse
import logging
import re
import sys
import time

import anthropic
from notion_client import Client

from config import load_config, setup_logging
from reviewer import load_rules, save_new_rules, SECTION_DELIMITER
from notion_poster import markdown_to_blocks, qa_to_toggle_blocks, split_blocks_for_api, _make_rich_text

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"
API_INTERVAL = 1


def fetch_page_content(client: Client, page_id: str) -> dict:
    """Notionページのプロパティと本文ブロックを取得"""
    page = client.pages.retrieve(page_id=page_id)
    title = ""
    title_prop = page.get("properties", {}).get("Name", {})
    if title_prop.get("title"):
        title = title_prop["title"][0]["plain_text"]

    url = page.get("properties", {}).get("URL", {}).get("url", "")

    # ブロック取得
    blocks = []
    cursor = None
    while True:
        kwargs = {"block_id": page_id}
        if cursor:
            kwargs["start_cursor"] = cursor
        result = client.blocks.children.list(**kwargs)
        blocks.extend(result.get("results", []))
        if not result.get("has_more"):
            break
        cursor = result.get("next_cursor")

    # ブロックをテキストに変換
    text_parts = []
    for block in blocks:
        btype = block.get("type", "")
        bdata = block.get(btype, {})
        rich_text = bdata.get("rich_text", [])
        text = "".join(rt.get("plain_text", "") for rt in rich_text)

        if btype == "heading_2":
            text_parts.append(f"## {text}")
        elif btype == "heading_3":
            text_parts.append(f"### {text}")
        elif btype == "bulleted_list_item":
            text_parts.append(f"- {text}")
        elif btype == "code":
            lang = bdata.get("language", "")
            text_parts.append(f"```{lang}\n{text}\n```")
        elif btype == "callout":
            text_parts.append(f"> {text}")
        elif btype == "toggle":
            text_parts.append(f"### {text}")
            # Get toggle children
            children = block.get("children", bdata.get("children", []))
            if not children and block.get("has_children"):
                child_result = client.blocks.children.list(block_id=block["id"])
                children = child_result.get("results", [])
            for child in children:
                ctype = child.get("type", "")
                cdata = child.get(ctype, {})
                ctext = "".join(rt.get("plain_text", "") for rt in cdata.get("rich_text", []))
                text_parts.append(ctext)
        elif text:
            text_parts.append(text)

    return {
        "title": title,
        "url": url,
        "page_id": page_id,
        "content": "\n\n".join(text_parts),
        "block_ids": [b["id"] for b in blocks],
    }


def apply_feedback(api_key: str, page_content: dict, feedback: str,
                   rules_path: str = "review_rules.yaml") -> dict | None:
    """フィードバックを反映した修正版を生成"""
    rules = load_rules(rules_path)

    rules_text = ""
    if rules:
        rules_text = "\n## 既存の修正ルール\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    prompt = f"""あなたは技術記事の日本語要約を改善する専門家です。
以下の要約に対するフィードバックを反映して、修正版を出力してください。
{rules_text}

## 現在の要約
{page_content["content"]}

## フィードバック
{feedback}

## 出力形式
以下の3パートに分けて出力してください。

### パート1: 修正済み要約
修正済みの要約をそのままMarkdown形式で出力してください。
セクション区切りは「<!-- SECTION: content -->」で囲んでください。

<!-- SECTION: content -->
（修正済みの要約全体をMarkdownで）

### パート2: 修正メモ
<!-- REVIEW_NOTES -->
- 修正点1の説明
- 修正点2の説明

### パート3: 新規ルール（汎用的なものがあれば）
<!-- NEW_RULES -->
- pattern: 問題パターン | fix: 修正方法

汎用的なルールがなければ「なし」と記載してください。"""

    client = anthropic.Anthropic(api_key=api_key)

    for attempt in range(2):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            )
            response_text = message.content[0].text

            # Parse content section
            content_match = re.search(
                r"<!-- SECTION: content -->\s*\n(.*?)(?=<!-- REVIEW_NOTES|<!-- NEW_RULES|\Z)",
                response_text, re.DOTALL
            )
            if not content_match:
                if attempt == 0:
                    logger.warning("Parse failed, retrying")
                    continue
                return None

            revised_content = content_match.group(1).strip()

            # Parse review notes
            review_notes = []
            notes_match = re.search(
                r"<!-- REVIEW_NOTES -->\s*\n(.*?)(?=<!-- NEW_RULES|\Z)",
                response_text, re.DOTALL
            )
            if notes_match:
                for line in notes_match.group(1).strip().split("\n"):
                    line = line.strip().lstrip("- ").strip()
                    if line:
                        review_notes.append(line)

            # Parse new rules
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
                "content": revised_content,
                "review_notes": review_notes,
                "new_rules": new_rules,
            }

        except anthropic.APIError as e:
            logger.error(f"Claude API error: {e}")
            return None

    return None


def update_notion_page(client: Client, page_id: str, old_block_ids: list[str],
                       new_content: str) -> bool:
    """Notionページの本文ブロックを置き換える"""
    # 既存ブロックを削除
    for bid in old_block_ids:
        try:
            client.blocks.delete(block_id=bid)
            time.sleep(0.3)
        except Exception as e:
            logger.warning(f"Failed to delete block {bid}: {e}")

    # 新しいブロックを追加
    blocks = markdown_to_blocks(new_content)
    chunks = split_blocks_for_api(blocks)

    for idx, chunk in enumerate(chunks):
        try:
            client.blocks.children.append(block_id=page_id, children=chunk)
            logger.info(f"Appended block chunk {idx + 1}/{len(chunks)}")
            if idx < len(chunks) - 1:
                time.sleep(API_INTERVAL)
        except Exception as e:
            logger.error(f"Failed to append blocks (chunk {idx + 1}): {e}")
            return False

    return True


def main():
    setup_logging()

    parser = argparse.ArgumentParser(description="Notionページの要約にフィードバックを反映")
    parser.add_argument("--page-id", required=True, help="NotionページID")
    parser.add_argument("--feedback", help="フィードバックテキスト")
    parser.add_argument("--feedback-file", help="フィードバックを記載したテキストファイル")
    args = parser.parse_args()

    if not args.feedback and not args.feedback_file:
        print("--feedback または --feedback-file を指定してください", file=sys.stderr)
        sys.exit(1)

    feedback = args.feedback
    if args.feedback_file:
        with open(args.feedback_file, "r", encoding="utf-8") as f:
            feedback = f.read()

    cfg = load_config()
    notion = Client(auth=cfg.notion_api_key)

    # 1. Notionページの現在の内容を取得
    logger.info(f"Fetching page content: {args.page_id}")
    page_content = fetch_page_content(notion, args.page_id)
    logger.info(f"Page title: {page_content['title']}")
    logger.info(f"Content length: {len(page_content['content'])} chars")

    # 2. フィードバックを反映した修正版を生成
    logger.info("Applying feedback via Claude API...")
    result = apply_feedback(cfg.anthropic_api_key, page_content, feedback)
    if result is None:
        logger.error("Failed to generate revised content")
        sys.exit(1)

    # 3. 修正メモを表示
    for note in result["review_notes"]:
        logger.info(f"修正: {note}")

    # 4. review_rules.yamlに新規ルールを蓄積
    if result["new_rules"]:
        save_new_rules(result["new_rules"])
        logger.info(f"Added {len(result['new_rules'])} new review rules")

    # 5. Notionページを更新
    logger.info("Updating Notion page...")
    success = update_notion_page(
        notion, args.page_id, page_content["block_ids"], result["content"]
    )

    if success:
        logger.info("Page updated successfully")
    else:
        logger.error("Failed to update page")
        sys.exit(1)


if __name__ == "__main__":
    main()
