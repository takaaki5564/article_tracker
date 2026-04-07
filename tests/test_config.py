# tests/test_config.py
import os
import pytest
from unittest.mock import patch

from config import load_config


def test_load_config_success():
    """全必須環境変数が設定されている場合、正常にConfigを返す"""
    env = {
        "ANTHROPIC_API_KEY": "sk-ant-test",
        "NOTION_API_KEY": "ntn_test",
        "NOTION_DATABASE_ID": "abc123",
        "MEDIUM_COOKIE": "sid=test; uid=test",
    }
    with patch("config.load_dotenv"), patch.dict(os.environ, env, clear=False):
        cfg = load_config()
        assert cfg.anthropic_api_key == "sk-ant-test"
        assert cfg.notion_api_key == "ntn_test"
        assert cfg.notion_database_id == "abc123"
        assert cfg.medium_cookie == "sid=test; uid=test"


def test_load_config_missing_key():
    """必須環境変数が欠けている場合、SystemExitを送出する"""
    env = {
        "ANTHROPIC_API_KEY": "sk-ant-test",
        # NOTION_API_KEY missing
    }
    with patch("config.load_dotenv"), patch.dict(os.environ, env, clear=False):
        # Remove keys that might exist
        for key in ["NOTION_API_KEY", "NOTION_DATABASE_ID", "MEDIUM_COOKIE"]:
            os.environ.pop(key, None)
        with pytest.raises(SystemExit):
            load_config()
