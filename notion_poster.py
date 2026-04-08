# notion_poster.py
import logging
import re
import time

from notion_client import Client

logger = logging.getLogger(__name__)

NOTION_BLOCK_LIMIT = 100
NOTION_TEXT_LIMIT = 2000
API_INTERVAL = 1


def parse_inline_formatting(text: str) -> list[dict]:
    parts = []
    pattern = r"(\*\*(.+?)\*\*|\[(.+?)\]\((.+?)\))"
    last_end = 0

    for match in re.finditer(pattern, text):
        if match.start() > last_end:
            plain = text[last_end:match.start()]
            if plain:
                parts.append({"type": "text", "text": {"content": plain}})

        if match.group(2):  # bold
            parts.append({
                "type": "text",
                "text": {"content": match.group(2)},
                "annotations": {"bold": True, "italic": False, "strikethrough": False,
                                "underline": False, "code": False, "color": "default"},
            })
        elif match.group(3):  # link
            parts.append({
                "type": "text",
                "text": {"content": match.group(3), "link": {"url": match.group(4)}},
            })
        last_end = match.end()

    if last_end < len(text):
        remaining = text[last_end:]
        if remaining:
            parts.append({"type": "text", "text": {"content": remaining}})

    if not parts:
        parts.append({"type": "text", "text": {"content": text}})

    return parts


def _make_rich_text(text: str) -> list[dict]:
    return parse_inline_formatting(text)


def _split_long_text(text: str, limit: int = NOTION_TEXT_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        chunks.append(text[:limit])
        text = text[limit:]
    return chunks


def markdown_to_blocks(markdown: str) -> list[dict]:
    blocks = []
    lines = markdown.split("\n")
    i = 0

    while i < len(lines):
        line = lines[i]

        # Code block (including mermaid)
        if line.startswith("```"):
            raw_lang = line[3:].strip().lower()
            NOTION_LANGUAGES = {
                "mermaid", "python", "javascript", "typescript", "java", "c", "c++",
                "c#", "go", "rust", "ruby", "php", "swift", "kotlin", "scala",
                "html", "css", "sql", "bash", "shell", "json", "yaml", "xml",
                "markdown", "r", "matlab", "plain text",
            }
            lang = raw_lang if raw_lang in NOTION_LANGUAGES else "plain text"
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            code_content = "\n".join(code_lines)
            blocks.append({
                "type": "code",
                "code": {
                    "rich_text": [{"type": "text", "text": {"content": code_content}}],
                    "language": lang,
                },
            })
            continue

        if line.startswith("## "):
            blocks.append({
                "type": "heading_2",
                "heading_2": {"rich_text": _make_rich_text(line[3:].strip())},
            })
            i += 1
            continue

        if line.startswith("### "):
            blocks.append({
                "type": "heading_3",
                "heading_3": {"rich_text": _make_rich_text(line[4:].strip())},
            })
            i += 1
            continue

        if line.startswith("- "):
            blocks.append({
                "type": "bulleted_list_item",
                "bulleted_list_item": {"rich_text": _make_rich_text(line[2:].strip())},
            })
            i += 1
            continue

        if not line.strip():
            i += 1
            continue

        text = line.strip()
        for chunk in _split_long_text(text):
            blocks.append({
                "type": "paragraph",
                "paragraph": {"rich_text": _make_rich_text(chunk)},
            })
        i += 1

    return blocks


def qa_to_toggle_blocks(qa_markdown: str) -> list[dict]:
    blocks = []
    lines = qa_markdown.split("\n")
    current_q = None
    current_a_lines = []

    for line in lines:
        if line.startswith("### "):
            if current_q is not None:
                answer_text = "\n".join(current_a_lines).strip()
                blocks.append({
                    "type": "toggle",
                    "toggle": {
                        "rich_text": _make_rich_text(current_q),
                        "children": [{
                            "type": "paragraph",
                            "paragraph": {"rich_text": _make_rich_text(answer_text)},
                        }],
                    },
                })
            current_q = line[4:].strip()
            current_a_lines = []
        elif current_q is not None:
            if line.strip():
                current_a_lines.append(line.strip())

    if current_q is not None:
        answer_text = "\n".join(current_a_lines).strip()
        blocks.append({
            "type": "toggle",
            "toggle": {
                "rich_text": _make_rich_text(current_q),
                "children": [{
                    "type": "paragraph",
                    "paragraph": {"rich_text": _make_rich_text(answer_text or "（回答なし）")},
                }],
            },
        })
    return blocks


def split_blocks_for_api(blocks: list[dict], limit: int = NOTION_BLOCK_LIMIT) -> list[list[dict]]:
    return [blocks[i:i + limit] for i in range(0, len(blocks), limit)]


def check_duplicate(client: Client, database_id: str, url: str) -> bool:
    results = client.search(
        filter={"property": "object", "value": "page"},
        query=url,
    )
    # Check if any result is in the target database and has matching URL
    for page in results.get("results", []):
        parent = page.get("parent", {})
        if parent.get("database_id", "").replace("-", "") == database_id.replace("-", ""):
            page_url = page.get("properties", {}).get("URL", {}).get("url", "")
            if page_url == url:
                return True
    return False


def create_notion_page(client: Client, database_id: str,
                       summary: dict, article_url: str,
                       author: str, date: str) -> str | None:
    if check_duplicate(client, database_id, article_url):
        logger.info(f"Duplicate URL, skipping: {article_url}")
        return None

    properties = {
        "Name": {"title": [{"text": {"content": summary.get("title", "Untitled")}}]},
        "URL": {"url": article_url},
        "Author": {"rich_text": [{"text": {"content": author}}]},
        "Status": {"select": {"name": "Done"}},
    }
    if date:
        properties["Published"] = {"date": {"start": date}}

    all_blocks = []

    overview = summary.get("overview", "")
    if overview:
        all_blocks.append({
            "type": "callout",
            "callout": {
                "rich_text": _make_rich_text(overview),
                "icon": {"type": "emoji", "emoji": "📝"},
            },
        })

    section_order = ["background", "purpose", "summary", "approach",
                     "results", "conclusion", "qa"]
    for key in section_order:
        content = summary.get(key, "")
        if not content:
            continue
        if key == "qa":
            all_blocks.extend(qa_to_toggle_blocks(content))
        else:
            all_blocks.extend(markdown_to_blocks(content))

    page = client.pages.create(
        parent={"database_id": database_id},
        properties=properties,
    )
    page_id = page["id"]
    logger.info(f"Created Notion page: {page_id}")

    chunks = split_blocks_for_api(all_blocks)
    for idx, chunk in enumerate(chunks):
        try:
            client.blocks.children.append(block_id=page_id, children=chunk)
            logger.info(f"Appended block chunk {idx + 1}/{len(chunks)}")
            if idx < len(chunks) - 1:
                time.sleep(API_INTERVAL)
        except Exception as e:
            logger.error(f"Failed to append blocks (chunk {idx + 1}): {e}")
            break

    return page_id
