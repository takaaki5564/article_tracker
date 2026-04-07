# config.py
import logging
import os
import sys
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass
class Config:
    anthropic_api_key: str
    notion_api_key: str
    notion_database_id: str
    medium_cookie: str


REQUIRED_VARS = [
    "ANTHROPIC_API_KEY",
    "NOTION_API_KEY",
    "NOTION_DATABASE_ID",
    "MEDIUM_COOKIE",
]


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def load_config() -> Config:
    load_dotenv()
    missing = [v for v in REQUIRED_VARS if not os.environ.get(v)]
    if missing:
        print(f"Missing required environment variables: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    return Config(
        anthropic_api_key=os.environ["ANTHROPIC_API_KEY"],
        notion_api_key=os.environ["NOTION_API_KEY"],
        notion_database_id=os.environ["NOTION_DATABASE_ID"],
        medium_cookie=os.environ["MEDIUM_COOKIE"],
    )
