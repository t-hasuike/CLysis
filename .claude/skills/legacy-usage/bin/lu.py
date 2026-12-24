#!/usr/bin/env python3
"""legacy-usage の実行入口。

  lu.py plan     CONFIG [--mode MODE]      設定を検証し、実効スコープを表示する（外部アクセスも書き込みもしない）
  lu.py init     CONFIG --mode MODE        新規ランを作る（MODE: dynamic / correlate / all）
  lu.py record   RUN_DIR                   コード側の記録（/legacy-decode の出力）を受け取る
  lu.py dynamic  RUN_DIR                   CloudWatch のログ・メトリクスを読み取り、集計の証拠を作る
  lu.py add      RUN_DIR FILE|-            記録から拾った事実と照合の判断（JSONL）を検証して追記する
  lu.py report   RUN_DIR                   report.md の雛形を作る。既にあれば件数の行と表だけを更新する
  lu.py status   RUN_DIR                   件数と状態、次の手順を表示する
  lu.py validate RUN_DIR                   出力を検証する（確定済みのランにも使える）
  lu.py finalize RUN_DIR                   検証し、作業領域を消し、manifest.json を最後に書く
  lu.py clean    RUN_DIR                   未確定ランの作業領域（_work）だけを消す

引数はデータとして扱う。シェルを介したコマンド実行はしない。終了コード: 0 成功 / 1 検証エラー / 2 設定・使い方の誤り。
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lulib import authoring, coderecord, config, cwlogs, cwmetrics, finish  # noqa: E402
from lulib.common import CONTRACT_VERSION, LUError  # noqa: E402
from lulib.store import Run  # noqa: E402
from lulib.validate import validate_run  # noqa: E402

MODES = ("dynamic", "correlate", "all")
_OPENED = []  # このコマンドで開いたラン。終わりに排他ロックを外す


def out(*lines):
    for line in lines:
        print(line)


def _load(cfg_path, cwd):
    cfg = config.load(cfg_path, cwd)
    effective, probs, unusable = config.validate(cfg, cwd)
    return cfg, effective, probs, unusable


def _check_inputs(effective, cwd):
    """correlate の入力ランを検証する。[{run_id, path, state}] と問題の一覧を返す。"""
    runs, problems = [], []
    for rel in effective["correlation_inputs"]:
        d = Path(cwd) / rel
        if not config.inside(cwd, d) or not (d / "manifest.json").is_file():
            problems.append("%s: 確定済みのラン（manifest.json あり）ではない" % rel)
            continue
        m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        if m.get("contract_version") != CONTRACT_VERSION:
            problems.append("%s: 出力契約の版が %s でない" % (rel, CONTRACT_VERSION))
            continue
        if m.get("state") == "failed":
            problems.append("%s: 失敗したランは入力にできない" % rel)
            continue
        errs, _, _ = validate_run(d, cwd)
        if errs:
            problems.append("%s: 検証エラー %d 件（例: %s）" % (rel, len(errs), errs[0]))
            continue
        runs.append({"run_id": m["run_id"], "path": rel, "state": m["state"]})
    return runs, problems


def _mode_problem(effective, mode, inputs=None):
    if mode == "correlate":
        if not effective["correlation_pairs"]:
            return "correlate には correlation_pairs が必要"
        if not inputs:
            return "correlate には検証を通る correlation_inputs が 1 件以上必要"
        if not config.sources_for_mode(effective, mode):
            return "correlate には有効な code-record のソースが 1 件以上必要"
        return None
    sources = config.sources_for_mode(effective, mode)
    if sources and all(s["type"] == "code-record" for s in sources):
        return "%s には、本番側の有効なソース（ログか利用量）が 1 件以上必要" % mode
    if not sources:
        return "%s モードで収集できる有効なソースが無い（enabled と設定値を確認する）" % mode
    return None


def cmd_plan(a, cwd):
    _, effective, probs, unusable = _load(a.config, cwd)
    mode = a.mode or "all"
    out("== 収集計画（外部アクセスなし・書き込みなし） ==", "モード: %s / 出力先: %s/<新規ラン>" % (mode, effective["output_root"]),
        "実効設定の SHA-256: %s" % config.config_hash(effective), "")
    for s in effective["sources"]:
        lim = ", ".join("%s=%s" % kv for kv in sorted(s.get("limits", {}).items()))
        if s["type"] == "code-record":
            out("[%s] コード側の記録 %s @ %s" % (s["id"], s["repository"], s["commit_sha"]),
                "  記録: %s（遠隔アクセスなし）" % s["record"])
        elif s["type"] == "cloudwatch-logs":
            w = s["window"]
            out("[%s] CloudWatch Logs %s / %s（%s）" % (s["id"], s["account_id"], s["region"], s["environment"]),
                "  グループ: %s" % ", ".join(g["name"] for g in s["groups"]),
                "  期間: %s 以上 %s 未満 / 自由文の扱い: %s" % (w["start_utc"], w["end_utc"], s.get("message_mode", "structured")),
                "  認証前提: プロファイル %s。対象グループに絞った logs:FilterLogEvents。boto3 が必要" % s["profile"])
        else:
            w = s["window"]
            out("[%s] CloudWatch メトリクス %s / %s（%s）" % (s["id"], s["account_id"], s["region"], s["environment"]),
                "  メトリクス: %s" % ", ".join(m["label"] for m in s["metrics"]),
                "  期間: %s 以上 %s 未満 / 粒度 %d 秒" % (w["start_utc"], w["end_utc"], s["period_seconds"]),
                "  認証前提: プロファイル %s。cloudwatch:GetMetricData。boto3 が必要" % s["profile"])
        out(*(["  上限: %s" % lim] if lim else []), "")
    out("照合ペア: %s" % (", ".join("%s × %s" % (p["static_source_id"], p["dynamic_source_id"])
                                 for p in effective["correlation_pairs"]) or "なし"))
    notes = [p for p in probs if p["level"] != "info"]
    disabled = [p["source_id"] for p in probs if p["code"] == "disabled"]
    if disabled:
        out("無効のため接続しないソース: %s" % ", ".join(disabled))
    inputs, in_problems = _check_inputs(effective, cwd) if mode == "correlate" else ([], [])
    block = _mode_problem(effective, mode, inputs)
    if notes or in_problems or block:
        out("", "== 未解決項目 ==")
        for p in notes:
            out("- [%s] %s" % (p["source_id"], p["message"]))
        for p in in_problems:
            out("- [correlation_inputs] %s" % p)
        if block:
            out("- %s" % block)
    else:
        out("", "未解決項目: なし")
    return 2 if block else 0


def cmd_init(a, cwd):
    _, effective, probs, unusable = _load(a.config, cwd)
    inputs, in_problems = _check_inputs(effective, cwd) if a.mode == "correlate" else ([], [])
    for p in in_problems:
        out("入力ランの問題: %s" % p)
    block = _mode_problem(effective, a.mode, inputs)
    if block:
        raise LUError(block)
    scoped = dict(effective, sources=config.sources_for_mode(effective, a.mode))
    run = Run.create(cwd, scoped, config.config_hash(scoped), a.mode, unusable, inputs)
    _OPENED.append(run)
    if a.mode == "correlate":
        for inp in inputs:  # 入力ランの欠損を参照付きで引き継ぐ
            for line in (Path(cwd) / inp["path"] / "gaps.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    g = json.loads(line)
                    run.add_gap(g["source_id"], g["scope"], g["reason"], g["impact"], g["next_check"],
                                propagated_from={"run_id": inp["run_id"], "id": g["id"]})
        for p in in_problems:
            run.add_gap(None, "入力ラン " + p.split(":")[0], "version_mismatch",
                        "この入力ランは照合に使っていない: " + p, "入力ランを作り直すか一覧から外す")
        run.save()
    out("RUN_DIR=%s" % os.path.relpath(run.dir, cwd), "run_id=%s" % run.run_id,
        "対象ソース: %s" % (", ".join(run.state["sources"]) or "（照合のみ）"))
    return 0


def _open(run_dir, cwd):
    run = Run.open(run_dir, cwd)
    _OPENED.append(run)
    if run.recovered:
        out("前回の %s は途中で止まっていた。その分の記録を取り消した" % run.recovered)
    return run


def _guarded(run, label, fn, drop=None):
    """追記を伴う処理を実行する。途中で止まったら、始める前の状態に戻してから知らせる。"""
    run.begin(label, drop)
    try:
        result = fn()
    except LUError:
        run.rollback()
        raise
    except BaseException as e:
        run.rollback()
        if isinstance(e, Exception):
            raise LUError("%s が途中で止まった（%s）。その分の記録は取り消した。同じコマンドで再実行できる"
                          % (label, type(e).__name__))
        raise
    run.commit()
    return result


def _collect(run, kinds, fn_for):
    done = 0
    for sid, st in list(run.state["sources"].items()):
        if st["type"] not in kinds:
            continue
        if st["state"] is not None:
            out("[%s] 収集済み（%s）。同じランでは再取得しない" % (sid, st["state"]))
            continue
        state = _guarded(run, "ソース %s の収集" % sid,
                         lambda: fn_for(st["type"])(run, run.source_cfg(sid)), drop=("records", sid))
        done += 1
        out("[%s] 状態: %s / 要求 %d 回 / 欠損 %d 件" % (sid, state, run.src(sid)["requests_used"],
                                                 len(run.src(sid).get("gap_ids", []))))
    return done


def cmd_record(a, cwd):
    run = _open(a.run_dir, cwd)
    _collect(run, {"code-record"}, lambda t: coderecord.collect)
    for sid, st in run.state["sources"].items():
        if st.get("record"):
            out("", "[%s] 記録の写し（伏せ字済み。確定時に削除される）: %s（%d 行。引用できるのは %d〜%d 行の節。版の証拠 %s）" % (
                sid, os.path.join(os.path.relpath(run.dir, cwd), st["record"]["work_path"]),
                st["record"]["line_count"], *st["record"]["section"], st["evidence_id"]))
    out("", "次: 写しを読み、照合に使う入口などを JSONL にして add で追記する（書式は reference/output.md）")
    return 0


def cmd_dynamic(a, cwd):
    run = _open(a.run_dir, cwd)
    fns = {"cloudwatch-logs": cwlogs.collect, "cloudwatch-metrics": cwmetrics.collect}
    _collect(run, set(fns), lambda t: fns[t])
    out("", "次: evidence.jsonl の本番側の証拠を読み、コード側の証拠との照合を add で追記する")
    return 0


def cmd_add(a, cwd):
    run = _open(a.run_dir, cwd)
    if a.file == "-":
        text = sys.stdin.read()
    else:
        p = Path(a.file) if os.path.isabs(a.file) else Path(cwd) / a.file
        if not config.inside(run.dir, p):
            raise LUError("追記用のファイルはランの _work/ の中に置く: %s" % a.file)
        text = p.read_text(encoding="utf-8")
    ids, errors = _guarded(run, "追記", lambda: authoring.add_records(run, text))
    if errors:
        out("追記しなかった（%d 件の誤り。直して全体を再実行する）:" % len(errors), *("- " + e for e in errors))
        return 1
    out("追記した ID: %s" % (", ".join(ids) or "なし"))
    return 0


def cmd_report(a, cwd):
    run = _open(a.run_dir, cwd)
    path, changed = finish.write_report_skeleton(run)
    if changed is None:
        out("雛形を作った: %s" % os.path.relpath(path, cwd), "次: TODO のコメントをすべて本文に置き換えてから finalize する")
    elif changed:
        out("件数の行と表を今の出力に合わせて更新した（%s）: %s" % (", ".join(changed), os.path.relpath(path, cwd)),
            "本文は変えていない。足した欠損・照合に触れる文が要れば書き足してから finalize する")
    else:
        out("更新する箇所は無い: %s" % os.path.relpath(path, cwd))
    return 0


def _print_validation(errors, warnings, summary):
    out("証拠 %s / 欠損 %s / 照合 %s" % (summary.get("evidence"), summary.get("gaps"), summary.get("correlations")),
        "ソース状態: %s" % json.dumps(summary.get("sources", {}), ensure_ascii=False),
        "種別ごとの件数: %s" % json.dumps(summary.get("by_kind", {}), ensure_ascii=False, sort_keys=True),
        "照合の状態: %s" % json.dumps(summary.get("by_status", {}), ensure_ascii=False, sort_keys=True))
    for w in warnings:
        out("注意: %s" % w)
    for e in errors:
        out("エラー: %s" % e)


def cmd_status(a, cwd):
    if not config.inside(cwd, Path(cwd) / a.run_dir):
        raise LUError("作業ディレクトリの外のランは読まない")
    errors, warnings, summary = validate_run(Path(cwd) / a.run_dir, cwd)
    _print_validation(errors, warnings, summary)
    return 0


def cmd_validate(a, cwd):
    d = Path(cwd) / a.run_dir
    if not config.inside(cwd, d):
        raise LUError("作業ディレクトリの外のランは読まない")
    errors, warnings, summary = validate_run(d, cwd)
    _print_validation(errors, warnings, summary)
    out("検証: %s" % ("エラー %d 件" % len(errors) if errors else "合格"))
    return 1 if errors else 0


def cmd_finalize(a, cwd):
    run = _open(a.run_dir, cwd)
    ok, errors, warnings, summary = finish.finalize(run)
    _print_validation(errors, [w for w in warnings if "未確定" not in w], summary)
    if not ok:
        out("確定しなかった。エラーを直すか、直せないものは欠損として add で記録してから再実行する")
        return 1
    out("確定した: %s（ラン状態: %s）" % (os.path.relpath(run.dir, cwd), summary["state"]))
    return 0


def cmd_clean(a, cwd):
    run = _open(a.run_dir, cwd)
    run.drop_work()
    out("作業領域を削除した。このランは manifest.json が無いので不完全として残る: %s" % a.run_dir)
    return 0


def main(argv=None, cwd=None):
    p = argparse.ArgumentParser(prog="lu.py", description="legacy-usage（本番の記録の収集と、コード側の記録との照合）")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("plan"); s.add_argument("config"); s.add_argument("--mode", choices=MODES)
    s = sub.add_parser("init"); s.add_argument("config"); s.add_argument("--mode", choices=MODES, required=True)
    for name in ("record", "dynamic", "report", "status", "validate", "finalize", "clean"):
        sub.add_parser(name).add_argument("run_dir")
    s = sub.add_parser("add"); s.add_argument("run_dir"); s.add_argument("file")
    a = p.parse_args(argv)
    cwd = cwd or os.getcwd()
    try:
        return globals()["cmd_" + a.cmd](a, cwd)
    except LUError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 2
    finally:
        while _OPENED:
            _OPENED.pop().close()


if __name__ == "__main__":
    sys.exit(main())
