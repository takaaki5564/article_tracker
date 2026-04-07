# Medium記事自動要約・Notion投稿パイプライン Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Medium記事のURLを入力し、Claude APIで日本語要約を生成、レビュー後にNotionデータベースに自動登録するPythonパイプラインを構築する。

**Architecture:** 5つの独立モジュール（config, fetcher, summarizer, reviewer, notion_poster）をmain.pyが順次呼び出すパイプライン構成。要約フォーマットはtemplate.yamlで外出し、レビューの修正ルールはreview_rules.yamlに蓄積して次回以降にフィードバックする。

**Tech Stack:** Python 3.10+, requests, beautifulsoup4, anthropic SDK, notion-client, python-dotenv, pyyaml

**Spec:** `docs/superpowers/specs/2026-04-07-medium-article-summarizer-design.md`

---

## File Structure

| File | Responsibility |
|------|---------------|
| `config.py` | .env読み込み、環境変数バリデーション、ロガー設定 |
| `fetcher.py` | Medium記事のHTML取得、BeautifulSoupで本文・メタ情報抽出、Cookie検証 |
| `summarizer.py` | template.yaml読み込み、Claude APIで要約JSON生成、レスポンスパース |
| `reviewer.py` | 要約のレビュー＆修正（Claude API 2回目）、review_rules.yaml読み書き |
| `notion_poster.py` | Markdown→Notionブロック変換、重複チェック、ページ作成 |
| `main.py` | CLI引数パース、バッチ実行制御、サマリー表示 |
| `template.yaml` | 要約フォーマット定義（セクション構成・設定） |
| `review_rules.yaml` | レビュー修正ルールの蓄積ファイル（初期は空） |
| `.env.example` | 環境変数サンプル |
| `requirements.txt` | 依存パッケージ |
| `tests/test_config.py` | config.pyのテスト |
| `tests/test_fetcher.py` | fetcher.pyのテスト |
| `tests/test_summarizer.py` | summarizer.pyのテスト |
| `tests/test_reviewer.py` | reviewer.pyのテスト |
| `tests/test_notion_poster.py` | notion_poster.pyのテスト |
| `tests/test_main.py` | main.pyの統合テスト |
| `tests/conftest.py` | テストのimportパス設定 |

---

### Task 1: プロジェクトセットアップ（設定ファイル群）

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `template.yaml`
- Create: `review_rules.yaml`
- Create: `tests/conftest.py`

- [ ] **Step 1: requirements.txtを作成**

```
requests>=2.31.0
beautifulsoup4>=4.12.0
anthropic>=0.40.0
notion-client>=2.2.0
python-dotenv>=1.0.0
pyyaml>=6.0.0
pytest>=8.0.0
```

- [ ] **Step 2: .env.exampleを作成**

```
ANTHROPIC_API_KEY=your-anthropic-api-key
NOTION_API_KEY=your-notion-api-key
NOTION_DATABASE_ID=your-notion-database-id
MEDIUM_COOKIE=sid=your-sid-value; uid=your-uid-value
```

- [ ] **Step 3: template.yamlを作成**

スペックのtemplate.yaml構造をそのまま作成する（sections 9項目 + settings）。

```yaml
sections:
  - key: title
    label: "タイトル"
    instruction: "記事の内容を端的に表す日本語タイトル。40字以内"
  - key: overview
    label: "概要"
    instruction: "この記事の内容を100字程度の1文で簡潔にまとめる。背景や詳細には踏み込まず、何について書かれた記事かを端的に伝える"
  - key: background
    label: "背景"
    instruction: "この記事が書かれた背景・文脈を調査・推測して説明。非技術者にもわかる言葉で。参考文献があれば記載"
  - key: purpose
    label: "記事の目的"
    instruction: "この記事が何を達成しようとしているかを明確に記載"
  - key: summary
    label: "結果の要旨"
    instruction: "主要な結論・発見を箇条書き3-5点で"
  - key: approach
    label: "アプローチ・視点の特徴"
    instruction: "手法やアプローチの特徴。Mermaid記法のフローチャートやシーケンス図を必ず1つ以上含める"
    include_diagram: true
  - key: results
    label: "結果と効果"
    instruction: "具体的な結果・効果・数値があれば記載"
  - key: conclusion
    label: "まとめ・所感"
    instruction: "記事全体のまとめと、技術的な所感"
  - key: qa
    label: "質疑応答"
    instruction: "読者向けの素朴な疑問3つ＋発表時に聞かれそうな質問3つ、それぞれ回答付き"

settings:
  language: "ja"
  audience: "非技術者にもわかるように"
  style: "Qiitaブログ投稿風。短めの章・節構成"
  references: "各セクション末尾に関連する参考文献・URLを記載"
  diagrams: "Mermaid記法を使用"
```

- [ ] **Step 4: review_rules.yamlを作成（初期状態）**

```yaml
rules: []
```

- [ ] **Step 5: tests/conftest.pyを作成**

```python
# tests/conftest.py
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

- [ ] **Step 6: 依存パッケージをインストール**

Run: `pip install -r requirements.txt`

- [ ] **Step 7: コミット**

```bash
git add requirements.txt .env.example template.yaml review_rules.yaml tests/conftest.py
git commit -m "chore: add project config files (requirements, template, env example, conftest)"
```

---

### Task 2: config.py — 設定管理

**Files:**
- Create: `config.py`
- Create: `tests/test_config.py`

- [ ] **Step 1: テストを書く**

```python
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
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'config'`

- [ ] **Step 3: config.pyを実装**

```python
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
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_config.py -v`
Expected: 2 passed

- [ ] **Step 5: コミット**

```bash
git add config.py tests/test_config.py
git commit -m "feat: add config module with env loading and logging setup"
```

---

### Task 3: fetcher.py — Medium記事取得

**Files:**
- Create: `fetcher.py`
- Create: `tests/test_fetcher.py`

- [ ] **Step 1: テストを書く**

```python
# tests/test_fetcher.py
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
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_fetcher.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'fetcher'`

- [ ] **Step 3: fetcher.pyを実装**

```python
# fetcher.py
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
        # ログイン済みならリダイレクトされない、またはステータス200
        return resp.status_code == 200
    except requests.RequestException as e:
        logger.error(f"Cookie validation failed: {e}")
        return False


def extract_article(html: str, url: str) -> Article | None:
    soup = BeautifulSoup(html, "html.parser")

    # タイトル抽出
    article_tag = soup.find("article")
    if not article_tag:
        logger.warning(f"No <article> tag found: {url}")
        return None

    h1 = article_tag.find("h1")
    title = h1.get_text(strip=True) if h1 else soup.title.get_text(strip=True) if soup.title else "Untitled"

    # 著者抽出
    author_el = soup.find(attrs={"data-testid": "authorName"})
    author = author_el.get_text(strip=True) if author_el else "Unknown"

    # 公開日抽出
    time_el = soup.find("time")
    date = time_el.get("datetime", "")[:10] if time_el else ""

    # 本文抽出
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
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_fetcher.py -v`
Expected: 3 passed

- [ ] **Step 5: コミット**

```bash
git add fetcher.py tests/test_fetcher.py
git commit -m "feat: add fetcher module for Medium article extraction with cookie auth"
```

---

### Task 4: summarizer.py — Claude API要約生成

**Files:**
- Create: `summarizer.py`
- Create: `tests/test_summarizer.py`

- [ ] **Step 1: テストを書く**

```python
# tests/test_summarizer.py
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
    # プロンプト内の記事本文が50,000文字以下に切り詰められている
    assert "あ" * 50000 in prompt
    assert "あ" * 50001 not in prompt
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_summarizer.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: summarizer.pyを実装**

```python
# summarizer.py
import json
import logging
import re

import yaml
import anthropic

logger = logging.getLogger(__name__)

REQUIRED_SECTIONS = ["title", "overview", "background", "purpose"]
MAX_BODY_LENGTH = 50_000
MODEL = "claude-sonnet-4-6"


def load_template(template_path: str) -> dict:
    with open(template_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_prompt(title: str, author: str, body: str,
                 template_path: str, rules: list[dict]) -> str:
    template = load_template(template_path)
    sections = template["sections"]
    settings = template["settings"]

    if len(body) > MAX_BODY_LENGTH:
        logger.warning(f"Article body truncated from {len(body)} to {MAX_BODY_LENGTH} chars")
        body = body[:MAX_BODY_LENGTH]

    section_instructions = "\n".join(
        f'- "{s["key"]}": {s["instruction"]}'
        for s in sections
    )

    keys = [s["key"] for s in sections]
    json_skeleton = ", ".join(f'"{k}": "..."' for k in keys)

    rules_text = ""
    if rules:
        rules_text = "\n\n## 過去のレビューで発見された修正ルール（必ず従ってください）\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    return f"""あなたは技術記事を日本語で要約する専門家です。

## 出力要件
- 言語: {settings["language"]}
- 対象読者: {settings["audience"]}
- スタイル: {settings["style"]}
- 参考文献: {settings["references"]}
- 図: {settings["diagrams"]}
{rules_text}

## 記事情報
- タイトル: {title}
- 著者: {author}

## 記事本文
{body}

## 各セクションの指示
{section_instructions}

## 出力形式
以下のJSON形式で出力してください。各セクションの値はMarkdown形式の文字列です。
見出し（##, ###）、箇条書き（-）、Mermaidコードブロック、太字（**）、リンク（[text](url)）を適宜使用してください。

```json
{{{json_skeleton}}}
```"""


def parse_response(response_text: str) -> dict | None:
    pattern = r"```json\s*\n?(.*?)\n?\s*```"
    match = re.search(pattern, response_text, re.DOTALL)
    if not match:
        logger.error("No JSON block found in response")
        return None

    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}")
        return None

    missing = [k for k in REQUIRED_SECTIONS if k not in data]
    if missing:
        logger.error(f"Missing required sections: {missing}")
        return None

    return data


def summarize(api_key: str, article_title: str, author: str, body: str,
              template_path: str = "template.yaml",
              rules: list[dict] | None = None) -> dict | None:
    rules = rules or []
    prompt = build_prompt(article_title, author, body, template_path, rules)

    client = anthropic.Anthropic(api_key=api_key)

    for attempt in range(2):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            )
            response_text = message.content[0].text
            result = parse_response(response_text)
            if result is not None:
                return result
            if attempt == 0:
                logger.warning("Parse failed, retrying with error context")
                prompt += "\n\n前回の出力がJSONとしてパースできませんでした。正しいJSON形式で再出力してください。"
        except anthropic.RateLimitError as e:
            retry_after = int(e.response.headers.get("retry-after", 60))
            logger.warning(f"Rate limited, waiting {retry_after}s")
            import time
            time.sleep(retry_after)
        except anthropic.APIError as e:
            logger.error(f"Claude API error: {e}")
            return None

    logger.error("Failed to get valid summary after retries")
    return None
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_summarizer.py -v`
Expected: 6 passed

- [ ] **Step 5: コミット**

```bash
git add summarizer.py tests/test_summarizer.py
git commit -m "feat: add summarizer module with Claude API integration and JSON parsing"
```

---

### Task 5: reviewer.py — レビュー＆修正

**Files:**
- Create: `reviewer.py`
- Create: `tests/test_reviewer.py`

- [ ] **Step 1: テストを書く**

```python
# tests/test_reviewer.py
import json
import os
import pytest
import yaml
from unittest.mock import patch, MagicMock
from reviewer import build_review_prompt, parse_review_response, load_rules, save_new_rules


def test_build_review_prompt_contains_summary():
    """レビュープロンプトに要約内容が含まれる"""
    summary = {"title": "テスト", "background": "背景テスト"}
    prompt = build_review_prompt(summary, rules=[])
    assert "テスト" in prompt
    assert "背景テスト" in prompt


def test_build_review_prompt_includes_existing_rules():
    """既存ルールがプロンプトに含まれる"""
    rules = [{"pattern": "テストパターン", "fix": "修正方法"}]
    prompt = build_review_prompt({"title": "t"}, rules=rules)
    assert "テストパターン" in prompt


def test_parse_review_response_valid():
    """正常なレビューレスポンスをパースできる"""
    data = {
        "revised_summary": {"title": "修正済み", "overview": "概要"},
        "review_notes": ["修正1"],
        "new_rules": [{"pattern": "p", "fix": "f"}]
    }
    text = f"```json\n{json.dumps(data, ensure_ascii=False)}\n```"
    result = parse_review_response(text)
    assert result["revised_summary"]["title"] == "修正済み"
    assert len(result["new_rules"]) == 1


def test_parse_review_response_invalid():
    """パース失敗時Noneを返す"""
    result = parse_review_response("invalid")
    assert result is None


def test_load_rules_empty(tmp_path):
    """空のreview_rules.yamlからは空リストを返す"""
    rules_path = tmp_path / "review_rules.yaml"
    rules_path.write_text("rules: []", encoding="utf-8")
    rules = load_rules(str(rules_path))
    assert rules == []


def test_save_new_rules_no_duplicates(tmp_path):
    """既存ルールと同じpatternは追加しない"""
    rules_path = tmp_path / "review_rules.yaml"
    rules_path.write_text(
        yaml.dump({"rules": [{"pattern": "existing", "fix": "fix1", "added": "2026-01-01", "source": "test"}]}),
        encoding="utf-8"
    )
    new_rules = [
        {"pattern": "existing", "fix": "fix2"},  # duplicate - should skip
        {"pattern": "brand_new", "fix": "fix3"},  # new - should add
    ]
    save_new_rules(new_rules, str(rules_path))
    loaded = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    patterns = [r["pattern"] for r in loaded["rules"]]
    assert patterns.count("existing") == 1
    assert "brand_new" in patterns
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_reviewer.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: reviewer.pyを実装**

```python
# reviewer.py
import json
import logging
import re
from datetime import date

import yaml
import anthropic

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"


def load_rules(rules_path: str = "review_rules.yaml") -> list[dict]:
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data.get("rules", []) if data else []
    except FileNotFoundError:
        return []


def save_new_rules(new_rules: list[dict], rules_path: str = "review_rules.yaml") -> None:
    if not new_rules:
        return
    existing = load_rules(rules_path)
    existing_patterns = {r["pattern"] for r in existing}
    added = []
    for rule in new_rules:
        if rule["pattern"] not in existing_patterns:
            existing.append({
                "pattern": rule["pattern"],
                "fix": rule["fix"],
                "added": str(date.today()),
                "source": "reviewer.py自動追加",
            })
            added.append(rule["pattern"])
    if added:
        with open(rules_path, "w", encoding="utf-8") as f:
            yaml.dump({"rules": existing}, f, allow_unicode=True, default_flow_style=False)
        logger.info(f"Added {len(added)} new review rules: {added}")


def build_review_prompt(summary: dict, rules: list[dict]) -> str:
    summary_json = json.dumps(summary, ensure_ascii=False, indent=2)

    rules_text = ""
    if rules:
        rules_text = "\n## 過去に発見された修正パターン（同じ問題が残っていないか確認してください）\n"
        for r in rules:
            rules_text += f'- {r["pattern"]} → {r["fix"]}\n'

    return f"""あなたは技術記事の日本語要約をレビューする専門家です。
以下の要約を5つの観点でレビューし、修正版を出力してください。

## レビュー観点
1. **表現**: 非技術者にわかりにくい用語が残っていないか。未定義の専門用語は初出時に説明があるか
2. **内容**: 背景→目的→結果の論理的なつながり。行間の補足が十分か。事実と推測が区別されているか
3. **フォーマット**: 各セクションの長さのバランス。Mermaid図が適切か（構文エラーがないか）。参考文献が各セクション末尾にあるか
4. **質疑応答**: 素朴な疑問と専門的な質問の両方があるか。回答が具体的か。質問の多様性（重複していないか）
5. **概要**: 100字程度で簡潔にまとまっているか。背景や詳細に踏み込みすぎていないか
{rules_text}

## レビュー対象の要約
```json
{summary_json}
```

## 出力形式
以下のJSON形式で出力してください。

```json
{{
  "revised_summary": {{修正済みの要約。元の要約と同じキー構成}},
  "review_notes": ["修正点1の説明", "修正点2の説明", ...],
  "new_rules": [
    {{"pattern": "今回発見した汎用的な問題パターン", "fix": "修正方法"}},
    ...
  ]
}}
```

修正不要なセクションもrevised_summaryにそのまま含めてください。
new_rulesには今回の記事固有でない、汎用的に適用できる修正パターンのみ記載してください。修正がなければ空配列にしてください。"""


def parse_review_response(response_text: str) -> dict | None:
    pattern = r"```json\s*\n?(.*?)\n?\s*```"
    match = re.search(pattern, response_text, re.DOTALL)
    if not match:
        logger.error("No JSON block found in review response")
        return None
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        logger.error(f"Review JSON parse error: {e}")
        return None
    if "revised_summary" not in data:
        logger.error("Review response missing 'revised_summary'")
        return None
    return data


def review_summary(api_key: str, summary: dict,
                   rules_path: str = "review_rules.yaml") -> dict:
    rules = load_rules(rules_path)
    prompt = build_review_prompt(summary, rules)

    client = anthropic.Anthropic(api_key=api_key)

    for attempt in range(2):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            )
            response_text = message.content[0].text
            result = parse_review_response(response_text)
            if result is None:
                if attempt == 0:
                    logger.warning("Review parse failed, retrying")
                    prompt += "\n\n前回の出力がJSONとしてパースできませんでした。正しいJSON形式で再出力してください。"
                    continue
                logger.warning("Review parse failed after retry, using original summary")
                return summary

            # Log review notes
            for note in result.get("review_notes", []):
                logger.info(f"Review: {note}")

            # Save new rules
            save_new_rules(result.get("new_rules", []), rules_path)

            return result["revised_summary"]
        except anthropic.RateLimitError as e:
            retry_after = int(e.response.headers.get("retry-after", 60))
            logger.warning(f"Rate limited during review, waiting {retry_after}s")
            import time
            time.sleep(retry_after)
        except anthropic.APIError as e:
            logger.error(f"Claude API error during review: {e}")
            return summary

    logger.warning("Review failed after retries, using original summary")
    return summary
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_reviewer.py -v`
Expected: 6 passed

- [ ] **Step 5: コミット**

```bash
git add reviewer.py tests/test_reviewer.py
git commit -m "feat: add reviewer module with quality review and rule accumulation"
```

---

### Task 6: notion_poster.py — Notion投稿

**Files:**
- Create: `notion_poster.py`
- Create: `tests/test_notion_poster.py`

- [ ] **Step 1: テストを書く（Markdown→Notionブロック変換）**

```python
# tests/test_notion_poster.py
import pytest
from notion_poster import (
    markdown_to_blocks,
    parse_inline_formatting,
    split_blocks_for_api,
)


def test_heading2_conversion():
    """## をheading_2ブロックに変換"""
    blocks = markdown_to_blocks("## セクション見出し")
    assert blocks[0]["type"] == "heading_2"
    assert blocks[0]["heading_2"]["rich_text"][0]["text"]["content"] == "セクション見出し"


def test_heading3_conversion():
    """### をheading_3ブロックに変換"""
    blocks = markdown_to_blocks("### サブ見出し")
    assert blocks[0]["type"] == "heading_3"


def test_bullet_conversion():
    """- をbulleted_list_itemに変換"""
    blocks = markdown_to_blocks("- 項目1\n- 項目2")
    assert len(blocks) == 2
    assert blocks[0]["type"] == "bulleted_list_item"
    assert blocks[1]["type"] == "bulleted_list_item"


def test_mermaid_code_block():
    """```mermaid をcodeブロック（language: mermaid）に変換"""
    md = "```mermaid\ngraph TD\n  A-->B\n```"
    blocks = markdown_to_blocks(md)
    assert blocks[0]["type"] == "code"
    assert blocks[0]["code"]["language"] == "mermaid"


def test_paragraph_conversion():
    """通常テキストをparagraphに変換"""
    blocks = markdown_to_blocks("通常のテキストです")
    assert blocks[0]["type"] == "paragraph"


def test_inline_bold():
    """**太字** をboldアノテーションに変換"""
    parts = parse_inline_formatting("これは**太字**です")
    bold_parts = [p for p in parts if p.get("annotations", {}).get("bold")]
    assert len(bold_parts) == 1
    assert bold_parts[0]["text"]["content"] == "太字"


def test_inline_link():
    """[text](url) をlink付きrich_textに変換"""
    parts = parse_inline_formatting("詳細は[こちら](https://example.com)を参照")
    link_parts = [p for p in parts if p["text"].get("link")]
    assert len(link_parts) == 1
    assert link_parts[0]["text"]["link"]["url"] == "https://example.com"


def test_split_blocks_for_api():
    """100ブロック超を分割する"""
    blocks = [{"type": "paragraph", "paragraph": {"rich_text": []}} for _ in range(250)]
    chunks = split_blocks_for_api(blocks)
    assert len(chunks) == 3
    assert len(chunks[0]) == 100
    assert len(chunks[1]) == 100
    assert len(chunks[2]) == 50


def test_long_paragraph_split():
    """2000文字超のテキストが複数paragraphに分割される"""
    long_text = "あ" * 3000
    blocks = markdown_to_blocks(long_text)
    assert len(blocks) >= 2
    for b in blocks:
        total_len = sum(len(rt["text"]["content"]) for rt in b["paragraph"]["rich_text"])
        assert total_len <= 2000


def test_qa_toggle_blocks():
    """Q&Aセクションをtoggleブロックに変換"""
    from notion_poster import qa_to_toggle_blocks
    qa_md = "### Q1: 質問1\nこれは回答1です\n### Q2: 質問2\nこれは回答2です"
    blocks = qa_to_toggle_blocks(qa_md)
    assert len(blocks) == 2
    assert blocks[0]["type"] == "toggle"
    assert "質問1" in blocks[0]["toggle"]["rich_text"][0]["text"]["content"]
    assert blocks[0]["toggle"]["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == "これは回答1です"
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_notion_poster.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: notion_poster.pyを実装**

```python
# notion_poster.py
import logging
import re
import time

from notion_client import Client

logger = logging.getLogger(__name__)

NOTION_BLOCK_LIMIT = 100
NOTION_TEXT_LIMIT = 2000
API_INTERVAL = 1  # seconds between Notion API calls


def parse_inline_formatting(text: str) -> list[dict]:
    """Markdownのinline書式をNotionのrich_textに変換"""
    parts = []
    # bold and link patterns
    pattern = r"(\*\*(.+?)\*\*|\[(.+?)\]\((.+?)\))"
    last_end = 0

    for match in re.finditer(pattern, text):
        # Add text before match
        if match.start() > last_end:
            plain = text[last_end:match.start()]
            if plain:
                parts.append({"type": "text", "text": {"content": plain}})

        if match.group(2):  # bold
            parts.append({
                "type": "text",
                "text": {"content": match.group(2)},
                "annotations": {"bold": True, "italic": False, "strikethrough": False,
                                "underline": False, "code": False, "color": "default"},
            })
        elif match.group(3):  # link
            parts.append({
                "type": "text",
                "text": {"content": match.group(3), "link": {"url": match.group(4)}},
            })
        last_end = match.end()

    # Remaining text
    if last_end < len(text):
        remaining = text[last_end:]
        if remaining:
            parts.append({"type": "text", "text": {"content": remaining}})

    if not parts:
        parts.append({"type": "text", "text": {"content": text}})

    return parts


def _make_rich_text(text: str) -> list[dict]:
    return parse_inline_formatting(text)


def _split_long_text(text: str, limit: int = NOTION_TEXT_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        chunks.append(text[:limit])
        text = text[limit:]
    return chunks


def markdown_to_blocks(markdown: str) -> list[dict]:
    """Markdown文字列をNotionブロックのリストに変換"""
    blocks = []
    lines = markdown.split("\n")
    i = 0

    while i < len(lines):
        line = lines[i]

        # Code block (including mermaid)
        if line.startswith("```"):
            raw_lang = line[3:].strip().lower()
            # Map to Notion's accepted language values
            NOTION_LANGUAGES = {
                "mermaid", "python", "javascript", "typescript", "java", "c", "c++",
                "c#", "go", "rust", "ruby", "php", "swift", "kotlin", "scala",
                "html", "css", "sql", "bash", "shell", "json", "yaml", "xml",
                "markdown", "r", "matlab", "plain text",
            }
            lang = raw_lang if raw_lang in NOTION_LANGUAGES else "plain text"
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # skip closing ```
            code_content = "\n".join(code_lines)
            blocks.append({
                "type": "code",
                "code": {
                    "rich_text": [{"type": "text", "text": {"content": code_content}}],
                    "language": lang,
                },
            })
            continue

        # Heading 2
        if line.startswith("## "):
            blocks.append({
                "type": "heading_2",
                "heading_2": {"rich_text": _make_rich_text(line[3:].strip())},
            })
            i += 1
            continue

        # Heading 3
        if line.startswith("### "):
            blocks.append({
                "type": "heading_3",
                "heading_3": {"rich_text": _make_rich_text(line[4:].strip())},
            })
            i += 1
            continue

        # Bulleted list
        if line.startswith("- "):
            blocks.append({
                "type": "bulleted_list_item",
                "bulleted_list_item": {"rich_text": _make_rich_text(line[2:].strip())},
            })
            i += 1
            continue

        # Empty line - skip
        if not line.strip():
            i += 1
            continue

        # Paragraph (with long text splitting)
        text = line.strip()
        for chunk in _split_long_text(text):
            blocks.append({
                "type": "paragraph",
                "paragraph": {"rich_text": _make_rich_text(chunk)},
            })
        i += 1

    return blocks


def qa_to_toggle_blocks(qa_markdown: str) -> list[dict]:
    """Q&AセクションをNotionのtoggleブロックに変換"""
    blocks = []
    lines = qa_markdown.split("\n")
    current_q = None
    current_a_lines = []

    for line in lines:
        if line.startswith("### "):
            # Save previous Q&A
            if current_q is not None:
                answer_text = "\n".join(current_a_lines).strip()
                blocks.append({
                    "type": "toggle",
                    "toggle": {
                        "rich_text": _make_rich_text(current_q),
                        "children": [{
                            "type": "paragraph",
                            "paragraph": {"rich_text": _make_rich_text(answer_text)},
                        }],
                    },
                })
            current_q = line[4:].strip()
            current_a_lines = []
        elif current_q is not None:
            if line.strip():
                current_a_lines.append(line.strip())

    # Last Q&A
    if current_q is not None:
        answer_text = "\n".join(current_a_lines).strip()
        blocks.append({
            "type": "toggle",
            "toggle": {
                "rich_text": _make_rich_text(current_q),
                "children": [{
                    "type": "paragraph",
                    "paragraph": {"rich_text": _make_rich_text(answer_text or "（回答なし）")},
                }],
            },
        })
    return blocks


def split_blocks_for_api(blocks: list[dict], limit: int = NOTION_BLOCK_LIMIT) -> list[list[dict]]:
    return [blocks[i:i + limit] for i in range(0, len(blocks), limit)]


def check_duplicate(client: Client, database_id: str, url: str) -> bool:
    results = client.databases.query(
        database_id=database_id,
        filter={"property": "URL", "url": {"equals": url}},
    )
    return len(results.get("results", [])) > 0


def create_notion_page(client: Client, database_id: str,
                       summary: dict, article_url: str,
                       author: str, date: str) -> str | None:
    # Check duplicate
    if check_duplicate(client, database_id, article_url):
        logger.info(f"Duplicate URL, skipping: {article_url}")
        return None

    # Build page properties
    properties = {
        "Name": {"title": [{"text": {"content": summary.get("title", "Untitled")}}]},
        "URL": {"url": article_url},
        "Author": {"rich_text": [{"text": {"content": author}}]},
        "Status": {"select": {"name": "Done"}},
    }
    if date:
        properties["Published"] = {"date": {"start": date}}

    # Build page body blocks
    all_blocks = []

    # Overview as callout-style paragraph (before background)
    overview = summary.get("overview", "")
    if overview:
        all_blocks.append({
            "type": "callout",
            "callout": {
                "rich_text": _make_rich_text(overview),
                "icon": {"type": "emoji", "emoji": "📝"},
            },
        })

    # Process each section (skip title and overview, already handled)
    section_order = ["background", "purpose", "summary", "approach",
                     "results", "conclusion", "qa"]
    for key in section_order:
        content = summary.get(key, "")
        if not content:
            continue
        if key == "qa":
            all_blocks.extend(qa_to_toggle_blocks(content))
        else:
            all_blocks.extend(markdown_to_blocks(content))

    # Create page
    page = client.pages.create(
        parent={"database_id": database_id},
        properties=properties,
    )
    page_id = page["id"]
    logger.info(f"Created Notion page: {page_id}")

    # Append blocks in chunks
    chunks = split_blocks_for_api(all_blocks)
    for idx, chunk in enumerate(chunks):
        try:
            client.blocks.children.append(block_id=page_id, children=chunk)
            logger.info(f"Appended block chunk {idx + 1}/{len(chunks)}")
            if idx < len(chunks) - 1:
                time.sleep(API_INTERVAL)
        except Exception as e:
            logger.error(f"Failed to append blocks (chunk {idx + 1}): {e}")
            break

    return page_id
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_notion_poster.py -v`
Expected: 11 passed

- [ ] **Step 5: コミット**

```bash
git add notion_poster.py tests/test_notion_poster.py
git commit -m "feat: add notion_poster with markdown-to-blocks conversion and duplicate check"
```

---

### Task 7: main.py — バッチ実行＆統合

**Files:**
- Create: `main.py`
- Create: `tests/test_main.py`

- [ ] **Step 1: テストを書く**

```python
# tests/test_main.py
import pytest
from main import load_urls


def test_load_urls_filters_comments_and_blanks(tmp_path):
    """空行とコメント行をスキップしてURLを読み込む"""
    f = tmp_path / "urls.txt"
    f.write_text("https://medium.com/article1\n\n# comment\nhttps://medium.com/article2\n  \n")
    urls = load_urls(str(f))
    assert urls == ["https://medium.com/article1", "https://medium.com/article2"]


def test_load_urls_empty_file(tmp_path):
    """空ファイルから空リストを返す"""
    f = tmp_path / "urls.txt"
    f.write_text("")
    urls = load_urls(str(f))
    assert urls == []
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `pytest tests/test_main.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: main.pyを実装**

```python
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

    # Determine URLs
    if args.url:
        urls = [args.url]
    else:
        urls = load_urls(args.file)

    if not urls:
        logger.info("No URLs to process")
        return

    logger.info(f"Processing {len(urls)} URL(s)")

    # Setup sessions/clients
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
            # Fetch
            article = fetch_article(session, url)
            if article is None:
                skipped += 1
                continue

            # Summarize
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

            # Review
            reviewed = review_summary(
                api_key=cfg.anthropic_api_key,
                summary=summary,
            )

            # Post to Notion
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
```

- [ ] **Step 4: テストがパスすることを確認**

Run: `pytest tests/test_main.py -v`
Expected: 2 passed

- [ ] **Step 5: urls.txtのサンプルを作成**

```
# Medium記事URLを1行に1つ記載
# https://medium.com/example/article-1
```

- [ ] **Step 6: コミット**

```bash
git add main.py tests/test_main.py urls.txt
git commit -m "feat: add main.py batch runner with CLI args and pipeline orchestration"
```

---

### Task 8: 統合テスト＆全テスト実行

**Files:**
- Modify: `tests/test_main.py`（統合テスト追加）

- [ ] **Step 1: 全テストを実行**

Run: `pytest tests/ -v`
Expected: All tests pass

- [ ] **Step 2: 実行確認（dry run）**

Run: `python main.py --help`
Expected: ヘルプが表示される

- [ ] **Step 3: .gitignoreに.envを追加確認**

`.gitignore`に`.env`が既に含まれていることを確認。

- [ ] **Step 4: 最終コミット**

```bash
git add -A
git commit -m "chore: finalize project setup, verify all tests pass"
```
