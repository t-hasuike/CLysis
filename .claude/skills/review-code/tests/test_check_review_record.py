"""check_review_record.sh / .py のテスト。架空の報告書だけを使う。外部には接続しない。

  cd .claude/skills/review-code && python3 -m unittest discover -s tests

検査スクリプトは、違反を「NG[番号]」の形で出す。CASES は、番号ごとに「その違反を起こす報告書」を作る。
test_every_check_has_a_case が、スクリプトにある番号と CASES の番号が一致することを確かめるので、
検査を足してテストを足し忘れると落ちる。

確かめているのは、報告書の形と、欄どうしの整合の検査である。レビューの中身の質（当てた基準の選び方、
事実の正しさ）は、このテストでは確かめない。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report_builder as rb  # noqa: E402


def run(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def sub(text, old, new, count=1):
    """置き換え。置き換える文字列が無ければ、テストの書き方の誤りとして止める。"""
    assert old in text, "置き換える文字列が報告書に無い: %r" % old[:60]
    return text.replace(old, new, count)


def drop_line(text, start):
    lines = text.split("\n")
    hit = [i for i, l in enumerate(lines) if l.startswith(start)]
    assert hit, "消す行が報告書に無い: %r" % start
    del lines[hit[0]]
    return "\n".join(lines)


def codes(out):
    return sorted(set(re.findall(r"NG\[(E\d{3})\]", out)))


FIX, DUE, ASK, INV, REC, NONE = [w for w, _ in rb.REQUEST_WORDS]
X1, X2, X3, X4 = rb.PROBLEMS.split("\n")
X1_EVAL, X2_EVAL, X3_EVAL, X4_EVAL = rb.EVALS.split("\n")
R6_ROW = "| R6 | 問題あり | K6: `OrderList.php:40-58` の呼び出し回数を base と head で数えた | [コード確認] | X2 |"
P1_ROW = "| P1 | 未確認 | 書かれた目的が無い。推定だけ | — | Q1 |"
S5_ROW = "| S5 | 対象外 | 当てる変更に当たらない | — | — |"
F1_ROW = "| F1 | 問題なし | K1: `ShipmentOrderList.php:10-58` を全部読んだ | [コード確認] | — |"
CHANGE_ROW = "| 注文の一覧に発送状況が出る | なし | 一覧の各行に発送状況が出る `[コード確認]` | 照合不能 |"
GOAL_BASIS = "| 判定不能 | Q1。推定に照らすと達成 `[推測]` |"
PRIOR = "## 先行結論との比較\n\n- 推定した目的と、書かれた目的: 書かれた目的なし\n"
KNOWLEDGE = "## 8. knowledge/影響判定\n\n- なし\n"

CONDITION = "#9998 のマイグレーションを先に流す（PR 本文）"
RELEASE = {
    "該当なし": rb.ORDER,
    "充足": "- リリース条件: 充足\n- 条件と確かめた結果: %s — 満たされている — #9998 はマージ済み\n- 取り込む順: なし" % CONDITION,
    "未充足": "- リリース条件: 未充足\n- 条件と確かめた結果: %s — 満たされていない — #9998 は OPEN。マージされれば解ける\n- 取り込む順: #9998 が先" % CONDITION,
    "未確認": "- リリース条件: 未確認（Q1）\n- 条件と確かめた結果: %s — 確かめられない — 本番の適用の状況を読めない\n- 取り込む順: なし" % CONDITION,
}

Q2 = """
### Q2

- 種類: 判断を求める
- 判定保留の対象: いいえ
- 対応する問題・観点: X3

1. 決めてほしいこと: 写した一覧が全件をメモリに持つことを、このまま取り込むか。
2. 分かっていること: `ShipmentOrderList.php:20-30` が、絞り込みの結果を全件、配列に持つ `[コード確認]`。
3. 分かっていないことと、その理由: 1 人の利用者が持つ注文の最大の件数（理由: 本番の件数を読めない）。件数が多い利用者がいれば、メモリの上限に当たる（リスク）。
4. レビュー担当の推定: 推定できない。
5. 選択肢と、選んだ場合に起きること: (a) このまま取り込む → 対応要求は変わらない。 (b) 1 ページ分だけ持つ形に直す → マージ前の修正になる。
6. 推奨と理由: 推奨なし。件数が分からないため。
7. 尋ねる相手と、確かめ方: オーナー。利用者ごとの注文の件数の最大を数える。

- 答えが届くまでの扱い: 推定のとおりに仮で進める
- オーナーの判断: 未判断
"""


def set_release(t, state):
    return sub(t, rb.ORDER, RELEASE[state])


def no_fix_requests(t):
    """マージ前の修正を求める問題を無くす（X2 は非 5 で「なし」、X3 は負 4 で「推奨」）。件数の欄も揃える。"""
    return rb.recount(rb.request(rb.request(t, "X2", NONE, "非 5"), "X3", REC, "負 4"))


def no_requests_at_all(t):
    """期限つきの対応も無くす（X1 は、変更の前からある状態として前段 4 で「なし」）。"""
    return rb.recount(rb.request(no_fix_requests(t), "X1", NONE, "前段 4", change="維持"))


def with_hold(t):
    return rb.recount(sub(t, "- 判定保留の対象: いいえ", "- 判定保留の対象: はい（§4-2 の条件 3）"))


def verdict(t, word):
    return re.sub(r"^判定: \S+?（", "判定: %s（" % word, t, count=1, flags=re.M)


def extra_eval(t, row, questions=""):
    """X3 に評価の行を 1 つ足す（問いかけを足すこともできる）。件数の欄も揃える。"""
    t = sub(t, X3_EVAL, X3_EVAL + "\n" + row)
    if questions:
        t = sub(t, "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n" + questions + "\n## 他の PR との順序")
    return rb.recount(t)


ASK_ROW = "| X3 | 非機能品質 | 資源 | 1 ページ分を持つ | 全件をメモリに持つ（件数に上限が無い） | 悪化 | %s |"

# (違反の番号, 説明, 合格する報告書 → その違反を起こす報告書)
CASES = [
    ("E101", "判定の行が無い", lambda t: sub(t, rb.VERDICT + "\n", "")),
    ("E101", "判定の行の形が違う", lambda t: sub(t, "問題 4: ", "問題4: ")),
    ("E102", "判定の語", lambda t: verdict(t, "要修正")),
    ("E103", "判定の行が 2 つ", lambda t: sub(t, rb.VERDICT, rb.VERDICT + "\n\n" + rb.VERDICT.replace("修正必須", "承認"))),
    ("E104", "判定の行がサマリーより後", lambda t: sub(sub(t, rb.VERDICT + "\n", ""), "# サマリー\n", "# サマリー\n\n" + rb.VERDICT + "\n")),
    ("E110", "部の名前", lambda t: sub(t, "# 評価結果\n", "# 評価\n")),
    ("E111", "節の名前", lambda t: sub(t, "## 件数", "## かず")),
    ("E113", "変わるものの列が多い", lambda t: sub(t, CHANGE_ROW, CHANGE_ROW + " 余分 |")),
    ("E120", "目的・成果の評価の語", lambda t: sub(t, "| 推定 | 判定不能 |", "| 推定 | 不明 |")),
    ("E121", "期待する成果が 0 行", lambda t: sub(t, rb.GOALS + "\n", "")),
    ("E122", "期待する成果の番号に添え書き", lambda t: sub(t, "| G1 | 注文の一覧で", "| G1: | 注文の一覧で")),
    ("E123", "目的・成果の列が多い", lambda t: sub(t, rb.GOALS, rb.GOALS + " 余分 |")),
    ("E123", "目的・成果の列が少ない", lambda t: sub(t, rb.GOALS, "| G1 | 注文の一覧で、発送状況を見られる | 判定不能 | Q1 |")),
    ("E124", "期待する成果が空", lambda t: sub(t, "| G1 | 注文の一覧で、発送状況を見られる |", "| G1 | — |")),
    ("E124", "期待する成果の出所が空", lambda t: sub(t, "| 推定 | 判定不能 |", "|  | 判定不能 |")),
    ("E124", "期待する成果の根拠が空", lambda t: sub(t, GOAL_BASIS, "| 判定不能 | — |")),
    ("E125", "判定不能なのに、問いかけの番号が無い", lambda t: sub(t, GOAL_BASIS, "| 判定不能 | 推定に照らすと達成 `[推測]` |")),
    ("E125", "判定不能が、無い問いかけを指す", lambda t: sub(t, GOAL_BASIS, "| 判定不能 | Q9。推定に照らすと達成 `[推測]` |")),
    ("E126", "目的の出所が線だけ", lambda t: sub(t, "- 目的の出所: なし", "- 目的の出所: —")),
    ("E126", "維持する振る舞い・制約の行が無い", lambda t: drop_line(t, "- 維持する振る舞い・制約:")),
    ("E127", "期待する成果の番号の重複", lambda t: sub(t, rb.GOALS, rb.GOALS + "\n" + rb.GOALS)),
    ("E130", "問題の番号の重複", lambda t: sub(t, X4, X4 + "\n" + X4)),
    ("E131", "問題の列が足りない", lambda t: sub(t, X4, X4.replace(" | 新規 | 今回 | 新設 |", " | 今回 | 新設 |"))),
    ("E131", "問題の列が多い", lambda t: sub(t, X4, X4 + " 余分 |")),
    ("E132", "問題の場所が無い", lambda t: sub(t, "| X4 | `ShipmentReader.php:8-30` |", "| X4 | — |")),
    ("E133", "問題の事実が無い", lambda t: sub(t, "発送状況の取得を 1 つのクラスに分けた |", " |")),
    ("E134", "問題の確度が推測", lambda t: sub(t, "2 か所を直すことになる | `[コード確認]` |", "2 か所を直すことになる | `[推測]` |")),
    ("E135", "問題の確度が無い", lambda t: sub(t, "1 つのクラスに分けた | `[コード確認]` |", "1 つのクラスに分けた | — |")),
    ("E136", "対象の語", lambda t: sub(t, X4, X4.replace("| 新規 | 今回 | 新設 |", "| 新 | 今回 | 新設 |"))),
    ("E137", "起源の語", lambda t: sub(t, X4, X4.replace("| 新規 | 今回 | 新設 |", "| 新規 | 過去 | 新設 |"))),
    ("E138", "変更の性質の語", lambda t: sub(t, X4, X4.replace("| 新規 | 今回 | 新設 |", "| 新規 | 今回 | 追加 |"))),
    ("E139", "対応要求の語", lambda t: sub(t, "| マージ前の修正を求める | 未判断 |", "| 修正必須 | 未判断 |")),
    ("E140", "オーナーの判断の語", lambda t: sub(t, "| なし | 未判断 |", "| なし | 保留 |")),
    ("E141", "「なし」の行に中身がある", lambda t: sub(t, X4, "| なし | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |\n" + X4)),
    ("E141", "1 列目が見出しと同じ字の行", lambda t: sub(t, X4, "| # | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |\n" + X4)),
    ("E141", "問題の番号に添え書き", lambda t: sub(t, "| X4 | `ShipmentReader.php:8-30` |", "| X4（軽い） | `ShipmentReader.php:8-30` |")),
    ("E150", "評価の列が足りない", lambda t: sub(t, X4_EVAL, "| X4 | 解消容易性 | 変更の局所性 | 無い | 改善 | 前段 3 |")),
    ("E150", "評価の列が多い", lambda t: sub(t, X4_EVAL, X4_EVAL + " 余分 |")),
    ("E151", "評価が、無い問題を指す", lambda t: sub(t, X4_EVAL, X4_EVAL + "\n| X9 | 欠陥 | 機能 | a | b | 維持 | 前段 4 |")),
    ("E152", "評価軸の語", lambda t: sub(t, "| X4 | 解消容易性 |", "| X4 | 品質 |")),
    ("E153", "変化の語", lambda t: sub(t, "まとまっている | 改善 |", "まとまっている | 変更なし |")),
    ("E154", "評価の欄が空", lambda t: sub(t, "| X4 | 解消容易性 | 変更の局所性 |", "| X4 | 解消容易性 | — |")),
    ("E155", "問題に評価が無い", lambda t: sub(t, "\n" + X4_EVAL, "")),
    ("E156", "基準に無い行の名前", lambda t: sub(t, "| 新規混入 | 検 3 |", "| 新規混入 | 検 9 |")),
    ("E156", "行の名前ではない語", lambda t: sub(t, "| 新規混入 | 検 3 |", "| 新規混入 | 基準どおり |")),
    ("E156", "問題を起こさない行（前段 1）", lambda t: sub(t, "| 改善 | 前段 3 |", "| 改善 | 前段 1 |")),
    ("E156", "行の名前が 2 つ", lambda t: sub(t, "| 新規混入 | 負 1 |", "| 新規混入 | 負 1・負 2 |")),
    ("E156", "目 2 に、欠ではない行が添えられている", lambda t: sub(t, "| 改善 | 前段 3 |", "| 改善 | 目 2（検 1） |")),
    ("E156", "目 2 に、行が 2 つ添えられている", lambda t: sub(t, "| 改善 | 前段 3 |", "| 改善 | 目 2（欠 1・欠 3） |")),
    ("E156", "目 2 に、欠の行が添えられていない", lambda t: sub(t, "| 改善 | 前段 3 |", "| 改善 | 目 2 |")),
    ("E157", "行と評価軸が合わない", lambda t: sub(t, "| 新規混入 | 検 3 |", "| 新規混入 | 負 2 |")),
    ("E157", "行と変化が合わない", lambda t: sub(t, "| 改善 | 前段 3 |", "| 改善 | 前段 4 |")),
    ("E158", "対応要求が、当てた基準より弱い", lambda t: rb.recount(sub(t, X2, X2.replace(FIX, NONE)), "修正必須")),
    ("E158", "対応要求が、当てた基準より強い", lambda t: rb.recount(sub(t, X4, X4.replace("| なし | 未判断 |", "| %s | 未判断 |" % REC)))),
    ("E159", "評価の行の番号に添え書き", lambda t: sub(t, "| X4 | 解消容易性 |", "| X4（続き） | 解消容易性 |")),
    ("E160", "問いかけの見出し", lambda t: sub(t, "### Q1", "### 問い 1")),
    ("E160", "問いかけの中に、字下げした見出しの問いかけ", lambda t: sub(t, "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n\n ### Q2\n\n- 判定保留の対象: はい\n\n## 他の PR との順序")),
    ("E160", "問いかけの中に、深い見出しの問いかけ", lambda t: sub(t, "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n\n#### Q2\n\n- 判定保留の対象: はい\n\n## 他の PR との順序")),
    ("E161", "問いかけの番号の重複", lambda t: sub(t, rb.QUESTION, rb.QUESTION + "\n" + rb.QUESTION)),
    ("E162", "問いかけの種類", lambda t: sub(t, "- 種類: 目的の確認", "- 種類: 確認")),
    ("E163", "判定保留の対象が無い", lambda t: drop_line(t, "- 判定保留の対象:")),
    ("E164", "問いかけの項目 5 が無い", lambda t: drop_line(t, "5. 選択肢と、選んだ場合に起きること:")),
    ("E165", "答えが届くまでの扱いが無い", lambda t: drop_line(t, "- 答えが届くまでの扱い:")),
    ("E166", "判断を求める問題に問いかけが無い", lambda t: sub(t, "| なし | 未判断 |", "| 判断を求める | 未判断 |")),
    ("E167", "判断を求める評価の行に、問いかけの番号が無い", lambda t: extra_eval(t, ASK_ROW % "非 4")),
    ("E168", "評価の行が、無い問いかけを指す", lambda t: extra_eval(t, ASK_ROW % "非 4（Q9）")),
    ("E168", "評価の行が指す問いかけが、その問題を挙げていない", lambda t: extra_eval(t, ASK_ROW % "非 4（Q1）")),
    ("E169", "問いかけの見出しが深く、最初の見出しより前に中身がある", lambda t: sub(t, "### Q1", "#### Q1")),
    ("E170", "一覧に無い観点", lambda t: sub(t, F1_ROW, F1_ROW + "\n| Z9 | 問題なし | K1 を読んだ | [コード確認] | — |")),
    ("E171", "検査記録の列が足りない", lambda t: sub(t, F1_ROW, "| F1 | 問題なし | K1 を読んだ | [コード確認] |")),
    ("E171", "検査記録の列が多い", lambda t: sub(t, F1_ROW, F1_ROW + " 余分 |")),
    ("E172", "結果の語", lambda t: sub(t, F1_ROW, F1_ROW.replace("| 問題なし |", "| 確認済み |"))),
    ("E173", "問題ありに問題の番号が無い", lambda t: sub(t, R6_ROW, R6_ROW.replace("| X2 |", "| — |"))),
    ("E174", "問題ありが、無い問題を指す", lambda t: sub(t, R6_ROW, R6_ROW.replace("| X2 |", "| X9 |"))),
    ("E175", "未確認の理由が無い", lambda t: sub(t, P1_ROW, "| P1 | 未確認 | — | — | Q1 |")),
    ("E176", "未確認に問いかけの番号が無い", lambda t: sub(t, P1_ROW, P1_ROW.replace("| Q1 |", "| — |"))),
    ("E177", "未確認が、無い問いかけを指す", lambda t: sub(t, P1_ROW, P1_ROW.replace("| Q1 |", "| Q9 |"))),
    ("E178", "対象外の理由が「—」", lambda t: sub(t, S5_ROW, "| S5 | 対象外 | — | — | — |")),
    ("E179", "問題なしの読んだ範囲が無い", lambda t: sub(t, F1_ROW, "| F1 | 問題なし | — | [コード確認] | — |")),
    ("E180", "問題ありの確度が無い", lambda t: sub(t, R6_ROW, R6_ROW.replace("| [コード確認] |", "| — |"))),
    ("E180", "問題なしの確度が無い", lambda t: sub(t, F1_ROW, F1_ROW.replace("| [コード確認] |", "| — |"))),
    ("E181", "観点の行が無い", lambda t: sub(t, "\n" + S5_ROW, "")),
    ("E182", "観点の行が 2 回", lambda t: sub(t, F1_ROW, F1_ROW + "\n" + F1_ROW)),
    ("E183", "検査記録の観点に添え書き", lambda t: sub(t, "| F1 | 問題なし |", "| F1（再掲） | 問題なし |")),
    ("E190", "判定の行の問題の数", lambda t: sub(t, "問題 4: ", "問題 5: ")),
    ("E191", "判定の行の対応要求の数", lambda t: sub(t, "問題 4: マージ前の修正 2", "問題 4: マージ前の修正 1")),
    ("E192", "判定の行の問いかけの数", lambda t: sub(t, "問いかけ 1、", "問いかけ 2、")),
    ("E193", "判定の行の判定保留の対象の数", lambda t: sub(t, "うち判定保留の対象 0。", "うち判定保留の対象 1。")),
    ("E194", "判定の行の目的・成果の数", lambda t: sub(t, "判定不能 1）", "判定不能 0）")),
    ("E195", "件数の表（対応要求）が合わない", lambda t: sub(t, "| マージ前の修正を求める | 2 |", "| マージ前の修正を求める | 3 |")),
    ("E195", "件数の表（対応要求）の行が無い", lambda t: sub(t, "| 判断を求める | 0 |\n", "")),
    ("E195", "件数の表（対応要求）が N のまま", lambda t: sub(t, "| 判断を求める | 0 |", "| 判断を求める | N |")),
    ("E195", "件数の表（対応要求）の列が多い", lambda t: sub(t, "| 判断を求める | 0 |", "| 判断を求める | 0 | 0 |")),
    ("E195", "件数の表（対応要求）の行が 2 回", lambda t: sub(t, "| 判断を求める | 0 |", "| 判断を求める | 0 |\n| 判断を求める | 0 |")),
    ("E196", "件数の表（評価軸）の行が 2 回", lambda t: sub(t, "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |", "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |\n| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |")),
    ("E196", "件数の表（評価軸）が合わない", lambda t: sub(t, "| 技術的負債 | 1 | 0 |", "| 技術的負債 | 0 | 1 |")),
    ("E196", "件数の表（評価軸）の行が無い", lambda t: sub(t, "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |\n", "")),
    ("E196", "件数の表（評価軸）の列が多い", lambda t: sub(t, "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 |", "| 目的・成果 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |")),
    ("E197", "件数のまとめの行が無い", lambda t: sub(t, rb.COUNTS_LINE, "")),
    ("E198", "件数のまとめの行が合わない", lambda t: sub(t, "評価結果は 4 件", "評価結果は 5 件")),
    ("E210", "根拠の章が、本体から参照されていない",
     lambda t: sub(t, "## 先行結論との比較\n", "## 3. 業務のルールとの照合\n\n- `knowledge/domain/a.md` と照合した\n\n## 先行結論との比較\n")),
    ("E210", "根拠の節が、本体から参照されていない",
     lambda t: sub(sub(t, "## 先行結論との比較\n", "## 5. リリース影響\n\n### 5-2. 不可逆な操作の有無\n\n- 該当なし\n\n## 先行結論との比較\n"),
                   "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（5 章）")),
    ("E211", "根拠の本文を全部消した", lambda t: t.split("# 根拠\n")[0] + "# 根拠\n"),
    ("E211", "常に書く章（8 章）が無い", lambda t: sub(t, KNOWLEDGE + "\n", "")),
    ("E211", "常に書く章（先行結論との比較）が無い", lambda t: sub(t, PRIOR + "\n", "")),
    ("E212", "本体が指す「根拠 N」が無い", lambda t: sub(t, GOAL_BASIS, "| 判定不能 | Q1。根拠 3。推定に照らすと達成 `[推測]` |")),
    ("E212", "本体が指す章が無い", lambda t: sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（4 章）")),
    ("E212", "本体が指す節が無い", lambda t: sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（2-B）")),
    ("E212", "「根拠 N 章」と書いた章が無い", lambda t: sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（根拠 4 章）")),
    ("E212", "「根拠の N 章」と書いた章が無い", lambda t: sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（根拠の 4 章）")),
    ("E212", "「根拠 N-A」と書いた節が無い", lambda t: sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（根拠 2-B）")),
    ("E213", "問題の詳細（2-A）が無い", lambda t: sub(t, rb.DETAILS, "")),
    ("E213", "2-A に、問題 X3 の詳細が無い", lambda t: drop_line(t, "- X3: `OrderList.php:12-60` を写している")),
    ("E214", "章が、見出しと引用と線だけ", lambda t: sub(t, PRIOR, "## 先行結論との比較\n\n> 常に書く\n\n---\n")),
    ("E214", "節が、見出しだけ",
     lambda t: sub(t, "## 先行結論との比較\n", "### 2-B. 取り下げた指摘（あれば）\n\n## 先行結論との比較\n")),
    ("E200", "修正を求める問題があるのに承認", lambda t: verdict(t, "承認")),
    ("E200", "修正を求める問題があるのに判定保留", lambda t: verdict(with_hold(t), "判定保留")),
    ("E200", "修正を求める問題があるのに、リリース条件が未充足だからとリリース保留", lambda t: verdict(set_release(t, "未充足"), "リリース保留")),
    ("E200", "判定保留の対象があるのに条件付き承認", lambda t: verdict(with_hold(no_fix_requests(t)), "条件付き承認")),
    ("E200", "期限つきの対応があるのに承認", lambda t: verdict(no_fix_requests(t), "承認")),
    ("E200", "リリース条件が該当なしなのにリリース保留", lambda t: verdict(no_fix_requests(t), "リリース保留")),
    ("E200", "リリース条件が充足なのにリリース保留", lambda t: verdict(set_release(no_fix_requests(t), "充足"), "リリース保留")),
    ("E200", "リリース条件が未充足なのに条件付き承認", lambda t: verdict(set_release(no_fix_requests(t), "未充足"), "条件付き承認")),
    ("E200", "リリース条件が未充足なのに承認", lambda t: verdict(set_release(no_requests_at_all(t), "未充足"), "承認")),
    ("E201", "未達なのに、マージ前の修正を求める問題が無い",
     lambda t: rb.recount(sub(no_fix_requests(t), "| 推定 | 判定不能 |", "| 推定 | 未達 |"), "条件付き承認")),
    ("E202", "リリース条件の行が無い", lambda t: sub(t, rb.ORDER, "なし")),
    ("E202", "リリース条件の行が 2 つ", lambda t: sub(t, rb.ORDER, rb.ORDER + "\n- リリース条件: 充足")),
    ("E202", "リリース条件の語", lambda t: sub(t, "- リリース条件: 該当なし", "- リリース条件: 満たした")),
    ("E202", "リリース条件の語の後に、括弧の無い添え書き", lambda t: sub(t, "- リリース条件: 該当なし", "- リリース条件: 該当なしではない")),
    ("E203", "未確認なのに、問いかけの番号が無い", lambda t: sub(set_release(t, "未確認"), "未確認（Q1）", "未確認")),
    ("E203", "未確認が、無い問いかけを指す", lambda t: sub(set_release(t, "未確認"), "未確認（Q1）", "未確認（Q9）")),
    ("E204", "充足なのに、条件が線だけ", lambda t: sub(set_release(t, "充足"), "- 条件と確かめた結果: %s — 満たされている — #9998 はマージ済み" % CONDITION, "- 条件と確かめた結果: —")),
    ("E204", "充足なのに、条件が「なし。」", lambda t: sub(set_release(t, "充足"), "- 条件と確かめた結果: %s — 満たされている — #9998 はマージ済み" % CONDITION, "- 条件と確かめた結果: なし。")),
    ("E204", "未確認なのに、条件が「なし（…）」", lambda t: sub(set_release(t, "未確認"), "- 条件と確かめた結果: %s — 確かめられない — 本番の適用の状況を読めない" % CONDITION, "- 条件と確かめた結果: なし（リリース条件が「該当なし」のときだけ）")),
    ("E204", "未充足なのに、条件が書かれていない",
     lambda t: sub(set_release(t, "未充足"), "- 条件と確かめた結果: %s — 満たされていない — #9998 は OPEN。マージされれば解ける" % CONDITION, "- 条件と確かめた結果: なし")),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, text, name="report.md"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def py(self, text, *extra):
        return run([sys.executable, rb.CHECK_PY, self.write(text)] + list(extra))

    def sh(self, text, *extra):
        return run(["sh", rb.CHECK_SH] + list(extra) + [self.write(text)])

    def assertOK(self, text):
        rc, out = self.py(text)
        self.assertEqual(rc, 0, out)

    def assertOnly(self, text, *expected):
        """出る違反の番号が、expected ちょうどであること（ほかの検査が巻き添えで落ちていないこと）。"""
        rc, out = self.py(text)
        self.assertEqual(rc, 1, out)
        self.assertEqual(codes(out), sorted(expected), out)


class EveryCheck(Base):
    def test_each_case_raises_its_check(self):
        base = rb.build()
        for code, name, mutate in CASES:
            with self.subTest(code=code, name=name):
                rc, out = self.py(mutate(base))
                self.assertEqual(rc, 1, "%s: %s\n%s" % (code, name, out))
                self.assertIn("NG[%s]" % code, out, "%s: %s" % (code, name))
                self.assertNotIn("Traceback", out)

    def test_every_check_has_a_case(self):
        in_script = set(re.findall(r'(?:ng|columns|numbered)\("(E\d{3})"', rb.read(rb.CHECK_PY)))
        in_cases = {c[0] for c in CASES}
        self.assertEqual(in_script - in_cases, set(), "テストの無い検査がある")
        self.assertEqual(in_cases - in_script, set(), "スクリプトに無い番号をテストしている")


def no_problem_report(**over):
    """問題も問いかけも無い報告書。"""
    ids = rb.point_ids()
    p = dict(
        verdict="判定: 承認（問題 0: マージ前の修正 0 / 期限つきの対応 0 / 判断 0 / 追加調査 0 / 推奨 0 / なし 0。"
                "問いかけ 0、うち判定保留の対象 0。目的・成果: 達成 1 / 部分達成 0 / 未達 0 / 判定不能 0）。理由: 問題が無い",
        goals="| G1 | 一覧に発送状況が出る | PR 本文 | 達成 | 根拠 1 |",
        counts_req="\n".join("| %s | 0 |" % n for n, _ in rb.REQUEST_WORDS),
        counts_axis="\n".join("| %s | 0 | 0 | 0 | 0 | 0 | 0 |" % a for a in rb.AXIS_WORDS),
        counts_line="問題は 0 件、評価結果は 0 件、問いかけは 0 件（うち判定保留の対象 0 件）。",
        problems="| なし | | | | | | | | |", evals="| なし | | | | | | |", questions="なし\n",
        observations="\n".join("| %s | 問題なし | K1: `a.php:1-9` を全部読んだ | [コード確認] | — |" % i for i in ids),
        evidence="## 1. 改修前後の対比\n\n根拠 1:\n- `a.php:1-9` が、発送状況の列を返す\n\n")
    p.update(over)
    return rb.build(**p)


class ValidReports(Base):
    def test_valid_report_passes_through_the_wrapper(self):
        rc, out = self.sh(rb.build())
        self.assertEqual(rc, 0, out)
        self.assertIn("全観点（%d）" % len(rb.point_ids()), out)

    def test_report_without_problems_and_questions(self):
        self.assertOK(no_problem_report())

    def test_cell_with_escaped_pipe(self):
        self.assertOK(sub(rb.build(), "注文が 100 件なら 100 回", "`a \\| b` の形で、注文が 100 件なら 100 回"))

    def test_reference_written_next_to_japanese(self):
        self.assertOK(sub(rb.build(), R6_ROW, R6_ROW.replace("| X2 |", "| 問題X2と同じ |")))

    def test_headings_inside_fences_are_ignored(self):
        for fence in ("```", "~~~", "  ```"):
            with self.subTest(fence=fence):
                block = "\n%s\n# サマリー\n## 件数\n判定: 承認\n%s\n" % (fence, fence.strip() if fence.strip() == "~~~" else fence)
                self.assertOK(sub(rb.build(), "## オーナーに求める判断\n", "## オーナーに求める判断\n" + block))

    def test_crlf_and_trailing_space_still_reach_the_new_check(self):
        text = sub(rb.build(), "# 検査記録\n", "# 検査記録 \n").replace("\n", "\r\n")
        rc, out = self.sh(text)
        self.assertEqual(rc, 0, out)
        self.assertIn("全観点", out)

    def test_helpers_make_valid_reports(self):
        # テストの道具（対応要求を替えて件数を揃える）が、合格する報告書を作ること
        self.assertOK(verdict(no_fix_requests(rb.build()), "条件付き承認"))
        self.assertOK(verdict(no_requests_at_all(rb.build()), "承認"))
        self.assertOK(verdict(with_hold(no_requests_at_all(rb.build())), "判定保留"))


class PointsList(Base):
    def points(self, extra):
        path = os.path.join(self.tmp, "review_points.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(rb.read(rb.POINTS) + extra)
        return path

    def test_new_point_in_the_list_is_required(self):
        # 一覧に観点を 1 行足すと、足す前の報告書は不合格になる（数を決め打ちにしていない）
        points = self.points("\n## 評価の問い（追加）\n")  # 節の名前が違う表は読まない
        rc, out = self.py(rb.build(), "--points", points)
        self.assertEqual(rc, 0, out)
        text = rb.read(rb.POINTS)
        marker = "## 問題として記録しないもの"
        self.assertIn(marker, text)
        path = os.path.join(self.tmp, "points2.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(marker, "| S8 | 足した観点 | すべて | K1 | 欠陥 | 外部の基準 1.0 の 1.2.3 |\n\n" + marker))
        rc, out = self.py(rb.build(), "--points", path)
        self.assertEqual(rc, 1, out)
        self.assertIn("NG[E181]: 検査記録: 観点 S8 の行が無い", out)
        rc, out = self.py(rb.build(ids=rb.point_ids(path)), "--points", path)
        self.assertEqual(rc, 0, out)

    def test_malformed_id_in_the_list_stops_the_check(self):
        text = rb.read(rb.POINTS)
        marker = "## 問題として記録しないもの"
        for bad in ("NF1", "S-8", "s8", "**S8**"):
            with self.subTest(bad=bad):
                path = os.path.join(self.tmp, "bad.md")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text.replace(marker, "| %s | 足した観点 | すべて | K1 | 欠陥 | 独自 |\n\n%s" % (bad, marker)))
                rc, out = self.py(rb.build(), "--points", path)
                self.assertEqual(rc, 2, out)
                self.assertIn("観点の ID の形が読めない行がある", out)


def checker():
    sys.path.insert(0, os.path.dirname(rb.CHECK_PY))
    import check_review_record as c
    return c


def criteria_rule_rows():
    """review_criteria.md §3 の表の行を、{行の名前: 3 列目} で返す。"""
    criteria = rb.read(os.path.join(rb.REFERENCE, "review_criteria.md"))
    section = criteria.split("\n## 3. 対応要求の決め方\n", 1)[1].split("\n## 4. ", 1)[0]
    rows = {}
    for line in section.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and re.fullmatch(r"(前段|欠|検|非|負|容|目) \d+", cells[0]):
            assert cells[0] not in rows, cells[0]
            rows[cells[0]] = cells[2]
    return rows


class DocumentsAgree(unittest.TestCase):
    """検査スクリプトの語と、架空の報告書の骨組みが、文書と食い違っていないこと。"""

    def test_report_shape_matches_the_template(self):
        def body(text):  # 題名（# PR#…）は報告書ごとに違うので比べない
            return [l for l in rb.shape(text) if not l.startswith("# PR#")]
        self.assertEqual(body(rb.build()), body(rb.template_body()))

    def test_words_in_the_script_are_defined_in_the_documents(self):
        c = checker()
        criteria = rb.read(os.path.join(rb.REFERENCE, "review_criteria.md"))
        policy = rb.read(os.path.join(rb.REFERENCE, "review_policy.md"))
        template = rb.read(rb.TEMPLATE_MD)
        for words, doc, name in (
                (c.VERDICTS, criteria, "判定"), (c.REQUEST_NAMES, criteria, "対応要求"), (c.Q_KINDS, criteria, "問いかけの種類"),
                (c.Q_ITEMS, criteria, "問いかけの項目"), (c.OWNER, criteria, "オーナーの判断"), (c.CONFIRMED + c.UNCONFIRMED, criteria, "確度"),
                (c.CHANGES, policy, "変化"), (c.GOALS, policy, "目的・成果の評価"), (c.NATURES, policy, "変更の性質"),
                (c.ORIGINS, policy, "起源"), (c.TARGETS, policy, "対象"), (c.AXES, template, "評価軸"), (c.RESULTS, template, "検査記録の結果"),
                ([s for _, s in c.REQUESTS], template, "判定の行の呼び名"), (c.RELEASE_STATES, criteria, "リリース条件の状態"),
                (c.GOAL_ITEMS, template, "目的・成果の項目"),
                ([s for v in c.SECTIONS.values() for s in v] + c.PARTS, template, "部と節")):
            for w in words:
                self.assertIn(w, doc, "%s の語が文書に無い: %s" % (name, w))

    def test_rules_in_the_script_are_the_rows_of_the_criteria(self):
        # 基準（§3）の行を足す・消す・対応要求を変えると、スクリプトの RULES と合わなくなって落ちる
        c = checker()
        rows = criteria_rule_rows()
        self.assertEqual(sorted(rows), sorted(list(c.RULES) + c.RULES_WITHOUT_PROBLEM))
        strong = c.REQUEST_NAMES[:5]
        for name, (axes, changes, req) in c.RULES.items():
            with self.subTest(rule=name):
                found = {w for w in strong if w in rows[name]}
                if req is None:
                    self.assertEqual(name, "目 2")
                    self.assertIn("§3-2", rows[name])
                elif req == "なし":
                    self.assertEqual(found, set(), rows[name])
                    self.assertIn("なし", rows[name])
                else:
                    self.assertEqual(found, {req}, rows[name])
                self.assertTrue(set(axes) <= set(c.AXES) and set(changes) <= set(c.CHANGES))
        for name in c.RULES_WITHOUT_PROBLEM:
            self.assertRegex(rows[name], "問題として記録しない|問題は起こさない", name)

    def test_severity_table_gives_one_answer_for_every_combination(self):
        # 深刻さ: 結果の重大性 3 × 影響範囲 2 のどの組み合わせにも、当たる行がちょうど 1 つある（B1）
        criteria = rb.read(os.path.join(rb.REFERENCE, "review_criteria.md"))
        block = criteria.split("| 結果の重大性 | 影響範囲 | 深刻さ |\n", 1)[1].split("\n\n", 1)[0]
        rows = [[x.strip() for x in l.strip().strip("|").split("|")] for l in block.split("\n")[1:]]
        answers = {}
        for weight in ("重い", "中", "軽い"):
            for scope in ("広い", "限られる"):
                hit = [r[2] for r in rows if r[0] == weight and r[1] in (scope, "問わない")]
                self.assertEqual(len(hit), 1, (weight, scope, hit))
                answers[(weight, scope)] = hit[0][:2].rstrip("（")
        # 範囲が広いだけでは、結果が軽いものを重くしない
        self.assertEqual(answers[("軽い", "広い")], "軽い")
        self.assertEqual(answers[("中", "広い")], "重い")
        self.assertEqual(answers[("中", "限られる")], "中")
        self.assertEqual(answers[("重い", "限られる")], "重い")

    def test_release_states_and_columns_match_the_documents(self):
        c = checker()
        criteria = rb.read(os.path.join(rb.REFERENCE, "review_criteria.md"))
        self.assertEqual(column(criteria, "リリース条件は、", 0), c.RELEASE_STATES)
        tpl = rb.template_body()
        self.assertIn("- リリース条件: " + " / ".join(c.RELEASE_STATES) + "（Q…）", tpl)
        self.assertIn("- 条件と確かめた結果: ", tpl)
        for item in c.GOAL_ITEMS:
            self.assertRegex(tpl, r"(?m)^- %s[^:\n]*: " % re.escape(item))
        heads = {"目的・成果": "| # | 期待する成果 |", "変わるもの": "| 変わるもの |", "問題": "| # | 場所 |",
                 "評価": "| 問題 | 評価軸 |", "検査記録": "| 観点 | 結果 |"}
        self.assertEqual(sorted(heads), sorted(c.COLUMNS))
        for name, start in heads.items():
            line = next(l for l in tpl.split("\n") if l.startswith(start))
            self.assertEqual(len(line.strip().strip("|").split("|")), c.COLUMNS[name], name)
        for head in c.ALWAYS_CHAPTERS:
            self.assertRegex(tpl, r"(?m)^## %s" % re.escape(head))
        # 見出しの行の字（HEADS）が、雛形の見出しと同じ
        for name, start in (("目的・成果", "| # | 期待する成果 |"), ("問題", "| # | 場所 |"), ("評価", "| 問題 | 評価軸 |")):
            line = next(l for l in tpl.split("\n") if l.startswith(start))
            self.assertEqual([x.strip() for x in line.strip().strip("|").split("|")], c.HEADS[name], name)


class LegacyAndDoc(Base):
    """以前の様式は検査せずに書き直しを求めて止まり、--doc は改訂の前のスクリプト（tests/fixtures の写し）と同じ結果になること。"""

    def same_as_before(self, text, *extra):
        path = self.write(text)
        new = run(["sh", rb.CHECK_SH] + list(extra) + [path])
        self.assertEqual(new, run(["sh", rb.BEFORE_SH] + list(extra) + [path]))
        return new

    def assertAskedToRewrite(self, text):
        rc, out = run(["sh", rb.CHECK_SH, self.write(text)])
        self.assertEqual(rc, 1, out)
        self.assertIn("「# 検査記録」の部が無い", out)
        self.assertIn("新しいファイルに書き直す", out)
        self.assertNotIn("本体の見出しが規定と違う", out)

    def test_the_frozen_copy_exists(self):
        self.assertTrue(os.path.isfile(rb.BEFORE_SH))

    def test_unreadable_report_is_not_asked_to_rewrite(self):
        path = self.write(rb.build())
        os.chmod(path, 0)
        try:
            if os.access(path, os.R_OK):
                self.skipTest("権限で読めなくできない（root など）")
            rc, out = run(["sh", rb.CHECK_SH, path])
        finally:
            os.chmod(path, 0o600)
        self.assertEqual(rc, 2, out)
        self.assertNotIn("新しいファイルに書き直す", out)

    def test_undecidable_part_is_a_usage_error(self):
        # python3 が見つからないとき、部が無いとは扱わない
        path = self.write(rb.build())
        p = subprocess.run(["/bin/sh", rb.CHECK_SH, path], capture_output=True, text=True, env={"PATH": "/nonexistent"})
        rc, out = p.returncode, p.stdout + p.stderr
        self.assertEqual(rc, 2, out)
        self.assertNotIn("新しいファイルに書き直す", out)

    def test_legacy_report_is_not_checked_and_asks_for_a_rewrite(self):
        # 以前の検査なら合格した報告書でも止まる
        self.assertEqual(run(["sh", rb.BEFORE_SH, self.write(rb.LEGACY)])[0], 0)
        self.assertAskedToRewrite(rb.LEGACY)

    def test_legacy_report_with_missing_heading_asks_for_a_rewrite(self):
        # 見出しの違反を並べず、書き直しだけを求める
        self.assertAskedToRewrite(sub(rb.LEGACY, "## 後で追うもの\n\nなし\n\n", ""))

    def test_doc_record_passes(self):
        rc, out = self.same_as_before(rb.DOC, "--doc")
        self.assertEqual(rc, 0, out)

    def test_doc_record_is_never_sent_to_the_new_check(self):
        rc, out = self.same_as_before(rb.DOC + "\n# 検査記録\n", "--doc")
        self.assertEqual(rc, 0, out)

    def test_new_report_in_doc_mode_is_checked_as_before(self):
        self.same_as_before(rb.build(), "--doc")

    def test_usage_error(self):
        rc, out = run(["sh", rb.CHECK_SH, os.path.join(self.tmp, "no_such.md")])
        self.assertEqual(rc, 2, out)


def variant(fix, deadline, hold, release, word):
    """対応要求・判定保留の印・リリース条件の状態を指定して、件数の欄が揃った報告書を作る。"""
    t = rb.build()
    if fix < 1:
        t = rb.request(t, "X2", NONE, "非 5")
    if fix < 2:
        t = rb.request(t, "X3", REC, "負 4")
    if not deadline:
        t = rb.request(t, "X1", NONE, "前段 4", change="維持")
    if hold:
        t = sub(t, "- 判定保留の対象: いいえ", "- 判定保留の対象: はい（§4-2 の条件 3）")
    return rb.recount(set_release(t, release), word)


class VerdictRule(Base):
    """判定が、review_criteria.md §5 の順で決まる結果 1 つだけを通すこと。期待する結果は、ここで §5 から書き下ろす。"""

    def test_every_combination(self):
        words = ["修正必須", "判定保留", "リリース保留", "条件付き承認", "承認"]
        n = 0
        for fix in (0, 1, 2):
            for deadline in (0, 1):
                for hold in (False, True):
                    for release in ("該当なし", "充足", "未充足", "未確認"):
                        if fix:
                            want = "修正必須"
                        elif hold:
                            want = "判定保留"
                        elif release == "未充足":
                            want = "リリース保留"
                        else:
                            want = "条件付き承認" if deadline else "承認"
                        for word in words:
                            with self.subTest(fix=fix, deadline=deadline, hold=hold, release=release, word=word):
                                rc, out = self.py(variant(fix, deadline, hold, release, word))
                                self.assertEqual(rc == 0, word == want, out)
                                if word != want:
                                    self.assertEqual(codes(out), ["E200"], out)
                                n += 1
        self.assertEqual(n, 3 * 2 * 2 * 4 * 5)


class CodexFindings(Base):
    """外部レビューが見つけた、合格してはいけない報告書（A1〜A6）と、落としてはいけない報告書（B2〜B4）。

    不合格の側は、出る違反の番号がちょうどそれだけであること（巻き添えが無いこと）まで確かめる。
    """

    # ---- A1: 当てた基準と対応要求
    def test_a1_rule_that_does_not_exist(self):
        self.assertOnly(sub(rb.build(), "| 新規混入 | 検 3 |", "| 新規混入 | 検 9 |"), "E156")

    def test_a1_request_contradicts_the_rule(self):
        # 非 2（マージ前の修正）を当てたのに、対応要求は「なし」。件数と判定は、書かれた対応要求に揃えてある
        t = rb.recount(sub(rb.build(), X2, X2.replace(FIX, NONE)))
        self.assertOnly(t, "E158")

    def test_a1_problem_takes_the_strongest_request_of_its_rows(self):
        # X3 に、負 1（マージ前の修正）と、容 2（推奨）の 2 行。問題の対応要求は、強いほう
        row = "| X3 | 解消容易性 | 変更の局所性 | 条件は 1 か所 | 条件を変えると 2 か所に波及する | 悪化 | 容 2 |"
        self.assertOK(extra_eval(rb.build(), row))
        weak = rb.recount(sub(extra_eval(rb.build(), row), X3, X3.replace(FIX, REC)), "修正必須")
        self.assertOnly(weak, "E158")

    def test_a1_goal_row_with_the_defect_row_attached(self):
        # 部分達成: 目 2 は、対応要求を決めた欠の行を添える（欠 3 = 期限を切った対応）
        t = sub(rb.build(), rb.GOALS, "| G1 | 注文の一覧で、発送状況を見られる | PR 本文 | 部分達成 | X5 |")
        t = sub(t, X4, X4 + "\n| X5 | `ShipmentOrderList.php:50-58` | 取り消した注文では、発送状況が空で出る | `[コード確認]` | 新規 | 今回 | 新設 | %s | 未判断 |" % DUE)
        t = sub(t, X4_EVAL, X4_EVAL + "\n| X5 | 目的・成果 | G1 | 一覧に発送状況が無い | 取り消した注文だけ空で出る | 新規混入 | 目 2（欠 3） |")
        t = sub(t, "- X4: 発送状況の取得を", "- X5: 取り消した注文の発送状況が空で出る。直すには、取り消しの扱いを決める必要がある。\n- X4: 発送状況の取得を")
        self.assertOK(rb.recount(t))
        self.assertOnly(rb.recount(sub(t, "| 目 2（欠 3） |", "| 目 2（欠 1） |")), "E158")

    # ---- A2: 評価の行ごとの問いかけ
    def test_a2_question_for_a_row_is_missing(self):
        # X3 の対応要求は「マージ前の修正」のまま。判断を求める評価の行（非 4）に問いかけが無い
        self.assertOnly(extra_eval(rb.build(), ASK_ROW % "非 4"), "E167")

    def test_a2_question_for_a_row_is_present(self):
        self.assertOK(extra_eval(rb.build(), ASK_ROW % "非 4（Q2）", Q2))

    def test_a2_question_does_not_point_back(self):
        t = extra_eval(rb.build(), ASK_ROW % "非 4（Q2）", Q2.replace("- 対応する問題・観点: X3", "- 対応する問題・観点: X2"))
        self.assertOnly(t, "E168")

    # ---- A3: リリース条件と判定
    def test_a3_unmet_condition_is_release_hold_only(self):
        base = set_release(no_fix_requests(rb.build()), "未充足")
        self.assertOK(verdict(base, "リリース保留"))
        self.assertOnly(verdict(base, "条件付き承認"), "E200")

    def test_a3_met_condition_is_not_release_hold(self):
        base = set_release(no_fix_requests(rb.build()), "充足")
        self.assertOK(verdict(base, "条件付き承認"))
        self.assertOnly(verdict(base, "リリース保留"), "E200")

    def test_a3_unconfirmed_condition_needs_a_question(self):
        base = set_release(no_fix_requests(rb.build()), "未確認")
        self.assertOK(verdict(base, "条件付き承認"))
        self.assertOnly(verdict(sub(base, "未確認（Q1）", "未確認"), "条件付き承認"), "E203")
        # 印が付けば、判定保留になる
        self.assertOK(verdict(with_hold(base), "判定保留"))

    # ---- A4: 根拠
    def test_a4_evidence_removed(self):
        rc, out = self.py(rb.build().split("# 根拠\n")[0] + "# 根拠\n")
        self.assertEqual(rc, 1, out)
        self.assertEqual(codes(out), ["E211", "E213"], out)
        self.assertEqual(out.count("NG[E211]"), 4, out)

    def test_a4_reference_to_evidence_that_does_not_exist(self):
        self.assertOnly(no_problem_report(evidence=""), "E212")
        self.assertOK(no_problem_report())

    def test_a4_numbers_that_are_not_references(self):
        # 外の文書の章や案は、根拠への参照として読まない
        self.assertOK(sub(rb.build(), "- 目的の出所: なし", "- 目的の出所: 仕様書の 3 章、設計書 第4章、計画の案 1-A"))
        # 行の範囲、§ の番号、回数の書き方は、根拠への参照として読まない
        t = sub(rb.build(), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（`a.php:3-9`、review_criteria.md §4-2、再試行は 3-5 回、PR #2-A ではない）")
        self.assertOK(t)

    def test_a4_code_block_counts_as_body(self):
        self.assertOK(sub(rb.build(), KNOWLEDGE, "## 8. knowledge/影響判定\n\n```\nなし\n```\n"))

    def test_a4_details_written_as_a_range(self):
        t = rb.build(evidence="## 2. 問題の詳細\n\n### 2-A. 問題\n\nX1〜X4 は、どれも `ShipmentOrderList.php` の足した部分にある。\n\n")
        self.assertOK(t)

    # ---- A5: 列の数
    def test_a5_extra_column(self):
        for code, row in (("E131", X4), ("E150", X4_EVAL), ("E171", F1_ROW), ("E123", rb.GOALS), ("E113", CHANGE_ROW)):
            with self.subTest(code=code):
                rc, out = self.py(sub(rb.build(), row, row + " 余分 |"))
                self.assertEqual(rc, 1, out)
                self.assertIn("NG[%s]" % code, out)
                self.assertIn("列の数が違う", out)

    def test_a5_unescaped_pipe_is_reported_as_columns(self):
        rc, out = self.py(sub(rb.build(), "注文が 100 件なら 100 回", "`a || b` の形で、注文が 100 件なら 100 回"))
        self.assertIn("NG[E131]", out)

    # ---- A6: 目的・成果
    def test_a6_goal_fields_are_empty(self):
        rc, out = self.py(sub(rb.build(), rb.GOALS, "| G1 |  |  | 判定不能 |  |"))
        self.assertEqual(rc, 1, out)
        self.assertEqual(codes(out), ["E124", "E125"], out)
        self.assertEqual(out.count("NG[E124]"), 3, out)

    def test_a6_unknown_goal_is_written_with_reason_and_question(self):
        self.assertOK(sub(rb.build(), rb.GOALS, "| G1 | 注文の一覧で、発送状況を見られる | 推定 | 判定不能 | 書かれた目的が無く、確かめられない（Q1） |"))

    # ---- B4: 同じ評価軸に、改善と悪化
    def test_b4_improvement_and_worsening_on_the_same_axis(self):
        better = "| X2 | 非機能品質 | 資源 | 発送状況を全件、配列に持つ | 1 件ずつ読んで捨てる | 改善 | 前段 3 |"
        t = sub(rb.build(), X2_EVAL, X2_EVAL + "\n" + better)
        # 行を足しただけでは、件数が合わない（評価の行は、まとめられずに 1 行ずつ数えられる）
        self.assertOnly(t, "E196", "E198")
        t = rb.recount(t)
        self.assertIn("| 非機能品質 | 1 | 0 | 0 | 1 | 0 | 0 |", t)
        self.assertIn("評価結果は 5 件", t)
        self.assertOK(t)
        # 改善の行があっても、悪化の行（非 2）の対応要求は消えない
        self.assertOnly(rb.recount(sub(t, X2, X2.replace(FIX, NONE)), "修正必須"), "E158")

    # ---- B3: 数にできない非機能品質
    def test_b3_structural_change_confirmed_in_the_code(self):
        # コードで構造の差を確かめたもの（[コード確認]）は、問題として書ける
        self.assertOK(extra_eval(rb.build(), ASK_ROW % "非 4（Q2）", Q2))

    def test_b3_unconfirmed_risk_is_not_a_problem(self):
        # 確かめられないリスクを問題の表に書くと落ちる。問いかけだけなら通る
        risky = sub(rb.build(), "2 か所を直すことになる | `[コード確認]` |", "外部のサービスが遅いと、一覧が時間切れになるかもしれない | `[推測]` |")
        self.assertOnly(risky, "E134")
        q = Q2.replace("- 種類: 判断を求める", "- 種類: 追加調査を求める").replace("- 対応する問題・観点: X3", "- 対応する問題・観点: N3")
        t = sub(rb.build(), "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n" + q + "\n## 他の PR との順序")
        n3 = "| N3 | 問題なし | K1: `ShipmentOrderList.php:10-58` を全部読んだ | [コード確認] | — |"
        t = sub(t, n3, "| N3 | 未確認 | 外部のサービスの応答時間を確かめられない | — | Q2 |")
        self.assertOK(rb.recount(t))

    # ---- B2: 維持する振る舞いのために足した処理
    def test_b2_processing_needed_to_keep_a_behaviour(self):
        # 権限の確認を足してクエリが 1 本増えた。要る処理で、代替が無く、増大性も無い（非 5 = なし）
        t = sub(rb.build(), X4, X4 + "\n| X5 | `ShipmentOrderList.php:12-18` | 足した一覧にも権限の確認が入り、クエリが 1 本増えた | `[コード確認]` | 新規 | 今回 | 新設 | なし | 未判断 |")
        t = sub(t, X4_EVAL, X4_EVAL + "\n| X5 | 非機能品質 | 処理の時間 | 一覧 1 回でクエリ 2 本 | 3 本（権限の確認が 1 本） | 新規混入 | 非 5 |")
        t = sub(t, "- X4: 発送状況の取得を", "- X5: 既存の一覧 `OrderList.php:14-20` と同じ権限の確認。結果は絞り込みに使われる。\n- X4: 発送状況の取得を")
        self.assertOK(rb.recount(t))


def check_in_process(text):
    """検査を、プロセスを起こさずに呼ぶ（組み合わせを総当たりするテスト用）。出た番号の一覧を返す。"""
    return codes("\n".join(checker().check(text, rb.point_ids())))


AXIS_OF = {"欠": "欠陥", "検": "欠陥", "非": "非機能品質", "負": "技術的負債", "容": "解消容易性", "目": "目的・成果"}
ALL_RULES = (["前段 %d" % n for n in (2, 3, 4, 5)] + ["欠 %d" % n for n in (1, 2, 3)] + ["検 %d" % n for n in (1, 2, 3)]
             + ["非 %d" % n for n in (1, 2, 3, 4, 5)] + ["負 %d" % n for n in (1, 2, 3, 4)] + ["容 1", "容 2", "目 2", "目 3"])


def rule_fits(rule, axis, change):
    """基準（review_criteria.md §3）から書き下ろした、行と評価軸・変化の対応。検査の RULES は見ない。"""
    kind = rule.split()[0]
    if rule == "前段 2":      # 未判定の観察だけ。技術的負債とは書かない。変化は問わない（§3-1）
        return axis == "未判定"
    if axis == "未判定":      # 評価軸の欄の「未判定」は、前段 2 のほかには当てない（§3-1）
        return False
    if kind == "前段":        # 目的・成果の軸には当てない（§3-7）
        want = {"前段 3": ("改善", "解消"), "前段 4": ("維持",), "前段 5": ("判定不能",)}[rule]
        return axis != "目的・成果" and change in want
    if kind == "目":          # 変化は、維持・新規混入・悪化（§3-7）
        return axis == "目的・成果" and change in ("新規混入", "悪化", "維持")
    if rule == "負 3":        # 新しく作った負債（§3-5）
        return axis == "技術的負債" and change == "新規混入"
    return axis == AXIS_OF[kind] and change in ("新規混入", "悪化")   # 確かめられた新規混入・悪化（§3-1 の末尾）


class RulesMatrix(Base):
    """当てた基準の行と、評価軸の欄の値・変化の組み合わせ（23 行 × 6 つの値〈5 軸と未判定〉 × 6 変化）を総当たりで確かめる。"""

    def test_every_rule_axis_change(self):
        c = checker()
        self.assertEqual(sorted(ALL_RULES), sorted(c.RULES))
        base, n = rb.build(), 0
        for rule in ALL_RULES:
            cell = {"目 2": "目 2（欠 3）"}.get(rule, rule)
            for axis in c.AXES:
                for change in c.CHANGES:
                    row = "| X4 | %s | 分類 | 前 | 後 | %s | %s |" % (axis, change, cell)
                    got = "E157" in check_in_process(sub(base, X4_EVAL, row))
                    self.assertEqual(got, not rule_fits(rule, axis, change), (rule, axis, change))
                    n += 1
        self.assertEqual(n, 23 * 6 * 6)

    def test_unjudged_observation_is_written_apart_from_technical_debt(self):
        # 振る舞いが必要かどうか決められない間の構造の負担は、評価軸の欄を「未判定」にして書く。技術的負債の件数に入らない
        c = checker()
        base = rb.build()
        row = "| X4 | %s | 手動の運用 | 前 | 後 | 維持 | 前段 2（Q1） |"
        asked = sub(base, X4, X4.replace("| なし | 未判断 |", "| %s | 未判断 |" % ASK))
        asked = sub(asked, "- 対応する問題・観点: P1・P2・P4・P5、G1", "- 対応する問題・観点: P1・P2・P4・P5、G1、X4")
        ok = rb.recount(sub(asked, X4_EVAL, row % c.UNJUDGED))
        self.assertIn("| 未判定 | 0 | 0 | 1 | 0 | 0 | 0 |", ok)
        self.assertIn("| 技術的負債 | 1 | 0 | 0 | 0 | 0 | 0 |", ok)
        self.assertOK(ok)   # 未判定の行を持つ報告書が、丸ごと合格する
        # 未判定の行にも、問いかけの番号が要る
        self.assertIn("E167", check_in_process(sub(ok, "前段 2（Q1） |", "前段 2 |")))
        # 未判定の行に、前段 2 のほかの基準は当てられない
        self.assertIn("E157", check_in_process(sub(ok, "前段 2（Q1） |", "負 4 |")))
        # 同じ行を「技術的負債」と書けば、前段 2 は当てられない
        self.assertIn("E157", check_in_process(rb.recount(sub(asked, X4_EVAL, row % "技術的負債"))))
        # 件数の表の「未判定」の行は、未判定の評価があれば要る。0 件なら無くてよい
        line = "\n| 未判定 | 0 | 0 | 1 | 0 | 0 | 0 |"
        self.assertIn("E196", check_in_process(sub(ok, line, "")))
        self.assertNotIn("E196", check_in_process(sub(base, "\n| 未判定 | 0 | 0 | 0 | 0 | 0 | 0 |", "")))
        # 行があるなら、0 件でも列の数は雛形と同じでなければならない
        self.assertIn("E196", check_in_process(sub(base, "| 未判定 | 0 | 0 | 0 | 0 | 0 | 0 |", "| 未判定 | 0 |")))
        self.assertIn("E196", check_in_process(sub(base, "| 未判定 | 0 | 0 | 0 | 0 | 0 | 0 |", "| 未判定 | 0 | 0 | 1 | 0 | 0 | 0 |")))

    def test_request_of_every_rule(self):
        # 行ごとの対応要求（§3 の表から書き下ろす）。問題の対応要求が違えば E158
        want = {"前段 2": ASK, "前段 3": NONE, "前段 4": NONE, "前段 5": INV, "欠 1": FIX, "欠 2": FIX, "欠 3": DUE,
                "検 1": FIX, "検 2": DUE, "検 3": DUE, "非 1": FIX, "非 2": FIX, "非 3": ASK, "非 4": ASK, "非 5": NONE,
                "負 1": FIX, "負 2": DUE, "負 3": DUE, "負 4": REC, "容 1": ASK, "容 2": REC, "目 3": FIX}
        self.assertEqual(sorted(list(want) + ["目 2"]), sorted(ALL_RULES))
        base = rb.build()
        for rule, req in want.items():
            for written in [w for w, _ in rb.REQUEST_WORDS]:
                with self.subTest(rule=rule, written=written):
                    t = sub(sub(base, X4_EVAL, "| X4 | 欠陥 | 分類 | 前 | 後 | 悪化 | %s |" % rule), X4, X4.replace("| なし | 未判断 |", "| %s | 未判断 |" % written))
                    self.assertEqual("E158" in check_in_process(t), written != req)
        for sub_rule, req in (("欠 1", FIX), ("欠 2", FIX), ("欠 3", DUE)):
            for written in (FIX, DUE, NONE):
                t = sub(sub(base, X4_EVAL, "| X4 | 目的・成果 | G1 | 前 | 後 | 維持 | 目 2（%s） |" % sub_rule), X4, X4.replace("| なし | 未判断 |", "| %s | 未判断 |" % written))
                self.assertEqual("E158" in check_in_process(t), written != req, (sub_rule, written))

    def test_asking_rows_are_exactly_the_five(self):
        # 問いかけの番号が要るのは、判断を求める・追加調査を求める になる 5 行だけ
        base = rb.build()
        for rule in ALL_RULES:
            cell = {"目 2": "目 2（欠 3）"}.get(rule, rule)
            t = sub(base, X4_EVAL, "| X4 | 欠陥 | 分類 | 前 | 後 | 悪化 | %s |" % cell)
            self.assertEqual("E167" in check_in_process(t), rule in ("前段 2", "前段 5", "非 3", "非 4", "容 1"), rule)


class ReviewerFindings(Base):
    """code-reviewer（2026-11-30）が見つけた抜け道と、誤って落ちる書き方。"""

    # ---- G-1: 番号の形でない行で、検査を外せない
    def test_g1_problem_hidden_by_a_note_on_its_number(self):
        hidden = "| X1（重大） | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |"
        self.assertOnly(no_problem_report(problems=hidden), "E141")
        self.assertOnly(no_problem_report(goals="| G1 | 一覧に発送状況が出る | PR 本文 | 達成 | 根拠 1 |\n| G2: | 既存の一覧は変わらない | PR 本文 | 未達 | 根拠 1 |"), "E122")
        self.assertOnly(sub(rb.build(), "| F1 | 問題なし |", "| F1（再掲） | 問題なし |"), "E181", "E183")

    def test_g1_question_hidden_by_a_deeper_heading(self):
        rc, out = self.py(sub(rb.build(), "### Q1", "#### Q1"))
        self.assertEqual(rc, 1, out)
        self.assertIn("NG[E169]", out)
        self.assertIn("NG[E160]", out)

    def test_separator_row_with_a_single_dash(self):
        # 区切り行の線が 1 本でも、表として読む（番号の形でない行、とは出さない）
        for sep in ("|-|-|-|-|-|-|-|-|-|", "| - | - | - | - | - | - | - | - | - |", "|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|"):
            with self.subTest(sep=sep):
                self.assertOK(sub(rb.build(), "|---|------|------------|------|------|------|----------|---------|--------------|", sep))

    def test_table_of_facts_may_have_any_heading(self):
        ktab = "| 事実 | 内容 | 読んだ範囲 |\n|---|---|---|\n| K1 | 変更した処理の全体 | `a.php:1-9` |\n\n| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |"
        self.assertOK(sub(rb.build(), "| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |", ktab))

    def test_content_row_made_to_look_like_a_heading(self):
        # N-1: 中身の行の次に区切り行を置いて、見出しに見せても読み飛ばさない
        sep9 = "|---|---|---|---|---|---|---|---|---|"
        row = "| %s | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |"
        for first in ("X1（重大）", "#", "なし", "**X1**", "1"):
            with self.subTest(first=first):
                t = no_problem_report(problems="| なし | | | | | | | | |\n\n" + row % first + "\n" + sep9)
                self.assertOnly(t, "E141")
        phead = "| # | 場所 | 確認した事実 | 確度 | 対象 | 起源 | 変更の性質 | 対応要求 | オーナーの判断 |"
        self.assertOnly(sub(no_problem_report(), phead, row % "X1（重大）"), "E141")
        g2 = "| G1 | 一覧に発送状況が出る | PR 本文 | 達成 | 根拠 1 |\n\n| G2（未達） | 一覧が 1 秒以内に出る | Issue #1 | 未達 | — |\n|---|---|---|---|---|"
        self.assertOnly(no_problem_report(goals=g2), "E122")
        e = X3_EVAL + "\n\n" + (ASK_ROW % "非 4").replace("| X3 |", "| X3（続き） |") + "\n|---|---|---|---|---|---|---|"
        self.assertOnly(sub(rb.build(), X3_EVAL, e), "E159")

    def test_heading_rows_that_are_allowed(self):
        # 雛形の見出しを付けて表を 2 つに分ける、欄の間の空白を詰める、は通る
        phead = "| # | 場所 | 確認した事実 | 確度 | 対象 | 起源 | 変更の性質 | 対応要求 | オーナーの判断 |"
        psep = "|---|------|------------|------|------|------|----------|---------|--------------|"
        self.assertOK(sub(rb.build(), X1 + "\n", X1 + "\n\n" + phead + "\n" + psep + "\n"))
        self.assertOK(sub(rb.build(), phead, phead.replace(" | ", "|").replace("| ", "|").replace(" |", "|")))
        for changed in (phead.replace("| # |", "| 番号 |"), phead.replace("| オーナーの判断 |", "| 判断 |"),
                        phead.replace("| 対象 | 起源 |", "| 起源 | 対象 |")):
            with self.subTest(changed=changed):
                rc, out = self.py(sub(rb.build(), phead, changed))
                self.assertEqual(codes(out), ["E141"], out)
                self.assertIn("見出しの行が、雛形と違う", out)

    def test_edges_of_the_heading_rule(self):
        # N-2: 見出しの決め方の 2 つの条件と、E160 の式の枝
        row = "| X1（重大） | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |"
        psep = "|---|------|------------|------|------|------|----------|---------|--------------|"
        phead = "| # | 場所 | 確認した事実 | 確度 | 対象 | 起源 | 変更の性質 | 対応要求 | オーナーの判断 |"
        # 表の途中の行の次に区切り行（表の最初ではないので、見出しにしない）
        out = self.py(sub(rb.build(), X1 + "\n", X1 + "\n" + row + "\n" + psep + "\n"))[1]
        self.assertIn("NG[E141]", out)
        self.assertIn("1 列目が番号の形でない行がある", out)
        self.assertNotIn("見出しの行が、雛形と違う", out)
        f1 = "| F1 | 問題なし | K1: `ShipmentOrderList.php:10-58` を全部読んだ | [コード確認] | — |"
        out = self.py(sub(rb.build(), f1, f1 + "\n| F1（再掲） | 見ていない | — | — | — |\n|---|---|---|---|---|"))[1]
        self.assertIn("NG[E183]", out)
        # 区切り行の無い表の最初の行（次が区切り行でないので、見出しにしない）
        rc, out = self.py(sub(no_problem_report(), phead + "\n" + psep, row))
        self.assertIn("NG[E141]", out)
        self.assertIn("次の行を区切り行にする", out)
        # 区切り行で始まる表でも、例外にならない
        rc, out = self.py(sub(no_problem_report(), phead + "\n" + psep, psep + "\n" + psep))
        self.assertNotIn("Traceback", out)
        self.assertEqual(rc, 0, out)
        for head in ("###\tQ2", "   ### Q2"):
            with self.subTest(head=head):
                t = sub(rb.build(), "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n\n" + head + "\n\n- 判定保留の対象: はい\n\n## 他の PR との順序")
                self.assertIn("NG[E160]", self.py(t)[1])

    def test_first_row_without_a_separator_is_not_a_heading(self):
        # 検査記録の部でも、次が区切り行でない最初の行は、見出しにしない
        head = "| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |\n|------|------|----------------|------|--------------|"
        out = self.py(sub(rb.build(), head, "| F0（再掲） | 問題あり | 見ていない | [コード確認] | X1 |"))[1]
        self.assertIn("NG[E183]", out)
        # 区切り行が、最初の行の次ではなく、その後ろの行の次にあっても、最初の行は見出しにしない
        head, sep = head.split("\n")
        p1 = "| P1 | 未確認 | 書かれた目的が無い。推定だけ | — | Q1 |"
        out = self.py(sub(rb.build(), head + "\n" + sep + "\n" + p1, "| F0（再掲） | 問題あり | 見ていない | [コード確認] | X1 |\n" + p1 + "\n" + sep))[1]
        self.assertIn("NG[E183]", out)

    def test_row_that_looks_like_a_heading_is_not_skipped(self):
        hidden = "| # | `a.php:3` | 金額が 2 重に引かれる | `[確認済]` | 新規 | 今回 | 変更 | マージ前の修正を求める | 未判断 |"
        self.assertOnly(no_problem_report(problems=hidden), "E141")
        t = sub(rb.build(), X3_EVAL, X3_EVAL + "\n" + (ASK_ROW % "非 4").replace("| X3 |", "| 問題 |"))
        self.assertOnly(t, "E159")

    def test_only_one_of_two_sections_is_referenced(self):
        ch5 = "## 5. リリース影響\n\n### 5-1. リリースに関わる性質\n\n- なし\n\n### 5-2. 不可逆な操作の有無\n\n- 該当なし\n\n## 先行結論との比較\n"
        t = sub(sub(rb.build(), "## 先行結論との比較\n", ch5), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（5-1）")
        rc, out = self.py(t)
        self.assertEqual(codes(out), ["E210"], out)
        self.assertIn("根拠「5-2」は", out)
        self.assertNotIn("根拠「5-1」は", out)

    def test_points_list_that_is_not_utf8(self):
        path = os.path.join(self.tmp, "points_sjis.md")
        with open(path, "wb") as f:
            f.write(rb.read(rb.POINTS).encode("cp932", errors="replace"))
        rc, out = self.py(rb.build(), "--points", path)
        self.assertEqual(rc, 2, out)
        self.assertNotIn("Traceback", out)

    def test_g1_tables_that_are_allowed(self):
        # 「なし」だけの行と、検査記録の部に置いた確かめる事実（K…）の表は、違反にしない
        self.assertOK(no_problem_report())
        ktab = "| # | 確かめる事実 | 読んだ範囲 |\n|---|---|---|\n| K1 | 変更した処理の全体 | `a.php:1-9` |\n\n| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |"
        self.assertOK(sub(rb.build(), "| 観点 | 結果 | 理由・読んだ範囲 | 確度 | 問題・問いかけ |", ktab))

    # ---- G-2・S-2: 根拠への参照の読み取り
    def test_g2_references_to_the_evidence_part(self):
        for ref in ("根拠 4 章", "根拠の 4 章", "根拠 2-B", "根拠の 2-B", "V1 は 4 章", "詳細は 2-B", "K1 4 章", "詳細: 4 章", "K19: 4 章",
                    "`4 章`", "`2-B`", "。4 章", "：4 章"):
            with self.subTest(ref=ref):
                self.assertOnly(sub(rb.build(), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（%s）" % ref), "E212")
        # 表のセルの頭に書いた参照も読む
        self.assertOnly(sub(rb.build(), "| 問題なし | K1: `ShipmentOrderList.php:10-58` を全部読んだ |", "| 問題なし | 4 章の実測のとおり |"), "E212")

    def test_s2_words_that_are_not_references(self):
        for text in ("根拠 2 件を確かめた", "ブランチ `fix/2-C`", "ケース 1-A と同じ", "下書きの第 3 章", "PR #2-B ではない",
                     "仕様（`docs/shipping_spec.md`）4 章", "`docs/shipping_spec.md` 4 章", "docs/shipping_spec.md:4 章", "spec 4 章",
                     "仕様 (docs/shipping_spec.md) 4 章", "README 4 章", "SPEC 4 章"):
            with self.subTest(text=text):
                self.assertOK(sub(rb.build(), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（%s）" % text))
        # 問題が無く、2-A の無い報告書でも同じ（# の除外を、2-A がある報告書で確かめたことにしない）
        self.assertOK(sub(no_problem_report(), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（PR #2-A ではない。`a.php:2-A` でもない）"))

    def test_s2_reference_inside_a_quote_is_not_read(self):
        quote = "## 変わるもの\n\n> 行は「目的に対して変わるもの」の単位。操作単位の対比は 4 章。\n"
        self.assertOK(sub(rb.build(), "## 変わるもの\n", quote))
        # 引用の中の語は、根拠の章を参照したことにもならない
        t = sub(sub(rb.build(), "## 変わるもの\n", quote), "## 先行結論との比較\n", "## 4. テストが確かめていること\n\n- テストは無い\n\n## 先行結論との比較\n")
        self.assertOnly(t, "E210")

    def test_outside_words_do_not_count_as_a_reference_to_the_evidence(self):
        # 根拠に 3 章があり、本体には外の文書の「3 章」しか無い。根拠の 1 章があり、本体には数え方の「根拠 2 件」しか無い
        ch3 = "## 3. 業務のルールとの照合\n\n- `knowledge/domain/a.md` と照合した\n\n## 先行結論との比較\n"
        t = sub(sub(rb.build(), "## 先行結論との比較\n", ch3), "- 目的の出所: なし", "- 目的の出所: 仕様書の 3 章")
        self.assertOnly(t, "E210")
        self.assertOK(sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（3 章）"))
        ch1 = "## 1. 改修前後の対比\n\n根拠 1:\n- `a.php:1-9` を読んだ\n\n## 先行結論との比較\n"
        t = sub(sub(rb.build(), "## 先行結論との比較\n", ch1), "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（根拠 2 件を確かめた）")
        self.assertOnly(t, "E210")
        self.assertOK(sub(t, "根拠 2 件を確かめた", "根拠 1"))

    def test_section_ending_with_a_digit_is_found_by_its_name(self):
        ch5 = "## 5. リリース影響\n\n### 5-2. 不可逆な操作の有無\n\n- 該当なし\n\n## 先行結論との比較\n"
        t = sub(rb.build(), "## 先行結論との比較\n", ch5)
        self.assertOK(sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（5-2）"))
        rc, out = self.py(sub(t, "- 注文の一覧の応答時間", "- 注文の一覧の応答時間（`a.php:5-2`）"))
        self.assertEqual(codes(out), ["E210"], out)

    def test_s2_body_starting_with_a_number_sign(self):
        self.assertOK(sub(rb.build(), KNOWLEDGE, "## 8. knowledge/影響判定\n\n#9998 で扱う。\n"))

    def test_evidence_chapter_two_needs_a_reference_when_there_are_no_problems(self):
        # 2 章と 2-A の参照の免除は、問題があるときだけ
        t = no_problem_report(evidence="## 1. 改修前後の対比\n\n根拠 1:\n- `a.php:1-9` が、発送状況の列を返す\n\n## 2. 問題の詳細\n\n### 2-A. 問題\n\n- なし\n\n")
        rc, out = self.py(t)
        self.assertEqual(codes(out), ["E210"], out)
        self.assertEqual(out.count("NG[E210]"), 2, out)

    # ---- G-3: 条件の意味を変える書き換えで落ちるテスト
    def test_strongest_request_is_not_the_first_row(self):
        weak = "| X3 | 解消容易性 | 変更の局所性 | 条件は 1 か所 | 条件を変えると 2 か所に波及する | 悪化 | 容 2 |"
        first = rb.recount(sub(rb.build(), X3_EVAL, weak + "\n" + X3_EVAL))
        self.assertOK(first)
        self.assertOnly(rb.recount(sub(first, X3, X3.replace(FIX, REC)), "修正必須"), "E158")

    def test_investigation_row_needs_a_question(self):
        row = "| X3 | 欠陥 | 機能 | base で確かめられない | 絞り込みの結果が 0 件になる | 判定不能 | 前段 5 |"
        self.assertOnly(extra_eval(rb.build(), row), "E167")
        self.assertOK(extra_eval(rb.build(), row.replace("前段 5", "前段 5（Q2）"), Q2.replace("- 種類: 判断を求める", "- 種類: 追加調査を求める")))

    def test_question_on_the_problem_does_not_replace_the_number_on_the_row(self):
        # 問題に結ばれた問いかけがあっても、当てた基準の欄に番号が無ければ違反
        t = rb.request(rb.build(), "X4", ASK, "容 1", change="悪化")
        t = sub(t, "- オーナーの判断: 未判断\n\n## 他の PR との順序", "- オーナーの判断: 未判断\n" + Q2.replace("X3", "X4") + "\n## 他の PR との順序")
        self.assertOnly(rb.recount(t), "E167")
        self.assertOK(rb.recount(sub(t, "| 悪化 | 容 1 |", "| 悪化 | 容 1（Q2） |")))

    # ---- S-4・S-5
    def test_file_that_is_not_utf8(self):
        path = os.path.join(self.tmp, "sjis.md")
        with open(path, "wb") as f:
            f.write(rb.build().encode("cp932", errors="replace"))
        rc, out = run([sys.executable, rb.CHECK_PY, path])
        self.assertEqual(rc, 2, out)
        self.assertNotIn("Traceback", out)
        self.assertIn("UTF-8 として読めない", out)


class WritingStyles(Base):
    """正しい報告書が、書き方の揺れで落ちないこと。"""

    def test_none_is_a_valid_before_state(self):
        self.assertOK(sub(rb.build(), "| 発送状況の取得は無い |", "| なし |"))

    def test_question_item_may_continue_on_the_next_lines(self):
        t = sub(rb.build(), "5. 選択肢と、選んだ場合に起きること: (a) そのとおり", "5. 選択肢と、選んだ場合に起きること:\n   - (a) そのとおり")
        self.assertOK(t)

    def test_goal_item_may_continue_on_the_next_lines(self):
        t = sub(rb.build(), "- 維持する振る舞い・制約: 書かれていない", "- 維持する振る舞い・制約:\n  - 既存の一覧の並び順\n  - 権限の確認")
        self.assertOK(t)

    def test_goal_item_followed_by_the_table_is_missing(self):
        # 項目が空のとき、すぐ後の表を、項目の続きとして読まない
        rc, out = self.py(sub(rb.build(), "- 維持する振る舞い・制約: 書かれていない", "- 維持する振る舞い・制約:"))
        self.assertEqual(codes(out), ["E126"], out)

    def test_question_item_with_only_a_dash_is_missing(self):
        t = sub(rb.build(), "6. 推奨と理由: (a)。差分に他の振る舞いの変更が無い。", "6. 推奨と理由: —")
        rc, out = self.py(t)
        self.assertEqual(rc, 1, out)
        self.assertIn("NG[E164]", out)
        rc, out = self.py(sub(rb.build(), "- 答えが届くまでの扱い: 推定のとおりに仮で進める", "- 答えが届くまでの扱い: —"))
        self.assertIn("NG[E165]", out)

    def test_verdict_like_line_in_the_evidence_part(self):
        self.assertOK(sub(rb.build(), "## 先行結論との比較\n", "## 先行結論との比較\n\n判定: 前回は承認だった\n"))

    def test_guess_label_inside_the_fact_text(self):
        self.assertOK(sub(rb.build(), "発送状況の取得を 1 つのクラスに分けた |", "発送状況の取得を 1 つのクラスに分けた（作者の説明は [推測] だった） |"))

    def test_range_of_numbers(self):
        self.assertOK(sub(rb.build(), R6_ROW, R6_ROW.replace("| X2 |", "| X1〜X3 |")))
        rc, out = self.py(sub(rb.build(), R6_ROW, R6_ROW.replace("| X2 |", "| X3〜X6 |")))
        self.assertIn("NG[E174]", out)

    def test_count_must_be_plain_digits(self):
        rc, out = self.py(sub(rb.build(), "| 判断を求める | 0 |", "| 判断を求める | ⁰ |"))
        self.assertEqual(rc, 1, out)
        self.assertIn("NG[E195]", out)
        self.assertNotIn("Traceback", out)

    def test_rule_name_without_a_space_and_with_a_note(self):
        self.assertOK(sub(rb.build(), "| 新規混入 | 検 3 |", "| 新規混入 | 検3。守る振る舞いは一覧の表示 |"))

    def test_release_state_with_a_note_in_parentheses(self):
        t = set_release(no_fix_requests(rb.build()), "充足")
        self.assertOK(verdict(sub(t, "- リリース条件: 充足", "- リリース条件: 充足（#9998 はマージ済み）"), "条件付き承認"))


class Routing(Base):
    """入口（check_review_record.sh）の振り分け。"""

    def test_report_with_indented_fence_reaches_the_new_check(self):
        t = sub(rb.build(), "## オーナーに求める判断\n", "## オーナーに求める判断\n\n  ```\n  例\n```\n")
        rc, out = self.sh(t)
        self.assertIn("全観点", out, out)

    def test_legacy_report_quoting_the_heading_in_a_fence_is_asked_to_rewrite(self):
        for fence in ("~~~", "  ```"):
            with self.subTest(fence=fence):
                t = sub(rb.LEGACY, "# 根拠\n", "%s\n# 検査記録\n%s\n\n# 根拠\n" % (fence, fence.strip()))
                rc, out = run(["sh", rb.CHECK_SH, self.write(t)])
                self.assertEqual(rc, 1, out)
                self.assertIn("新しいファイルに書き直す", out)


def cell(text, start, index):
    """start で始まる表の行の、index 番目のセルを「 / 」で分けて返す。"""
    line = next(l for l in text.split("\n") if l.startswith(start))
    return [x.strip() for x in [c.strip() for c in line.strip().strip("|").split("|")][index].split(" / ")]


def column(text, heading, index, stop="\n\n"):
    """heading の後の最初の表の、index 番目の列を返す（見出し行と区切り行を除く）。"""
    block = text.split(heading, 1)[1]
    block = block[block.index("\n|"):].lstrip("\n").split(stop)[0]
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in block.split("\n") if l.startswith("|")]
    return [r[index] for r in rows[2:]]


class WordsAreTheSame(unittest.TestCase):
    """文書に語を足す・消す・並べ替えると、スクリプトの語と合わなくなって落ちること。"""

    @classmethod
    def setUpClass(cls):
        cls.c = checker()
        cls.tpl = rb.template_body()
        cls.criteria = rb.read(os.path.join(rb.REFERENCE, "review_criteria.md"))
        cls.policy = rb.read(os.path.join(rb.REFERENCE, "review_policy.md"))

    def test_template_rows(self):
        c, t = self.c, self.tpl
        self.assertEqual(cell(t, "| なし / X1 | 欠陥", 1), c.AXES)
        self.assertEqual(cell(t, "| なし / X1 | 欠陥", 5), c.CHANGES)
        self.assertEqual(cell(t, "| なし / X1 | `ファイル:行`", 4), c.TARGETS)
        self.assertEqual(cell(t, "| なし / X1 | `ファイル:行`", 5), c.ORIGINS)
        self.assertEqual(cell(t, "| なし / X1 | `ファイル:行`", 6), c.NATURES)
        self.assertEqual(cell(t, "| なし / X1 | `ファイル:行`", 7), c.REQUEST_NAMES)
        self.assertEqual(cell(t, "| G1 |", 3), c.GOALS)
        self.assertEqual(cell(t, "| P1 |", 1), c.RESULTS)
        self.assertEqual(column(t, "## 件数", 0), c.REQUEST_NAMES)
        self.assertEqual(column(t, "| なし | N |", 0), c.AXES)

    def test_criteria_and_policy_tables(self):
        c = self.c
        self.assertEqual(column(self.criteria, "## 1. 対応要求", 0), c.REQUEST_NAMES)
        self.assertEqual(column(self.criteria, "## 5. PR 単位の判定", 1), c.VERDICTS)
        self.assertEqual(column(self.criteria, "### 4-1. 書き方", 1), c.Q_ITEMS)
        self.assertIn("種類は 3 つ。" + "／".join(c.Q_KINDS) + "。", self.criteria)
        self.assertIn("値は、" + "／".join(c.OWNER) + "。", self.criteria)
        self.assertEqual(column(self.policy, "比べた結果を「変化」として", 0), c.CHANGES)
        self.assertIn("達成／部分達成／未達／判定不能", self.policy)
        self.assertEqual(["達成", "部分達成", "未達", "判定不能"], c.GOALS)


if __name__ == "__main__":
    unittest.main()
