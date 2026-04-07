# tests/test_main.py
import pytest
from main import load_urls


def test_load_urls_filters_comments_and_blanks(tmp_path):
    f = tmp_path / "urls.txt"
    f.write_text("https://medium.com/article1\n\n# comment\nhttps://medium.com/article2\n  \n")
    urls = load_urls(str(f))
    assert urls == ["https://medium.com/article1", "https://medium.com/article2"]


def test_load_urls_empty_file(tmp_path):
    f = tmp_path / "urls.txt"
    f.write_text("")
    urls = load_urls(str(f))
    assert urls == []
