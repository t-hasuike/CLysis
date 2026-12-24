"""CloudWatch Logs の動的収集。生のメッセージは保存も出力もせず、許可した形の集計だけを証拠にする。"""
import json
import re
import time

from . import aws, redact
from .common import ms_to_iso, parse_utc, to_ms

MIN_SUPPORT = 3        # 自由文テンプレートを記録する最小出現数
MAX_PER_KIND = 200     # 1 グループ・1 種別あたりの証拠の上限
_START = re.compile(r"^START RequestId: \S+ Version: (\S+)")
_REPORT = re.compile(r"^REPORT RequestId: \S+\s+Duration: ([\d.]+) ms")
_ACCESS = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/\S*?)(?:\s+HTTP/[\d.]+)?[\"']?(?:\s+(\d{3})\b)?(?=\s|$)")
_LEVEL = re.compile(r"^[A-Za-z]{3,10}$")

ALIASES = {
    "method": ("method", "httpmethod", "http_method", "request_method", "verb"),
    "path": ("path", "route", "uri", "url", "resource", "request_uri", "rawpath", "endpoint"),
    "status": ("status", "statuscode", "status_code", "http_status", "response_code"),
    "level": ("level", "severity", "log_level", "levelname"),
    "service": ("service", "app", "application", "function", "function_name", "component"),
    "handler": ("handler", "action", "controller", "operation", "job", "task", "command"),
    "event": ("event", "eventname", "event_name", "event_type", "eventtype"),
    "error": ("errortype", "error_type", "exception", "exception_class"),
    "version": ("version", "build", "commit", "git_sha", "gitsha", "release", "revision", "image_tag"),
    "message": ("message", "msg"),
}
NESTED = ("http", "request", "req", "response", "res")


class Bucket:
    def __init__(self):
        self.count, self.first, self.last, self.samples, self.status = 0, None, None, [], {}

    def add(self, ev, status=None):
        ts = ev["timestamp"]
        self.count += 1
        self.first = ts if self.first is None else min(self.first, ts)
        self.last = ts if self.last is None else max(self.last, ts)
        if len(self.samples) < 3:
            self.samples.append({"stream": ev.get("logStreamName"), "event_id": ev.get("eventId"),
                                 "timestamp_utc": ms_to_iso(ts),
                                 "ingestion_utc": ms_to_iso(ev["ingestionTime"]) if ev.get("ingestionTime") else None})
        if status is not None:
            self.status[str(status)] = self.status.get(str(status), 0) + 1

    def merge(self, other):
        self.count += other.count
        self.first = min(x for x in (self.first, other.first) if x is not None)
        self.last = max(x for x in (self.last, other.last) if x is not None)
        self.samples = (self.samples + other.samples)[:3]
        for k, v in other.status.items():
            self.status[k] = self.status.get(k, 0) + v


def _lookup(obj, names):
    low = {k.lower(): v for k, v in obj.items() if isinstance(k, str)}
    for n in names:
        if n in low and low[n] is not None and not isinstance(low[n], (dict, list)):
            return low[n]
    for c in NESTED:
        sub = low.get(c)
        if isinstance(sub, dict):
            sl = {k.lower(): v for k, v in sub.items() if isinstance(k, str)}
            for n in names:
                if n in sl and sl[n] is not None and not isinstance(sl[n], (dict, list)):
                    return sl[n]
    return None


class GroupAgg:
    def __init__(self, mode):
        self.mode = mode
        self.routes, self.events, self.templates, self.versions = {}, {}, {}, {}
        self.keys, self.levels = {}, {}
        self.n = {"json": 0, "text": 0, "platform": 0, "route": 0, "event": 0, "template": 0, "free_text": 0}
        self.lam = {"invocations": 0, "reports": 0, "cold_starts": 0, "timeouts": 0, "dur_sum": 0.0, "dur_max": 0.0}

    def _bucket(self, table, key):
        return table.setdefault(key, Bucket())

    def _report(self, dur, cold):
        self.lam["reports"] += 1
        self.lam["dur_sum"] += dur
        self.lam["dur_max"] = max(self.lam["dur_max"], dur)
        self.lam["cold_starts"] += 1 if cold else 0

    def _version(self, field, value, ev):
        v = redact.safe_ident(value, "version")
        if v:
            self._bucket(self.versions, (field, v)).add(ev)

    def feed(self, ev):
        msg = ev.get("message") or ""
        m = _START.match(msg)
        if m:
            self.n["platform"] += 1
            self.lam["invocations"] += 1
            self._version("lambda_version", m.group(1), ev)
            return
        m = _REPORT.match(msg)
        if m:
            self.n["platform"] += 1
            self._report(float(m.group(1)), "Init Duration:" in msg)
            return
        if msg.startswith(("END RequestId:", "INIT_START", "EXTENSION", "TELEMETRY")):
            self.n["platform"] += 1
            return
        if "Task timed out after" in msg:
            self.lam["timeouts"] += 1
        obj = None
        if msg.lstrip().startswith("{"):
            try:
                obj = json.loads(msg)
            except ValueError:
                obj = None
        if isinstance(obj, dict):
            self._feed_json(obj, ev)
        else:
            self._feed_text(msg, ev)

    def _feed_json(self, obj, ev):
        typ = obj.get("type")
        if isinstance(typ, str) and typ.startswith("platform."):
            self.n["platform"] += 1
            rec = obj.get("record") if isinstance(obj.get("record"), dict) else {}
            if typ == "platform.start":
                self.lam["invocations"] += 1
                self._version("lambda_version", rec.get("version"), ev)
            elif typ == "platform.report":
                met = rec.get("metrics") if isinstance(rec.get("metrics"), dict) else {}
                self._report(float(met.get("durationMs") or 0), "initDurationMs" in met)
            return
        self.n["json"] += 1
        for k in obj:
            name = redact.safe_ident(k, "key") or "<key>"
            self.keys[name] = self.keys.get(name, 0) + 1
        f = {name: _lookup(obj, al) for name, al in ALIASES.items()}
        level = str(f["level"]).upper() if isinstance(f["level"], str) and _LEVEL.match(f["level"]) else None
        if level:
            self.levels[level] = self.levels.get(level, 0) + 1
        self._version("log_field", f["version"], ev)
        method = str(f["method"]).upper() if isinstance(f["method"], str) else None
        path = redact.template_path(f["path"]) if isinstance(f["path"], str) else None
        status = f["status"] if isinstance(f["status"], int) and 100 <= f["status"] <= 599 else None
        if isinstance(f["status"], str) and re.fullmatch(r"[1-5]\d\d", f["status"]):
            status = int(f["status"])
        if method in redact.METHODS and path:
            self.n["route"] += 1
            self._bucket(self.routes, (method, path)).add(ev, status)
            return
        ident = tuple(redact.safe_ident(f[k]) for k in ("service", "handler", "event", "error"))
        if any(ident):
            self.n["event"] += 1
            self._bucket(self.events, (level,) + ident).add(ev, status)
            return
        self._free_text(f["message"], ev)

    def _feed_text(self, msg, ev):
        self.n["text"] += 1
        m = _ACCESS.search(msg)
        path = redact.template_path(m.group(2)) if m else None
        if m and path:
            self.n["route"] += 1
            self._bucket(self.routes, (m.group(1), path)).add(ev, int(m.group(3)) if m.group(3) else None)
            return
        self._free_text(msg, ev)

    def _free_text(self, msg, ev):
        if self.mode == "template" and isinstance(msg, str) and msg.strip():
            self._bucket(self.templates, redact.template_message(msg)).add(ev)
        else:
            self.n["free_text"] += 1


def _emit(run, src, group, agg, window):
    """集計を証拠にする。(採用件数, 秘匿件数) を返す。"""
    sid = src["id"]
    ver = {"window_start_utc": window[0], "window_end_utc": window[1],
           "environment": src["environment"], "runtime_version": None}

    def loc(bucket=None):
        d = dict(aws.base_locator(src, "cloudwatch_logs"), group=group)
        d["samples"] = bucket.samples if bucket else []
        return d

    def span(b):
        return {"count": b.count, "first_seen_utc": ms_to_iso(b.first), "last_seen_utc": ms_to_iso(b.last)}

    adopted, withheld, dropped = agg.n["platform"], agg.n["free_text"], 0
    mapping = redact.generalize_paths(set(agg.routes))
    routes = {}
    for key, b in agg.routes.items():
        new = mapping[key]
        if new in routes:
            routes[new].merge(b)
        else:
            routes[new] = b
    ranked = sorted(routes.items(), key=lambda kv: (-kv[1].count, kv[0]))
    for (method, path), b in ranked[:MAX_PER_KIND]:
        run.add_evidence(sid, "log_route", loc(b), "%s %s を %d 件観測" % (method, path, b.count),
                         data=dict(span(b), method=method, path=path, status_counts=b.status), version=ver)
        adopted += b.count
    dropped += sum(b.count for _, b in ranked[MAX_PER_KIND:])

    ranked = sorted(agg.events.items(), key=lambda kv: (-kv[1].count, str(kv[0])))
    for (level, service, handler, event, error), b in ranked[:MAX_PER_KIND]:
        fields = {"level": level, "service": service, "handler": handler, "event": event, "error_type": error}
        label = ", ".join("%s=%s" % (k, v) for k, v in fields.items() if v)
        run.add_evidence(sid, "log_event", loc(b), "構造化ログ（%s）を %d 件観測" % (label, b.count),
                         data=dict(span(b), status_counts=b.status, **fields), version=ver)
        adopted += b.count
    dropped += sum(b.count for _, b in ranked[MAX_PER_KIND:])

    ranked = sorted(agg.templates.items(), key=lambda kv: (-kv[1].count, kv[0]))
    kept = [(t, b) for t, b in ranked if b.count >= MIN_SUPPORT and t and not redact.detect(t)]
    for t, b in kept[:MAX_PER_KIND]:
        run.add_evidence(sid, "log_template", loc(b), "ログテンプレートを %d 件観測" % b.count,
                         data=dict(span(b), template=t), version=ver)
        adopted += b.count
    dropped += sum(b.count for _, b in kept[MAX_PER_KIND:])
    withheld += sum(b.count for _, b in ranked) - sum(b.count for _, b in kept)

    for (field, value), b in sorted(agg.versions.items(), key=lambda kv: (-kv[1].count, kv[0]))[:20]:
        run.add_evidence(sid, "runtime_version", loc(b),
                         "ログで版の文字列 %s=%s を観測（Git SHA との対応は未確認）" % (field, value),
                         data=dict(span(b), field=field, value=value), version=dict(ver, runtime_version=value))
    lam = agg.lam
    if agg.n["platform"]:
        run.add_evidence(
            sid, "invocation_summary", loc(), "Lambda の実行開始を %d 回観測" % lam["invocations"],
            data={"invocations": lam["invocations"], "reports": lam["reports"], "cold_starts": lam["cold_starts"],
                  "timeouts": lam["timeouts"], "duration_ms_max": lam["dur_max"],
                  "duration_ms_avg": round(lam["dur_sum"] / lam["reports"], 1) if lam["reports"] else None},
            version=ver)
    top = lambda d, n: dict(sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:n])  # noqa: E731
    run.add_evidence(
        sid, "log_shape", loc(), "ログの形（JSON %d・テキスト %d・プラットフォーム %d）"
        % (agg.n["json"], agg.n["text"], agg.n["platform"]),
        data={"events_json": agg.n["json"], "events_text": agg.n["text"], "events_platform": agg.n["platform"],
              "top_keys": top(agg.keys, 40), "levels": top(agg.levels, 10), "message_mode": agg.mode}, version=ver)
    return adopted, withheld, dropped


def collect(run, src, session_factory=None, sleep=time.sleep):
    sid, lim, st = src["id"], src["limits"], run.src(src["id"])
    budget, logs, gap, gaps, early = aws.open_source(run, src, "logs", session_factory, sleep)

    def finish(state):
        st["requests_used"] = budget.used
        run.set_state(sid, state, gap_ids=gaps)
        run.save()
        return state

    if logs is None:
        return finish(early)
    window = (src["window"]["start_utc"], src["window"]["end_utc"])
    start_ms, end_ms = to_ms(parse_utc(window[0])), to_ms(parse_utc(window[1]))
    st["pinned"] = {"window_start_utc": window[0], "window_end_utc": window[1], "environment": src["environment"]}
    mode = src.get("message_mode", "structured")
    states, total = [], 0
    for g in src["groups"]:
        name = g["name"]
        agg, seen, tokens = GroupAgg(mode), set(), set()
        c = {"pages": 0, "fetched": 0, "out_of_window": 0, "duplicates": 0, "in_window": 0}
        kwargs = {"logGroupName": name, "startTime": start_ms, "endTime": end_ms}
        if g.get("stream_prefix"):
            kwargs["logStreamNamePrefix"] = g["stream_prefix"]
        if g.get("filter_pattern"):
            kwargs["filterPattern"] = g["filter_pattern"]
        state, why = None, None
        while state is None:
            remaining = lim["max_events_per_group"] - c["in_window"]
            if remaining <= 0:
                state, why = "partial", ("limit_reached", "max_events_per_group=%d に到達" % lim["max_events_per_group"])
                break
            if c["pages"] >= lim["max_pages_per_group"]:
                state, why = "partial", ("limit_reached", "max_pages_per_group=%d に到達" % lim["max_pages_per_group"])
                break
            kwargs["limit"] = min(remaining, 10000)
            try:
                resp = budget.call(logs.filter_log_events, **kwargs)
            except aws.BudgetExceeded:
                state, why = "partial", ("limit_reached", "max_requests=%d に到達" % lim["max_requests"])
                break
            except aws.AwsError as e:
                state = "failed" if c["pages"] == 0 else "partial"
                why = (e.reason, "API エラー %s" % e.code)
                break
            c["pages"] += 1
            for ev in resp.get("events", []):
                c["fetched"] += 1
                ts = ev.get("timestamp")
                if not isinstance(ts, int) or not (start_ms <= ts < end_ms):
                    c["out_of_window"] += 1
                elif ev.get("eventId") in seen:
                    c["duplicates"] += 1
                elif c["in_window"] < lim["max_events_per_group"]:
                    seen.add(ev.get("eventId"))
                    c["in_window"] += 1
                    agg.feed(ev)
            token = resp.get("nextToken")
            if not token:
                state = "complete"
            elif token in tokens:
                state, why = "partial", ("fetch_failed", "同じページトークンが繰り返された")
            else:
                tokens.add(token)
                kwargs["nextToken"] = token
        adopted, withheld, dropped = _emit(run, src, name, agg, window) if c["in_window"] else (0, 0, 0)
        c.update({"adopted": adopted, "withheld": withheld, "over_evidence_cap": dropped, "state": state})
        st["counts"][name] = c
        params = {"logGroupName": name, "has_stream_prefix": bool(g.get("stream_prefix")),
                  "has_filter_pattern": bool(g.get("filter_pattern")), "startTime": start_ms, "endTime": end_ms}
        run.log_op(sid, "logs:FilterLogEvents", params, c["pages"], c["fetched"])
        scope = "ロググループ %s" % name
        if why:
            gap("%s: %s" % (scope, why[1]), why[0],
                "期間内の残りのイベントは見ていない。未観測を「処理が無い」とは言えない",
                "上限を増やすか期間を分割して新規ランで再取得する")
        if state == "complete" and c["in_window"] == 0:
            state = "empty"
            gap("%s: 期間内 0 件" % scope, "unverified",
                "利用が無いのか、フィルター・保存期間・グループ名の違いなのかを区別できない",
                "保存期間とグループ名を確認し、期間を広げて再取得する")
        if withheld:
            gap("%s: 記録しなかったイベント %d 件（自由文、または出現 %d 回未満）" % (scope, withheld, MIN_SUPPORT),
                "redaction_excluded", "自由文だけに現れる処理は証拠に入っていない",
                "log_shape の top_keys を見て構造化キーを確認する。必要なら message_mode を template にする")
        if dropped:
            gap("%s: 種別あたり %d 件を超えた集計 %d イベント分" % (scope, MAX_PER_KIND, dropped), "limit_reached",
                "頻度の低い経路・イベントは証拠に入っていない", "filter_pattern か stream_prefix で対象を分ける")
        if g.get("filter_pattern"):
            gap("%s: filter_pattern を適用" % scope, "unverified",
                "フィルターに一致したイベントだけを見ている", "フィルターなしの短い期間でも取得して比較する")
        states.append(state)
        total += c["in_window"]
    if all(s == "failed" for s in states):
        return finish("failed")
    if all(s in ("complete", "empty") for s in states):
        return finish("complete" if total else "empty")
    return finish("partial")
