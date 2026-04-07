import pytest
from unittest.mock import patch, MagicMock
from fetcher import Article, extract_article, create_session, validate_cookie


def _make_medium_html(title="Test Title", author="Test Author", body_text="A" * 300):
    """テスト用のMedium風HTMLを生成"""
    return f"""
    <html><head><title>{title}</title></head>
    <body>
    <article>
        <h1>{title}</h1>
        <div data-testid="authorName">{author}</div>
        <time datetime="2026-01-15">{{}}</time>
        <p>{body_text}</p>
    </article>
    </body></html>
    """


def test_extract_article_success():
    """正常なHTMLからArticleを抽出できる"""
    html = _make_medium_html()
    article = extract_article(html, "https://medium.com/test")
    assert article.title == "Test Title"
    assert article.url == "https://medium.com/test"
    assert len(article.body) >= 200


def test_extract_article_too_short():
    """本文が200字未満の場合Noneを返す"""
    html = _make_medium_html(body_text="Short")
    article = extract_article(html, "https://medium.com/test")
    assert article is None


def test_create_session_sets_cookie():
    """SessionにCookieが正しくセットされる"""
    session = create_session("sid=abc123; uid=def456")
    cookies = session.cookies.get_dict()
    assert cookies.get("sid") == "abc123"
    assert cookies.get("uid") == "def456"
