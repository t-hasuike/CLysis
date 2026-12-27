# CLysis — レガシーシステムの発掘調査のスキルとエージェント

対象システムの発掘調査に使う Claude Code のスキルとエージェント定義を集約したリポジトリ。調査で得た知識は、設定した知識の保存先に置く。

## 使い方

このリポジトリを clone し、そのディレクトリで Claude Code を開いて使う。調べる対象のリポジトリは、別の場所に clone して `CLYSIS_REPOS_ROOT` で指す（下の「設定（環境変数）」）。

```bash
git clone https://github.com/t-hasuike/CLysis.git
cd CLysis
cp .claude/settings.local.json.example .claude/settings.local.json   # 値を自分の環境に書き換える
claude
```

どの作業でどのスキルを使うかは、[CLAUDE.md](CLAUDE.md) の「状況別の入口」の表で引く。スキルを順に流す流れは `flows/` に定義があり、`/run-flow <流れの名前>` で流す。

プラグインとしては配っていない。以前のプラグイン構成（5 プラグイン）は、タグ `v1` に残っている。

## 構成

| パス | 内容 |
|------------|------|
| `.claude/skills/` | 調査・レビュー・変更の手順（一覧は [.claude/skills/README.md](.claude/skills/README.md)）。`/legacy-usage` とそのテストは、Python の `boto3` を使う |
| `.claude/agents/` | エージェント定義と、判断に使う資材（`reference/`） |
| `requirements.in`・`requirements.txt` | Python のパッケージ（`flows/` の検査の PyYAML と、`/legacy-usage` の `boto3`）の版とハッシュ。入れ方と更新の手順は下の「Python のパッケージ」 |
| `flows/` | スキルを流す順番の定義（[flows/README.md](flows/README.md)）。`/run-flow` が読む |
| `knowledge/` | 知識の運用のきまり（[knowledge/README.md](knowledge/README.md)）。保存先を設定しないときの既定の置き場 |
| `CLAUDE.md` | 作業のきまりと、状況別の入口 |
| `.claude/hooks/`・`.claude/settings.json` | 破壊的な git 操作と、レビュアーのメモリへの書き込みを止める hook と、その設定。hook は `jq` を使う |
| `workspace/in_progress/` | セッション間の引き継ぎと、`/run-flow` の実行の記録の置き場（追跡しない） |
| `CONVENTIONS.md`・`DOMAIN.md`・`DOC_UPDATE_MAP.md` | 対象システムの約束・用語・文書の波及先を書くための雛形 |
| `IMPACT_AXES.md` | 影響調査の調査軸 |

## はじめにすること

1. 知識の保存先を `.claude/settings.local.json` に設定する（下の「設定（環境変数）」）。設定しないと、既にある知識を読めない
2. 保存先の索引（`$CLYSIS_KNOWLEDGE_DIR/README.md`）で全体を見る
3. 作業のきまりは [CLAUDE.md](CLAUDE.md) を読む

## プラグインとして使う

CLysis を clone してその中で開く代わりに、自分のリポジトリで Claude Code を開いたまま、CLysis をプラグインとして読み込める。スキル・エージェント定義・hook は clone して使うときと同じもので、プラグイン用の写しは持たない。

```bash
claude --plugin-dir <CLysis を clone した場所>
```

hook は `jq` を使う。`jq` が無いと、止める hook も、CLysis の場所を伝える注記も働かない。

| 項目 | 内容 |
| :--- | :--- |
| 読み込まれるもの | `.claude/skills/` のスキル、エージェント 3 本（code-reviewer・doc-reviewer・investigator）、`.claude/hooks/` の 2 本。1 本は、Bash の `git checkout`・`git clean`・`git restore` と `--work-tree` を付けた git を止める（追跡していないファイルを消しうるため）。もう 1 本は、レビュアー（code-reviewer・doc-reviewer）のメモリの置き場への書き込みを、`followup_open_items.md` と `MEMORY.md` の 2 つだけに限る。hook は、止めるときだけ判定を返す（clone の中で使うときも同じ。止めないコマンドで確認が出るかどうかは、自分の設定で決まる） |
| 呼び出し名 | スキルは `/run-flow` のような短い名前でも、`/clysis:run-flow` でも呼べる。エージェントは `clysis:investigator` のようにプラグイン名が付く。スキル・流れの定義・`CLAUDE.md` が `investigator`・`code-reviewer`・`doc-reviewer` と書いている所は、プラグイン名を付けた名前で起動する（注記がそう伝える） |
| CLysis の側から読むもの | `flows/`・`.claude/skills/`・`.claude/agents/`・`IMPACT_AXES.md`・`DOC_UPDATE_MAP.md`・`CLAUDE.md`・`README.md`（この文書）・`knowledge/README.md`（知識の運用のきまり）と、写して使う見本（`review_targets.example.yml`・`.claude/settings.local.json.example`）。セッションの初めとエージェントの起動の時に、`plugin/context.sh` が CLysis の場所を文脈に入れ、スキルが書いているこれらのパスをそこから読ませる |
| 自分のリポジトリの側に置くもの | `knowledge/`（`knowledge/README.md` を除く）・`reports/`・`workspace/`・`.claude/agent-memory/`（スキルとエージェントが書く先）、対象システムの約束 `CONVENTIONS.md` と用語 `DOMAIN.md`（CLysis 直下の同じ名前のファイルを写して置く。どちらも見出しと形だけの雛形で、自分の対象システムの中身は、雛形の冒頭の文のとおり知識の保存先に書く）、対応表 `review_targets.yml`（CLysis の `review_targets.example.yml` を写して書き換える）、`/legacy-usage` を使うときの収集の設定 `collection.json` と、その出力の置き場 `collection-runs/`。環境変数は自分のリポジトリの `.claude/settings.local.json` に置く（雛形は CLysis の `.claude/settings.local.json.example`） |
| 追跡から外すもの | CLysis は `.gitignore` で `reports/`・`.claude/agent-memory/`・`.claude/settings.local.json`・`/review_targets.yml`・`/collection.json`・`/collection-runs/` などを外している。自分のリポジトリにはこの除外が無いので、共有しないものは自分の `.gitignore` に足す（CLysis の `.gitignore` を見本にする） |
| 読み込まれないもの | CLysis の `CLAUDE.md` は、自分のリポジトリのきまりとしては読み込まれない（スキルが「CLAUDE.md §N」と指すときに、CLysis の側のものを読む）。`.claude/settings.json` の許可と拒否の設定も読み込まれない |

clone の中で開く使い方と、プラグインとしての読み込みは、どちらか一方にする。両方を同時に使うと、同じ hook が 2 回走る。止めるコマンドは、どちらも止める。止めないコマンドには、どちらも判定を返さない。

hook の登録は 2 か所にある。clone の中で使うときは `.claude/settings.json`、プラグインとして使うときは `.claude-plugin/plugin.json` が読まれる。`.claude/hooks/` の hook を足す・外す・呼び方を変えるときは、両方を同じ変更で直す。`.claude/hooks/` の hook の登録の違いは、次の 2 つだけにする（プラグインの側だけにある `plugin/context.sh` の登録は、この決まりの外）。

| 違い | `.claude/settings.json` | `.claude-plugin/plugin.json` | 理由 |
| :--- | :--- | :--- | :--- |
| スクリプトの場所の指し方 | `$CLAUDE_PROJECT_DIR` | `${CLAUDE_PLUGIN_ROOT}` | プラグインとして使うとき、開いているリポジトリは CLysis でないため |
| メモリの置き場の名前 | そのまま渡す | `sed` で `agent-memory/clysis-` を `agent-memory/` に読み替えてから渡す | プラグインのエージェントのメモリは、プラグイン名が前に付いたフォルダに置かれるため |

`.claude-plugin/plugin.json` か `plugin/context.sh` を直したら、CLysis のルートで次を流す（`jq` が要る。CI でも PR と main への push のたびに走る。下の「テスト」）。`.claude/settings.json` の hook の登録を変えたときも流す（`.claude/hooks/` のスクリプトの登録が、プラグインの側の登録と食い違うと落ちる。登録するスクリプトと、上の表の 2 つの違いを除いた呼び方を比べる。`.claude/hooks/` を呼ばない hook は比べない）。

```bash
python3 -m unittest discover -s plugin/tests
```

下の「設定（環境変数）」と「対応表」の「CLysis のルート」「CLysis 直下」「`.`（CLysis 自身）」は、プラグインとして使うときは、自分のリポジトリのルート（自分のリポジトリ自身）と読む（スキルは、今いるリポジトリのルートを起点にするため）。

## 設定（環境変数）

手元の値は `.claude/settings.local.json`（追跡しない）の `env` に置く。雛形は `.claude/settings.local.json.example`。追跡する `.claude/settings.json` には置かない（settings の `env` は起動時の環境変数を上書きするため、プロジェクトの設定を読む CI の構成では workflow で渡す値が消える）。

| 変数 | 意味 | 既定値 |
|------|------|--------|
| `CLYSIS_REPOS_ROOT` | 対象リポジトリの clone を並べた親ディレクトリ | なし（`/process-review`・`/doc-organize`・`/legacy-difficulty`・`review_targets.yml`（`/review-code` が読む）が使う。設定が要る） |
| `CLYSIS_KNOWLEDGE_REPO` | 知識の保存先リポジトリ | `.`（CLysis 自身） |
| `CLYSIS_KNOWLEDGE_DIR` | 保存先リポジトリの中の置き場 | `knowledge` |
| `CLYSIS_KNOWLEDGE_RULES` | 置き場のきまりを書いた文書 | `CLAUDE.md` |
| `CLYSIS_STAGES` | 本番より前の段階の名前。デプロイされる順にカンマで並べる（`/verification-items` と `/review-code` が使う。「本番」は固定で、書かない） | `dev,stg` |

`CLYSIS_KNOWLEDGE_REPO` は CLysis のルートからの相対パスか絶対パス、`CLYSIS_KNOWLEDGE_DIR`・`CLYSIS_KNOWLEDGE_RULES` は保存先リポジトリのルートからのパス。外部の保存先は fetch 後の origin の既定ブランチを読む。`/context-inject` は保存先を検索する。ほかの CLysis の文書に書かれた `knowledge/<パス>` は、読むときに CLAUDE.md §9 に従って保存先で同じファイル名を探す。

## Python のパッケージ

`flows/` の検査と `/legacy-usage` を使うときだけ、仮想環境で次を実行する。版とハッシュが `requirements.txt` と合わなければ、導入は失敗する。

```bash
python3 -m pip install --require-hashes --only-binary :all: -r requirements.txt
```

勝手に新しい版が入らないように、自動では更新しない。更新するときは次で作り直し、PR を出す（公開から 7 日以上たった版だけを使う。`<日付>` は 7 日前の日付。`requirements.txt` は直接書き換えない）。

```bash
uv pip compile requirements.in --universal --python-version 3.12 --generate-hashes --upgrade --exclude-newer <日付> -o requirements.txt
```

## 対応表（review_targets.yml）

`/process-review` と `/review-code` は、変更が影響するリポジトリ（下流）と、先にリリースされている必要があるリポジトリ（上流）を、CLysis 直下の `review_targets.yml` で引く。`/legacy-difficulty` は、直す難しさで数える他リポジトリの相手を、同じ対応表の下流から引く。`/verification-items` は、段階ごとのブランチを、同じ対応表の `stages` から引く（無ければデプロイの workflow から推測する）。対象システムごとに値が違うので追跡しない。見本の `review_targets.example.yml` を写して書き換える。無いと `/process-review` は止まり、`/review-code` は他リポジトリを未確認として進み、`/legacy-difficulty` は他リポジトリを数に入れずに進む（出力にそう書く）。

## ファイル命名規則

| 接頭辞 | 視点 | 対象 |
|--------|------|------|
| `birdseye_` | 鳥の目（Bird's eye view） | 全体俯瞰・鳥瞰図 |
| `fisheye_` | 魚の目（Fish eye view） | 時系列フロー・プロセスの流れ |
| `wormseye_` | 虫の目（Worm's eye view） | 実装詳細・仕様 |

## テスト

PR と main への push のたびに、GitHub Actions（`.github/workflows/tests.yml`）が次の 3 つを流す。

- リポジトリのテスト: `tests` という名前のディレクトリにある、git が追跡している `test_*.py`。置き場は実行のたびに拾うので、テストを足すときはこの名前にする（違う名前のファイルと、`git add` していないファイルは拾われない）
- 流れの定義の検査: `flows/bin/check_flows.py`
- スキルの機械の検査: `.claude/skills/review-skill/bin/check_skill.py`（`.claude/skills/` の Markdown の全部に当てる。当たりが 1 件でもあれば落ちる。誤りでない書き方に当たったときは、書き方を変えるか、`.claude/skills/review-skill/reference/check_rules.json` のルールを直す）

手元でも同じものを 1 行で流せる。要るライブラリは `requirements.txt`（入れ方は上の「Python のパッケージ」）。hook とプラグインのテストは `jq` も使う。

```bash
bash .github/run_tests.sh
```

終了コードは、すべて通れば 0、1 つでも落ちるかテストのディレクトリが 1 つも無ければ 1。このスクリプトを変えたら `.github/tests` を流す（上のスクリプトが一緒に流す）。

## 正（Single Source of Truth）

スキルとエージェント定義は本リポジトリ、対象システムの知識は知識の保存先が正。

---

> **Last Updated**: 2026-12-27
