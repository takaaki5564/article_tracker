import pytest
from notion_poster import (
    markdown_to_blocks,
    parse_inline_formatting,
    split_blocks_for_api,
)


def test_heading2_conversion():
    blocks = markdown_to_blocks("## セクション見出し")
    assert blocks[0]["type"] == "heading_2"
    assert blocks[0]["heading_2"]["rich_text"][0]["text"]["content"] == "セクション見出し"


def test_heading3_conversion():
    blocks = markdown_to_blocks("### サブ見出し")
    assert blocks[0]["type"] == "heading_3"


def test_bullet_conversion():
    blocks = markdown_to_blocks("- 項目1\n- 項目2")
    assert len(blocks) == 2
    assert blocks[0]["type"] == "bulleted_list_item"
    assert blocks[1]["type"] == "bulleted_list_item"


def test_mermaid_code_block():
    md = "```mermaid\ngraph TD\n  A-->B\n```"
    blocks = markdown_to_blocks(md)
    assert blocks[0]["type"] == "code"
    assert blocks[0]["code"]["language"] == "mermaid"


def test_paragraph_conversion():
    blocks = markdown_to_blocks("通常のテキストです")
    assert blocks[0]["type"] == "paragraph"


def test_inline_bold():
    parts = parse_inline_formatting("これは**太字**です")
    bold_parts = [p for p in parts if p.get("annotations", {}).get("bold")]
    assert len(bold_parts) == 1
    assert bold_parts[0]["text"]["content"] == "太字"


def test_inline_link():
    parts = parse_inline_formatting("詳細は[こちら](https://example.com)を参照")
    link_parts = [p for p in parts if p["text"].get("link")]
    assert len(link_parts) == 1
    assert link_parts[0]["text"]["link"]["url"] == "https://example.com"


def test_split_blocks_for_api():
    blocks = [{"type": "paragraph", "paragraph": {"rich_text": []}} for _ in range(250)]
    chunks = split_blocks_for_api(blocks)
    assert len(chunks) == 3
    assert len(chunks[0]) == 100
    assert len(chunks[1]) == 100
    assert len(chunks[2]) == 50


def test_long_paragraph_split():
    long_text = "あ" * 3000
    blocks = markdown_to_blocks(long_text)
    assert len(blocks) >= 2
    for b in blocks:
        total_len = sum(len(rt["text"]["content"]) for rt in b["paragraph"]["rich_text"])
        assert total_len <= 2000


def test_qa_toggle_blocks():
    from notion_poster import qa_to_toggle_blocks
    qa_md = "### Q1: 質問1\nこれは回答1です\n### Q2: 質問2\nこれは回答2です"
    blocks = qa_to_toggle_blocks(qa_md)
    assert len(blocks) == 2
    assert blocks[0]["type"] == "toggle"
    assert "質問1" in blocks[0]["toggle"]["rich_text"][0]["text"]["content"]
    assert blocks[0]["toggle"]["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == "これは回答1です"
