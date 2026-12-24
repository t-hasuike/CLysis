---
name: context-inject
description: タスク着手前に関連する知識の保存先（既定は knowledge/）と reports/ の既存情報を列挙し、情報欠落を防ぐ。新規調査の着手前、ドメイン整理・SPEC 作成の前、影響分析の前には必ずこのスキルで既存の調査結果・分析結果を確認してから作業を始めること。
---

# /context-inject — 関連コンテキスト注入スキル

## 概要

タスク着手前に「このタスクに関連する既存の調査結果・ドメイン知識」を自動列挙するスキル。
知識の保存先（既定は knowledge/）の確定知識、reports/ の作業中レポート、memory/ の行動ルールを一覧表示し、情報欠落と重複調査を防ぐ。

---

---

## 実行手順

### Step 1: キーワード特定
ユーザーのプロンプトまたは現在のタスクから、関連キーワードを特定する。

**キーワード例**:
- ドメイン用語（`DOMAIN.md` の語）
- プロセス名: ビジネスプロセスの番号と名前（知識の保存先にある業務プロセスの定義の文書）
- リポジトリ名（一覧は知識の保存先の `wormseye_repositories.md`）
- 機能用語: 売上集計、在庫、検索、ポイント、通知等

### Step 2: 知識の保存先の検索
保存先は環境変数で決まる（README の「設定（環境変数）」）。未設定なら CLysis 自身の `knowledge/` を検索する。`CLYSIS_KNOWLEDGE_REPO` は CLysis のルートからの相対パスか絶対パス、`CLYSIS_KNOWLEDGE_DIR` と `CLYSIS_KNOWLEDGE_RULES` は保存先リポジトリのルートからのパスである。

```bash
R=$(git rev-parse --show-toplevel)
KR="${CLYSIS_KNOWLEDGE_REPO:-.}"; KD="${CLYSIS_KNOWLEDGE_DIR:-knowledge}"; KRULES="${CLYSIS_KNOWLEDGE_RULES:-CLAUDE.md}"
case "$KR" in /*) ;; *) KR="$R/$KR" ;; esac
if [ "$KR" = "$R/." ]; then
  if [ -d "$KR/$KD" ]; then grep -rl -i -e "<キーワード>" "$KR/$KD" | head -20
  else echo "検索実行不可: $KR/$KD が無い"; fi
else
  LEFT=$(git -c core.quotepath=off -C "$R" ls-files -- knowledge ':!knowledge/README.md')
  if [ -n "$LEFT" ]; then echo "CLysis に残った文書: $(printf '%s\n' "$LEFT" | wc -l | tr -d ' ') 件"; printf '%s\n' "$LEFT" | head -20; fi
  if ! git -C "$KR" fetch -q origin; then echo "検索実行不可: fetch 失敗"
  else
    REF=$(git -C "$KR" symbolic-ref -q --short refs/remotes/origin/HEAD || echo origin/main)
    echo "$(basename "$KR") $REF $(git -C "$KR" log -1 --format='%h %cs' "$REF")"
    if git -C "$KR" cat-file -e "${REF}:${KD}" 2>/dev/null; then git -c core.quotepath=off -C "$KR" grep -l -I -i -e "<キーワード>" "$REF" -- "$KD" | head -20
    else echo "検索実行不可: $REF に $KD が無い"; fi
  fi
fi
```

- 外部の保存先は、fetch したあとの origin の既定ブランチを検索する。手元の作業ツリーは古いことや別ブランチのことがあるため使わない。検索した ref と日付（echo の行）を報告に書く
- 外部の保存先のファイルは `git -C "$KR" show "${REF}:<パス>"` で開く
- 置き場の構成（どのディレクトリに何があるか）は `$KRULES` の文書を読む。外部の保存先では `git -C "$KR" show "${REF}:${KRULES}"`、未設定なら CLysis の CLAUDE.md §5 Q3 の 5 系統（system・domain・quality・standards・runbooks）。汎用のレビュー基準（`.claude/agents/reference/`）は検索対象に含めない
- 「CLysis に残った文書」の行が出たら、保存先を設定する前に CLysis の `knowledge/` に置いた文書が残っている（移した後に消していないものも含む）。件数と名前を報告に書く。名前だけでは関係が分からないので、`git -C "$(git rev-parse --show-toplevel)" grep -l -I -i -e "<キーワード>" -- knowledge ':!knowledge/README.md'` で中身も探し、当たったものを開いて読む。保存先に同じ文書があれば、保存先を優先する。行に出る名前は先頭 20 件なので、件数がそれより多ければ、続きを `git ls-files -- knowledge` で見る。移すことも消すこともしない（オーナーが決める）
- 「検索実行不可」の行が出たら、0 件（該当情報なし）とは分けて報告する
- `$KR`・`$REF`・`$KRULES` はシェルの呼び出しをまたいで残らない。後でファイルを開く・きまりの文書を読むときは、コマンドの先頭 3 行（`R=`・`KR=`… と `case`）と `REF=` の行を同じ呼び出しに付け直す

### Step 3: reports/ 検索
過去の調査レポートから関連するものを検索する。2026-08-06時点、reports/ 配下に「archived」区分は存在しない（完了済み持ち越しは workspace/archive/ に格納される。CLAUDE.md §5 Q5 参照）。将来 reports/ 内に除外すべき命名規則が生じた場合は、以下のコマンドの `grep -v` パターンを実態に合わせて更新すること。

```bash
grep -rl "<キーワード>" <PROJECT_ROOT>/reports/ 2>/dev/null | head -10
```

**検索対象の意味**:
- reports/ — 作業中レポート（参考情報として参照）

### Step 4: memory/ 検索
関連する feedback memory を検索:

```bash
grep -rl "<キーワード>" ~/.claude/projects/<project-hash>/memory/ 2>/dev/null | head -10
grep -rl "<キーワード>" <PROJECT_ROOT>/.claude/agent-memory/ 2>/dev/null | head -10
```

**検索対象の意味**:
- ~/.claude/projects/<project-hash>/memory/ — ユーザー単位の行動ルール・判断基準（セッション横断的な学習記録）
- <PROJECT_ROOT>/.claude/agent-memory/<エージェント名>/ — 各エージェントの持続メモリ（プロジェクト scoped、ローカル限定・.gitignore対象）

### Step 5: 結果をフォーマットして出力

以下の形式で報告する:

```
## 関連コンテキスト一覧

### 知識の保存先（knowledge/ または CLYSIS_KNOWLEDGE_REPO）
- [ファイル名](パス) — 概要（Step 2/3のgrep結果は各ファイル名のみを返すため、概要を記載する前に必ず当該ファイルを実際に開き、冒頭の見出し（`# タイトル`）から1〜3行を抜粋すること。開かずに推測で概要を記載してはならない）
- CLysis に残った文書: N 件（Step 2 で行が出たときだけ書く。名前を並べ、読んだものには概要を添える）

### reports/ （作業中レポート・参考情報）
- [ファイル名](パス) — 概要

### memory/ （行動ルール・判断基準）
- [ファイル名](パス) — description

### 推奨参照順序
1. まず知識の保存先を確認（SSOT = Single Source of Truth）
2. 次に reports/ の過去調査を確認（作業中の分析・着眼点）
3. memory/ のルールを意識して作業開始（過去の教訓）

### 差分・矛盾チェック
知識の保存先と reports/ で同一テーマの記述がある場合、保存先を SSOT として参照し、reports/（作業版）の差分に注意を促す。
```

### Step 6: 重複・矛盾チェック（Step 5の報告作成前に実施）
Step 5のテンプレート内「### 差分・矛盾チェック」に記載する内容は、本Stepで知識の保存先と reports/ の該当ファイルを比較した結果を反映すること。Step 5は出力の型を示すのみであり、実際の比較作業は本Stepで行う。

---

## 使用タイミング

| タイミング | 例 |
|-----------|-----|
| **新規調査着手前** | 「契約ドメインの調査を開始する」-> 契約関連の既存知識を列挙 |
| **ドメイン整理前** | 「在庫管理の SPEC を作成する」-> 在庫関連の既存調査結果を確認 |
| **影響分析前** | 「価格 API を変更する」-> 価格機能の既存分析結果を把握 |
| **ドメイン知識統合前** | 「レガシー機能を整理する」-> 過去のレガシー調査レポートを列挙 |

---

## I/O仕様

### OUTPUT
| 種別 | 形式 | 出力先 |
|------|------|--------|
| 関連コンテキスト一覧 | Markdown（Step 5の出力形式） | stdout（報告）。セッションを跨いで再利用する場合は reports/ への保存をオーナーが判断する |

---

## 現状の制約

本スキルは他スキルからの後続呼び出し・前提条件としての参照を受けていない（2026-08-06時点、全SKILL.md実測）。実行契機はメインセッションの裁量に委ねられている。

---

## 注意事項

### grep実行時の前提確認
知識の保存先は Step 2 のコマンドが存在と fetch を確かめ、だめなら「検索実行不可」の行を出す。外部の保存先で fetch が失敗しても、手元の作業ツリーで代用しない。reports/ と memory/ も実行前に `ls <ディレクトリ> >/dev/null 2>&1 && echo OK || echo NG` 等で存在を確かめ、NGの場合は「検索実行不可（対象ディレクトリ不在）」と「検索結果0件（該当情報なし）」を区別して報告すること。

### 検索結果が 0 件の場合
`CLYSIS_KNOWLEDGE_REPO` が未設定なら、下の定型文を使わず「知識の保存先が設定されていない。外部の保存先に移した知識は検索していない」と報告する（CLAUDE.md §9）。設定済みなら次を使う。ただし「CLysis に残った文書」の行が出ていれば、Step 2 のとおり中身も探して 0 件だったときだけ使い、残った文書の件数と名前を添える。

```
関連する既存情報なし。新規調査が必要。

【推奨アクション】
- 関連キーワードを拡張して再検索
- 知識の保存先のきまりの文書（`$KRULES`）で置き場の構成を確認
- 調査完了後は保存先のきまりに従って統合することを想定して着手
```

### 検索結果が多すぎる場合（20件超）
キーワードを絞り込み、最も関連度の高い5〜10件に絞って報告。

関連度の判定基準（優先順）: (1) キーワードとの完全一致度が高いファイル名 (2) 知識の保存先を reports/ より優先 (3) ファイルの更新日時が新しいもの。基準を適用した結果を報告に一言添えること。

**例**: 
- 「価格」->「価格API」「価格設定」「割引」等で再分類
- 「会員」->「会員登録」「会員ランク」等で再分類

### 知識の保存先と reports/ の区別
- **知識の保存先 (確定版)**: プロジェクト全体で確定した情報。SSOT として参照
- **reports/ (作業中)**: セッション中に作成された調査結果・分析・提案。参考情報として参照

---

## 実装上の留意点

### 知識の保存先のファイルの概要抽出
ファイル開始時の見出し（`# タイトル`）から1〜3行を概要として抜粋すること。

### パス表示ルール
- 相対パスではなく、必ずプロジェクトルートからの絶対パスで表示
- 外部の保存先のファイルは `<リポジトリ名>@<REF>:<パス>`（例: `<保存先>@origin/main:<置き場>/...`）で表示

### 大文字小文字・アンダースコア・ハイフン
検索時は「-」と「_」両方を考慮。例: `legacy_decode` と `legacy-decode` の両方を検索対象に含める。

---

## 期待される効果

| 課題 | 解決方法 |
|------|--------|
| タスク着手時に既存情報が見落とされる | Step 2-4 の検索で既存情報を自動列挙 |
| 知識の保存先と reports/ に同一テーマの重複記述がある | Step 6 の差分チェックで矛盾を検出 |
| 新規調査の重複 | 「既存情報なし」判定で新規調査が真に新規であることを確認 |
| 過去の教訓が活用されない | memory/ の検索で過去の判断基準・行動ルールを参照 |
