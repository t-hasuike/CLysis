#!/usr/bin/env python3
"""レビュー報告書（4 部構成）が、雛形の記入ルール 4 のとおりに書かれているかを検査する。

  check_review_record.py <報告書> [--points <review_points.md>]
  check_review_record.py --detect <報告書>    4 部構成（「# 検査記録」の部がある）なら終了コード 0、違えば 1

check_review_record.sh が、「# 検査記録」の部がある報告書に対して呼ぶ。
スクリプトか、観点の一覧（reference/review_points.md）か、基準（reference/review_criteria.md）か、雛形を変えたら、
スキルのディレクトリで `python3 -m unittest discover -s tests` を流す（CI でも PR と main への push のたびに走る）。
違反は「NG[番号]: 内容」の形で出す。番号は、テストがどの検査を確かめたかを突き合わせるためのもの。
確かめるのは、報告書の形と、欄どうしの整合である。当てた基準の選び方と、事実の正しさは確かめない。
終了コード: 0 = 合格 / 1 = 違反あり / 2 = 使い方の誤り、または観点の一覧か報告書を読めない
"""
import os
import re
import sys

PARTS = ["サマリー", "評価結果", "検査記録", "根拠"]
SECTIONS = {
    "サマリー": ["目的・成果", "件数", "オーナーに求める判断"],
    "評価結果": ["変わるもの", "問題", "評価", "問いかけ", "他の PR との順序",
                 "リリース時に見るもの", "見た head とその後のコミット"],
}
VERDICTS = ["修正必須", "判定保留", "リリース保留", "条件付き承認", "承認"]
# 対応要求: 報告書に書く語 → 判定の行での短い呼び名。並びは、強い順（review_criteria.md §1 の表の順）
REQUESTS = [
    ("マージ前の修正を求める", "マージ前の修正"),
    ("期限を切った対応を求める", "期限つきの対応"),
    ("判断を求める", "判断"),
    ("追加調査を求める", "追加調査"),
    ("修正を推奨する", "推奨"),
    ("なし", "なし"),
]
REQUEST_NAMES = [r[0] for r in REQUESTS]
TARGETS = ["新規", "既存"]
ORIGINS = ["既存", "今回"]
NATURES = ["新設", "変更", "複製", "利用の追加", "削除", "触れていない"]
CONFIRMED = ["[確認済]", "[コード確認]"]
UNCONFIRMED = ["[推測]", "[未確認]"]
OWNER = ["未判断", "対応する", "許容する", "別に追う", "棄却"]
# 「未判定」は評価軸ではない。振る舞いが必要かどうか決められない間の、構造の負担の観察を書くときの、評価軸の欄の値（前段 2）
UNJUDGED = "未判定"
AXES = ["欠陥", "非機能品質", "技術的負債", "解消容易性", "目的・成果", UNJUDGED]
CHANGES = ["新規混入", "悪化", "維持", "改善", "解消", "判定不能"]
GOALS = ["達成", "部分達成", "未達", "判定不能"]
RESULTS = ["問題あり", "改善あり", "問題なし", "対象外", "未確認"]
Q_KINDS = ["目的の確認", "追加調査を求める", "判断を求める"]
Q_ITEMS = ["決めてほしいこと", "分かっていること", "分かっていないことと、その理由",
           "レビュー担当の推定", "選択肢と、選んだ場合に起きること", "推奨と理由",
           "尋ねる相手と、確かめ方"]
GOAL_ITEMS = ["推定した目的", "書かれた目的と背景", "目的の出所", "維持する振る舞い・制約"]
RELEASE_STATES = ["該当なし", "充足", "未充足", "未確認"]
# 根拠の部に、参照によらず常に書く章（見出しの始まり）
ALWAYS_CHAPTERS = ["0. ", "先行結論との比較", "8. ", "付録"]
# 表の列の数（雛形と同じ）
COLUMNS = {"目的・成果": 5, "変わるもの": 4, "問題": 9, "評価": 7, "検査記録": 5}
# 見出しの行（雛形と同じ）。検査記録の部は、確かめる事実（K…）の表も置けるので、見出しの字を問わない
HEADS = {
    "目的・成果": ["#", "期待する成果", "出所", "評価", "根拠"],
    "問題": ["#", "場所", "確認した事実", "確度", "対象", "起源", "変更の性質", "対応要求", "オーナーの判断"],
    "評価": ["問題", "評価軸", "分類", "As-Is", "To-Be", "変化", "当てた基準"],
}

# review_criteria.md §3 の行のうち、評価の表に書けるもの: 行の名前 → (評価軸, 変化, 対応要求)
_FIX, _DUE, _ASK, _INV, _REC, _NONE = REQUEST_NAMES
_NEW = ("新規混入", "悪化")
_NOT_GOAL = ("欠陥", "非機能品質", "技術的負債", "解消容易性")
_GOAL_CHANGES = ("新規混入", "悪化", "維持")
RULES = {
    "前段 2": ((UNJUDGED,), tuple(CHANGES), _ASK),
    "前段 3": (_NOT_GOAL, ("改善", "解消"), _NONE),
    "前段 4": (_NOT_GOAL, ("維持",), _NONE),
    "前段 5": (_NOT_GOAL, ("判定不能",), _INV),
    "欠 1": (("欠陥",), _NEW, _FIX),
    "欠 2": (("欠陥",), _NEW, _FIX),
    "欠 3": (("欠陥",), _NEW, _DUE),
    "検 1": (("欠陥",), _NEW, _FIX),
    "検 2": (("欠陥",), _NEW, _DUE),
    "検 3": (("欠陥",), _NEW, _DUE),
    "非 1": (("非機能品質",), _NEW, _FIX),
    "非 2": (("非機能品質",), _NEW, _FIX),
    "非 3": (("非機能品質",), _NEW, _ASK),
    "非 4": (("非機能品質",), _NEW, _ASK),
    "非 5": (("非機能品質",), _NEW, _NONE),
    "負 1": (("技術的負債",), _NEW, _FIX),
    "負 2": (("技術的負債",), _NEW, _DUE),
    "負 3": (("技術的負債",), ("新規混入",), _DUE),
    "負 4": (("技術的負債",), _NEW, _REC),
    "容 1": (("解消容易性",), _NEW, _ASK),
    "容 2": (("解消容易性",), _NEW, _REC),
    "目 2": (("目的・成果",), _GOAL_CHANGES, None),   # 対応要求は、添えた「欠 N」の行で決まる
    "目 3": (("目的・成果",), _GOAL_CHANGES, _FIX),
}
# §3 にあるが、問題を起こさないので、評価の表には出ない行
RULES_WITHOUT_PROBLEM = ["前段 1", "目 1", "目 4"]
GOAL_SUB_RULES = ["欠 1", "欠 2", "欠 3"]
ASKING = (_ASK, _INV)

VERDICT_RE = re.compile(
    r"^判定: (?P<v>\S+?)（問題 (?P<n>\d+): マージ前の修正 (?P<r0>\d+) / 期限つきの対応 (?P<r1>\d+) / "
    r"判断 (?P<r2>\d+) / 追加調査 (?P<r3>\d+) / 推奨 (?P<r4>\d+) / なし (?P<r5>\d+)。"
    r"問いかけ (?P<q>\d+)、うち判定保留の対象 (?P<h>\d+)。"
    r"目的・成果: 達成 (?P<g0>\d+) / 部分達成 (?P<g1>\d+) / 未達 (?P<g2>\d+) / 判定不能 (?P<g3>\d+)）。理由: \S")
REF_RE = re.compile(r"(?<![A-Za-z0-9])([XQ]\d+)(?![0-9])")
RULE_RE = re.compile(r"(?<![一-龥])(前段|欠|検|非|負|容|目)\s*([0-9]+)")
RELEASE_RE = re.compile(r"^(%s)(（.*）)?$" % "|".join(sorted(RELEASE_STATES, key=len, reverse=True)))
# 本体から根拠への参照。「根拠 5-1」「根拠 1 章」と、数え方（「根拠 2 件」）は、「根拠 N」として読まない
EVIDENCE_NUM_RE = re.compile(r"根拠 ([0-9]+)(?![0-9-]| ?章| ?(?:件|つ|個|本|点|か所|箇所|行|回|種類|通り))")
# 外の文書を指すものとして読まない書き方: 直前（空白 1 つを挟んでもよい）が漢字・カタカナ・「の」・英字・）・) のもの
# （「仕様書の 3 章」「第 3 章」「案 1-A」「ケース 1-A」）、: の直後に空白なしで続くもの（「docs/spec.md:2 章」）、
# ` の後ろに空白を挟むもの（「`docs/spec.md` 2 章」）。「詳細: 4 章」と「`4 章`」は、根拠への参照として読む。
# 直前が「根拠」「根拠の」のものは読む
_OUTSIDE = (r"(?:(?<=根拠)|(?<=根拠 )|(?<=根拠の)|(?<=根拠の )"
            r"|(?<![一-龥ァ-ヶーのA-Za-z）):])(?<![一-龥ァ-ヶーのA-Za-z）)`] ))")
CHAPTER_REF_RE = re.compile(_OUTSIDE + r"(?<![0-9-])([1-5]) ?章")
# 英字で終わる節（2-A など）だけを読む。数字で終わる節（5-1 など）は、行の範囲や回数の書き方と見分けられないので読まない
SECTION_REF_RE = re.compile(_OUTSIDE + r"(?<![0-9A-Za-z§.:#/_-])([1-5])-([A-C])(?![0-9A-Za-z])")
DASHES = {"", "—", "-", "–", "―", "ー"}
FENCED = "　（コード）"


class PointsError(Exception):
    pass


def strip_fences(text, filler=""):
    """コードフェンス（``` と ~~~。字下げしたものを含む）の中を filler にし、行末の空白と CR を落とす。"""
    out, fence = [], None
    for raw in text.split("\n"):
        line = raw.rstrip()
        head = line.lstrip()
        mark = head[:3]
        if mark in ("```", "~~~") and (fence is None or fence == mark):
            fence = None if fence else mark
            out.append(filler)
        else:
            out.append(filler if fence else line)
    return out


def split_by(lines, prefix):
    """見出し（prefix）ごとに [(名前, 行の一覧)] を返す。最初の見出しより前は捨てる。"""
    blocks, name, buf = [], None, []
    for line in lines:
        if line.startswith(prefix):
            if name is not None:
                blocks.append((name, buf))
            name, buf = line[len(prefix):].strip(), []
        elif name is not None:
            buf.append(line)
    if name is not None:
        blocks.append((name, buf))
    return blocks


def cells_of(line):
    """表の 1 行をセルに分ける。セルの中の `\\|` は区切りにしない。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


class Row(list):
    """表の 1 行（セルの一覧）。head は、見出しの行（表の最初の行で、次が区切り行のもの）の印。"""
    head = False


def table_rows(lines):
    """Markdown の表の行を、セルの一覧にして返す。区切り行（|---|。線は 1 本から）は除く。見出しの行に head の印を付ける。"""
    rows, first = [], None
    for line in lines:
        if not line.strip().startswith("|"):
            first = None
            continue
        cells = Row(cells_of(line))
        if any(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells if c != ""):
            if first is not None and first is not False and rows and first is rows[-1]:
                first.head = True
            first = False
            continue
        if first is None:
            first = cells
        rows.append(cells)
    return rows


def item_text(block, head):
    """箇条書きの 1 項目の中身。見出しの行の残りと、次の項目・見出し・表までの続きの行をつなげて返す。無ければ空。"""
    out, taking = [], False
    for line in block:
        m = re.match(r"^%s(.*)$" % head, line)
        if m:
            out, taking = [m.group(1).strip()], True
        elif taking:
            if re.match(r"^(\d+\. |- |#|\|)", line):
                break
            out.append(line.strip())
    return " ".join(x for x in out if x)


def blank(cell):
    """空か、線だけ。「なし」は中身として認める（変更の前が無い、など）。"""
    return cell.strip() in DASHES


def no_reason(cell):
    """検査記録の理由・読んだ範囲の欄など。空・線・「なし」は、書かれていないものとして扱う。"""
    return cell.strip() in DASHES or cell.strip() == "なし"


def starts_with_none(cell):
    """空・線か、「なし」で始まる（「なし。」「なし（…）」）。条件が書かれていないものとして扱う欄に使う。"""
    return cell.strip() in DASHES or cell.strip().startswith("なし")


def refs_in(cell):
    """X…・Q… の番号を読む。「X3〜X5」のような範囲は、間の番号も含める。"""
    found = set(REF_RE.findall(cell))
    for m in re.finditer(r"([XQ])(\d+)\s*[〜~～-]\s*\1?(\d+)", cell):
        lo, hi = int(m.group(2)), int(m.group(3))
        if lo <= hi <= lo + 200:
            found.update("%s%d" % (m.group(1), n) for n in range(lo, hi + 1))
    return found


def is_count(cell):
    return re.fullmatch(r"[0-9]+", cell) is not None


def has_any(cell, words):
    return any(w in cell for w in words)


def starts_any(cell, words):
    return any(cell.startswith(w) for w in words)


def has_body(block):
    """見出し・引用（>）・区切りの線のほかに、中身の行があるか。"""
    return any(l.strip() and not re.match(r"#{1,6} ", l) and not l.lstrip().startswith(">")
               and not re.fullmatch(r"[-—–―ー*_ ]+", l.strip()) for l in block)


def rule_of(cell):
    """評価の表の「当てた基準」から、(行の名前, 対応要求, 誤りの説明) を返す。読めなければ、行の名前と対応要求は None。"""
    names = ["%s %s" % m for m in RULE_RE.findall(cell)]
    if not names:
        return None, None, "review_criteria.md §3 の行の名前が無い"
    name = names[0]
    if name in RULES_WITHOUT_PROBLEM:
        return None, None, "%s は問題を起こさない行で、評価の表には書けない" % name
    if name not in RULES:
        return None, None, "review_criteria.md §3 に無い行の名前: %s" % name
    if name == "目 2":
        if len(names) != 2 or names[1] not in GOAL_SUB_RULES:
            return None, None, "目 2 は、対応要求を決めた行を添えて「目 2（欠 N）」と書く"
        return name, RULES[names[1]][2], None
    if len(names) != 1:
        return None, None, "行の名前が 2 つ以上ある（1 つの評価の行に 1 つ）: %s" % "・".join(names)
    return name, RULES[name][2], None


def point_ids(points_path):
    """review_points.md の「## 評価の問い」の表から、観点の ID を出てくる順に返す。

    ID の形（英大文字 1 字 + 数字）から外れた行があれば、黙って落とさずに PointsError にする。
    """
    with open(points_path, encoding="utf-8") as f:
        lines = strip_fences(f.read())
    section = dict(split_by(lines, "## ")).get("評価の問い")
    if section is None:
        raise PointsError("「## 評価の問い」の節が無い")
    ids = []
    for cells in table_rows(section):
        first = cells[0]
        if first == "#":
            continue
        if not re.fullmatch(r"[A-Z]\d+", first):
            raise PointsError("観点の ID の形が読めない行がある: %s" % first)
        if first in ids:
            raise PointsError("観点の ID が重複している: %s" % first)
        ids.append(first)
    if not ids:
        raise PointsError("観点の行が 1 つも無い")
    return ids


def check(text, expected_points):
    errors = []

    def ng(code, msg):
        errors.append("NG[%s]: %s" % (code, msg))

    def columns(code, label, name, row):
        """列の数が雛形と同じなら True。違えば違反を出して False。"""
        want = COLUMNS[label]
        if len(row) == want:
            return True
        ng(code, "%s %s: 列の数が違う（%d 列のはずが %d 列。セルの中の | は \\| と書く）" % (label, name, want, len(row)))
        return False

    def numbered(code, label, rows, pattern):
        """表の行のうち、1 列目が番号の形のものを返す。

        見出しの行と「なし」だけの行のほかに、番号の形でない行があれば違反にする（黙って読み飛ばさない）。
        """
        out = []
        for r in rows:
            if re.fullmatch(pattern, r[0]):
                out.append(r)
            elif r.head and label in HEADS and list(r) != HEADS[label]:
                ng(code, "%s: 見出しの行が、雛形と違う（見出しの行は書き換えない。中身の行の次に区切り行を置かない）: %s" % (label, r[0] or "空"))
            elif not r.head and not (r[0] == "なし" and all(blank(x) for x in r[1:])):
                ng(code, "%s: 1 列目が番号の形でない行がある（番号に添え書きをしない。見出しの行は、次の行を区切り行にする）: %s" % (label, r[0] or "空"))
        return out

    lines = strip_fences(text)

    # ---- 判定の行（1 つだけ。サマリーより前）
    evidence_at = next((i for i, l in enumerate(lines) if l == "# 根拠"), len(lines))
    verdict_lines = [(i, l) for i, l in enumerate(lines[:evidence_at]) if l.startswith("判定:")]
    summary_at = next((i for i, l in enumerate(lines) if l == "# サマリー"), None)
    m, verdict = None, None
    if len(verdict_lines) > 1:
        ng("E103", "判定の行が %d つある（1 つにする）" % len(verdict_lines))
    if not verdict_lines:
        ng("E101", "判定の行が無い（判定: <判定>（問題 N: マージ前の修正 N / … ）。理由: …）")
    else:
        at, line = verdict_lines[0]
        m = VERDICT_RE.match(line)
        if not m:
            ng("E101", "判定の行が、雛形の形でない（判定: <判定>（問題 N: マージ前の修正 N / … ）。理由: …）")
        else:
            verdict = m.group("v")
            if verdict not in VERDICTS:
                ng("E102", "判定が決められた語でない: %s" % verdict)
        if summary_at is not None and at > summary_at:
            ng("E104", "判定の行が、サマリーより後にある（メタ行の直後に置く）")

    # ---- 部と節
    parts = split_by(lines, "# ")
    body_parts = [n for n, _ in parts if n in PARTS]
    if body_parts != PARTS:
        ng("E110", "部（# 見出し）が規定と違う。期待: %s / 実際: %s" % (" → ".join(PARTS), " → ".join(body_parts) or "なし"))
    part = {}
    for n, b in parts:
        if n in PARTS and n not in part:
            part[n] = b
    sec = {}
    for pname, expected in SECTIONS.items():
        blocks = split_by(part.get(pname, []), "## ")
        actual = [n for n, _ in blocks]
        if actual != expected:
            ng("E111", "「%s」の節（## 見出し）が規定と違う。期待: %s / 実際: %s"
               % (pname, "・".join(expected), "・".join(actual) or "なし"))
        for n, b in blocks:
            sec.setdefault((pname, n), b)

    # ---- 目的・成果
    goal_block = sec.get(("サマリー", "目的・成果"), [])
    for label in GOAL_ITEMS:
        if blank(item_text(goal_block, r"- %s[^:]*:" % re.escape(label))):
            ng("E126", "目的・成果: 「%s」が書かれていない（無ければ、無いことと理由を書く）" % label)
    goals = numbered("E122", "目的・成果", table_rows(goal_block), r"G\d+")
    for gid in sorted(set(r[0] for r in goals)):
        if [r[0] for r in goals].count(gid) > 1:
            ng("E127", "目的・成果 %s: 番号が重複している" % gid)
    goal_count = dict.fromkeys(GOALS, 0)
    goal_questions = []   # (G…, 根拠の欄)。評価が判定不能の行
    for r in goals:
        if not columns("E123", "目的・成果", r[0], r):
            continue
        gid, outcome, source, val, basis = r
        for label, cell in (("期待する成果", outcome), ("出所", source), ("根拠", basis)):
            if blank(cell):
                ng("E124", "目的・成果 %s: %s が無い（確かめられないときは、理由と問いかけの番号を書く）" % (gid, label))
        if val not in GOALS:
            ng("E120", "目的・成果 %s: 評価が決められた語でない: %s" % (gid, val or "空"))
        else:
            goal_count[val] += 1
            if val == "判定不能":
                goal_questions.append((gid, basis))
    if not goals:
        ng("E121", "目的・成果の表に、期待する成果（G1…）が 1 行も無い")

    # ---- 変わるもの
    for r in table_rows(sec.get(("評価結果", "変わるもの"), [])):
        columns("E113", "変わるもの", r[0] or "（空の行）", r)

    # ---- 問題
    problems = {}
    for r in numbered("E141", "問題", table_rows(sec.get(("評価結果", "問題"), [])), r"X\d+"):
        pid = r[0]
        if pid in problems:
            ng("E130", "問題 %s: 番号が重複している" % pid)
            continue
        if not columns("E131", "問題", pid, r):
            continue
        place, fact, conf, target, origin, nature, req, owner = r[1:9]
        problems[pid] = req
        if blank(place):
            ng("E132", "問題 %s: 場所が無い" % pid)
        if blank(fact):
            ng("E133", "問題 %s: 確認した事実が無い" % pid)
        if has_any(conf, UNCONFIRMED):
            ng("E134", "問題 %s: 確度が [推測] か [未確認]。問題にせず、問いかけに書く" % pid)
        elif not has_any(conf, CONFIRMED):
            ng("E135", "問題 %s: 確度が無い（[確認済] か [コード確認]）" % pid)
        if target not in TARGETS:
            ng("E136", "問題 %s: 対象が決められた語でない: %s" % (pid, target or "空"))
        if origin not in ORIGINS:
            ng("E137", "問題 %s: 起源が決められた語でない: %s" % (pid, origin or "空"))
        if nature not in NATURES:
            ng("E138", "問題 %s: 変更の性質が決められた語でない: %s" % (pid, nature or "空"))
        if req not in REQUEST_NAMES:
            ng("E139", "問題 %s: 対応要求が決められた語でない: %s" % (pid, req or "空"))
        if not starts_any(owner, OWNER):
            ng("E140", "問題 %s: オーナーの判断が決められた語で始まっていない: %s" % (pid, owner or "空"))

    # ---- 評価（1 行 = 評価結果 1 つ。同じ問題・同じ評価軸の行が複数あってよい）
    evaluated, matrix = set(), {(a, c): 0 for a in AXES for c in CHANGES}
    n_eval = 0
    derived = {}        # 問題 → 評価の行から決まる対応要求の一覧。読めない行があった問題は None
    asking_rows = []    # (問題, 行の名前, 対応要求, 当てた基準の欄)。問いかけが要る評価の行
    for r in numbered("E159", "評価", table_rows(sec.get(("評価結果", "評価"), [])), r"X\d+"):
        n_eval += 1
        if not columns("E150", "評価", r[0], r):
            derived[r[0]] = None
            continue
        pid, axis, cls, as_is, to_be, change, rule = r
        if pid not in problems:
            ng("E151", "評価: 問題の表に無い番号を参照している: %s" % pid)
        evaluated.add(pid)
        if axis not in AXES:
            ng("E152", "評価（%s）: 評価軸が決められた語でない: %s" % (pid, axis or "空"))
        if change not in CHANGES:
            ng("E153", "評価（%s）: 変化が決められた語でない: %s" % (pid, change or "空"))
        if axis in AXES and change in CHANGES:
            matrix[(axis, change)] += 1
        for label, val in (("分類", cls), ("As-Is", as_is), ("To-Be", to_be), ("当てた基準", rule)):
            if blank(val):
                ng("E154", "評価（%s）: %s が無い" % (pid, label))
        if blank(rule):
            derived[pid] = None
            continue
        name, row_req, why = rule_of(rule)
        if name is None:
            ng("E156", "評価（%s）: 当てた基準が読めない。%s（書いてある: %s）" % (pid, why, rule))
            derived[pid] = None
            continue
        axes, changes = RULES[name][0], RULES[name][1]
        if (axis in AXES and axis not in axes) or (change in CHANGES and change not in changes):
            hint = "。評価軸の欄が「%s」の行に当てられるのは、前段 2 だけ" % UNJUDGED if axis == UNJUDGED and name != "前段 2" else ""
            ng("E157", "評価（%s）: 当てた基準 %s は、評価軸 %s・変化 %s の行には当てられない（%s は、評価軸 %s、変化 %s の行に当てる%s）"
               % (pid, name, axis, change, name, "／".join(axes), "／".join(changes), hint))
        if derived.get(pid, []) is not None:
            derived.setdefault(pid, []).append(row_req)
        if row_req in ASKING:
            asking_rows.append((pid, name, row_req, rule))
    for pid, req in problems.items():
        if pid not in evaluated:
            ng("E155", "問題 %s: 評価が 1 行も無い" % pid)
        elif derived.get(pid) and req in REQUEST_NAMES:
            want = min(derived[pid], key=REQUEST_NAMES.index)
            if req != want:
                ng("E158", "問題 %s: 対応要求が、評価の行から決まる結果と合わない。%s と書いてあるが、評価の行（%s）のうち最も強いのは %s"
                   % (pid, req, "・".join(derived[pid]), want))

    # ---- 問いかけ
    questions, hold, q_links = {}, 0, {}
    q_section = sec.get(("評価結果", "問いかけ"), [])
    for line in q_section:
        if line.startswith("### "):
            break
        if line.strip() and line.strip() not in ("なし", "なし /"):
            ng("E169", "問いかけ: 「### Q<番号>」の見出しより前に、「なし」のほかの行がある: %s" % line.strip()[:30])
            break
    for line in q_section:
        if re.match(r" {1,3}#{1,6}[ \t\u3000]|#{3}[\t\u3000]|#{4,6}[ \t\u3000]", line):
            ng("E160", "問いかけ: 見出しは、行頭からの「### Q<番号>」だけにする（字下げした見出しと、#### 以下の見出しは、問いかけとして読まれない）: %s" % line.strip()[:30])
    for name, block in split_by(sec.get(("評価結果", "問いかけ"), []), "### "):
        if not re.fullmatch(r"Q\d+", name):
            ng("E160", "問いかけ: 見出しが Q<番号> でない: %s" % name)
            continue
        if name in questions:
            ng("E161", "問いかけ %s: 番号が重複している" % name)
            continue
        body = "\n".join(block)
        questions[name] = body
        lm = re.search(r"^- 対応する問題・観点: (.*)$", body, re.M)
        q_links[name] = refs_in(lm.group(1)) if lm else set()
        km = re.search(r"^- 種類: (.+)$", body, re.M)
        if not km or km.group(1).strip() not in Q_KINDS:
            ng("E162", "問いかけ %s: 種類が決められた語でない" % name)
        hm = re.search(r"^- 判定保留の対象: (はい|いいえ)", body, re.M)
        if not hm:
            ng("E163", "問いかけ %s: 判定保留の対象（はい／いいえ）が無い" % name)
        elif hm.group(1) == "はい":
            hold += 1
        for i, label in enumerate(Q_ITEMS, 1):
            if blank(item_text(block, r"%d\. %s:" % (i, re.escape(label)))):
                ng("E164", "問いかけ %s: 項目 %d（%s）が無い" % (name, i, label))
        for label in ("答えが届くまでの扱い", "オーナーの判断"):
            if blank(item_text(block, r"- %s:" % re.escape(label))):
                ng("E165", "問いかけ %s: 「%s」が無い" % (name, label))
    for pid, req in problems.items():
        if req in ASKING and not any(pid in links for links in q_links.values()):
            ng("E166", "問題 %s: 対応要求が「%s」なのに、対応する問いかけが無い" % (pid, req))
    # 評価の行ごとの問いかけ（問題の対応要求が、より強い要求になっていても要る）
    for pid, name, row_req, rule in asking_rows:
        qs = sorted(q for q in refs_in(rule) if q.startswith("Q"))
        if not qs:
            ng("E167", "評価（%s・%s）: 「%s」になる行なのに、当てた基準に問いかけの番号が無い（例: %s（Q1））" % (pid, name, row_req, name))
        for q in qs:
            if q not in questions:
                ng("E168", "評価（%s・%s）: 問いかけに無い番号: %s" % (pid, name, q))
            elif pid not in q_links[q]:
                ng("E168", "評価（%s・%s）: 問いかけ %s の「対応する問題・観点」に %s が無い" % (pid, name, q, pid))
    # 目的・成果が判定不能のときの問いかけ
    for gid, basis in goal_questions:
        qs = sorted(q for q in refs_in(basis) if q.startswith("Q"))
        if not qs:
            ng("E125", "目的・成果 %s: 評価が判定不能なのに、根拠の欄に問いかけの番号が無い" % gid)
        for q in qs:
            if q not in questions:
                ng("E125", "目的・成果 %s: 問いかけに無い番号: %s" % (gid, q))

    # ---- 検査記録
    seen = {}
    for r in numbered("E183", "検査記録", table_rows(part.get("検査記録", [])), r"[A-Z]\d+"):
        oid = r[0]
        if oid.startswith("K"):
            continue
        seen[oid] = seen.get(oid, 0) + 1
        if oid not in expected_points:
            ng("E170", "検査記録: 一覧（review_points.md）に無い観点: %s" % oid)
            continue
        if not columns("E171", "検査記録", oid, r):
            continue
        result, reason, conf, ref = r[1:5]
        if result not in RESULTS:
            ng("E172", "検査記録 %s: 結果が決められた語でない: %s" % (oid, result or "空"))
            continue
        refs = sorted(refs_in(ref))
        if result in ("問題あり", "改善あり"):
            xs = [x for x in refs if x.startswith("X")]
            if not xs:
                ng("E173", "検査記録 %s: 結果が「%s」なのに、問題の番号が無い" % (oid, result))
            for x in xs:
                if x not in problems:
                    ng("E174", "検査記録 %s: 問題の表に無い番号: %s" % (oid, x))
        if result == "未確認":
            qs = [q for q in refs if q.startswith("Q")]
            if no_reason(reason):
                ng("E175", "検査記録 %s: 未確認の理由が無い" % oid)
            if not qs:
                ng("E176", "検査記録 %s: 未確認なのに、問いかけの番号が無い" % oid)
            for q in qs:
                if q not in questions:
                    ng("E177", "検査記録 %s: 問いかけに無い番号: %s" % (oid, q))
        if result == "対象外" and no_reason(reason):
            ng("E178", "検査記録 %s: 対象外の理由が無い" % oid)
        if result == "問題なし" and no_reason(reason):
            ng("E179", "検査記録 %s: 読んだ範囲が無い" % oid)
        if result in ("問題あり", "改善あり", "問題なし") and not has_any(conf, CONFIRMED):
            ng("E180", "検査記録 %s: 確度が無い（[確認済] か [コード確認]）" % oid)
    for oid in expected_points:
        n = seen.get(oid, 0)
        if n == 0:
            ng("E181", "検査記録: 観点 %s の行が無い" % oid)
        elif n > 1:
            ng("E182", "検査記録: 観点 %s の行が %d 回ある" % (oid, n))

    # ---- 件数（判定の行・サマリー「件数」・表の行数）
    req_count = dict.fromkeys(REQUEST_NAMES, 0)
    for req in problems.values():
        if req in req_count:
            req_count[req] += 1
    if m:
        if int(m.group("n")) != len(problems):
            ng("E190", "判定の行: 問題 %s 件と書いてあるが、問題の表は %d 行" % (m.group("n"), len(problems)))
        for i, (name, short) in enumerate(REQUESTS):
            if int(m.group("r%d" % i)) != req_count[name]:
                ng("E191", "判定の行: %s %s 件と書いてあるが、問題の表では %d 件" % (short, m.group("r%d" % i), req_count[name]))
        if int(m.group("q")) != len(questions):
            ng("E192", "判定の行: 問いかけ %s 件と書いてあるが、問いかけは %d 件" % (m.group("q"), len(questions)))
        if int(m.group("h")) != hold:
            ng("E193", "判定の行: 判定保留の対象 %s 件と書いてあるが、印のある問いかけは %d 件" % (m.group("h"), hold))
        for i, g in enumerate(GOALS):
            if int(m.group("g%d" % i)) != goal_count[g]:
                ng("E194", "判定の行: 目的・成果の %s %s 件と書いてあるが、表では %d 件" % (g, m.group("g%d" % i), goal_count[g]))
    count_table = table_rows(sec.get(("サマリー", "件数"), []))
    count_rows = {r[0]: r for r in count_table}
    count_heads = [r[0] for r in count_table]
    # 「なし」は対応要求の表の行。評価軸の表と名前は重ならない
    for name in REQUEST_NAMES:
        if count_heads.count(name) > 1:
            ng("E195", "件数: 対応要求の表に「%s」の行が %d 回ある" % (name, count_heads.count(name)))
    for axis in AXES:
        if count_heads.count(axis) > 1:
            ng("E196", "件数: 評価軸の表に「%s」の行が %d 回ある" % (axis, count_heads.count(axis)))
    for name in REQUEST_NAMES:
        r = count_rows.get(name)
        if r is None or len(r) != 2 or not is_count(r[1]):
            ng("E195", "件数: 対応要求の表に「%s」の行が無いか、2 列でないか、件数が数字でない" % name)
        elif int(r[1]) != req_count[name]:
            ng("E195", "件数: %s %s 件と書いてあるが、問題の表では %d 件" % (name, r[1], req_count[name]))
    for axis in AXES:
        r = count_rows.get(axis)
        # 「未判定」の行は、未判定の評価が 0 件なら無くてよい（この値を足す前の雛形で書いた報告書を落とさない）
        if r is None and axis == UNJUDGED and not any(matrix[(axis, c)] for c in CHANGES):
            continue
        if r is None or len(r) != 7 or not all(is_count(c) for c in r[1:7]):
            ng("E196", "件数: 評価軸の表に「%s」の行が無いか、7 列でないか、件数が数字でない" % axis)
            continue
        for c, cell in zip(CHANGES, r[1:7]):
            if int(cell) != matrix[(axis, c)]:
                ng("E196", "件数: %s の %s %s 件と書いてあるが、評価の表では %d 件" % (axis, c, cell, matrix[(axis, c)]))
    sm = re.search(r"^問題は (\d+) 件、評価結果は (\d+) 件、問いかけは (\d+) 件（うち判定保留の対象 (\d+) 件）",
                   "\n".join(sec.get(("サマリー", "件数"), [])), re.M)
    if not sm:
        ng("E197", "件数: 「問題は N 件、評価結果は N 件、問いかけは N 件（うち判定保留の対象 N 件）。」の行が無い")
    else:
        got = (len(problems), n_eval, len(questions), hold)
        if tuple(int(x) for x in sm.groups()) != got:
            ng("E198", "件数: まとめの行（%s）が、表の行数（問題 %d・評価結果 %d・問いかけ %d・判定保留の対象 %d）と合わない"
               % (" / ".join(sm.groups()), got[0], got[1], got[2], got[3]))

    # ---- 根拠（本体 → 根拠、根拠 → 本体の両方向）
    body_text = "\n".join(l for n in ("サマリー", "評価結果", "検査記録") for l in part.get(n, [])
                          if not l.lstrip().startswith(">"))
    evidence = part.get("根拠", [])
    chapters = [n for n, _ in split_by(evidence, "## ")]
    # 根拠の 1〜5 章と節が、サマリー・評価結果・検査記録から参照されていること（問題があるときの 2 章と 2-A は、問題の表が参照する）
    # 参照の読み方は、下の「本体が指す根拠」と同じ（外の文書の章や、数え方は読まない）。数字で終わる節（5-1 など）は、字面で探す
    ref_nums = set(EVIDENCE_NUM_RE.findall(body_text))
    ref_chapters = set(CHAPTER_REF_RE.findall(body_text))
    ref_sections = set("%s-%s" % m for m in SECTION_REF_RE.findall(body_text))
    ref_sections.update("%s-%s" % m for m in re.findall(r"(?<![0-9A-Za-z§.:#/_-])([1-5])-([0-9])(?![0-9A-Za-z-])", body_text))
    for line in evidence:
        cm = re.match(r"^## ([1-5])\. ", line)
        sm2 = re.match(r"^### ([1-5]-[A-C0-9])", line)
        if cm:
            n = cm.group(1)
            if n == "2" and problems:
                continue
            if not (n in ref_chapters or any(s.startswith(n + "-") for s in ref_sections) or (n == "1" and ref_nums)):
                ng("E210", "根拠「%s 章」は、サマリー・評価結果・検査記録から参照されていない（%s）。参照は「（%s 章）」「根拠 %s 章」の形で書く" % (n, line, n, n))
        elif sm2:
            if sm2.group(1) == "2-A" and problems:
                continue
            if sm2.group(1) not in ref_sections:
                ng("E210", "根拠「%s」は、サマリー・評価結果・検査記録から参照されていない（%s）。参照は「（%s）」「根拠 %s」の形で書く" % (sm2.group(1), line, sm2.group(1), sm2.group(1)))
    # 常に書く章
    for head in ALWAYS_CHAPTERS:
        if not any(c.startswith(head) for c in chapters):
            ng("E211", "根拠: 常に書く章が無い: 「## %s…」" % head.strip())
    # サマリー・評価結果・検査記録が指す根拠が、根拠の部にあること
    for n in sorted(set(EVIDENCE_NUM_RE.findall(body_text)), key=int):
        if not any(re.match(r"^根拠 %s[:：]" % n, l) for l in evidence):
            ng("E212", "根拠: 本体が「根拠 %s」を指しているが、根拠の部に「根拠 %s:」が無い" % (n, n))
    for n in sorted(set(CHAPTER_REF_RE.findall(body_text))):
        if not any(c.startswith(n + ". ") for c in chapters):
            ng("E212", "根拠: 本体が「%s 章」を指しているが、根拠の部に「## %s. 」の章が無い" % (n, n))
    for n, x in sorted(set(SECTION_REF_RE.findall(body_text))):
        if not any(l.startswith("### %s-%s" % (n, x)) for l in evidence):
            ng("E212", "根拠: 本体が「%s-%s」を指しているが、根拠の部に「### %s-%s」の節が無い" % (n, x, n, x))
    # 問題の詳細（2-A）
    if problems:
        detail, taking = None, False
        for line in evidence:
            if line.startswith("### 2-A"):
                detail, taking = [], True
            elif taking and (line.startswith("## ") or line.startswith("### ")):
                taking = False
            elif taking:
                detail.append(line)
        if detail is None:
            ng("E213", "根拠: 問題が %d 件あるのに、問題の詳細（### 2-A）が無い" % len(problems))
        else:
            in_detail = refs_in("\n".join(detail))
            for pid in problems:
                if pid not in in_detail:
                    ng("E213", "根拠: 問題 %s の詳細が、2-A に無い" % pid)
    # 章と節の本文（コードフェンスの中も本文として数える）
    kept = dict((n, b) for n, b in split_by(strip_fences(text, FENCED), "# ") if n == "根拠")
    for cname, cblock in split_by(kept.get("根拠", []), "## "):
        if not has_body(cblock):
            ng("E214", "根拠: 章「%s」に本文が無い" % cname)
        for sname, sblock in split_by(cblock, "### "):
            if not has_body(sblock):
                ng("E214", "根拠: 節「%s」に本文が無い" % sname)

    # ---- リリース条件の状態（review_criteria.md §5）
    order_block = sec.get(("評価結果", "他の PR との順序"), [])
    release_lines = [l for l in order_block if l.startswith("- リリース条件:")]
    release = None
    if len(release_lines) != 1:
        ng("E202", "他の PR との順序: 「- リリース条件: <%s>」の行が %d つある（1 つ書く）" % (" / ".join(RELEASE_STATES), len(release_lines)))
    else:
        rm = RELEASE_RE.match(release_lines[0][len("- リリース条件:"):].strip())
        if not rm:
            ng("E202", "他の PR との順序: リリース条件の状態が決められた語でない（%s。添え書きは（ ）の中に書く）" % " / ".join(RELEASE_STATES))
        else:
            release = rm.group(1)
            if release != "該当なし" and starts_with_none(item_text(order_block, r"- 条件と確かめた結果:")):
                ng("E204", "他の PR との順序: リリース条件が「%s」なのに、「- 条件と確かめた結果:」が書かれていない" % release)
            if release == "未確認":
                qs = sorted(q for q in refs_in(release_lines[0]) if q.startswith("Q"))
                if not qs:
                    ng("E203", "他の PR との順序: リリース条件が「未確認」なのに、問いかけの番号が無い（未確認（Q1））")
                for q in qs:
                    if q not in questions:
                        ng("E203", "他の PR との順序: 問いかけに無い番号: %s" % q)

    # ---- 判定が、対応要求・問いかけ・リリース条件の状態から決まる結果と合うか（review_criteria.md §5）
    if verdict in VERDICTS:
        fix, due = req_count["マージ前の修正を求める"], req_count["期限を切った対応を求める"]
        if fix > 0:
            want = "修正必須"
        elif hold > 0:
            want = "判定保留"
        elif release is None:
            want = None     # リリース条件の状態が読めない（E202）。リリース保留かどうかを決められない
        elif release == "未充足":
            want = "リリース保留"
        else:
            want = "条件付き承認" if due > 0 else "承認"
        if want is not None and verdict != want:
            ng("E200", "判定が規則と合わない: %s と書いてあるが、%s になる（マージ前の修正 %d・判定保留の対象 %d・リリース条件 %s・期限つきの対応 %d）"
               % (verdict, want, fix, hold, release or "読めない", due))
        if goal_count["未達"] > 0 and fix == 0:
            ng("E201", "目的・成果に「未達」があるのに、マージ前の修正を求める問題が無い（review_criteria.md §3-7）")
    return errors


def main(argv):
    args = argv[1:]
    usage = "usage: check_review_record.py <report.md> [--points <review_points.md>] | --detect <report.md>"
    if len(args) == 2 and args[0] == "--detect":
        if not os.path.isfile(args[1]):
            return 2
        with open(args[1], encoding="utf-8", errors="replace") as f:
            return 0 if "# 検査記録" in strip_fences(f.read()) else 1
    points = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reference", "review_points.md")
    if "--points" in args:
        i = args.index("--points")
        if i + 1 >= len(args):
            print(usage, file=sys.stderr)
            return 2
        points = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1 or not os.path.isfile(args[0]) or not os.path.isfile(points):
        print(usage, file=sys.stderr)
        return 2
    try:
        expected = point_ids(points)
    except (PointsError, UnicodeDecodeError) as e:
        print("観点の一覧（%s）を読めない: %s" % (points, e), file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError as e:
        print("報告書（%s）を UTF-8 として読めない: %s" % (args[0], e), file=sys.stderr)
        return 2
    errors = check(text, expected)
    if errors:
        for e in errors:
            print(e)
        print("違反 %d 件（%s）" % (len(errors), args[0]))
        return 1
    print("OK: 4 つの部、検査記録の全観点（%d）、件数、判定の整合を確認した（%s）" % (len(expected), args[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
