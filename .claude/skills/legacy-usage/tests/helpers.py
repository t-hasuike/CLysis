"""テスト用の架空の記録（/legacy-decode の出力の代わり）と模擬 AWS セッション。外部には一切接続しない。"""
import copy
import json
import os
import sys

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin")
sys.path.insert(0, BIN)

C1 = "c1" * 20
FAKE_VALUE = "hunter2" + "value9"   # 架空の値。検査式に当たらないよう分割して書く
AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"

RECORD_PATH = "reports/investigation/order_phase2_analysis.md"
RECORD = """# 分析レポート: 注文

## 本番の記録と照合する手がかり

> **対象リポジトリ**: acme/legacy
> **対象バージョン**: %s

| 種別 | 内容 | 根拠 |
| :--- | :--- | :--- |
| 入口 | POST /orders → order | `src/routes/web.js:1` |
| 入口 | GET /health → ok | `src/routes/web.js:2` |
| ロググループ | /aws/lambda/legacy-order | `serverless.yml:6` |
| ログの出力 | order created | `src/handlers/order.js:2-3` |
""" % C1


def line_of(text, needle):
    """needle を含む最初の行の番号（1 始まり）。"""
    return next(n for n, line in enumerate(text.splitlines(), 1) if needle in line)


def write_record(cwd, text=None):
    path = os.path.join(cwd, RECORD_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(RECORD if text is None else text)


def entry(needle="POST /orders", line=1, path="src/routes/web.js", **over):
    """記録の 1 行を引用した、入口の証拠。"""
    n = line_of(RECORD, needle)
    method, route = needle.split()
    rec = {"record": "evidence", "source_id": "legacy-code", "kind": "entrypoint", "path": path,
           "lines": [line, line], "record_lines": [n, n], "observation": "%s の入口がある" % needle,
           "data": {"entry_type": "http_route", "method": method, "path": route}}
    rec.update(over)
    return rec


def code_source(**over):
    src = {"id": "legacy-code", "type": "code-record", "enabled": True, "repository": "acme/legacy",
           "commit_sha": C1, "record": RECORD_PATH}
    src.update(over)
    return src


def logs_source(**over):
    src = {
        "id": "legacy-runtime", "type": "cloudwatch-logs", "enabled": True, "profile": "readonly",
        "account_id": "123456789012", "region": "ap-northeast-1", "environment": "production",
        "message_mode": "structured",
        "groups": [{"name": "/aws/lambda/legacy-order", "stream_prefix": None, "filter_pattern": None}],
        "window": {"start_utc": "2026-11-08T00:00:00Z", "end_utc": "2026-11-15T00:00:00Z"},
        "limits": {"max_pages_per_group": 30, "max_events_per_group": 5000, "max_requests": 100},
    }
    src.update(over)
    return src


def metrics_source(**over):
    src = {
        "id": "legacy-usage", "type": "cloudwatch-metrics", "enabled": True, "profile": "readonly",
        "account_id": "123456789012", "region": "ap-northeast-1", "environment": "production",
        "metrics": [{"label": "fn-invocations", "namespace": "AWS/Lambda", "metric_name": "Invocations",
                     "dimensions": {"FunctionName": "legacy-order"}, "stat": "Sum"}],
        "window": {"start_utc": "2026-11-08T00:00:00Z", "end_utc": "2026-11-15T00:00:00Z"},
        "period_seconds": 86400, "limits": {"max_requests": 10, "max_datapoints": 5000},
    }
    src.update(over)
    return src


def make_config(*sources, **over):
    cfg = {
        "schema_version": "2.0", "output_root": "collection-runs", "sources": copy.deepcopy(list(sources)),
        "correlation_pairs": [], "correlation_inputs": [],
    }
    ids = {s["id"]: s["type"] for s in sources}
    for dyn in ("legacy-runtime", "legacy-usage"):
        if "legacy-code" in ids and dyn in ids:
            cfg["correlation_pairs"].append({"static_source_id": "legacy-code", "dynamic_source_id": dyn})
    cfg.update(over)
    return cfg


class FakeSession:
    """boto3.Session の代役。Stubber を付けた実クライアントを返す（通信しない）。"""

    def __init__(self, account="123456789012"):
        import boto3
        from botocore.stub import Stubber
        kw = {"region_name": "ap-northeast-1", "aws_access_key_id": "x", "aws_secret_access_key": "x"}
        self.clients = {n: boto3.client(n, **kw) for n in ("sts", "logs", "cloudwatch")}
        self.stubs = {n: Stubber(c) for n, c in self.clients.items()}
        self.stubs["sts"].add_response("get_caller_identity", {"Account": account, "UserId": "u", "Arn": "arn:aws:iam::%s:user/u" % account})
        for s in self.stubs.values():
            s.activate()

    def client(self, name, config=None):
        return self.clients[name]

    def factory(self, profile, region):
        return self


from lulib.common import parse_utc, to_ms  # noqa: E402

START_MS = to_ms(parse_utc("2026-11-08T00:00:00Z"))
END_MS = to_ms(parse_utc("2026-11-15T00:00:00Z"))


def event(i, message, ts=None, stream="2026/11/08/[$LATEST]abc"):
    return {"eventId": "%056d" % i, "timestamp": START_MS + 1000 * i if ts is None else ts,
            "ingestionTime": START_MS + 1000 * i + 500, "logStreamName": stream, "message": message}


def all_output_text(run_dir):
    text = ""
    for root, _, names in os.walk(run_dir):
        for n in names:
            with open(os.path.join(root, n), encoding="utf-8") as f:
                text += f.read()
    return text
