"""テスト用の架空の報告書を組み立てる。対象システムのコードや実データは使わない。

架空の変更: 注文の一覧に「発送状況」を足す PR。既存の一覧の関数を写して新しい一覧を作り、
ループの中で発送状況を 1 件ずつ取得している。自動のテストは足していない。
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..")
REFERENCE = os.path.join(SKILL, "reference")
POINTS = os.path.join(REFERENCE, "review_points.md")
TEMPLATE_MD = os.path.join(REFERENCE, "review_report_template.md")
CHECK_SH = os.path.join(SKILL, "bin", "check_review_record.sh")
CHECK_PY = os.path.join(SKILL, "bin", "check_review_record.py")
# 改訂の前の検査スクリプトの写し。--doc の結果が変わっていないことを比べる相手
BEFORE_SH = os.path.join(HERE, "fixtures", "check_review_record_before_revision.sh")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def point_ids(path=POINTS):
    ids = []
    for line in read(path).split("\n"):
        m = re.match(r"^\| ([A-Z]\d+) \|", line)
        if m and not m.group(1).startswith("K"):
            ids.append(m.group(1))
    return ids


# 検査記録で「問題なし・対象外」以外になる観点（架空の変更に合わせた）
SPECIAL = {
    "P1": ("未確認", "書かれた目的が無い。推定だけ", "—", "Q1"),
    "P2": ("未確認", "書かれた目的が無いので、推定に照らしただけ", "—", "Q1"),
    "P4": ("未確認", "書かれた目的が無いので、推定に照らしただけ", "—", "Q1"),
    "P5": ("未確認", "維持する振る舞いが書かれていない", "—", "Q1"),
    "R6": ("問題あり", "K6: `OrderList.php:40-58` の呼び出し回数を base と head で数えた", "[コード確認]", "X2"),
    "V1": ("問題あり", "K19: `tests/` に `ShipmentOrderList` を通るテストが無い", "[コード確認]", "X1"),
    "T3": ("問題あり", "K3: `OrderList.php:12-60` を写した `ShipmentOrderList.php:10-58`", "[コード確認]", "X3"),
    "E2": ("改善あり", "K2: 発送状況の取得を `ShipmentReader` に分けた", "[コード確認]", "X4"),
}
NOT_APPLIED = {"P3", "S5", "S7", "D2", "D3", "I1", "O4", "N4", "T10", "E1", "E5", "E6", "E8"}


def observation_rows(ids):
    rows = []
    for i in ids:
        if i in SPECIAL:
            r = SPECIAL[i]
            rows.append("| %s | %s | %s | %s | %s |" % (i, r[0], r[1], r[2], r[3]))
        elif i in NOT_APPLIED:
            rows.append("| %s | 対象外 | 当てる変更に当たらない | — | — |" % i)
        else:
            rows.append("| %s | 問題なし | K1: `ShipmentOrderList.php:10-58` を全部読んだ | [コード確認] | — |" % i)
    return "\n".join(rows)


QUESTION = """### Q1

- 種類: 目的の確認
- 判定保留の対象: いいえ
- 対応する問題・観点: P1・P2・P4・P5、G1

1. 決めてほしいこと: この変更の目的は「注文の一覧で、発送状況を見られるようにする」でよいか。
2. 分かっていること: 新しい一覧 `ShipmentOrderList.php:10-58` が発送状況の列を返す `[コード確認]`。
3. 分かっていないことと、その理由: PR 本文にも Issue にも目的が書かれていない（理由）。外れていた場合は、目的・成果の評価が変わる（リスク）。
4. レビュー担当の推定: 発送状況の表示の追加と推定する。足された列が発送状況だけのため。
5. 選択肢と、選んだ場合に起きること: (a) そのとおり → 目的・成果は達成になる。判定は変わらない。 (b) 別の目的がある → 目的を聞き、評価し直す。
6. 推奨と理由: (a)。差分に他の振る舞いの変更が無い。
7. 尋ねる相手と、確かめ方: 作者。PR のコメントで答える。

- 答えが届くまでの扱い: 推定のとおりに仮で進める
- オーナーの判断: 未判断
"""

VERDICT = ("判定: 修正必須（問題 4: マージ前の修正 2 / 期限つきの対応 1 / 判断 0 / 追加調査 0 / 推奨 0 / なし 1。"
           "問いかけ 1、うち判定保留の対象 0。目的・成果: 達成 0 / 部分達成 0 / 未達 0 / 判定不能 1）。"
           "理由: ループの中の取得（新規混入）と、既存の一覧の複製（新規混入）は、直さないと注文が増えるほど一覧が遅くなり、直す箇所が 2 つに増える")
GOALS = "| G1 | 注文の一覧で、発送状況を見られる | 推定 | 判定不能 | Q1。推定に照らすと達成 `[推測]` |"
COUNTS_REQ = ("| マージ前の修正を求める | 2 |\n| 期限を切った対応を求める | 1 |\n| 判断を求める | 0 |\n"
              "| 追加調査を求める | 0 |\n| 修正を推奨する | 0 |\n| なし | 1 |")
COUNTS_AXIS = ("| 欠陥 | 1 | 0 | 0 | 0 | 0 | 0 |\n| 非機能品質 | 1 | 0 | 0 | 0 | 0 | 0 |\n"
               "| 技術的負債 | 1 | 0 | 0 | 0 | 0 | 0 |\n| 解消容易性 | 0 | 0 | 0 | 1 | 0 | 0 |\n"
               "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |\n| 未判定 | 0 | 0 | 0 | 0 | 0 | 0 |")
COUNTS_LINE = "問題は 4 件、評価結果は 4 件、問いかけは 1 件（うち判定保留の対象 0 件）。"
PROBLEMS = (
    "| X1 | `ShipmentOrderList.php:10-58` | 足した一覧を通る自動のテストが無い。次に壊れても気づけない | `[コード確認]` | 新規 | 今回 | 新設 | 期限を切った対応を求める | 未判断 |\n"
    "| X2 | `ShipmentOrderList.php:40-46` | 注文 1 件ごとに発送状況を取得する。注文が 100 件なら 100 回 | `[コード確認]` | 新規 | 今回 | 新設 | マージ前の修正を求める | 未判断 |\n"
    "| X3 | `ShipmentOrderList.php:10-58` | 既存の一覧の関数を写している。絞り込みの条件を直すとき、2 か所を直すことになる | `[コード確認]` | 新規 | 今回 | 複製 | マージ前の修正を求める | 未判断 |\n"
    "| X4 | `ShipmentReader.php:8-30` | 発送状況の取得を 1 つのクラスに分けた | `[コード確認]` | 新規 | 今回 | 新設 | なし | 未判断 |")
EVALS = (
    "| X1 | 欠陥 | 検証 | テストあり（既存の一覧） | 足した一覧にテストなし | 新規混入 | 検 3 |\n"
    "| X2 | 非機能品質 | 処理の時間 | 一覧 1 回でクエリ 2 本 | 注文の件数 + 2 本 | 新規混入 | 非 2 |\n"
    "| X3 | 技術的負債 | 知識の重複 | 絞り込みの条件は 1 か所 | 2 か所 | 新規混入 | 負 1 |\n"
    "| X4 | 解消容易性 | 変更の局所性 | 発送状況の取得は無い | 取得が 1 か所にまとまっている | 改善 | 前段 3 |")


ORDER = "- リリース条件: 該当なし\n- 条件と確かめた結果: なし\n- 取り込む順: なし"
# 根拠のうち、報告書によって変わる章（0 章と「先行結論との比較」の間に入る）
DETAILS = """## 2. 問題の詳細

### 2-A. 問題

- X1: 足した一覧 `ShipmentOrderList.php:10-58` を通るテストが `tests/` に無い。守る振る舞いは一覧の表示で、壊れても取り消せる（深刻さは中）。
- X2: `ShipmentOrderList.php:40-46` のループの中で、注文 1 件ごとに発送状況を取得している。まとめて取る代替を `ShipmentReader.php:8-30` に足せる。
- X3: `OrderList.php:12-60` を写している。絞り込みの条件を直すとき、2 か所を直すことになる（増大性あり。この PR の中で共通化できる）。
- X4: 発送状況の取得を `ShipmentReader.php:8-30` に分けた。取得の方法を変えるとき、直す箇所が 1 つで済む。

"""


def build(ids=None, **over):
    """合格する報告書を返す。over で一部を差し替えて、不合格の入力を作る。"""
    ids = point_ids() if ids is None else ids
    p = {
        "verdict": VERDICT, "goals": GOALS, "counts_req": COUNTS_REQ, "counts_axis": COUNTS_AXIS,
        "counts_line": COUNTS_LINE, "problems": PROBLEMS, "evals": EVALS, "questions": QUESTION,
        "order": ORDER, "observations": observation_rows(ids), "evidence": DETAILS,
    }
    p.update(over)
    return TEMPLATE % p


TEMPLATE = """# PR#9999 レビューレポート

**PR**: 注文の一覧に発送状況を足す
**リポジトリ**: example-shop（架空）
**レビュー日**: 2026-11-29
**レビュアー**: code-reviewer
**対象**: head `aaaaaaa` / base `develop@bbbbbbb` / CI 全パス / 変更 3 ファイル +120 −0

%(verdict)s

# サマリー

## 目的・成果

- 推定した目的（本文を読む前に、差分から）: 注文の一覧で、発送状況を見られるようにする。
- 書かれた目的と背景: 書かれた目的なし（Q1 で確認）
- 目的の出所: なし
- 維持する振る舞い・制約: 書かれていない

| # | 期待する成果 | 出所 | 評価 | 根拠 |
|---|------------|------|------|------|
%(goals)s

## 件数

| 対応要求 | 件数 |
|---------|------|
%(counts_req)s

| 評価軸 | 新規混入 | 悪化 | 維持 | 改善 | 解消 | 判定不能 |
|-------|---------|------|------|------|------|---------|
%(counts_axis)s

%(counts_line)s

## オーナーに求める判断

- Q1 に答える。X1 の期限つきの対応を Issue にするか棄却するか決める。

# 評価結果

## 変わるもの

| 変わるもの | 変更前 | 変更後 | 意図との照合 |
|------------|--------|--------|--------------|
| 注文の一覧に発送状況が出る | なし | 一覧の各行に発送状況が出る `[コード確認]` | 照合不能 |

## 問題

| # | 場所 | 確認した事実 | 確度 | 対象 | 起源 | 変更の性質 | 対応要求 | オーナーの判断 |
|---|------|------------|------|------|------|----------|---------|--------------|
%(problems)s

- クローズ条件（期限を切った対応を求める問題ごとに）: X1: 作者が、足した一覧のテストを足す PR を、2026-12-31 までに出す
- 見る先（変化が「維持」の問題ごとに）: なし
- 改善余地（具体的な負担を示せない別解。件数と判定に入れない）: なし

## 評価

| 問題 | 評価軸 | 分類 | As-Is | To-Be | 変化 | 当てた基準 |
|------|-------|------|-------|-------|------|----------|
%(evals)s

## 問いかけ

%(questions)s
## 他の PR との順序

%(order)s

## リリース時に見るもの

- 注文の一覧の応答時間 — アプリケーションのログの処理時間 — stg で注文が 100 件ある利用者の一覧を開く

## 見た head とその後のコミット

- 見た head: `aaaaaaa`。記録時点の PR の head: `aaaaaaa`。後続コミット: なし
- label `question`: label なし
- 前回までに見た head: なし（初回）

---

# 検査記録

| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |
|------|------|----------------|------|--------------|
%(observations)s

---

# 根拠

## 0. レビュー対象の固定

| 項目 | 内容 |
|------|------|
| リスクレベル | 中 |
| 変更の領域 | 業務ロジック（`.php`） |

%(evidence)s## 先行結論との比較

- 推定した目的と、書かれた目的: 書かれた目的なし

## 8. knowledge/影響判定

- なし

## 付録: 定義と基準の所在

定義と基準は `.claude/skills/review-code/reference/` にある。
"""


def _section(text, heading):
    return text.split("\n## %s\n" % heading, 1)[1].split("\n## ", 1)[0]


def _rows(text, heading, prefix):
    return [[c.strip() for c in l.strip().strip("|").split("|")]
            for l in _section(text, heading).split("\n") if re.match(r"^\| %s\d+ \|" % prefix, l)]


REQUEST_WORDS = [("マージ前の修正を求める", "マージ前の修正"), ("期限を切った対応を求める", "期限つきの対応"), ("判断を求める", "判断"),
                 ("追加調査を求める", "追加調査"), ("修正を推奨する", "推奨"), ("なし", "なし")]
AXIS_WORDS = ["欠陥", "非機能品質", "技術的負債", "解消容易性", "目的・成果", "未判定"]
CHANGE_WORDS = ["新規混入", "悪化", "維持", "改善", "解消", "判定不能"]
GOAL_WORDS = ["達成", "部分達成", "未達", "判定不能"]


def recount(text, word=None):
    """問題・評価・問いかけ・目的・成果の表を数えて、判定の行と「件数」の節を書き直す。word を渡すと、判定の語も替える。

    表を書き換えて作った報告書の、件数の欄だけを揃えるための道具。判定の語は、渡されたものをそのまま書く。
    """
    body = text.split("\n# 根拠\n", 1)[0]
    reqs = [r[7] for r in _rows(body, "問題", "X")]
    evals = [(r[1], r[5]) for r in _rows(body, "評価", "X")]
    questions = _section(body, "問いかけ")
    n_q = len(re.findall(r"^### Q\d+", questions, re.M))
    n_hold = len(re.findall(r"^- 判定保留の対象: はい", questions, re.M))
    goals = [r[3] for r in _rows(body, "目的・成果", "G")]
    old = re.search(r"^判定: (\S+?)（.*?）。理由: ", text, re.M)
    line = "判定: %s（問題 %d: %s。問いかけ %d、うち判定保留の対象 %d。目的・成果: %s）。理由: " % (
        word or old.group(1), len(reqs), " / ".join("%s %d" % (s, reqs.count(n)) for n, s in REQUEST_WORDS), n_q, n_hold,
        " / ".join("%s %d" % (g, goals.count(g)) for g in GOAL_WORDS))
    text = text.replace(old.group(0), line, 1)
    counts = _section(text, "件数")
    new = counts
    for n, _ in REQUEST_WORDS:
        new = re.sub(r"^\| %s \| \d+ \|$" % re.escape(n), "| %s | %d |" % (n, reqs.count(n)), new, flags=re.M)
    for a in AXIS_WORDS:
        new = re.sub(r"^\| %s \|( \d+ \|){6}$" % re.escape(a),
                     "| %s | %s |" % (a, " | ".join(str(evals.count((a, c))) for c in CHANGE_WORDS)), new, flags=re.M)
    new = re.sub(r"^問題は \d+ 件、評価結果は \d+ 件、問いかけは \d+ 件（うち判定保留の対象 \d+ 件）。$",
                 "問題は %d 件、評価結果は %d 件、問いかけは %d 件（うち判定保留の対象 %d 件）。" % (len(reqs), len(evals), n_q, n_hold),
                 new, flags=re.M)
    return text.replace(counts, new, 1)


def request(text, pid, req, rule, change=None):
    """問題 pid の対応要求と、その評価の行（1 行だけの問題）の当てた基準・変化を替える。件数の欄は recount で揃える。"""
    out, n = [], 0
    for line in text.split("\n"):
        if line.startswith("| %s | " % pid):
            cells = line.split(" | ")
            if n == 0:
                assert len(cells) == 9, line
                cells[7] = req
            else:
                assert n == 1 and len(cells) == 7, line
                cells[6] = rule + " |"
                if change:
                    cells[5] = change
            n += 1
            line = " | ".join(cells)
        out.append(line)
    assert n == 2, "問題の行と評価の行が 1 つずつ無い: %s" % pid
    return "\n".join(out)


def shape(text, until="# 根拠"):
    """報告書の骨組み（部と節の見出し、表の見出し行）を、出てくる順に返す。根拠の部より前だけ。"""
    out, fence = [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        if line.strip() == until:
            out.append(line.strip())
            break
        if re.match(r"^#{1,2} ", line):
            out.append(line.strip())
        elif re.match(r"^\| (#|対応要求|評価軸|変わるもの|問題|観点) \|", line):
            out.append(re.sub(r"\s+", " ", line.strip()))
    return out


def template_body():
    """雛形のうち、コピーして使う本体（「ここから下がテンプレート本体」より後）を返す。"""
    text = read(TEMPLATE_MD)
    return text.split("# ここから下がテンプレート本体（コピーして使用）", 1)[1]


# 以前の様式（改訂の前の形。「# 検査記録」の部が無い）の最小の報告書。既定の検査が、検査せずに書き直しを求めて止まることを確かめる
LEGACY = """# PR#1 レビューレポート

**対象**: head `aaaaaaa` / base `develop@bbbbbbb` / CI 全パス / 変更 1 ファイル +1 −0

判定: 承認（欠陥: 壊れる 0 / 悪化する 0 / 保証できなくなる 0。改善提案 0。確認していないこと 0）。理由: 変わる振る舞いが無い

## マージしてよいか

- 確認したこと: 差分の全件 `[コード確認]`（根拠 1）

## 指摘

なし

## 他の PR との順序

なし

## 後で追うもの

なし

## 見た head とその後のコミット

- 見た head: `aaaaaaa`

## リリース時に見るもの

なし

# 根拠

## 見なかった観点

| 一覧の行・分類 | 理由 |
|---|---|
| F2 | 対象外 |

## 0. レビュー対象の固定

## 1. 改修前後の対比

根拠 1:
- x

## 先行結論との比較

## 8. knowledge/影響判定

## 付録: 判定基準の所在
"""

# doc-reviewer の監査記録（--doc）の最小の形
DOC = """# 文書の監査記録

判定: 合格

## 取り込んでよいか

- 確認したこと: 全文

## 指摘

なし

## 他の PR との順序

なし

## 後で追うもの

なし

## 見た head とその後のコミット

- 見た head: `aaaaaaa`

## 取り込んだ後に確かめること

なし

# 根拠

## 確かめたこと
"""
