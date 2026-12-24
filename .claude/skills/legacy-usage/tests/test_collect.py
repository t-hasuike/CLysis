"""収集器のテスト。コード側は架空の記録、AWS は botocore の Stubber を使い、通信しない。"""
import json
import os
import tempfile
import unittest

import helpers
from helpers import END_MS, START_MS, event
from lulib import config, coderecord, cwlogs, cwmetrics
from lulib.common import parse_utc
from lulib.store import Run


def new_run(*sources, mode="all"):
    cwd = tempfile.mkdtemp()
    helpers.write_record(cwd)
    effective, probs, unusable = config.validate(helpers.make_config(*sources), cwd)
    assert not unusable, probs
    return Run.create(cwd, effective, config.config_hash(effective), mode)


def by_kind(run):
    out = {}
    for r in run.read_jsonl("evidence.jsonl"):
        out.setdefault(r["kind"], []).append(r)
    return out


class CodeRecordTest(unittest.TestCase):
    def collect(self, text=None, **over):
        run = new_run(helpers.code_source(**over))
        helpers.write_record(run.cwd, text)
        return run, coderecord.collect(run, run.source_cfg("legacy-code"))

    def test_collect(self):
        run, state = self.collect()
        self.assertEqual(state, "complete")
        ev = run.read_jsonl("evidence.jsonl")
        self.assertEqual([r["kind"] for r in ev], ["code_version"])
        self.assertEqual(ev[0]["locator"], {"type": "code", "repository": "acme/legacy", "commit_sha": helpers.C1,
                                            "record": helpers.RECORD_PATH})
        self.assertEqual(run.src("legacy-code")["pinned"]["commit_sha"], helpers.C1)
        self.assertEqual("\n".join(coderecord.record_lines(run, "legacy-code")) + "\n", helpers.RECORD)

    def test_record_without_the_commit_is_refused(self):
        run, state = self.collect(text=helpers.RECORD.replace(helpers.C1, "main branch at 20261101"))
        self.assertEqual(state, "failed")
        self.assertEqual(run.read_jsonl("evidence.jsonl"), [])
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "version_mismatch")

    def test_record_about_another_version_or_repository_is_refused(self):
        other = helpers.RECORD.replace(helpers.C1, "main")
        bad = {
            "節の外にだけ SHA がある": other + "\n## 補足\n\n比較した版: %s\n" % helpers.C1,
            "節の別の行にだけ SHA がある": other + "\n比較した版: %s\n" % helpers.C1,
            "版が 2 つある": helpers.RECORD.replace(helpers.C1, "%s と %s" % (helpers.C1, "d2" * 20)),
            "別のリポジトリ": helpers.RECORD.replace("acme/legacy", "acme/OTHER"),
            "欄が節の外にだけある": "## 本番の記録と照合する手がかり\n\n" + helpers.RECORD.replace("本番の記録と照合する手がかり", "調査の範囲"),
            "節が 2 つある": helpers.RECORD + "\n" + helpers.RECORD.replace("acme/legacy", "acme/OTHER"),
            "節が無い": helpers.RECORD.replace("本番の記録と照合する手がかり", "まとめ"),
        }
        for name, text in bad.items():
            run, state = self.collect(text=text)
            self.assertEqual((state, run.read_jsonl("evidence.jsonl")), ("failed", []), name)
            self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "version_mismatch", name)
        ok = helpers.RECORD.replace(helpers.C1, "`%s`（main、2026-12-17）" % helpers.C1)
        self.assertEqual(self.collect(text=ok)[1], "complete")

    def test_line_numbers_of_the_section(self):
        real = coderecord.redact.mask_text
        self.addCleanup(setattr, coderecord.redact, "mask_text", real)
        # 複数行の値が 1 行の伏せ字になる場合。写しの行番号で数えること
        coderecord.redact.mask_text = lambda text, **kw: real(text.replace("値 1\n値 2\n値 3", "伏せ字"), **kw)
        text = "前書き\x0c\n値 1\n値 2\n値 3\n" + helpers.RECORD + "\n### 補足\n\n## 次の節\n\n本文\n"
        for name, t in (("LF", text), ("CRLF", text.replace("\n", "\r\n"))):
            run = new_run(helpers.code_source())
            with open(os.path.join(run.cwd, helpers.RECORD_PATH), "w", encoding="utf-8", newline="") as f:
                f.write(t)
            self.assertEqual(coderecord.collect(run, run.source_cfg("legacy-code")), "complete", name)
            lines = coderecord.record_lines(run, "legacy-code")
            first, last = run.src("legacy-code")["record"]["section"]
            self.assertEqual(lines[first - 1], "## 本番の記録と照合する手がかり", name)
            self.assertEqual(lines[last], "## 次の節", name)

    def test_record_that_is_not_utf8_is_a_gap(self):
        run = new_run(helpers.code_source())
        with open(os.path.join(run.cwd, helpers.RECORD_PATH), "wb") as f:
            f.write(helpers.RECORD.encode("cp932"))
        self.assertEqual(coderecord.collect(run, run.source_cfg("legacy-code")), "failed")
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "fetch_failed")

    def test_missing_and_too_large_records_are_gaps(self):
        run, state = self.collect(record="reports/nope.md")
        self.assertEqual((state, run.read_jsonl("gaps.jsonl")[0]["reason"]), ("failed", "fetch_failed"))
        run, state = self.collect(text=helpers.RECORD + "x" * coderecord.MAX_RECORD_BYTES)
        self.assertEqual((state, run.read_jsonl("gaps.jsonl")[0]["reason"]), ("failed", "limit_reached"))

    def test_symlink_out_of_the_project_is_refused(self):
        run = new_run(helpers.code_source(record="reports/link.md"))
        outside = os.path.join(tempfile.mkdtemp(), "x.md")
        with open(outside, "w", encoding="utf-8") as f:
            f.write(helpers.RECORD)
        os.symlink(outside, os.path.join(run.cwd, "reports", "link.md"))
        self.assertEqual(coderecord.collect(run, run.source_cfg("legacy-code")), "failed")
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "config_invalid")
        self.assertEqual(run.read_jsonl("evidence.jsonl"), [])
        self.assertFalse((run.work / "records").exists(), "外の記録は写さない")

    def test_cites(self):
        row = "| 入口 | POST /orders/7 | `app/src/a.js:12-34` |"
        self.assertTrue(coderecord.cites(row, "app/src/a.js", [12, 34]))
        self.assertTrue(coderecord.cites("`app/src/a.js`:L12", "app/src/a.js", [12, 12]))
        self.assertTrue(coderecord.cites("`a.js:1`、`a.js:5`", "a.js", [5, 5]))
        for path, lines in (("app/src/a.js", [12, 35]), ("app/src/a.js", [11, 34]), ("app/src/a.js", [12, 12]),
                            ("app/src/a.js", [7, 7]), ("src/a.js", [12, 34]), ("app/src/a", [12, 34]),
                            ("app/src/b.js", [12, 34]), ("POST", [7, 7])):
            self.assertFalse(coderecord.cites(row, path, lines), (path, lines))
        self.assertFalse(coderecord.cites("v2/a3.js", "v2/a3.js", [3, 3]), "パスの中の数字を行番号と数えない")
        # 隣の行にある、別のファイルの行番号
        self.assertFalse(coderecord.cites(helpers.RECORD, "src/routes/web.js", [6, 6]))
        self.assertFalse(coderecord.cites(helpers.RECORD, "src/routes/web.js", [3, 3]))


class LogsTest(unittest.TestCase):
    def run_logs(self, pages, src=None, account="123456789012"):
        src = src or helpers.logs_source()
        run = new_run(src)
        session = helpers.FakeSession(account)
        for resp, expected in pages:
            session.stubs["logs"].add_response("filter_log_events", resp, expected)
        state = cwlogs.collect(run, run.source_cfg(src["id"]), session_factory=session.factory,
                               sleep=lambda s: None)
        return run, state, session

    def test_account_mismatch_reads_nothing(self):
        run, state, session = self.run_logs([], account="999999999999")
        self.assertEqual(state, "failed")
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "config_invalid")
        session.stubs["logs"].assert_no_pending_responses()

    def test_paging_window_dedupe_and_no_raw_text(self):
        pii = "taro.yamada@example.co.jp"
        base = {"logGroupName": "/aws/lambda/legacy-order", "startTime": START_MS, "endTime": END_MS, "limit": 5000}
        page1 = {"events": [
            event(1, "START RequestId: 11111111-2222-3333-4444-555555555555 Version: $LATEST"),
            event(2, json.dumps({"level": "info", "method": "post", "path": "/orders/123?email=" + pii,
                                 "status": 201, "user": pii, "version": "build-42"})),
            event(3, json.dumps({"level": "info", "method": "POST", "path": "/orders/456", "status": 500})),
            event(4, "user %s logged in from 203.0.113.7" % pii),
            event(5, "REPORT RequestId: 11111111-2222-3333-4444-555555555555\tDuration: 12.5 ms\tInit Duration: 100 ms"),
        ], "nextToken": "t1"}
        page2 = {"events": [], "nextToken": "t2"}  # 空ページでも続行する
        page3 = {"events": [
            event(3, "dup"),                                         # 重複
            event(6, "late", ts=END_MS),                             # 終了時刻ちょうどは期間外
            event(7, json.dumps({"event": "OrderShipped", "handler": "ShipJob", "msg": "shipped to " + pii})),
            event(8, '203.0.113.7 - - "GET /health HTTP/1.1" 200 12'),
        ]}
        run, state, session = self.run_logs([
            (page1, base), (page2, dict(base, limit=4995, nextToken="t1")),
            (page3, dict(base, limit=4995, nextToken="t2"))])
        self.assertEqual(state, "complete")
        session.stubs["logs"].assert_no_pending_responses()
        c = run.src("legacy-runtime")["counts"]["/aws/lambda/legacy-order"]
        self.assertEqual((c["pages"], c["fetched"], c["in_window"], c["duplicates"], c["out_of_window"]),
                         (3, 9, 7, 1, 1))
        self.assertEqual((c["adopted"], c["withheld"]), (6, 1))
        ev = by_kind(run)
        routes = {(r["data"]["method"], r["data"]["path"]): r["data"] for r in ev["log_route"]}
        self.assertEqual(routes[("POST", "/orders/{n}")]["count"], 2)
        self.assertEqual(routes[("POST", "/orders/{n}")]["status_counts"], {"201": 1, "500": 1})
        self.assertEqual(routes[("GET", "/health")]["status_counts"], {"200": 1})
        self.assertEqual(ev["log_event"][0]["data"]["event"], "OrderShipped")
        self.assertEqual(ev["invocation_summary"][0]["data"]["invocations"], 1)
        self.assertEqual(ev["invocation_summary"][0]["data"]["cold_starts"], 1)
        self.assertEqual({r["data"]["value"] for r in ev["runtime_version"]}, {"$LATEST", "build-42"})
        self.assertNotIn("log_template", ev)  # structured では自由文を記録しない
        text = helpers.all_output_text(run.dir)
        for raw in (pii, "203.0.113.7", "logged in", "shipped to"):
            self.assertNotIn(raw, text)
        self.assertIn("redaction_excluded", {g["reason"] for g in run.read_jsonl("gaps.jsonl")})
        sample = ev["log_route"][0]["locator"]["samples"][0]
        self.assertEqual(parse_utc(sample["timestamp_utc"]).year, 2026)

    def test_limit_and_empty(self):
        src = helpers.logs_source(limits={"max_pages_per_group": 30, "max_events_per_group": 2, "max_requests": 100})
        page = {"events": [event(i, json.dumps({"method": "GET", "path": "/a"})) for i in (1, 2)], "nextToken": "t"}
        run, state, _ = self.run_logs([(page, None)], src)
        self.assertEqual(state, "partial")
        self.assertIn("limit_reached", {g["reason"] for g in run.read_jsonl("gaps.jsonl")})

        run, state, _ = self.run_logs([({"events": []}, None)])
        self.assertEqual(state, "empty")  # 正常に消化して 0 件
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "unverified")

    def test_error_states(self):
        run = new_run(helpers.logs_source())
        session = helpers.FakeSession()
        session.stubs["logs"].add_client_error("filter_log_events", "AccessDeniedException")
        state = cwlogs.collect(run, run.source_cfg("legacy-runtime"), session_factory=session.factory)
        self.assertEqual(state, "failed")  # エラーで 0 件は empty と区別する
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "permission_denied")

        run = new_run(helpers.logs_source())
        session, slept = helpers.FakeSession(), []
        session.stubs["logs"].add_client_error("filter_log_events", "ThrottlingException")
        session.stubs["logs"].add_response("filter_log_events", {"events": [event(1, '{"method":"GET","path":"/a"}')]})
        state = cwlogs.collect(run, run.source_cfg("legacy-runtime"), session_factory=session.factory,
                               sleep=slept.append)
        self.assertEqual((state, len(slept), run.src("legacy-runtime")["requests_used"]), ("complete", 1, 3))

    def test_template_mode_needs_support(self):
        src = helpers.logs_source(message_mode="template")
        events = [event(i, "order %d shipped by worker" % i) for i in range(1, 5)]
        events.append(event(9, "rare message about yamada"))
        run, state, _ = self.run_logs([({"events": events}, None)], src)
        ev = by_kind(run)
        self.assertEqual([r["data"]["template"] for r in ev["log_template"]], ["order <n> shipped by worker"])
        self.assertNotIn("yamada", helpers.all_output_text(run.dir))


class MetricsTest(unittest.TestCase):
    def test_usage(self):
        run = new_run(helpers.metrics_source())
        session = helpers.FakeSession()
        days = [parse_utc("2026-11-%02dT00:00:00Z" % d) for d in range(8, 15)]
        session.stubs["cloudwatch"].add_response("get_metric_data", {"MetricDataResults": [
            {"Id": "m0", "Label": "x", "Timestamps": days, "Values": [0.0, 5.0, 0.0, 7.0, 0.0, 0.0, 3.0],
             "StatusCode": "Complete"}]})
        state = cwmetrics.collect(run, run.source_cfg("legacy-usage"), session_factory=session.factory)
        self.assertEqual(state, "complete")
        d = by_kind(run)["usage_metric"][0]["data"]
        self.assertEqual((d["total"], d["datapoints"], d["nonzero_periods"]), (15.0, 7, 3))
        self.assertEqual((d["first_nonzero_utc"], d["last_nonzero_utc"]),
                         ("2026-11-09T00:00:00.000Z", "2026-11-14T00:00:00.000Z"))

    def test_no_datapoints_is_not_zero_usage(self):
        run = new_run(helpers.metrics_source())
        session = helpers.FakeSession()
        session.stubs["cloudwatch"].add_response("get_metric_data", {"MetricDataResults": [
            {"Id": "m0", "Label": "x", "Timestamps": [], "Values": [], "StatusCode": "Complete"}]})
        state = cwmetrics.collect(run, run.source_cfg("legacy-usage"), session_factory=session.factory)
        self.assertEqual(state, "empty")
        self.assertEqual(run.read_jsonl("gaps.jsonl")[0]["reason"], "unverified")


if __name__ == "__main__":
    unittest.main()
