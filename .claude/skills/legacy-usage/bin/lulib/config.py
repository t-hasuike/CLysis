"""設定 JSON の読み込みと検証。ネットワークにもファイル書き込みにも触れない。"""
import json
import re
from pathlib import Path

from .common import (CONTRACT_VERSION, DYNAMIC_TYPES, LUError, STATIC_TYPES,
                     SUPPORTED_TYPES, canonical_json, parse_utc, sha256_hex)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
ACCOUNT_RE = re.compile(r"^\d{12}$")
REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-\d$")
GROUP_RE = re.compile(r"^[A-Za-z0-9._/#-]{1,512}$")
NAME_RE = re.compile(r"^[A-Za-z0-9._/# :-]{1,255}$")
STATS = {"Sum", "Average", "Maximum", "Minimum", "SampleCount"}
MESSAGE_MODES = {"structured", "template"}


def _placeholder(v):
    return isinstance(v, str) and ("YOUR-" in v or v.strip() == "")


def _pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def safe_relpath(p):
    """プロジェクト相対で、上位へ出ないパスか。"""
    if not isinstance(p, str) or not p or p.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", p):
        return False
    return ".." not in re.split(r"[\\/]", p)


def inside(base, target):
    """シンボリックリンク解決後に target が base の内側にあるか。"""
    base_r, target_r = Path(base).resolve(), Path(target).resolve()
    return target_r == base_r or base_r in target_r.parents


def load(path, cwd):
    p = Path(path)
    if not p.is_absolute():
        p = Path(cwd) / p
    if not inside(cwd, p):
        raise LUError("設定ファイルは作業ディレクトリの内側に置く: %s" % path)
    if not p.is_file():
        raise LUError("設定ファイルがない: %s（config.example.json をコピーして作る）" % path)
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise LUError("設定 JSON を解析できない: %s" % e)
    if not isinstance(cfg, dict):
        raise LUError("設定のルートはオブジェクトにする")
    return cfg


class Problems(list):
    def add(self, level, source_id, code, message):
        self.append({"level": level, "source_id": source_id, "code": code, "message": message})

    def errors(self, source_id="*"):
        return [p for p in self if p["level"] == "error" and (source_id == "*" or p["source_id"] == source_id)]


def _window(obj, sid, probs, label):
    if not isinstance(obj, dict):
        probs.add("error", sid, "window", "%s に start_utc / end_utc が必要" % label)
        return
    try:
        s, e = parse_utc(obj.get("start_utc")), parse_utc(obj.get("end_utc"))
    except LUError as ex:
        probs.add("error", sid, "window", "%s: %s" % (label, ex))
        return
    if not s < e:
        probs.add("error", sid, "window", "%s: 開始は終了より前にする（開始を含み終了を含まない）" % label)


def _limits(obj, keys, sid, probs):
    if not isinstance(obj, dict):
        probs.add("error", sid, "limits", "limits が必要: %s" % ", ".join(keys))
        return
    for k in keys:
        if not _pos_int(obj.get(k)):
            probs.add("error", sid, "limits", "limits.%s は正の整数にする" % k)


def _code_record(s, sid, probs):
    repo = s.get("repository")
    if _placeholder(repo) or not isinstance(repo, str) or not REPO_RE.match(repo):
        probs.add("error", sid, "repository", "repository は実在する owner/repo にする")
    sha = s.get("commit_sha")
    if not isinstance(sha, str) or not SHA_RE.match(sha) or not sha.strip("0"):
        probs.add("error", sid, "commit_sha", "commit_sha は記録が読んだ版の完全なコミット SHA にする")
    if "limits" in s:
        probs.add("error", sid, "limits", "code-record に limits は書かない")
    rec = s.get("record")
    if _placeholder(rec) or not safe_relpath(rec) or not rec.endswith(".md"):
        probs.add("error", sid, "record", "record は /legacy-decode の記録（.md）のプロジェクト相対パスにする")


def _aws_common(s, sid, probs):
    if _placeholder(s.get("profile")) or not isinstance(s.get("profile"), str):
        probs.add("error", sid, "profile", "profile は実在する読み取り専用プロファイル名にする")
    acct = s.get("account_id")
    if not isinstance(acct, str) or not ACCOUNT_RE.match(acct) or acct == "0" * 12:
        probs.add("error", sid, "account_id", "account_id は実際の 12 桁の文字列にする")
    if not isinstance(s.get("region"), str) or not REGION_RE.match(s["region"]):
        probs.add("error", sid, "region", "region が不正（例: ap-northeast-1）")
    if _placeholder(s.get("environment")) or not isinstance(s.get("environment"), str):
        probs.add("error", sid, "environment", "environment は利用者が指定する環境ラベル（例: production）")
    _window(s.get("window"), sid, probs, "window")


def _cw_logs(s, sid, probs):
    _aws_common(s, sid, probs)
    groups = s.get("groups")
    if not isinstance(groups, list) or not groups:
        probs.add("error", sid, "groups", "groups に完全なロググループ名を 1 つ以上書く（探索はしない）")
        groups = []
    seen = set()
    for g in groups:
        name = g.get("name") if isinstance(g, dict) else None
        if _placeholder(name) or not isinstance(name, str) or not GROUP_RE.match(name):
            probs.add("error", sid, "groups", "ロググループ名が不正または例示値のまま: %r" % (name,))
            continue
        if name in seen:
            probs.add("error", sid, "groups", "ロググループ名が重複: %s" % name)
        seen.add(name)
        for k in ("stream_prefix", "filter_pattern"):
            if g.get(k) is not None and not isinstance(g.get(k), str):
                probs.add("error", sid, "groups", "%s は文字列か null にする" % k)
    mode = s.get("message_mode", "structured")
    if mode not in MESSAGE_MODES:
        probs.add("error", sid, "message_mode", "message_mode は structured か template")
    _limits(s.get("limits"), ("max_pages_per_group", "max_events_per_group", "max_requests"), sid, probs)


def _cw_metrics(s, sid, probs):
    _aws_common(s, sid, probs)
    metrics = s.get("metrics")
    if not isinstance(metrics, list) or not metrics or len(metrics) > 500:
        probs.add("error", sid, "metrics", "metrics は 1〜500 件の配列にする")
        metrics = []
    labels = set()
    for m in metrics:
        if not isinstance(m, dict):
            probs.add("error", sid, "metrics", "metrics の要素はオブジェクトにする")
            continue
        label = m.get("label")
        if not isinstance(label, str) or not ID_RE.match(label) or label in labels:
            probs.add("error", sid, "metrics", "label は一意な英小文字・数字・_- にする: %r" % (label,))
        labels.add(label)
        for k in ("namespace", "metric_name"):
            if _placeholder(m.get(k)) or not isinstance(m.get(k), str) or not NAME_RE.match(m[k]):
                probs.add("error", sid, "metrics", "%s が不正または例示値のまま: %r" % (k, m.get(k)))
        dims = m.get("dimensions", {})
        if not isinstance(dims, dict) or len(dims) > 30 or not all(
                isinstance(k, str) and isinstance(v, str) and not _placeholder(v) for k, v in dims.items()):
            probs.add("error", sid, "metrics", "dimensions は文字列の対応表にする（例示値を残さない）")
        if m.get("stat") not in STATS:
            probs.add("error", sid, "metrics", "stat は %s のいずれか" % ", ".join(sorted(STATS)))
    period = s.get("period_seconds")
    if not _pos_int(period) or period % 60:
        probs.add("error", sid, "period_seconds", "period_seconds は 60 の倍数にする")
    _limits(s.get("limits"), ("max_requests", "max_datapoints"), sid, probs)
    if not probs.errors(sid):
        w = s["window"]
        span = (parse_utc(w["end_utc"]) - parse_utc(w["start_utc"])).total_seconds()
        expected = int(-(-span // period)) * len(metrics)
        if expected > s["limits"]["max_datapoints"]:
            probs.add("error", sid, "limits", "想定データポイント %d が max_datapoints を超える。期間・粒度・上限を見直す" % expected)


_CHECKS = {"code-record": _code_record, "cloudwatch-logs": _cw_logs, "cloudwatch-metrics": _cw_metrics}


def validate(cfg, cwd):
    """(effective, problems, unusable) を返す。effective は収集に使える部分だけの設定。致命的な誤りは LUError。"""
    probs = Problems()
    if cfg.get("schema_version") != CONTRACT_VERSION:
        raise LUError("schema_version は \"%s\" にする（現在: %r）" % (CONTRACT_VERSION, cfg.get("schema_version")))
    root = cfg.get("output_root")
    if not safe_relpath(root) or not inside(cwd, Path(cwd) / root):
        raise LUError("output_root は作業ディレクトリ内の相対パスにする: %r" % (root,))
    sources = cfg.get("sources")
    if not isinstance(sources, list) or not sources:
        raise LUError("sources に 1 件以上のソースを書く")
    ids = [s.get("id") if isinstance(s, dict) else None for s in sources]
    for i in ids:
        if not isinstance(i, str) or not ID_RE.match(i):
            raise LUError("ソース ID が不正: %r（英小文字・数字・_-）" % (i,))
    if len(set(ids)) != len(ids):
        raise LUError("ソース ID が重複している")

    usable, types = [], {}
    for s in sources:
        sid, typ = s["id"], s.get("type")
        types[sid] = typ
        if s.get("enabled") is not True:
            probs.add("info", sid, "disabled", "enabled が true でないため接続しない")
            continue
        if typ not in SUPPORTED_TYPES:
            probs.add("error", sid, "unsupported_source", "未対応のソース種別: %r" % (typ,))
            continue
        _CHECKS[typ](s, sid, probs)
        if not probs.errors(sid):
            usable.append(s)

    usable_ids = {s["id"] for s in usable}
    pairs = cfg.get("correlation_pairs", [])
    if not isinstance(pairs, list):
        raise LUError("correlation_pairs は配列にする")
    eff_pairs = []
    for p in pairs:
        a, b = (p or {}).get("static_source_id"), (p or {}).get("dynamic_source_id")
        if types.get(a) not in STATIC_TYPES or types.get(b) not in DYNAMIC_TYPES:
            raise LUError("照合ペアは 静的ソース ID と 動的ソース ID の組にする: %r" % (p,))
        eff_pairs.append({"static_source_id": a, "dynamic_source_id": b})
    inputs = cfg.get("correlation_inputs", [])
    if not isinstance(inputs, list) or not all(safe_relpath(i) for i in inputs):
        raise LUError("correlation_inputs はプロジェクト相対パスの配列にする")

    effective = {
        "schema_version": CONTRACT_VERSION,
        "output_root": root,
        "sources": usable,
        "correlation_pairs": eff_pairs,
        "correlation_inputs": inputs,
    }
    unusable = [{"id": s["id"], "type": s.get("type"),
                 "problems": [p["message"] for p in probs.errors(s["id"])]}
                for s in sources if s.get("enabled") is True and s["id"] not in usable_ids]
    return effective, probs, unusable


def config_hash(effective):
    return sha256_hex(canonical_json(effective))


def sources_for_mode(effective, mode):
    srcs = effective["sources"]
    if mode == "correlate":
        return [s for s in srcs if s["type"] in STATIC_TYPES]
    if mode == "dynamic":
        return [s for s in srcs if s["type"] in DYNAMIC_TYPES]
    if mode == "all":
        return list(srcs)
    return []
