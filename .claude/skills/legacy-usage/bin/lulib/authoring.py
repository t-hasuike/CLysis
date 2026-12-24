"""Claude が読解した結果（入口・照合・欠損）を、検証してからランに追記する。"""
import json
from pathlib import Path

from . import coderecord, redact
from .common import (AUTHORED_STATIC_KINDS, CORRELATION_STATUSES, DYNAMIC_KINDS, GAP_REASONS,
                     KEY_TYPES, VERSION_KEY_TYPES)
from .config import safe_relpath

ENTRY_TYPES = {"http_route", "cli", "lambda_handler", "main", "rpc", "other"}
MAX_CITED_LINES = 30  # 1 件の事実が引用できる記録の行数
REQUIRED_DATA = {
    "entrypoint": ("entry_type",), "job": ("name",), "event_subscription": ("event_source",),
    "log_statement": ("template",), "log_group_decl": ("log_group_name",),
    "deploy_ref": ("target",),
}


def load_index(run):
    """(run_id, id) → レコード。自ランと入力ランの証拠・欠損を引けるようにする。"""
    ev, gaps = {}, {}
    for rec in run.read_jsonl("evidence.jsonl"):
        ev[(run.run_id, rec["id"])] = rec
    for rec in run.read_jsonl("gaps.jsonl"):
        gaps[(run.run_id, rec["id"])] = rec
    for inp in run.state.get("input_runs", []):
        base = Path(run.cwd) / inp["path"]
        for name, table in (("evidence.jsonl", ev), ("gaps.jsonl", gaps)):
            for line in (base / name).read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    table[(inp["run_id"], rec["id"])] = rec
    return ev, gaps


def known_source_ids(run):
    ids = set(run.state["sources"])
    for p in run.state["effective_config"]["correlation_pairs"]:
        ids.update((p["static_source_id"], p["dynamic_source_id"]))
    return ids


def _line_range(v, last=None):
    return (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
            and 1 <= v[0] <= v[1] and (last is None or v[1] <= last))


def _text(v, name, limit, errs):
    if not isinstance(v, str) or not v.strip() or len(v) > limit:
        errs.append("%s は 1〜%d 文字の文字列にする" % (name, limit))


def _check_evidence(run, r, errs):
    sid, kind = r.get("source_id"), r.get("kind")
    st = run.state["sources"].get(sid)
    if not st or st["type"] != "code-record" or not st.get("pinned"):
        errs.append("source_id は record で受け取り済みのコード側ソースにする: %r" % (sid,))
        return
    if kind not in AUTHORED_STATIC_KINDS:
        errs.append("kind は %s のいずれか" % ", ".join(sorted(AUTHORED_STATIC_KINDS)))
        return
    path, lines, rl = r.get("path"), r.get("lines"), r.get("record_lines")
    if not safe_relpath(path):
        errs.append("path は対象リポジトリ相対のパスにする: %r" % (path,))
        return
    if not _line_range(lines):
        errs.append("lines は対象コードの [開始行, 終了行] にする")
        return
    first, last = st["record"]["section"]
    if not _line_range(rl, last) or rl[0] < first:
        errs.append("record_lines は写しの「%s」の節の中（%d〜%d 行）の [開始行, 終了行] にする" % (coderecord.SECTION, first, last))
        return
    if rl[1] - rl[0] >= MAX_CITED_LINES:
        errs.append("record_lines は %d 行以内にする（その事実を書いている行だけを指す）" % MAX_CITED_LINES)
        return
    if not coderecord.cites("\n".join(coderecord.record_lines(run, sid)[rl[0] - 1:rl[1]]), path, lines):
        errs.append("記録の %d〜%d 行に、%s の %d〜%d 行の引用（`パス:行` の形）が無い（記録に無い事実は足さない）"
                    % (rl[0], rl[1], path, lines[0], lines[1]))
    _text(r.get("observation"), "observation", 600, errs)
    data = r.get("data", {})
    if not isinstance(data, dict) or len(json.dumps(data, ensure_ascii=False)) > 2000:
        errs.append("data は 2000 文字以内のオブジェクトにする")
        return
    for k in REQUIRED_DATA[kind]:
        if not isinstance(data.get(k), str) or not data[k].strip():
            errs.append("%s には data.%s（文字列）が必要" % (kind, k))
    if kind == "entrypoint" and data.get("entry_type") not in ENTRY_TYPES:
        errs.append("data.entry_type は %s のいずれか" % ", ".join(sorted(ENTRY_TYPES)))
    if kind == "entrypoint" and data.get("entry_type") == "http_route":
        if data.get("method") not in redact.METHODS | {"ANY"} or not str(data.get("path", "")).startswith("/"):
            errs.append("http_route には data.method（GET 等または ANY）と / で始まる data.path が必要")


def _refs(refs, name, run, index, errs):
    out = []
    if not isinstance(refs, list):
        errs.append("%s は配列にする" % name)
        return out
    for ref in refs:
        if not isinstance(ref, dict) or not isinstance(ref.get("id"), str):
            errs.append("%s の要素は {\"id\": …}（入力ランなら run_id も）にする" % name)
            continue
        key = (ref.get("run_id") or run.run_id, ref["id"])
        if key not in index:
            errs.append("%s の参照先が無い: %s:%s" % (name, key[0], key[1]))
            continue
        out.append({"run_id": key[0], "id": key[1]})
    return out


def _check_correlation(run, r, ev, gaps, errs):
    status = r.get("status")
    if status not in CORRELATION_STATUSES:
        errs.append("status は %s のいずれか" % ", ".join(sorted(CORRELATION_STATUSES)))
    s_refs = _refs(r.get("static_refs", []), "static_refs", run, ev, errs)
    d_refs = _refs(r.get("dynamic_refs", []), "dynamic_refs", run, ev, errs)
    g_refs = _refs(r.get("gap_refs", []), "gap_refs", run, gaps, errs)
    s_src = {ev[(x["run_id"], x["id"])]["source_id"] for x in s_refs}
    d_src = {ev[(x["run_id"], x["id"])]["source_id"] for x in d_refs}
    for x in s_refs:
        if ev[(x["run_id"], x["id"])]["kind"] in DYNAMIC_KINDS:
            errs.append("static_refs に動的な証拠が入っている: %s" % x["id"])
    for x in d_refs:
        if ev[(x["run_id"], x["id"])]["kind"] not in DYNAMIC_KINDS:
            errs.append("dynamic_refs に静的な証拠が入っている: %s" % x["id"])
    pairs = {(p["static_source_id"], p["dynamic_source_id"])
             for p in run.state["effective_config"]["correlation_pairs"]}
    for a in s_src:
        for b in d_src:
            if (a, b) not in pairs:
                errs.append("照合ペアに無い組み合わせ: %s × %s" % (a, b))
    if s_refs and not d_refs and not any(a == p[0] for a in s_src for p in pairs):
        errs.append("照合ペアに無い静的ソース: %s" % ", ".join(sorted(s_src)))
    if d_refs and not s_refs and not any(b == p[1] for b in d_src for p in pairs):
        errs.append("照合ペアに無い動的ソース: %s" % ", ".join(sorted(d_src)))
    keys = r.get("keys", [])
    if not isinstance(keys, list) or not all(
            isinstance(k, dict) and k.get("type") in KEY_TYPES and isinstance(k.get("normalization"), str)
            for k in keys):
        errs.append("keys の要素は type（%s）と normalization を持つ" % ", ".join(sorted(KEY_TYPES)))
        keys = []
    _text(r.get("rationale"), "rationale", 800, errs)
    unc = r.get("uncertainties", [])
    if not isinstance(unc, list) or not all(isinstance(u, str) and u.strip() for u in unc):
        errs.append("uncertainties は文字列の配列にする")
        unc = []
    types = {k["type"] for k in keys}
    both = bool(s_refs) and bool(d_refs)
    if status == "verified" and not (both and types & VERSION_KEY_TYPES and types - VERSION_KEY_TYPES):
        errs.append("verified には両側の証拠と、版の照合キー（build_sha / deploy_record）および入口の照合キーが必要")
    if status == "candidate" and not (both and keys and unc):
        errs.append("candidate には両側の証拠、照合キー、uncertainties（不明点と確認方法）が必要")
    if status == "conflict" and not (both and keys):
        errs.append("conflict には両側の証拠と食い違った照合キーが必要")
    if status == "unmatched" and (bool(s_refs) == bool(d_refs)):
        errs.append("unmatched は片側だけに証拠を置く")
    return {"status": status, "static_refs": s_refs, "dynamic_refs": d_refs, "keys": keys,
            "rationale": r.get("rationale"), "uncertainties": unc, "gap_refs": g_refs}


def add_records(run, text):
    """JSONL（1 行 1 レコード）を検証し、全行が正しいときだけ追記する。(追加した ID, エラー) を返す。"""
    rows, errors = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError as e:
            errors.append("行 %d: JSON として読めない（%s）" % (n, e))
            continue
        if not isinstance(r, dict) or r.get("record") not in ("evidence", "gap", "correlation"):
            errors.append("行 %d: record は evidence / gap / correlation のいずれか" % n)
            continue
        rows.append((n, r))
    ev, gaps = load_index(run)
    prepared = []
    for n, r in rows:
        errs = []
        if r["record"] == "evidence":
            _check_evidence(run, r, errs)
            prepared.append(("evidence", r))
        elif r["record"] == "gap":
            if r.get("source_id") is not None and r.get("source_id") not in known_source_ids(run):
                errs.append("source_id はこのランのソース ID か null にする")
            if r.get("reason") not in GAP_REASONS:
                errs.append("reason は %s のいずれか" % ", ".join(sorted(GAP_REASONS)))
            for k, lim in (("scope", 400), ("impact", 600), ("next_check", 400)):
                _text(r.get(k), k, lim, errs)
            prepared.append(("gap", r))
        else:
            prepared.append(("correlation", _check_correlation(run, r, ev, gaps, errs)))
        errors.extend("行 %d: %s" % (n, e) for e in errs)
    if errors:
        return [], errors
    ids = []
    for kind, r in prepared:
        if kind == "evidence":
            sid = r["source_id"]
            src = run.source_cfg(sid)
            sha = src["commit_sha"]
            loc = {"type": "code", "repository": src["repository"], "commit_sha": sha, "path": r["path"],
                   "lines": r["lines"], "record": src["record"], "record_lines": r["record_lines"]}
            ids.append(run.add_evidence(sid, r["kind"], loc, r["observation"], data=r.get("data", {}),
                                        version={"commit_sha": sha}, origin="claude"))
        elif kind == "gap":
            ids.append(run.add_gap(r.get("source_id"), r["scope"], r["reason"], r["impact"], r["next_check"]))
        else:
            ids.append(run.add_correlation(r))
    run.save()
    return ids, []
