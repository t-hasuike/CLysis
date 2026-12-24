"""共通の定数・時刻・ハッシュ。"""
import datetime as dt
import hashlib
import json
import re

CONTRACT_VERSION = "2.0"
SKILL_VERSION = "2.0.0"
REDACTION_VERSION = "2"
HASH_METHOD = "sha256(UTF-8, キー順整列・空白なし JSON, ensure_ascii=False)"

# 証拠の種別（reference/output.md と一致させる）
SCRIPT_STATIC_KINDS = {"code_version"}
AUTHORED_STATIC_KINDS = {
    "entrypoint", "job", "event_subscription", "log_statement", "log_group_decl", "deploy_ref",
}
DYNAMIC_KINDS = {
    "log_route", "log_event", "log_template", "log_shape",
    "invocation_summary", "runtime_version", "usage_metric",
}
KINDS = SCRIPT_STATIC_KINDS | AUTHORED_STATIC_KINDS | DYNAMIC_KINDS

GAP_REASONS = {
    "permission_denied", "unsupported_source", "limit_reached", "redaction_excluded",
    "fetch_failed", "version_mismatch", "dependency_missing",
    "config_invalid", "unverified",
}
CORRELATION_STATUSES = {"verified", "candidate", "conflict", "unmatched"}
KEY_TYPES = {
    "log_group_name", "route_method", "handler_name", "event_name",
    "log_template", "deploy_record", "build_sha", "metric_dimension",
}
VERSION_KEY_TYPES = {"deploy_record", "build_sha"}
SOURCE_STATES = {"complete", "empty", "partial", "failed", "skipped"}
RUN_STATES = {"complete", "partial", "failed"}
STATIC_TYPES = {"code-record"}
DYNAMIC_TYPES = {"cloudwatch-logs", "cloudwatch-metrics"}
SUPPORTED_TYPES = STATIC_TYPES | DYNAMIC_TYPES

_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$")


class LUError(Exception):
    """利用者に見せる想定のエラー。"""


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def iso(d):
    d = d.astimezone(dt.timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (d.microsecond // 1000)


def is_utc(s):
    return isinstance(s, str) and bool(_UTC_RE.match(s))


def parse_utc(s):
    if not is_utc(s):
        raise LUError("UTC 時刻は YYYY-MM-DDTHH:MM:SSZ 形式で指定する: %r" % (s,))
    body = s[:-1]
    fmt = "%Y-%m-%dT%H:%M:%S.%f" if "." in body else "%Y-%m-%dT%H:%M:%S"
    return dt.datetime.strptime(body, fmt).replace(tzinfo=dt.timezone.utc)


def to_ms(d):
    return int(round(d.timestamp() * 1000))


def ms_to_iso(ms):
    return iso(dt.datetime.fromtimestamp(ms / 1000.0, tz=dt.timezone.utc))


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(b):
    return hashlib.sha256(b).hexdigest()
