"""コード側の記録（/legacy-decode の分析レポートか逆生成仕様書）の受け取り。

対象システムのコードは読まない。記録を読み、伏せ字にした写しを作業領域に置き、手がかりの節の
「対象リポジトリ」「対象バージョン」が設定と合うことを確かめて、版の証拠（code_version）を 1 件作る。遠隔アクセスはしない。
"""
import re
from pathlib import Path

from . import redact
from .common import sha256_hex
from .config import inside

MAX_RECORD_BYTES = 2 * 1024 * 1024
SECTION = "本番の記録と照合する手がかり"
_SECTION = re.compile(r"^(#{1,6})[ \t]+%s[ \t]*$" % SECTION, re.M)
_SHA = re.compile(r"(?<![0-9a-f])(?:[0-9a-f]{64}|[0-9a-f]{40})(?![0-9a-f])")
# パスの直後の `:行` か `:開始-終了`
_LINES = re.compile(r"`?[ \t]*[:：][ \t]*L?(\d+)(?:[ \t]*[-–〜~][ \t]*L?(\d+))?")


def _fail(run, sid, scope, reason, impact, next_check):
    gid = run.add_gap(sid, scope, reason, impact, next_check)
    run.set_state(sid, "failed", gap_ids=[gid])
    return "failed"


def _sections(text):
    """手がかりの節ごとの (見出しの行番号, 最後の行番号, 本文)。行番号は 1 始まり。"""
    out = []
    for m in _SECTION.finditer(text):
        end = re.compile(r"^#{1,%d}[ \t]" % len(m.group(1)), re.M).search(text, m.end())
        stop = end.start() if end else len(text)
        first = text.count("\n", 0, m.start()) + 1
        out.append((first, first + len(_lines(text[m.start():stop])) - 1, text[m.end():stop]))
    return out


def _lines(text):
    """改行（LF）だけで区切る。改ページなどで行番号がずれないようにする。"""
    return text[:-1].split("\n") if text.endswith("\n") else text.split("\n")


def _field(section, name):
    m = re.search(r"^[> \t]*\**%s\**[ \t]*[:：][ \t]*(.*)$" % name, section, re.M)
    return m.group(1) if m else ""


def _identity_problem(text, src):
    """記録が、設定のリポジトリと版について書かれたものでなければ、その理由を返す。"""
    sections = _sections(text)
    if len(sections) != 1:
        return "記録に「%s」の節が %d 個ある（1 個にする）" % (SECTION, len(sections))
    section = sections[0][2]
    if _field(section, "対象リポジトリ").strip(" \t*`").lower() != src["repository"].lower():
        return "節の「対象リポジトリ」が設定の repository と違うか、書かれていない"
    if _SHA.findall(_field(section, "対象バージョン")) != [src["commit_sha"]]:
        return "節の「対象バージョン」が設定の commit_sha と違うか、完全なコミット SHA で書かれていない"
    return None


def collect(run, src):
    sid, rel = src["id"], src["record"]
    impact = "コード側の証拠が無く、このソースとの照合はできない"
    path = Path(run.cwd) / rel
    if not inside(run.cwd, path):
        return _fail(run, sid, "記録 %s" % rel, "config_invalid", "記録が作業ディレクトリの外を指しているので読んでいない。" + impact,
                     "記録を作業ディレクトリの中に置いて新規ランで再実行する")
    if not path.is_file():
        return _fail(run, sid, "記録 %s" % rel, "fetch_failed", impact, "record のパスを確かめて新規ランで再実行する")
    raw = path.read_bytes()
    if len(raw) > MAX_RECORD_BYTES:
        return _fail(run, sid, "記録 %s（%d バイト）" % (rel, len(raw)), "limit_reached", impact,
                     "対象の機能だけの記録に分けて新規ランで再実行する")
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return _fail(run, sid, "記録 %s" % rel, "fetch_failed", impact, "記録を UTF-8 で保存して新規ランで再実行する")
    problem = _identity_problem(text, src)
    if problem:
        return _fail(run, sid, "記録 %s" % rel, "version_mismatch", problem + "。" + impact,
                     "記録の「%s」の節と、設定の repository・commit_sha を揃えて新規ランで再実行する" % SECTION)
    masked, counts = redact.mask_text(text, config_like=True)
    first, last, _ = _sections(masked)[0]  # 伏せ字で行数が変わりうるので、写しの側で数える
    work = run.work_file("records", sid, "record.md")
    work.write_text(masked, encoding="utf-8")
    digest = sha256_hex(raw)
    run.log_op(sid, "read_record", {"record": rel}, pages=1, items=1)
    loc = {"type": "code", "repository": src["repository"], "commit_sha": src["commit_sha"], "record": rel}
    eid = run.add_evidence(sid, "code_version", loc, "コード側の記録が読んだ版は %s" % src["commit_sha"],
                           data={"record_sha256": digest}, version={"commit_sha": src["commit_sha"]},
                           extra_redactions=counts)
    run.set_state(sid, "complete", gap_ids=[], evidence_id=eid,
                  pinned={"commit_sha": src["commit_sha"], "record_sha256": digest},
                  record={"work_path": "_work/records/%s/record.md" % sid,
                          "line_count": len(_lines(masked)), "section": [first, last]})
    return "complete"


def record_lines(run, sid):
    """伏せ字にした写しを行の配列で返す。"""
    return _lines((run.work / "records" / sid / "record.md").read_text(encoding="utf-8"))


def cites(text, path, lines):
    """記録の引用した範囲に、`パス:開始-終了`（1 行なら `パス:行`）が書かれているか。

    確かめるのは引用の位置だけで、観測の内容がその行の内容と合うかは確かめない。
    """
    i = text.find(path)
    while i >= 0:
        if not re.search(r"[A-Za-z0-9_./-]$", text[:i]):
            m = _LINES.match(text, i + len(path))
            if m and [int(m.group(1)), int(m.group(2) or m.group(1))] == list(lines):
                return True
        i = text.find(path, i + 1)
    return False
