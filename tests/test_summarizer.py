import json
import pytest
from unittest.mock import patch, MagicMock
from summarizer import build_prompt, parse_response, REQUIRED_SECTIONS


def test_build_prompt_contains_article_body():
    """プロンプトに記事本文が含まれる"""
    prompt = build_prompt(
        title="Test", author="Author", body="This is the article body",
        template_path="template.yaml", rules=[]
    )
    assert "This is the article body" in prompt


def test_build_prompt_includes_rules():
    """review_rulesがプロンプトに含まれる"""
    rules = [{"pattern": "略語の未定義使用", "fix": "正式名称を補足"}]
    prompt = build_prompt(
        title="Test", author="Author", body="body",
        template_path="template.yaml", rules=rules
    )
    assert "略語の未定義使用" in prompt


def test_parse_response_valid_json():
    """正常なJSONレスポンスをパースできる"""
    data = {
        "title": "テスト",
        "overview": "概要テスト",
        "background": "背景",
        "purpose": "目的",
        "summary": "要旨",
        "approach": "手法",
        "results": "結果",
        "conclusion": "まとめ",
        "qa": "Q&A"
    }
    response_text = f"以下が要約です。\n```json\n{json.dumps(data, ensure_ascii=False)}\n```"
    result = parse_response(response_text)
    assert result["title"] == "テスト"
    assert result["overview"] == "概要テスト"


def test_parse_response_missing_required():
    """必須セクションが欠けている場合Noneを返す"""
    data = {"title": "テスト"}  # overview, background, purpose missing
    response_text = f"```json\n{json.dumps(data)}\n```"
    result = parse_response(response_text)
    assert result is None


def test_parse_response_invalid_json():
    """JSONパース失敗時Noneを返す"""
    result = parse_response("This is not json at all")
    assert result is None


def test_body_truncation():
    """50,000文字を超える本文が切り詰められる"""
    long_body = "あ" * 60000
    prompt = build_prompt(
        title="Test", author="Author", body=long_body,
        template_path="template.yaml", rules=[]
    )
    assert "あ" * 50000 in prompt
    assert "あ" * 50001 not in prompt
