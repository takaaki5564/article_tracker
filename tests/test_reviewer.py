import pytest
import yaml
from reviewer import build_review_prompt, parse_review_response, load_rules, save_new_rules


def test_build_review_prompt_contains_summary():
    summary = {"title": "テスト", "background": "背景テスト"}
    prompt = build_review_prompt(summary, rules=[])
    assert "テスト" in prompt
    assert "背景テスト" in prompt


def test_build_review_prompt_includes_existing_rules():
    rules = [{"pattern": "テストパターン", "fix": "修正方法"}]
    prompt = build_review_prompt({"title": "t"}, rules=rules)
    assert "テストパターン" in prompt


def test_parse_review_response_valid():
    text = """<!-- SECTION: title -->
修正済みタイトル

<!-- SECTION: overview -->
修正済み概要

<!-- REVIEW_NOTES -->
- 修正1の説明
- 修正2の説明

<!-- NEW_RULES -->
- pattern: 略語の未定義使用 | fix: 正式名称を補足する
"""
    result = parse_review_response(text)
    assert result["revised_summary"]["title"] == "修正済みタイトル"
    assert len(result["review_notes"]) == 2
    assert len(result["new_rules"]) == 1
    assert result["new_rules"][0]["pattern"] == "略語の未定義使用"


def test_parse_review_response_invalid():
    result = parse_review_response("invalid text with no markers")
    assert result is None


def test_load_rules_empty(tmp_path):
    rules_path = tmp_path / "review_rules.yaml"
    rules_path.write_text("rules: []", encoding="utf-8")
    rules = load_rules(str(rules_path))
    assert rules == []


def test_save_new_rules_no_duplicates(tmp_path):
    rules_path = tmp_path / "review_rules.yaml"
    rules_path.write_text(
        yaml.dump({"rules": [{"pattern": "existing", "fix": "fix1", "added": "2026-01-01", "source": "test"}]}),
        encoding="utf-8"
    )
    new_rules = [
        {"pattern": "existing", "fix": "fix2"},
        {"pattern": "brand_new", "fix": "fix3"},
    ]
    save_new_rules(new_rules, str(rules_path))
    loaded = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    patterns = [r["pattern"] for r in loaded["rules"]]
    assert patterns.count("existing") == 1
    assert "brand_new" in patterns
