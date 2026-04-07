import logging
import re
from dataclasses import dataclass

import requests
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


def create_session(cookie_str: str) -> requests.Session:
    session = requests.Session()
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" in pair:
            key, value = pair.split("=", 1)
            session.cookies.set(key.strip(), value.strip())
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return session


def validate_cookie(session: requests.Session) -> bool:
    try:
        resp = session.get("https://medium.com/", timeout=15)
        return resp.status_code == 200
    except requests.RequestException as e:
        logger.error(f"Cookie validation failed: {e}")
        return False


def extract_article(html: str, url: str) -> Article | None:
    soup = BeautifulSoup(html, "html.parser")

    article_tag = soup.find("article")
    if not article_tag:
        logger.warning(f"No <article> tag found: {url}")
        return None

    h1 = article_tag.find("h1")
    title = h1.get_text(strip=True) if h1 else soup.title.get_text(strip=True) if soup.title else "Untitled"

    author_el = soup.find(attrs={"data-testid": "authorName"})
    author = author_el.get_text(strip=True) if author_el else "Unknown"

    time_el = soup.find("time")
    date = time_el.get("datetime", "")[:10] if time_el else ""

    body_parts = []
    for el in article_tag.find_all(["p", "h1", "h2", "h3", "h4", "pre", "blockquote", "li", "figure"]):
        text = el.get_text(strip=True)
        if text:
            body_parts.append(text)
    body = "\n\n".join(body_parts)

    if len(body) < MIN_BODY_LENGTH:
        logger.warning(f"Article body too short ({len(body)} chars), possibly paywalled: {url}")
        return None

    return Article(title=title, author=author, date=date, url=url, body=body)


def fetch_article(session: requests.Session, url: str) -> Article | None:
    try:
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning(f"Failed to fetch {url}: {e}")
        return None
    return extract_article(resp.text, url)
