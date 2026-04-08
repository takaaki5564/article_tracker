import pytest
from summarizer import build_prompt, parse_response, REQUIRED_SECTIONS


def test_build_prompt_contains_article_body():
    prompt = build_prompt(
        title="Test", author="Author", body="This is the article body",
        template_path="template.yaml", rules=[]
    )
    assert "This is the article body" in prompt


def test_build_prompt_includes_rules():
    rules = [{"pattern": "略語の未定義使用", "fix": "正式名称を補足"}]
    prompt = build_prompt(
        title="Test", author="Author", body="body",
        template_path="template.yaml", rules=rules
    )
    assert "略語の未定義使用" in prompt


def test_parse_response_valid():
    response_text = """<!-- SECTION: title -->
テストタイトル

<!-- SECTION: overview -->
概要テスト

<!-- SECTION: background -->
## 背景
背景の説明

<!-- SECTION: purpose -->
## 記事の目的
目的の説明
"""
    result = parse_response(response_text)
    assert result["title"] == "テストタイトル"
    assert result["overview"] == "概要テスト"


def test_parse_response_missing_required():
    response_text = "<!-- SECTION: title -->\nテスト\n"
    result = parse_response(response_text)
    assert result is None


def test_parse_response_no_delimiters():
    result = parse_response("This has no section delimiters at all")
    assert result is None


def test_body_truncation():
    long_body = "あ" * 60000
    prompt = build_prompt(
        title="Test", author="Author", body=long_body,
        template_path="template.yaml", rules=[]
    )
    assert "あ" * 50000 in prompt
    assert "あ" * 50001 not in prompt
