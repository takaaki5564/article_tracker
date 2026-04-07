# main.py
import argparse
import logging
import sys

from notion_client import Client

from config import load_config, setup_logging
from fetcher import create_session, validate_cookie, fetch_article
from summarizer import summarize
from reviewer import review_summary, load_rules
from notion_poster import create_notion_page

logger = logging.getLogger(__name__)


def load_urls(file_path: str) -> list[str]:
    with open(file_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    urls = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


def main():
    setup_logging()

    parser = argparse.ArgumentParser(description="Medium記事を要約してNotionに投稿")
    parser.add_argument("--file", default="urls.txt", help="URLリストファイル (default: urls.txt)")
    parser.add_argument("--url", help="単一URLを指定して処理")
    args = parser.parse_args()

    cfg = load_config()

    if args.url:
        urls = [args.url]
    else:
        urls = load_urls(args.file)

    if not urls:
        logger.info("No URLs to process")
        return

    logger.info(f"Processing {len(urls)} URL(s)")

    session = create_session(cfg.medium_cookie)
    if not validate_cookie(session):
        logger.error("Medium cookie is invalid or expired. Please update MEDIUM_COOKIE in .env")
        sys.exit(1)

    notion = Client(auth=cfg.notion_api_key)

    success = 0
    failed = 0
    skipped = 0

    for idx, url in enumerate(urls, 1):
        logger.info(f"[{idx}/{len(urls)}] Processing: {url}")
        try:
            article = fetch_article(session, url)
            if article is None:
                skipped += 1
                continue

            rules = load_rules()
            summary = summarize(
                api_key=cfg.anthropic_api_key,
                article_title=article.title,
                author=article.author,
                body=article.body,
                rules=rules,
            )
            if summary is None:
                failed += 1
                continue

            reviewed = review_summary(
                api_key=cfg.anthropic_api_key,
                summary=summary,
            )

            page_id = create_notion_page(
                client=notion,
                database_id=cfg.notion_database_id,
                summary=reviewed,
                article_url=article.url,
                author=article.author,
                date=article.date,
            )
            if page_id is None:
                skipped += 1
            else:
                success += 1

        except Exception as e:
            logger.error(f"Unexpected error processing {url}: {e}")
            failed += 1

    logger.info(f"Done: {success} succeeded, {failed} failed, {skipped} skipped")


if __name__ == "__main__":
    main()
