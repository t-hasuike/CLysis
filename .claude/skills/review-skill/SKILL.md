---
name: review-skill
description: CLysis のスキル（.claude/skills/**）を新しく作った・直したときに、オーナーが「レビューして」と指示したときと、/run-flow code-change の review-skill の工程で使う。実行者（Claude）がその手順を書かれたとおりに流したとき、失敗で次へ進む・前提の状態が崩れる・片付けが他のものを消す、などの誤りの候補を挙げる。綴りで拾える形はスクリプトで、残りは観点の問いで拾う。実行者は doc-reviewer（メインセッションは委任する）。文書として正しいか（引用・件数・置き場・決まり）のレビューは doc-reviewer の通常の監査、アプリケーションコードは /review-code。
argument-hint: <PR番号 | スキルのディレクトリかファイル>...
---

# /review-skill

## 概要

スキルを作る・直すとき、doc-reviewer（文書として正しいか）と code-reviewer（対象システムで効くか）のどちらの観点にも「実行者がそれを読んでどう動くか」が無いため、手順の誤りはマージの後、実際の作業の中で初めて見つかることがある（スキルを 3 本に分けたある PR では 18 件）。本スキルは、その誤りの候補をマージの前に挙げる。挙げるのは候補で、是非は本スキルでは決めない（オーナーが判断する。`/run-flow code-change` では /triage-findings が 1 件ずつ今のファイルに当てて振り分け、直さない理由も PR のコメントに残るので、オーナーは取り込む前にそれを見る）。

- 対象: CLysis の `.claude/skills/**` だけ
- 流すとき: `/run-flow code-change` で、CLysis の PR の変更に `.claude/skills/**` があるとき（review-doc の後。文書の変更が無ければ review-code の後。`flows/code-change.yaml`）と、オーナーが指示したとき。ほかのスキル（publish-pr など）からは呼ばない
- 実行者: doc-reviewer。メインセッションは自分でレビューせず委任する（CLAUDE.md §8）

## 受け取るもの・渡すもの

| 種別 | 内容 |
| :--- | :--- |
| INPUT | CLysis の PR 番号、またはスキルのディレクトリ・ファイルのパス |
| OUTPUT | 監査記録 `reports/audit/YYYY.MM.DD_CLysis_<対象>_review_skill.md`（機械の検査の結果・候補の一覧・F01〜F09 の判定） |
| 後続 | 候補を直すときは /develop-change。PR の指摘として対応するときは /triage-findings から（/develop-change → /publish-pr `--findings`） |

## 資材

| ファイル | 使い方 |
| :--- | :--- |
| `bin/check_skill.py` | 機械の検査。ルールを Markdown（`*.md`）に当てる。終了コード 0 当たり無し / 1 当たりあり / 2 使い方の誤り・読めないファイル・ルールの誤り |
| `reference/check_rules.json` | 機械の検査のルール |
| `reference/review_points.md` | 観点の問い（P1〜P7）と当て方 |
| `reference/skill_file_criteria.md` | スキルファイルの構造の基準（F01〜F09） |
| `reference/detection_baseline.md` | 拾えるかを測る基準の指摘と、基準の足し方 |

## 手順

### Step 1: 対象を決める

- PR 番号のとき: `gh pr view <番号> -R <OWNER/REPO> --json headRefOid,state,files` で head・state・変更ファイルを取り（`<OWNER/REPO>` は、流しているリポジトリの origin から `u=$(git remote get-url origin) && gh repo view "$u" --json nameWithOwner --jq .nameWithOwner` で取る。引数を付けない `gh repo view` は、remote に upstream があると origin でなく upstream を返し、後段の `git fetch origin` と別のリポジトリになるため。`&&` で 2 段に分けるのは、origin が無いとき、`gh repo view "$(git remote get-url origin)"` の形では空の引数が渡り、ほかの remote のリポジトリが返って止まらないため。どちらかが失敗したら、エラーを添えて報告して止まる）、`.claude/skills/` の下のファイルだけを対象にする。対象が 0 件なら、そう書いて終える。state が OPEN でなくても（MERGED・CLOSED）流してよく、記録に state を書く。PR の head を `git fetch origin pull/<番号>/head` で取り、`git show <head>:<パス>` でファイルを読む（手元の作業ツリーは PR と違うことがあるため使わない）。PR が消したファイルと、改名の前のパスは head に無く `git show` が失敗するので、読まずに記録に「消した」「改名した」と書き、残ったファイルがその古いパスを指していないかを見る（改名の前のパスは `gh api "repos/<OWNER/REPO>/pulls/<番号>/files" --paginate --jq '.[] | select(.previous_filename) | [.previous_filename, .filename] | @tsv'` で取る）
- パスのとき: そのディレクトリの下の `*.md`（ファイルを指定したときはそのファイル）を対象にする
- 変更のあったファイルだけでなく、そのスキルの SKILL.md と、SKILL.md が参照する同じスキルの `reference/`・`bin/` も読む。手順の誤りは段と段の間で起きるため

### Step 2: 機械の検査

```bash
python3 -I .claude/skills/review-skill/bin/check_skill.py <対象のファイルかディレクトリ>
```

PR のときは、`git show` で取り出したファイルをセッションの一時領域に置いて当てる。終了コードが 2 なら、出力を添えて報告して止まる。1 なら、当たりを監査記録に写す。当たりは候補で、文の中の説明に当たることもあるので、当たった行を読み、誤りかどうかの見立てを添える。

### Step 3: 観点の問いを当てる

`reference/review_points.md` の「当て方」に従い、対象の SKILL.md の段とコマンドのブロックごとに P1〜P7 を当てる。Step 2 で当たった形は、ここで重ねて挙げない。

候補ごとに、次を書く。

- 場所（`ファイル:行`）と観点の ID
- 状態: どの状態のときに起きるか（例: 同じパスに別の作業ツリーがあるとき）
- 起きること: 実行者が何をして、何が壊れるか・誰が何を誤って判断するか
- 確かめ方: 読んだだけか、使い捨てのリポジトリなどで流して確かめたか。流して確かめたときは、そのコマンドと結果

直し方は書かない（是非と直し方はオーナーと作者が決める）。

### Step 4: スキルファイルの基準

対象の SKILL.md ごとに `reference/skill_file_criteria.md` の F01〜F09 を OK / NG で判定し、NG には理由を書く。

### Step 5: 記録

監査記録を `reports/audit/YYYY.MM.DD_CLysis_<対象>_review_skill.md` に書く。1 行目に答え（候補の件数と、機械・観点・F の内訳。機械の件数は `check_skill.py` が出した当たりの行の数で数える）を置き、続けて、対象（PR 番号と head、またはパス）・機械の検査の結果（コマンドと終了コード）・候補の一覧・F01〜F09 の判定・読んだファイルの一覧を書く。同じ対象の 2 回目以降は、`_reaudit`（3 回目以降は `_reaudit2`…）の新しいファイルに書く。

## 基準の育て方

本スキルを通した後に、ほかのレビュー（CodeRabbit・Codex・人）が手順の誤りを見つけて直したときは、オーナーの指示で、メインセッションが `reference/detection_baseline.md` に 1 行足す。綴りで拾える形ならルールも `check_rules.json` に足し、どの問いにも当たらなければ `review_points.md` に問いを足す。

## 品質チェック

- [ ] 対象を `.claude/skills/**` に限ったか。PR のときは PR の head のファイルを読んだか
- [ ] 機械の検査を流し、コマンドと終了コードを記録に書いたか
- [ ] 候補ごとに、場所・観点・状態・起きること・確かめ方を書き、直し方を書かなかったか
- [ ] F01〜F09 を対象の SKILL.md ごとに判定したか
