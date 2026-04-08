"""
エクスポートスクリプト
Notionページの要約をMarkdownファイルとしてエクスポート、またはQiitaに投稿する。

使い方:
  # Markdownファイルにエクスポート
  python export.py --page-id <notion-page-id>
  python export.py --page-id <notion-page-id> --output my_article.md

  # Qiitaに投稿
  python export.py --page-id <notion-page-id> --qiita --tags "AI,ナレッジグラフ"

  # Qiitaに限定公開で投稿
  python export.py --page-id <notion-page-id> --qiita --private --tags "AI"
"""
import argparse
import json
import logging
import os
import re
import sys

import requests
from notion_client import Client

from config import load_config, setup_logging

logger = logging.getLogger(__name__)


def fetch_page_as_markdown(client: Client, page_id: str) -> dict:
    """Notionページの内容をMarkdown形式で取得"""
    page = client.pages.retrieve(page_id=page_id)

    # タイトル取得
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

    # ブロックをMarkdownに変換
    md_parts = []

    # タイトル
    if title:
        md_parts.append(f"# {title}")
        md_parts.append("")

    # 元記事リンク
    if url:
        md_parts.append(f"> 元記事: [{url}]({url})")
        md_parts.append("")

    for block in blocks:
        btype = block.get("type", "")
        bdata = block.get(btype, {})

        if btype in ("heading_1", "heading_2", "heading_3"):
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            level = int(btype[-1])
            md_parts.append(f"{'#' * level} {text}")
            md_parts.append("")

        elif btype == "paragraph":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            if text:
                md_parts.append(text)
                md_parts.append("")

        elif btype == "bulleted_list_item":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            md_parts.append(f"- {text}")

        elif btype == "numbered_list_item":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            md_parts.append(f"1. {text}")

        elif btype == "code":
            rich_text = bdata.get("rich_text", [])
            code = "".join(rt.get("plain_text", "") for rt in rich_text)
            lang = bdata.get("language", "")
            md_parts.append(f"```{lang}")
            md_parts.append(code)
            md_parts.append("```")
            md_parts.append("")

        elif btype == "callout":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            md_parts.append(f"> {text}")
            md_parts.append("")

        elif btype == "toggle":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            md_parts.append(f"<details><summary>{text}</summary>")
            md_parts.append("")
            # Get toggle children
            if block.get("has_children"):
                child_result = client.blocks.children.list(block_id=block["id"])
                for child in child_result.get("results", []):
                    ctype = child.get("type", "")
                    cdata = child.get(ctype, {})
                    ctext = _rich_text_to_markdown(cdata.get("rich_text", []))
                    if ctext:
                        md_parts.append(ctext)
                        md_parts.append("")
            md_parts.append("</details>")
            md_parts.append("")

        elif btype == "divider":
            md_parts.append("---")
            md_parts.append("")

        elif btype == "quote":
            rich_text = bdata.get("rich_text", [])
            text = _rich_text_to_markdown(rich_text)
            md_parts.append(f"> {text}")
            md_parts.append("")

    return {
        "title": title,
        "url": url,
        "markdown": "\n".join(md_parts),
    }


def _rich_text_to_markdown(rich_text_list: list) -> str:
    """Notionのrich_textリストをMarkdown文字列に変換"""
    parts = []
    for rt in rich_text_list:
        text = rt.get("plain_text", "")
        annotations = rt.get("annotations", {})
        href = rt.get("href")

        if annotations.get("bold"):
            text = f"**{text}**"
        if annotations.get("italic"):
            text = f"*{text}*"
        if annotations.get("code"):
            text = f"`{text}`"
        if annotations.get("strikethrough"):
            text = f"~~{text}~~"
        if href:
            text = f"[{text}]({href})"

        parts.append(text)
    return "".join(parts)


def post_to_qiita(title: str, markdown: str, tags: list[str],
                   private: bool = True, qiita_token: str = "") -> str | None:
    """Qiita APIで記事を投稿"""
    if not qiita_token:
        qiita_token = os.environ.get("QIITA_ACCESS_TOKEN", "")
    if not qiita_token:
        logger.error("QIITA_ACCESS_TOKEN is not set. Add it to .env or pass --qiita-token")
        return None

    payload = {
        "title": title,
        "body": markdown,
        "private": private,
        "tags": [{"name": tag.strip()} for tag in tags],
    }

    resp = requests.post(
        "https://qiita.com/api/v2/items",
        headers={
            "Authorization": f"Bearer {qiita_token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )

    if resp.status_code == 201:
        result = resp.json()
        return result.get("url")
    else:
        logger.error(f"Qiita API error ({resp.status_code}): {resp.text}")
        return None


def main():
    setup_logging()

    parser = argparse.ArgumentParser(description="Notionページの要約をエクスポート")
    parser.add_argument("--page-id", required=True, help="NotionページID")
    parser.add_argument("--output", help="出力Markdownファイルパス（デフォルト: タイトルから自動生成）")
    parser.add_argument("--qiita", action="store_true", help="Qiitaに投稿する")
    parser.add_argument("--qiita-token", help="Qiitaアクセストークン（.envのQIITA_ACCESS_TOKENでも可）")
    parser.add_argument("--tags", default="", help="Qiitaタグ（カンマ区切り）")
    parser.add_argument("--private", action="store_true", default=True, help="Qiita限定公開（デフォルト）")
    parser.add_argument("--public", action="store_true", help="Qiita全体公開")
    args = parser.parse_args()

    cfg = load_config()
    notion = Client(auth=cfg.notion_api_key)

    # Notionページを取得してMarkdownに変換
    logger.info(f"Fetching page: {args.page_id}")
    page_data = fetch_page_as_markdown(notion, args.page_id)
    logger.info(f"Title: {page_data['title']}")

    # Markdownファイルにエクスポート
    if args.output:
        output_path = args.output
    else:
        # タイトルからファイル名を生成
        safe_title = re.sub(r'[^\w\s-]', '', page_data['title']).strip().replace(' ', '_')
        output_path = f"exports/{safe_title[:60]}.md"

    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else "exports", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(page_data["markdown"])
    logger.info(f"Exported to: {output_path}")

    # Qiita投稿
    if args.qiita:
        tags = [t.strip() for t in args.tags.split(",") if t.strip()] or ["技術記事"]
        is_private = not args.public

        logger.info(f"Posting to Qiita ({'private' if is_private else 'public'})...")
        qiita_url = post_to_qiita(
            title=page_data["title"],
            markdown=page_data["markdown"],
            tags=tags,
            private=is_private,
            qiita_token=args.qiita_token or "",
        )
        if qiita_url:
            logger.info(f"Posted to Qiita: {qiita_url}")
        else:
            logger.error("Failed to post to Qiita")
            sys.exit(1)


if __name__ == "__main__":
    main()
