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
├── reviewer.py              # 要約のレビュー＆修正（Claude API 2回目呼び出し）
├── notion_poster.py         # Notion APIでページ作成
├── template.yaml            # 要約フォーマットのテンプレート（外出し）
├── review_rules.yaml        # レビューで蓄積された修正ルール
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
summarizer.py ──(Claude API 1回目)──► 構造化された日本語要約
  │                                    （template.yamlのフォーマットに従う）
  ▼
reviewer.py ──(Claude API 2回目)──► レビュー＆修正済み要約
  │                                  （review_rules.yamlの既存ルールも適用）
  │                                  （新たな修正パターンをreview_rules.yamlに蓄積）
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
| `NOTION_DATABASE_ID` | 投稿先NotionデータベースのID |
| `MEDIUM_COOKIE` | Mediumの認証Cookie（`sid=<value>; uid=<value>`形式。ブラウザのDevToolsからコピー）|

`python-dotenv`で読み込み、未設定の必須変数があればエラーで停止する。

**ログ設定**: Pythonの`logging`モジュールを使用。INFO以上をstdoutに出力。

| レベル | 用途 |
|--------|------|
| INFO | 処理開始・完了・進捗（「3/10件目を処理中...」）|
| WARNING | 記事スキップ（ペイウォール、Cookie期限切れ等）|
| ERROR | API呼び出し失敗、パースエラー |

### fetcher.py — 記事取得

**責務**: Medium記事のHTMLを取得し、本文とメタ情報を抽出する。

**認証方式**: `requests.Session`にMediumのCookieをセットしてリクエスト。`.env`の`MEDIUM_COOKIE`にブラウザDevToolsからコピーした値を設定（`sid`と`uid`が必要）。

**Cookie検証**: バッチ処理開始前に、既知のMedium記事（任意の公開記事）にアクセスしてCookieの有効性を確認する。無効な場合はエラーで停止し、再設定を促す。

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
    date: str          # ISO 8601形式（"2026-04-07"）
    url: str
    body: str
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

**出力形式**: Claude APIにJSON形式で出力するよう指示する。レスポンスからJSONブロックを抽出し、`dict[str, str]`として返す。

**パース方式**:
1. プロンプトで「以下のJSON形式で出力してください」と指示し、セクションのキーを明示する
2. レスポンスから```json ... ```ブロックを正規表現で抽出
3. `json.loads()`でパース。パース失敗時は1回リトライ（プロンプトにエラーを含めて再リクエスト）
4. 必須セクション（title, overview, background, purpose）が欠けている場合はエラーとしてスキップ

**出力JSON例**:
```json
{
  "title": "記事タイトル",
  "overview": "本記事は、○○の課題に対して△△のアプローチを提案し、□□の効果を示した研究について解説するものである。",
  "background": "## 背景\n本文...\n\n**参考文献**\n- [リンク](url)",
  "purpose": "## 記事の目的\n本文...",
  "summary": "## 結果の要旨\n- 要点1\n- 要点2",
  "approach": "## アプローチ\n本文...\n\n```mermaid\ngraph TD\n  A-->B\n```",
  "results": "## 結果と効果\n本文...",
  "conclusion": "## まとめ・所感\n本文...",
  "qa": "## 質疑応答\n### Q1: ...\nA1: ..."
}
```

各セクションの値はMarkdown形式の文字列。見出し・箇条書き・Mermaidコードブロック等を含む。

**本文の入力制限**: 記事本文は50,000文字を上限とし、超過時は先頭50,000文字に切り詰める。切り詰めが発生した場合はWARNINGログを出力する。

### reviewer.py — レビュー＆修正

**責務**: 生成された要約を品質観点でレビューし、修正版を返す。さらに、修正パターンを`review_rules.yaml`に蓄積し、次回以降の要約生成にフィードバックする。

**使用モデル**: `claude-sonnet-4-6`（summarizer.pyと同じ）

**処理フロー**:

```
要約JSON（summarizer.pyの出力）
  │
  ▼
review_rules.yaml から既存ルールを読み込み
  │
  ▼
Claude API（レビュー用プロンプト）
  │
  ├──► 修正済み要約JSON
  └──► 新規発見した修正パターン（あれば）
         │
         ▼
       review_rules.yaml に追記
```

**レビュー観点（プロンプトに組み込む）**:

| 観点 | チェック内容 |
|------|-------------|
| 表現 | 非技術者にわかりにくい用語が残っていないか。未定義の専門用語は初出時に説明があるか |
| 内容 | 背景→目的→結果の論理的なつながり。行間の補足が十分か。事実と推測が区別されているか |
| フォーマット | 各セクションの長さのバランス。Mermaid図が適切か（構文エラーがないか）。参考文献が各セクション末尾にあるか |
| 質疑応答 | 素朴な疑問と専門的な質問の両方があるか。回答が具体的か。質問の多様性（重複していないか）|
| 概要 | 100字程度で簡潔にまとまっているか。背景や詳細に踏み込みすぎていないか |

**プロンプト構成**:
1. レビュー観点を明示
2. `review_rules.yaml`の既存ルールを「過去に発見された修正パターン」として提示し、同じ問題が残っていないか確認させる
3. 修正済み要約をJSON形式で出力させる
4. 新たに発見した汎用的な修正パターンがあればリストで出力させる

**出力JSON形式**:
```json
{
  "revised_summary": {
    "title": "修正済みタイトル",
    "overview": "修正済み概要...",
    "background": "修正済み背景...",
    ...
  },
  "review_notes": [
    "「LLM」を未定義で使用していたため「大規模言語モデル（LLM）」に修正",
    "背景と目的のつながりが弱かったため、背景末尾に動機を補足"
  ],
  "new_rules": [
    {
      "pattern": "略語を未定義で使用",
      "fix": "初出時に正式名称を括弧書きで補足する"
    }
  ]
}
```

**review_rules.yamlの構造**:

```yaml
rules:
  - pattern: "略語を未定義で使用"
    fix: "初出時に正式名称を括弧書きで補足する"
    added: "2026-04-07"
    source: "reviewer.py自動追加"
  - pattern: "Mermaidのノードラベルに日本語を使うと構文エラーになる場合がある"
    fix: "ノードラベルはダブルクォートで囲む"
    added: "2026-04-07"
    source: "reviewer.py自動追加"
```

**ルール蓄積の仕組み**:
- レビュー結果の`new_rules`が空でなければ、`review_rules.yaml`に追記する
- 同じ`pattern`が既に存在する場合は追加しない（重複防止）
- ルールは手動で編集・削除も可能（YAMLファイルなので人間が直接編集できる）

**summarizer.pyへのフィードバック**: `summarizer.py`は要約生成時にも`review_rules.yaml`を読み込み、「以下のルールに従って生成してください」としてプロンプトに含める。これにより、過去のレビューで発見されたパターンが次回以降は最初から反映される。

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

各セクションのMarkdown文字列を以下のルールでNotionブロックに変換する。変換は自前で実装する（外部ライブラリは使わない）。

**Markdown → Notionブロック変換ルール**:

| Markdownパターン | Notionブロック | 備考 |
|------------------|---------------|------|
| `## 見出し` | `heading_2` | セクション見出し |
| `### 見出し` | `heading_3` | サブ見出し |
| 通常テキスト | `paragraph` | 2000文字超は分割 |
| `- 項目` | `bulleted_list_item` | 箇条書き |
| ` ```mermaid ... ``` ` | `code`（language: `"mermaid"`）| 図 |
| ` ```他 ... ``` ` | `code`（対応language）| コードブロック |
| `**太字**` | `bold`アノテーション付きrich_text | inline |
| `[テキスト](URL)` | `link`付きrich_text | inline |

**Q&Aセクションの変換**: 質疑応答セクションは`### Q1: 質問文`を`toggle`ブロックの見出しとし、回答を`toggle`の子ブロック（`paragraph`）として格納する。

**100ブロック制限への対応**: ブロック配列を100個ごとに分割し、Notion APIの`append_block_children`を複数回呼び出す。途中で失敗した場合、作成済みのページは残し（部分的な内容が見える状態）、エラーログを出力してスキップする。

**重複チェック**: 投稿前にNotionデータベースをURLプロパティで検索し、同一URLのページが既に存在する場合はスキップしてINFOログを出力する。

**API呼び出し間隔**: Notion APIへのリクエスト間に1秒のインターバルを設ける。Claude APIは1記事ずつ順次処理するため、追加のスロットリングは不要（レート制限ヘッダーで429が返った場合は`Retry-After`に従う）。

### main.py — バッチ実行

**責務**: 全体のパイプラインを制御する。

**処理フロー**:
1. `config.py`で設定を読み込み・検証
2. `urls.txt`を読み込み（空行・`#`コメント行はスキップ）
3. 各URLに対して順次実行:
   - `fetcher.py`で記事取得
   - `summarizer.py`で要約生成（`review_rules.yaml`の既存ルールを適用）
   - `reviewer.py`で要約をレビュー＆修正（新規ルールがあれば`review_rules.yaml`に蓄積）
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
ANTHROPIC_API_KEY=your-anthropic-api-key
NOTION_API_KEY=your-notion-api-key
NOTION_DATABASE_ID=your-notion-database-id
MEDIUM_COOKIE=sid=your-sid-value; uid=your-uid-value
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

- Mediumの有料記事取得にはブラウザからコピーしたCookie（`sid`, `uid`）が必要。有効期限切れ時は手動で再設定する。起動時にCookie有効性を自動検証する
- MediumのHTML構造が変更された場合、`fetcher.py`の抽出ロジックの修正が必要
- Notion APIのブロック追加は1リクエストあたり100ブロックまで。100個ごとに分割して複数回リクエストする
- Claude APIへの入力は記事本文50,000文字を上限とし、超過時は先頭を優先して切り詰める
- Notion APIへのリクエスト間に1秒のインターバルを設け、レート制限を回避する
- Claude APIで429が返った場合は`Retry-After`ヘッダーに従ってリトライする
