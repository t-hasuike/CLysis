"""出力検証。進行中のラン（_work/state.json）にも確定済みのラン（manifest.json）にも使える。"""
import json
import re
from pathlib import Path

from . import redact, reporting, store
from .authoring import load_index
from .common import (CONTRACT_VERSION, CORRELATION_STATUSES, DYNAMIC_KINDS, GAP_REASONS, KINDS,
                     RUN_STATES, SOURCE_STATES, canonical_json, is_utc, sha256_hex)

REPORT_HEADINGS = ("## 実効範囲", "## 入口とログ", "## 利用量", "## 照合",
                   "## 欠損と影響", "## 次に確認する項目")
TODO_MARK = "<!-- TODO"
ID_IN_REPORT = re.compile(r"(?<![A-Za-z0-9-])(?:(\d{8}T\d{6}Z-[0-9a-f]{8}):)?([EGC])-(\d{4,})\b")
EV_FIELDS = ("id", "source_id", "kind", "locator", "version", "collected_at_utc", "observation", "redactions")
GAP_FIELDS = ("id", "source_id", "scope", "reason", "impact", "next_check")
COR_FIELDS = ("id", "status", "static_refs", "dynamic_refs", "keys", "rationale", "uncertainties", "gap_refs")
LOCATOR_KEYS = {
    "code": ("repository", "commit_sha", "record"),
    "cloudwatch_logs": ("account_id", "region", "group", "samples"),
    "cloudwatch_metric": ("account_id", "region", "namespace", "metric_name", "stat", "period_seconds"),
}


def _read(path, errors):
    rows = []
    if not path.is_file():
        errors.append("必須ファイルが無い: %s" % path.name)
        return rows
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            errors.append("%s 行 %d: JSON として読めない" % (path.name, n))
            continue
        if not isinstance(rec, dict):
            errors.append("%s 行 %d: オブジェクトではない" % (path.name, n))
            continue
        rows.append(rec)
    return rows


def _ids(rows, prefix, name, errors):
    seen = set()
    for r in rows:
        i = r.get("id")
        if not isinstance(i, str) or not re.fullmatch(prefix + r"-\d{4,}", i):
            errors.append("%s: ID の形式が不正: %r" % (name, i))
        elif i in seen:
            errors.append("%s: ID が重複: %s" % (name, i))
        seen.add(i)
    return seen


def _leak(rec, name, errors):
    counts = {}
    store.mask_obj(rec, counts)
    if counts:
        errors.append("%s %s: マスキングされていない値が残っている（%s）"
                      % (name, rec.get("id"), ", ".join("%s×%d" % kv for kv in sorted(counts.items()))))


def validate_run(run_dir, cwd):
    """(errors, warnings, summary) を返す。"""
    d = Path(run_dir)
    errors, warnings = [], []
    manifest_path, state_path = d / "manifest.json", d / "_work" / "state.json"
    final = manifest_path.is_file()
    if final:
        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (d / "_work").exists():
            errors.append("確定済みのランに作業領域 _work が残っている")
    elif state_path.is_file():
        meta = json.loads(state_path.read_text(encoding="utf-8"))
        warnings.append("manifest.json が無い。このランは未確定（不完全）として扱う")
    else:
        return ["manifest.json も作業状態も無い。ランとして読めない"], warnings, {}
    sources = meta["sources"] if isinstance(meta.get("sources"), dict) else \
        {s["id"]: s for s in meta.get("sources", [])}

    ev = _read(d / "evidence.jsonl", errors)
    gaps = _read(d / "gaps.jsonl", errors)
    cors = _read(d / "correlations.jsonl", errors)
    ev_ids = _ids(ev, "E", "evidence.jsonl", errors)
    gap_ids = _ids(gaps, "G", "gaps.jsonl", errors)
    cor_ids = _ids(cors, "C", "correlations.jsonl", errors)

    # 1. 必須フィールドと語彙
    for r in ev:
        miss = [k for k in EV_FIELDS if k not in r]
        if miss:
            errors.append("evidence %s: 欠けている項目 %s" % (r.get("id"), ", ".join(miss)))
            continue
        if r["kind"] not in KINDS:
            errors.append("evidence %s: 未定義の種別 %s" % (r["id"], r["kind"]))
        if r["source_id"] not in sources:
            errors.append("evidence %s: このランに無いソース %s" % (r["id"], r["source_id"]))
        if not is_utc(r["collected_at_utc"]):
            errors.append("evidence %s: collected_at_utc が UTC 形式でない" % r["id"])
        loc = r["locator"] if isinstance(r["locator"], dict) else {}
        need = LOCATOR_KEYS.get(loc.get("type"))
        if need is None or any(k not in loc for k in need):
            errors.append("evidence %s: locator が出力契約の形でない" % r["id"])
        pinned = (sources.get(r["source_id"]) or {}).get("pinned") or {}
        if loc.get("type") == "code" and loc.get("commit_sha") != pinned.get("commit_sha"):
            errors.append("evidence %s: 固定 SHA と違うコミットを指している" % r["id"])
        if (r["kind"] in DYNAMIC_KINDS) != str(loc.get("type", "")).startswith("cloudwatch"):
            errors.append("evidence %s: 種別と位置の組み合わせが合わない" % r["id"])
        _leak(r, "evidence", errors)
    for r in gaps:
        miss = [k for k in GAP_FIELDS if k not in r]
        if miss:
            errors.append("gap %s: 欠けている項目 %s" % (r.get("id"), ", ".join(miss)))
            continue
        if r["reason"] not in GAP_REASONS:
            errors.append("gap %s: 未定義の理由 %s" % (r["id"], r["reason"]))
        _leak(r, "gap", errors)

    # 2. 照合の参照と条件
    index_ev = {(meta["run_id"], r.get("id")): r for r in ev}
    index_gap = {(meta["run_id"], r.get("id")): r for r in gaps}
    for inp in meta.get("input_runs", []):
        base = Path(cwd) / inp["path"]
        sub_errors = []
        for name, table in (("evidence.jsonl", index_ev), ("gaps.jsonl", index_gap)):
            for r in _read(base / name, sub_errors):
                table[(inp["run_id"], r.get("id"))] = r
        errors.extend("入力ラン %s: %s" % (inp["run_id"], e) for e in sub_errors)
    pairs = {(p["static_source_id"], p["dynamic_source_id"])
             for p in meta["effective_config"]["correlation_pairs"]}
    for r in cors:
        miss = [k for k in COR_FIELDS if k not in r]
        if miss:
            errors.append("correlation %s: 欠けている項目 %s" % (r.get("id"), ", ".join(miss)))
            continue
        if r["status"] not in CORRELATION_STATUSES:
            errors.append("correlation %s: 未定義の状態 %s" % (r["id"], r["status"]))
        sides = {}
        for side in ("static_refs", "dynamic_refs"):
            srcs = set()
            for ref in r[side]:
                rec = index_ev.get((ref.get("run_id"), ref.get("id")))
                if rec is None:
                    errors.append("correlation %s: %s の参照先が無い（%s:%s）"
                                  % (r["id"], side, ref.get("run_id"), ref.get("id")))
                else:
                    srcs.add(rec["source_id"])
            sides[side] = srcs
        for a in sides["static_refs"]:
            for b in sides["dynamic_refs"]:
                if (a, b) not in pairs:
                    errors.append("correlation %s: 照合ペアに無い組み合わせ %s × %s" % (r["id"], a, b))
        for ref in r["gap_refs"]:
            if (ref.get("run_id"), ref.get("id")) not in index_gap:
                errors.append("correlation %s: gap_refs の参照先が無い（%s）" % (r["id"], ref.get("id")))
        if r["status"] == "unmatched" and bool(r["static_refs"]) == bool(r["dynamic_refs"]):
            errors.append("correlation %s: unmatched は片側だけに証拠を置く" % r["id"])
        if r["status"] != "unmatched" and not (r["static_refs"] and r["dynamic_refs"]):
            errors.append("correlation %s: %s には両側の証拠が必要" % (r["id"], r["status"]))
        _leak(r, "correlation", errors)

    # 3. ソース状態と欠損の整合
    gap_sources = {g.get("source_id") for g in gaps}
    for sid, s in sources.items():
        state = s.get("state")
        if state is None:
            errors.append("ソース %s: まだ収集していない（record / dynamic を先に実行する）" % sid)
        elif state not in SOURCE_STATES:
            errors.append("ソース %s: 未定義の状態 %s" % (sid, state))
        elif state in ("partial", "failed", "skipped") and sid not in gap_sources:
            errors.append("ソース %s: 状態が %s なのに欠損の記録が無い" % (sid, state))
        for gid in s.get("gap_ids", []):
            if gid not in gap_ids:
                errors.append("ソース %s: 欠損 ID %s が gaps.jsonl に無い" % (sid, gid))

    # 4. レポート
    report = d / "report.md"
    if not report.is_file():
        (errors if final else warnings).append("report.md が無い（report で雛形を作り、本文を書く）")
    else:
        text = report.read_text(encoding="utf-8")
        for h in REPORT_HEADINGS:
            if h not in text:
                errors.append("report.md: 見出しが無い: %s" % h)
        if not reporting.has_blocks(text):
            errors.append("report.md: 件数の行と表の印（AUTO）が無い。report.md を別名に移して report で作り直し、本文を写す")
        else:
            old = reporting.stale(text, reporting.build(meta, sources, ev, gaps, cors))
            if old:
                errors.append("report.md: 件数の行か表が出力と合っていない（%s）。report をもう一度実行して更新する"
                              % ", ".join(old))
        if TODO_MARK in text:
            errors.append("report.md: 未記入の箇所（%s）が %d 個残っている" % (TODO_MARK, text.count(TODO_MARK)))
        known = {"E": ev_ids, "G": gap_ids, "C": cor_ids}
        cited = set()
        for m in ID_IN_REPORT.finditer(text):
            other, letter, num = m.groups()
            i = "%s-%s" % (letter, num)
            if other and other != meta["run_id"]:  # 入力ランの ID（ラン ID:ID）
                table = index_gap if letter == "G" else index_ev
                if letter == "C" or (other, i) not in table:
                    errors.append("report.md: 存在しない ID を引用している: %s:%s" % (other, i))
                continue
            cited.add(i)
            if i not in known[letter]:
                errors.append("report.md: 存在しない ID を引用している: %s" % i)
        uncited = sorted(gap_ids - cited)
        if uncited:
            errors.append("report.md: 引用されていない欠損がある: %s" % ", ".join(uncited[:20]))
        uncited = sorted(cor_ids - cited)
        if uncited:
            errors.append("report.md: 引用されていない照合がある: %s" % ", ".join(uncited[:20]))
        hits = redact.detect(text)
        if hits:
            errors.append("report.md: マスキングされていない値が残っている（%s）"
                          % ", ".join("%s×%d" % kv for kv in sorted(hits.items())))

    # 5. マニフェスト
    if final:
        for k in ("contract_version", "skill_version", "run_id", "mode", "started_utc", "finished_utc",
                  "state", "effective_config", "effective_config_sha256", "config_hash_method",
                  "tools", "redaction_rules_version", "input_run_ids", "sources", "counts"):
            if k not in meta:
                errors.append("manifest.json: 欠けている項目 %s" % k)
        if meta.get("contract_version") != CONTRACT_VERSION:
            errors.append("manifest.json: 出力契約の版が %s でない" % CONTRACT_VERSION)
        if meta.get("state") not in RUN_STATES:
            errors.append("manifest.json: 未定義のラン状態 %r" % (meta.get("state"),))
        if sha256_hex(canonical_json(meta.get("effective_config"))) != meta.get("effective_config_sha256"):
            errors.append("manifest.json: 実効設定のハッシュが再計算と一致しない")
        if meta.get("run_id") != d.name:
            errors.append("manifest.json: run_id とディレクトリ名が一致しない")
        c = meta.get("counts", {})
        if (c.get("evidence"), c.get("gaps"), c.get("correlations")) != (len(ev), len(gaps), len(cors)):
            errors.append("manifest.json: 件数が出力ファイルと一致しない")

    by_kind = {}
    for r in ev:
        by_kind[r.get("kind")] = by_kind.get(r.get("kind"), 0) + 1
    by_status = {}
    for r in cors:
        by_status[r.get("status")] = by_status.get(r.get("status"), 0) + 1
    summary = {"run_id": meta.get("run_id"), "final": final, "evidence": len(ev), "gaps": len(gaps),
               "correlations": len(cors), "by_kind": by_kind, "by_status": by_status,
               "sources": {sid: s.get("state") for sid, s in sources.items()}}
    return errors, warnings, summary


__all__ = ["validate_run", "REPORT_HEADINGS", "TODO_MARK", "load_index"]
