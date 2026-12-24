"""レポートの雛形と、ランの確定（検証 → 作業領域の削除 → マニフェストを最後に書く）。"""
import json
import os
import platform

from .common import (CONTRACT_VERSION, HASH_METHOD, LUError, REDACTION_VERSION, SKILL_VERSION,
                     iso, now_utc)
from . import reporting
from .validate import TODO_MARK, validate_run


def _target(src):
    if src["type"] == "code-record":
        return {"repository": src["repository"], "commit_sha": src["commit_sha"], "record": src["record"]}
    out = {"account_id": src["account_id"], "region": src["region"], "environment": src["environment"],
           "window": src["window"]}
    if src["type"] == "cloudwatch-logs":
        out["groups"] = [{"name": g["name"], "has_stream_prefix": bool(g.get("stream_prefix")),
                          "has_filter_pattern": bool(g.get("filter_pattern"))} for g in src["groups"]]
        out["message_mode"] = src.get("message_mode", "structured")
    else:
        out["metrics"] = [m["label"] for m in src["metrics"]]
        out["period_seconds"] = src["period_seconds"]
    return out


def write_report_skeleton(run):
    """雛形を作る。既にあれば、スクリプトが埋める部分（件数の行と表）だけを今の出力に合わせて更新する。

    (パス, 更新した部分の名前。新規作成なら None) を返す。"""
    path = run.dir / "report.md"
    st, ev = run.state, run.read_jsonl("evidence.jsonl")
    gaps, cors = run.read_jsonl("gaps.jsonl"), run.read_jsonl("correlations.jsonl")
    b = reporting.build(st, st["sources"], ev, gaps, cors)
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if not reporting.has_blocks(text):
            raise LUError("report.md は既にあり、スクリプトが更新できる印（AUTO）が無い。上書きしない（直接編集する）")
        text, changed = reporting.refresh(text, b)
        missing = [n for n in reporting.stale(text, b)]
        if missing:
            raise LUError("report.md の自動の部分が欠けている: %s（印を消した場合は元に戻す）" % ", ".join(missing))
        if changed:
            path.write_text(text, encoding="utf-8")
        return path, changed

    def auto(name):
        return reporting.block(name, b[name])

    L = ["# 証拠収集レポート %s" % run.run_id, "",
         "- モード: %s / 出力契約 %s / マスキング規則 v%s" % (st["mode"], CONTRACT_VERSION, REDACTION_VERSION),
         auto("counts"), "",
         "%s: 冒頭に結論を 1〜3 文で書く（何が分かり、何が分からなかったか）。主張には証拠 ID か欠損 ID を付ける -->" % TODO_MARK,
         "", "## 実効範囲", "", auto("scope"),
         "", "## 入口とログ", "", auto("kinds"),
         "", "%s: 記録にある入口（entrypoint / job / event_subscription）と、ログで観測した経路を、証拠 ID 付きで書く。"
             "仮説には根拠と確認方法を書く -->" % TODO_MARK,
         "", "## 利用量", "", auto("usage"),
         "", "%s: 利用量から言えること・言えないことを書く。データポイント 0 件を「利用なし」と断定しない -->" % TODO_MARK,
         "", "## 照合", "", auto("correlations"),
         "", "%s: verified / candidate / conflict / unmatched ごとに要点を書く。"
             "ログの未観測から処理の不存在を断定しない -->" % TODO_MARK,
         "", "## 欠損と影響", "", auto("gaps"),
         "", "## 次に確認する項目", "",
         "%s: 欠損の next_check と照合の uncertainties から、優先順に並べる -->" % TODO_MARK, ""]
    path.write_text("\n".join(L), encoding="utf-8")
    return path, None


def _run_state(run, n_ev, n_cor):
    states = [s.get("state") for s in run.state["sources"].values()]
    if run.state["mode"] == "correlate":
        if not n_cor:
            return "failed"
        used = states + [i.get("state") for i in run.state["input_runs"]]
        return "complete" if all(s in ("complete", "empty") for s in used) else "partial"
    if not states or all(s in ("failed", "skipped") for s in states) or not n_ev:
        return "failed"
    return "complete" if all(s in ("complete", "empty") for s in states) else "partial"


def finalize(run):
    """(確定できたか, errors, warnings, summary)。検証に失敗したら何も確定しない。"""
    errors, warnings, summary = validate_run(run.dir, run.cwd)
    if not (run.dir / "report.md").is_file():
        errors.append("report.md が無い（report で雛形を作り、本文を書く）")
    if errors:
        return False, errors, warnings, summary
    st = run.state
    sources = []
    for sid, s in st["sources"].items():
        src = run.source_cfg(sid)
        sources.append({
            "id": sid, "type": s["type"], "target": _target(src), "pinned": s.get("pinned"),
            "collected_at_utc": s.get("collected_at_utc"), "operations": s.get("operations", []),
            "counts": s.get("counts", {}), "limits": s.get("limits", src.get("limits", {})),
            "requests_used": s.get("requests_used", 0), "state": s.get("state"),
            "gap_ids": s.get("gap_ids", []),
        })
    tools = dict(st.get("tools", {}), python=platform.python_version())
    manifest = {
        "contract_version": CONTRACT_VERSION, "skill_version": SKILL_VERSION, "run_id": run.run_id,
        "mode": st["mode"], "started_utc": st["started_utc"], "finished_utc": iso(now_utc()),
        "state": _run_state(run, summary["evidence"], summary["correlations"]),
        "effective_config": st["effective_config"],
        "effective_config_sha256": st["effective_config_sha256"], "config_hash_method": HASH_METHOD,
        "tools": tools, "redaction_rules_version": REDACTION_VERSION,
        "input_run_ids": [i["run_id"] for i in st.get("input_runs", [])],
        "input_runs": st.get("input_runs", []), "sources": sources,
        "counts": {"evidence": summary["evidence"], "gaps": summary["gaps"],
                   "correlations": summary["correlations"], "by_kind": summary["by_kind"],
                   "by_status": summary["by_status"]},
    }
    run.drop_work()
    tmp = run.dir / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, run.dir / "manifest.json")
    errors, warnings, summary = validate_run(run.dir, run.cwd)
    summary["state"] = manifest["state"]
    return not errors, errors, warnings, summary
