# Medium記事自動要約・Notion投稿パイプライン 設計書

## 概要

Medium記事のURLを入力として受け取り、記事本文を取得し、Claude APIで日本語要約を生成し、Notionデータベースにページとして登録するPythonスクリプト。

要約はQiitaブログ投稿風の章・節構成で、非技術者にもわかる平易な日本語で記述する。Mermaid記法の図を含め、各セクション末尾に参考文献を都度記載する。

## 要件

### 機能要件

- Medium記事（有料記事含む）の本文を取得できる
- Claude APIで構造化された日本語要約を生成する
- Notionの指定データベースにページとして登録する
- バッチ処理: 複数URLをテキストファイルで一括指定
- 要約フォーマットはYAMLテンプレートで外出し、後から変更可能

### 非機能要件

- エラー時はスキップして次の記事へ（1件の失敗で全体が止まらない）
- 処理結果のサマリーを表示（成功N件、失敗N件）

## アーキテクチャ

### ファイル構成

```
article_tracker/
├── main.py                  # エントリーポイント（バッチ実行）
├── config.py                # 設定読み込み（.env）
├── fetcher.py               # Medium記事の本文取得（Cookie認証付き）
├── summarizer.py            # Claude APIで要約生成
├── notion_poster.py         # Notion APIでページ作成
├── template.yaml            # 要約フォーマットのテンプレート（外出し）
├── requirements.txt
├── .env.example             # 環境変数のサンプル
└── urls.txt                 # 入力: 処理するURLリスト（1行1URL）
```

### データフロー

```
urls.txt（1行1URL）
  │
  ▼
fetcher.py ──(Cookie付きHTTPリクエスト)──► Medium HTML
  │
  ▼
BeautifulSoupで本文・メタ情報抽出
  │
  ▼
summarizer.py ──(Claude API)──► 構造化された日本語要約
  │                              （template.yamlのフォーマットに従う）
  ▼
notion_poster.py ──(Notion API)──► Notionデータベースにページ作成
```

## モジュール詳細

### config.py — 設定管理

`.env`ファイルから以下の環境変数を読み込む:

| 変数名 | 用途 |
|--------|------|
| `ANTHROPIC_API_KEY` | Claude API認証キー |
| `NOTION_API_KEY` | Notion Integration APIキー |
| `NOTION_DATABASE_ID` | 投稿先NotionデータベースのID（`298a2482128f8054b5a6d80430c260e0`）|
| `MEDIUM_COOKIE` | Mediumの認証Cookie（`sid=...`形式）|

`python-dotenv`で読み込み、未設定の必須変数があればエラーで停止する。

### fetcher.py — 記事取得

**責務**: Medium記事のHTMLを取得し、本文とメタ情報を抽出する。

**認証方式**: `requests.Session`にMediumの`sid` Cookieをセットしてリクエスト。`.env`の`MEDIUM_COOKIE`に`sid=<value>`形式で設定。

**抽出対象**:
- タイトル
- 著者名
- 公開日
- 推定読了時間
- 元URL
- 本文テキスト

**出力**: `Article`データクラス

```python
@dataclass
class Article:
    title: str
    author: str
    date: str
    url: str
    body: str
    reading_time: str
```

**エラー処理**:
- HTTP エラー → スキップ＆警告ログ
- 本文200字未満 → ペイウォール等と判断しスキップ＆警告ログ

**本文抽出の実装方針**: BeautifulSoupでMediumの`<article>`タグ内のテキストを抽出。Mediumは`<article>`内に`<p>`, `<h1>`〜`<h4>`, `<pre>`, `<blockquote>`, `<figure>`等の要素で記事を構成しているため、これらを順に走査してテキスト化する。

### summarizer.py — Claude API要約生成

**責務**: 記事本文を受け取り、template.yamlで定義されたフォーマットに従って日本語要約を生成する。

**使用モデル**: `claude-sonnet-4-6`

**プロンプト構成**:
1. `template.yaml`からセクション定義と設定を読み込む
2. 記事本文とメタ情報をコンテキストとして渡す
3. 各セクションの指示に従い、構造化されたMarkdown形式で出力するよう指示

**template.yamlの構造**:

```yaml
sections:
  - key: title
    label: "タイトル"
    instruction: "記事の内容を端的に表す日本語タイトル。40字以内"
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

**出力形式**: 各セクションをキー付きの辞書として返す。Claude APIのレスポンスをパースし、セクションごとに分割する。

### notion_poster.py — Notion投稿

**責務**: 要約結果をNotionデータベースの新規ページとして登録する。

**使用ライブラリ**: `notion-client`（Notion公式Python SDK）

**データベースプロパティ**:

| プロパティ名 | 型 | 内容 |
|-------------|------|------|
| Name | Title | 日本語要約タイトル |
| URL | URL | 元記事のURL |
| Author | Rich Text | 著者名 |
| Published | Date | 公開日 |
| Status | Select | 処理ステータス |

**ページ本文のBlock構成**:

各セクションを以下のNotionブロックに変換する:

- セクション見出し → `heading_2`ブロック
- 本文テキスト → `paragraph`ブロック（Notion APIの2000文字制限に対応し、長文は分割）
- Mermaid図 → `code`ブロック（language: `"mermaid"`）
- 箇条書き → `bulleted_list_item`ブロック
- 参考文献 → セクション末尾に`bulleted_list_item`で配置
- 質疑応答 → `toggle`ブロック（質問をトグル見出し、回答を内部に格納）

### main.py — バッチ実行

**責務**: 全体のパイプラインを制御する。

**処理フロー**:
1. `config.py`で設定を読み込み・検証
2. `urls.txt`を読み込み（空行・`#`コメント行はスキップ）
3. 各URLに対して順次実行:
   - `fetcher.py`で記事取得
   - `summarizer.py`で要約生成
   - `notion_poster.py`でNotion投稿
4. エラーが発生した記事はスキップし、次の記事へ進む
5. 終了時にサマリー表示（成功N件、失敗N件、スキップN件）

**実行方法**:
```bash
python main.py                    # urls.txtを読み込んで実行
python main.py --file other.txt   # 別のファイルを指定
python main.py --url https://...  # 単一URL指定も可能
```

## 環境変数（.env.example）

```
ANTHROPIC_API_KEY=sk-ant-...
NOTION_API_KEY=ntn_...
NOTION_DATABASE_ID=298a2482128f8054b5a6d80430c260e0
MEDIUM_COOKIE=sid=...
```

## 依存パッケージ（requirements.txt）

```
requests>=2.31.0
beautifulsoup4>=4.12.0
anthropic>=0.40.0
notion-client>=2.2.0
python-dotenv>=1.0.0
pyyaml>=6.0.0
```

## 制約・注意事項

- Mediumの有料記事取得にはブラウザからコピーしたCookie（`sid`）が必要。有効期限切れ時は手動で再設定する
- MediumのHTML構造が変更された場合、`fetcher.py`の抽出ロジックの修正が必要
- Notion APIのブロック追加は1リクエストあたり100ブロックまで。長い要約は複数回に分けてリクエストする
- Claude APIのコンテキスト長に収まるよう、記事本文は必要に応じて先頭部分を優先的に使用する
