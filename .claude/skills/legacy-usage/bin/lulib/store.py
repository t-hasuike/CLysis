"""ランの作成・状態管理・記録の追記。永続的な書き込みは新規ランのディレクトリ内だけ。"""
import copy
import json
import os
import re
import secrets
import shutil
from pathlib import Path

from . import redact
from .common import (CONTRACT_VERSION, GAP_REASONS, KINDS, LUError, SKILL_VERSION,
                     SUPPORTED_TYPES, iso, now_utc)
from .config import inside

try:
    import fcntl
except ImportError:  # Windows。排他はかけない（同じランへの同時実行を避けるのは利用者）
    fcntl = None

LOCK_NAME = ".lock"

RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}$")
FILES = ("evidence.jsonl", "gaps.jsonl", "correlations.jsonl")
# マスキング対象から外す構造的な値（パス・URL・識別子）。値の形は各収集器が検証する。
STRUCTURAL_KEYS = {
    "path", "repository", "commit_sha", "group",
    "event_id", "namespace", "metric_name", "run_id", "id", "type", "account_id", "region",
}


def mask_obj(obj, counts, key=None):
    """入れ子の値のうち文字列をマスキングする。構造的なキーは対象外。"""
    if isinstance(obj, dict):
        return {k: mask_obj(v, counts, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_obj(v, counts, key) for v in obj]
    if isinstance(obj, str) and key not in STRUCTURAL_KEYS:
        out, c = redact.mask_text(obj)
        redact.merge_counts(counts, c)
        return out
    return obj


class Run:
    def __init__(self, run_dir, cwd):
        self.cwd = Path(cwd)
        self.dir = Path(run_dir) if Path(run_dir).is_absolute() else self.cwd / run_dir
        self.work = self.dir / "_work"
        self.state_path = self.work / "state.json"
        self.state = None
        self.recovered = None
        self._lock = None

    # ---- 作成と再開 ----
    @classmethod
    def create(cls, cwd, effective, cfg_hash, mode, unusable=(), input_runs=()):
        root = Path(cwd) / effective["output_root"]
        if not inside(cwd, root):
            raise LUError("output_root が作業ディレクトリの外を指している")
        root.mkdir(parents=True, exist_ok=True)
        started = now_utc()
        run_id = started.strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
        run = cls(root / run_id, cwd)
        run.dir.mkdir()  # 既存ランは上書きしない（存在すれば失敗）
        run.work.mkdir()
        run.acquire()
        for name in FILES:
            (run.dir / name).write_text("", encoding="utf-8")
        run.state = {
            "contract_version": CONTRACT_VERSION, "skill_version": SKILL_VERSION,
            "run_id": run_id, "mode": mode, "started_utc": iso(started),
            "effective_config": effective, "effective_config_sha256": cfg_hash,
            "input_runs": list(input_runs), "counters": {"E": 0, "G": 0, "C": 0},
            "sources": {}, "tools": {}, "steps_done": [],
        }
        for s in effective["sources"]:
            run.state["sources"][s["id"]] = {
                "type": s["type"], "state": None, "operations": [], "requests_used": 0,
                "counts": {}, "pinned": None, "collected_at_utc": None,
            }
        for u in unusable:
            reason = "config_invalid" if u["type"] in SUPPORTED_TYPES else "unsupported_source"
            run.add_gap(None, "ソース %s（%s）" % (u["id"], u["type"]), reason,
                        "このソースは収集していない: " + " / ".join(u["problems"])[:400],
                        "設定を直して新規ランで再実行する")
        run.save()
        return run

    @classmethod
    def open(cls, run_dir, cwd):
        run = cls(run_dir, cwd)
        if not inside(cwd, run.dir) or not RUN_ID_RE.match(run.dir.name):
            raise LUError("ランのディレクトリではない、または作業ディレクトリの外: %s" % run_dir)
        if (run.dir / "manifest.json").exists():
            raise LUError("このランは確定済み（manifest.json あり）。既存ランは編集しない")
        if not run.state_path.is_file():
            raise LUError("ランの作業状態がない: %s" % run.state_path)
        run.acquire()  # 別の実行がこのランを使っていれば、ここで止まる
        run.state = json.loads(run.state_path.read_text(encoding="utf-8"))
        # 排他が取れた = 前の実行は終わっている。追記が途中で止まっていれば、その分を取り消す
        run.recovered = run.rollback()
        return run

    # ---- 同じランへの同時実行の排他 ----
    def acquire(self):
        """作業領域の排他ロックを取る。取れなければ LUError。プロセスが終われば OS が外す。"""
        if fcntl is None or self._lock is not None:
            return
        f = open(self.work / LOCK_NAME, "a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise LUError("このランは別の実行が使っている（実行中）。終わってから実行する: %s" % self.dir.name)
        self._lock = f

    def close(self):
        """排他ロックを外す。"""
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    def save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.state_path)

    # ---- 途中で止まった追記の取り消し ----
    def begin(self, label, drop=None):
        """追記を始める前に戻り先（各ファイルの長さ、採番、ソース状態）を保存する。

        commit の前に止まった場合、次に open したとき（または rollback を呼んだとき）にここまで戻る。
        drop は、戻すときに消す作業領域内のディレクトリ（相対パスの各部分）。"""
        self.state.pop("pending", None)
        self.state["pending"] = {
            "label": label, "drop": list(drop or []),
            "sizes": {name: (self.dir / name).stat().st_size for name in FILES},
            "counters": dict(self.state["counters"]),
            "sources": copy.deepcopy(self.state["sources"]),
            "tools": dict(self.state["tools"]),
        }
        self.save()

    def commit(self):
        self.state.pop("pending", None)
        self.save()

    def rollback(self):
        """保存した戻り先まで戻す。戻したら、その追記の名前を返す。戻り先が無ければ None。"""
        p = self.state.get("pending")
        if not p:
            return None
        for name in FILES:  # 戻すのはこの 3 つだけ。保存された名前は使わない
            size = p["sizes"].get(name)
            path = self.dir / name
            if isinstance(size, int) and 0 <= size < path.stat().st_size:
                with open(path, "r+b") as f:
                    f.truncate(size)
        if p["drop"]:
            d = self.work.joinpath(*p["drop"])
            if inside(self.work, d) and d != self.work and d.is_dir():
                shutil.rmtree(d)
        self.state["counters"], self.state["sources"] = p["counters"], p["sources"]
        self.state["tools"] = p["tools"]
        del self.state["pending"]
        self.save()
        return p["label"]

    # ---- 参照 ----
    @property
    def run_id(self):
        return self.state["run_id"]

    def source_cfg(self, sid):
        for s in self.state["effective_config"]["sources"]:
            if s["id"] == sid:
                return s
        raise LUError("このランに無いソース ID: %s" % sid)

    def src(self, sid):
        return self.state["sources"][sid]

    def read_jsonl(self, name):
        path = self.dir / name
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    # ---- 追記 ----
    def _next(self, prefix):
        self.state["counters"][prefix] += 1
        return "%s-%04d" % (prefix, self.state["counters"][prefix])

    def _append(self, name, rec):
        with open(self.dir / name, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")

    def add_evidence(self, source_id, kind, locator, observation, data=None, version=None,
                     origin="script", extra_redactions=None):
        if kind not in KINDS:
            raise LUError("未定義の証拠種別: %s" % kind)
        counts = dict(extra_redactions or {})
        rec = {
            "id": self._next("E"), "source_id": source_id, "kind": kind,
            "locator": mask_obj(locator, counts),
            "version": version, "collected_at_utc": iso(now_utc()),
            "observation": mask_obj(str(observation)[:600], counts),
            "data": mask_obj(data or {}, counts),
            "redactions": redact.redactions_list(counts), "origin": origin,
        }
        self._append("evidence.jsonl", rec)
        return rec["id"]

    def add_gap(self, source_id, scope, reason, impact, next_check, propagated_from=None):
        if reason not in GAP_REASONS:
            raise LUError("未定義の欠損理由: %s" % reason)
        counts = {}
        rec = {
            "id": self._next("G"), "source_id": source_id,
            "scope": mask_obj(str(scope)[:400], counts), "reason": reason,
            "impact": mask_obj(str(impact)[:600], counts),
            "next_check": mask_obj(str(next_check)[:400], counts),
        }
        if propagated_from:
            rec["propagated_from"] = propagated_from
        self._append("gaps.jsonl", rec)
        return rec["id"]

    def add_correlation(self, rec):
        counts = {}
        out = mask_obj(rec, counts)
        out["id"] = self._next("C")
        self._append("correlations.jsonl", out)
        return out["id"]

    def log_op(self, sid, name, params=None, pages=0, items=0):
        self.src(sid)["operations"].append(
            {"name": name, "params": params or {}, "pages": pages, "items": items})

    def set_state(self, sid, state, **fields):
        src = self.src(sid)
        src["state"] = state
        src["collected_at_utc"] = iso(now_utc())
        src.update(fields)

    # ---- 一時領域 ----
    def work_file(self, *parts):
        p = self.work.joinpath(*parts)
        if not inside(self.work, p):
            raise LUError("作業領域の外へ出るパス: %s" % "/".join(parts))
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def drop_work(self):
        if self.work.exists():
            shutil.rmtree(self.work)
