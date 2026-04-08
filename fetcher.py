import logging
from dataclasses import dataclass

from playwright.sync_api import sync_playwright, Browser, BrowserContext
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MIN_BODY_LENGTH = 200


@dataclass
class Article:
    title: str
    author: str
    date: str
    url: str
    body: str


def create_session(cookie_str: str) -> dict:
    """Cookie文字列をパースしてdict形式で返す（Playwright用）"""
    cookies = []
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" in pair:
            key, value = pair.split("=", 1)
            cookies.append({
                "name": key.strip(),
                "value": value.strip(),
                "domain": ".medium.com",
                "path": "/",
            })
    return {"cookies": cookies}


def _create_browser_context(playwright, session_data: dict) -> tuple[Browser, BrowserContext]:
    """Playwrightのブラウザとコンテキストを作成"""
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    )
    context.add_cookies(session_data["cookies"])
    return browser, context


def validate_cookie(session_data: dict) -> bool:
    """Cookieの有効性を確認（Mediumトップページにアクセスして確認）"""
    try:
        with sync_playwright() as p:
            browser, context = _create_browser_context(p, session_data)
            page = context.new_page()
            page.goto("https://medium.com/", wait_until="domcontentloaded", timeout=20000)
            # ページタイトルが "Medium" なら少なくともアクセスできている
            title = page.title()
            browser.close()
            return "medium" in title.lower() or len(title) > 0
    except Exception as e:
        logger.error(f"Cookie validation failed: {e}")
        return False


def extract_article(html: str, url: str) -> Article | None:
    """HTMLからMedium記事のコンテンツを抽出"""
    soup = BeautifulSoup(html, "html.parser")

    # Medium uses <article> tag for the main content
    article_tag = soup.find("article")
    if not article_tag:
        # Fallback: try to find the main content area
        article_tag = soup.find("main") or soup.find("div", {"role": "article"})
    if not article_tag:
        logger.warning(f"No article content found: {url}")
        return None

    # タイトル抽出
    h1 = article_tag.find("h1")
    if not h1:
        h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else "Untitled"
    if title == "Untitled" and soup.title:
        title = soup.title.get_text(strip=True).replace(" | Medium", "").strip()

    # 著者抽出
    author_el = soup.find(attrs={"data-testid": "authorName"})
    if not author_el:
        # Fallback: meta tag
        meta_author = soup.find("meta", {"name": "author"})
        author = meta_author["content"] if meta_author and meta_author.get("content") else "Unknown"
    else:
        author = author_el.get_text(strip=True)

    # 公開日抽出
    time_el = soup.find("time")
    if time_el and time_el.get("datetime"):
        date = time_el["datetime"][:10]
    else:
        meta_date = soup.find("meta", {"property": "article:published_time"})
        date = meta_date["content"][:10] if meta_date and meta_date.get("content") else ""

    # 本文抽出
    body_parts = []
    for el in article_tag.find_all(["p", "h1", "h2", "h3", "h4", "pre", "blockquote", "li", "figure"]):
        text = el.get_text(strip=True)
        if text and text != title:  # タイトルの重複を除外
            body_parts.append(text)
    body = "\n\n".join(body_parts)

    if len(body) < MIN_BODY_LENGTH:
        logger.warning(f"Article body too short ({len(body)} chars), possibly paywalled: {url}")
        return None

    return Article(title=title, author=author, date=date, url=url, body=body)


def fetch_article(session_data: dict, url: str) -> Article | None:
    """Playwrightを使ってMedium記事を取得し、パースする"""
    try:
        with sync_playwright() as p:
            browser, context = _create_browser_context(p, session_data)
            page = context.new_page()
            logger.info(f"Fetching: {url}")
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            # JSレンダリングを待つ
            page.wait_for_timeout(5000)
            html = page.content()
            browser.close()
    except Exception as e:
        logger.warning(f"Failed to fetch {url}: {e}")
        return None
    return extract_article(html, url)
