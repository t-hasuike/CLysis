"""lu.py を通した一連の流れ（plan → init → record → add → dynamic → 照合 → report → finalize → validate）。"""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest

import helpers
from helpers import event

import lu
from lulib import aws
from lulib.common import parse_utc


def cli(cwd, *argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = lu.main(list(argv), cwd=cwd)
    return rc, buf.getvalue()


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def jsonl(path):
    return [json.loads(x) for x in read(path).splitlines() if x.strip()]


def tree(cwd):
    return sorted(os.path.join(r, n) for r, _, names in os.walk(cwd) for n in names)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.cwd = tempfile.mkdtemp()
        self.sessions = []
        self._saved = (aws.default_session, aws.versions)
        helpers.write_record(self.cwd)
        aws.default_session = lambda profile, region: self.sessions.pop(0)
        aws.versions = lambda: {"boto3": "test", "botocore": "test"}

    def tearDown(self):
        aws.default_session, aws.versions = self._saved

    def write_config(self, *sources, **over):
        with open(os.path.join(self.cwd, "collection.json"), "w", encoding="utf-8") as f:
            json.dump(helpers.make_config(*sources, **over), f)

    def queue_aws(self, logs=True, metrics=True):
        if logs:
            s = helpers.FakeSession()
            s.stubs["logs"].add_response("filter_log_events", {"events": [
                event(1, json.dumps({"method": "POST", "path": "/orders/123", "status": 201})),
                event(2, json.dumps({"method": "POST", "path": "/orders/456", "status": 201}))]})
            self.sessions.append(s)
        if metrics:
            s = helpers.FakeSession()
            s.stubs["cloudwatch"].add_response("get_metric_data", {"MetricDataResults": [
                {"Id": "m0", "Label": "x", "Timestamps": [parse_utc("2026-11-08T00:00:00Z")],
                 "Values": [2.0], "StatusCode": "Complete"}]})
            self.sessions.append(s)

    def add(self, run_dir, *records):
        inbox = os.path.join(self.cwd, run_dir, "_work", "inbox.jsonl")
        with open(inbox, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r, ensure_ascii=False) for r in records))
        return cli(self.cwd, "add", run_dir, os.path.join(run_dir, "_work", "inbox.jsonl"))

    def fill_report(self, run_dir):
        path = os.path.join(self.cwd, run_dir, "report.md")
        text = re.sub(r"<!-- TODO.*?-->", "記入済み。", read(path), flags=re.S)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def evidence(self, run_dir):
        return jsonl(os.path.join(self.cwd, run_dir, "evidence.jsonl"))

    def test_all_mode(self):
        self.write_config(helpers.code_source(), helpers.logs_source(), helpers.metrics_source())
        before = tree(self.cwd)
        rc, text = cli(self.cwd, "plan", "collection.json")
        self.assertEqual(rc, 0, text)
        self.assertIn("未解決項目: なし", text)
        self.assertEqual(tree(self.cwd), before, "plan は何も書かない")

        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "all")
        self.assertEqual(rc, 0, text)
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        rc, text = cli(self.cwd, "record", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("_work/records/legacy-code/record.md", text)

        # 読解結果の追記: 正しいものは入り、誤りがあれば 1 件も入らない
        entry, health = helpers.entry(), helpers.entry("GET /health", 2)
        rc, text = self.add(run_dir, entry, dict(entry, path="src/lib/util.js"))  # 記録に無いパス
        self.assertEqual(rc, 1)
        self.assertIn("行の引用（`パス:行` の形）が無い", text)
        n_lines = len(helpers.RECORD.splitlines())
        for bad in (dict(entry, lines=[7, 7]),                     # 記録に無い行番号
                    dict(entry, record_lines=health["record_lines"]),  # 別の事実の行を引用
                    dict(entry, record_lines=[1, n_lines + 1]),    # 記録の外
                    dict(entry, lines=[2, 2], record_lines=entry["record_lines"]),  # 別の行の番号
                    dict(entry, path="../web.js"),
                    {k: v for k, v in entry.items() if k != "record_lines"}):
            rc, text = self.add(run_dir, entry, health, bad)
            self.assertEqual(rc, 1, bad)
        n_before = len(self.evidence(run_dir))
        rc, text = self.add(run_dir, entry, health)
        self.assertEqual(rc, 0, text)
        e_post, e_health = re.search(r"追記した ID: (\S+), (\S+)", text).groups()
        self.assertEqual(len(self.evidence(run_dir)), n_before + 2)

        self.queue_aws()
        rc, text = cli(self.cwd, "dynamic", run_dir)
        self.assertEqual(rc, 0, text)
        ev = self.evidence(run_dir)
        route = [r for r in ev if r["kind"] == "log_route"][0]
        usage = [r for r in ev if r["kind"] == "usage_metric"][0]
        self.assertEqual(route["data"]["path"], "/orders/{n}")

        key = {"type": "route_method", "static_value": "POST /orders", "dynamic_value": "POST /orders/{n}",
               "normalization": "数値の区間を {n} に置換"}
        cand = {"record": "correlation", "status": "candidate", "static_refs": [{"id": e_post}],
                "dynamic_refs": [{"id": route["id"]}], "keys": [key],
                "rationale": "メソッドと経路の先頭が一致する", "uncertainties": ["稼働ビルドと固定 SHA の対応は未確認"],
                "gap_refs": []}
        rc, text = self.add(run_dir, dict(cand, status="verified"))
        self.assertEqual(rc, 1)
        self.assertIn("build_sha", text)
        rc, text = self.add(run_dir, dict(cand, static_refs=[{"id": route["id"]}]))
        self.assertEqual(rc, 1)
        rc, text = self.add(run_dir, dict(cand, dynamic_refs=[{"id": "E-9999"}]))
        self.assertEqual(rc, 1)
        unmatched = {"record": "correlation", "status": "unmatched", "static_refs": [{"id": e_health}],
                     "dynamic_refs": [], "keys": [], "rationale": "期間内のログに GET /health が無い",
                     "uncertainties": ["ヘルスチェックをログに出していない可能性"], "gap_refs": []}
        usage_c = dict(cand, dynamic_refs=[{"id": usage["id"]}], keys=[dict(key, type="metric_dimension")])
        rc, text = self.add(run_dir, cand, unmatched, usage_c)
        self.assertEqual(rc, 0, text)

        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1)
        self.assertIn("report.md が無い", text)
        rc, text = cli(self.cwd, "report", run_dir)
        self.assertEqual(rc, 0, text)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1)
        self.assertIn("未記入", text)
        self.assertFalse(os.path.exists(os.path.join(self.cwd, run_dir, "manifest.json")))
        self.fill_report(run_dir)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("ラン状態: complete", text)

        full = os.path.join(self.cwd, run_dir)
        self.assertFalse(os.path.exists(os.path.join(full, "_work")), "確定時に作業領域を消す")
        manifest = json.loads(read(os.path.join(full, "manifest.json")))
        self.assertEqual(manifest["state"], "complete")
        self.assertEqual({s["id"]: s["state"] for s in manifest["sources"]},
                         {"legacy-code": "complete", "legacy-runtime": "complete", "legacy-usage": "complete"})
        self.assertEqual(manifest["sources"][0]["pinned"]["commit_sha"], helpers.C1)
        self.assertNotIn(helpers.FAKE_VALUE, helpers.all_output_text(full))
        rc, text = cli(self.cwd, "validate", run_dir)
        self.assertEqual(rc, 0, text)

        # 確定済みのランは編集できない。改ざんは検証で見つかる
        rc, text = cli(self.cwd, "record", run_dir)
        self.assertEqual(rc, 2)
        with open(os.path.join(full, "report.md"), "a", encoding="utf-8") as f:
            f.write("\npassword = \"%s\" と E-9999\n" % helpers.FAKE_VALUE)
        rc, text = cli(self.cwd, "validate", run_dir)
        self.assertEqual(rc, 1)
        self.assertIn("マスキングされていない値", text)
        self.assertIn("存在しない ID", text)

    def one_mode(self, mode, *sources):
        self.write_config(*sources)
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", mode)
        self.assertEqual(rc, 0, text)
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        return run_dir

    def test_correlate_mode(self):
        dynamic_run = self.one_mode("dynamic", helpers.logs_source())
        self.queue_aws(metrics=False)
        self.assertEqual(cli(self.cwd, "dynamic", dynamic_run)[0], 0)
        cli(self.cwd, "report", dynamic_run)
        self.fill_report(dynamic_run)
        rc, text = cli(self.cwd, "finalize", dynamic_run)
        self.assertEqual(rc, 0, text)
        shape = [r for r in self.evidence(dynamic_run) if r["kind"] == "log_shape"][0]

        self.write_config(helpers.code_source(), helpers.logs_source(),
                          correlation_inputs=[dynamic_run, "collection-runs/missing"])
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "correlate")
        self.assertEqual(rc, 0, text)
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        dyn_id = os.path.basename(dynamic_run)
        self.assertEqual(cli(self.cwd, "record", run_dir)[0], 0)
        n = helpers.line_of(helpers.RECORD, "ロググループ")
        rc, text = self.add(run_dir, {
            "record": "evidence", "source_id": "legacy-code", "kind": "log_group_decl", "path": "serverless.yml",
            "lines": [6, 6], "record_lines": [n, n], "observation": "ロググループ名の宣言",
            "data": {"log_group_name": "/aws/lambda/legacy-order"}})
        self.assertEqual(rc, 0, text)
        decl = re.search(r"追記した ID: (\S+)", text).group(1)
        rc, text = self.add(run_dir, {
            "record": "correlation", "status": "candidate",
            "static_refs": [{"id": decl}], "dynamic_refs": [{"run_id": dyn_id, "id": shape["id"]}],
            "keys": [{"type": "log_group_name", "static_value": "/aws/lambda/legacy-order",
                      "dynamic_value": "/aws/lambda/legacy-order", "normalization": "完全一致"}],
            "rationale": "IaC の宣言と取得したグループ名が一致", "uncertainties": ["環境の対応は利用者の指定のみ"],
            "gap_refs": []})
        self.assertEqual(rc, 0, text)
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        full = os.path.join(self.cwd, run_dir)
        self.assertIn("%s:%s" % (dyn_id, shape["id"]), read(os.path.join(full, "report.md")))
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        manifest = json.loads(read(os.path.join(full, "manifest.json")))
        self.assertEqual(manifest["input_run_ids"], [dyn_id])
        self.assertEqual(manifest["state"], "complete")
        self.assertEqual([r["kind"] for r in self.evidence(run_dir)], ["code_version", "log_group_decl"])
        gaps = jsonl(os.path.join(full, "gaps.jsonl"))
        self.assertTrue(any(g["reason"] == "version_mismatch" for g in gaps))
        self.assertEqual(cli(self.cwd, "validate", run_dir)[0], 0)

        # コード側の記録を受け取れなかったランは、照合があっても complete にしない
        helpers.write_record(self.cwd, helpers.RECORD.replace(helpers.C1, "main"))
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "correlate")
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        cli(self.cwd, "record", run_dir)
        rc, text = self.add(run_dir, {
            "record": "correlation", "status": "unmatched", "static_refs": [],
            "dynamic_refs": [{"run_id": dyn_id, "id": shape["id"]}],
            "keys": [{"type": "log_group_name", "normalization": "完全一致"}],
            "rationale": "コード側の記録が無い", "uncertainties": ["記録の版が違う"], "gap_refs": []})
        self.assertEqual(rc, 0, text)
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("ラン状態: partial", text)

        self.write_config(helpers.code_source(enabled=False), helpers.logs_source(), correlation_inputs=[dynamic_run])
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "correlate")
        self.assertEqual(rc, 2, "コード側の記録が無い照合は始めない")

    def test_citation_outside_the_section_is_refused(self):
        other = "\n## 別のリポジトリの調査（acme/OTHER）\n\n| 入口 | POST /orders | `src/x.js:8` |\n"
        text = "## 前の節\n\n`src/x.js:8`\n\n" + helpers.RECORD + other
        helpers.write_record(self.cwd, text)
        run_dir = self.one_mode("all", helpers.code_source(), helpers.logs_source())
        rc, out = cli(self.cwd, "record", run_dir)
        self.assertEqual(rc, 0, out)
        for needle, n in (("前", 3), ("後", helpers.line_of(text, "| `src/x.js:8` |"))):
            rc, out = self.add(run_dir, helpers.entry(path="src/x.js", lines=[8, 8], record_lines=[n, n]))
            self.assertEqual(rc, 1, needle)
            self.assertIn("節の中", out)
        n = helpers.line_of(text, "POST /orders → order")
        self.assertEqual(self.add(run_dir, helpers.entry(record_lines=[n, n]))[0], 0)

    def test_cited_range_is_limited(self):
        helpers.write_record(self.cwd, helpers.RECORD + "補足\n" * 40)
        run_dir = self.one_mode("all", helpers.code_source(), helpers.logs_source())
        cli(self.cwd, "record", run_dir)
        first = helpers.entry()["record_lines"][0]
        self.assertEqual(self.add(run_dir, helpers.entry(record_lines=[first, first + 30]))[0], 1)
        self.assertEqual(self.add(run_dir, helpers.entry(record_lines=[first, first + 29]))[0], 0)

    def test_documented_examples_are_accepted(self):
        """reference/output.md の「追記の書式」の例が、実際に add を通ること（文書と実装のずれ防止）。"""
        doc = read(os.path.join(os.path.dirname(__file__), "..", "reference", "output.md"))
        lines = re.search(r"```json\n(.*?)```", doc, flags=re.S).group(1).strip().splitlines()
        ev, gap, cor = (json.loads(x) for x in lines)
        self.write_config(helpers.code_source(), helpers.logs_source())
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "all")
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        cli(self.cwd, "record", run_dir)
        self.queue_aws(metrics=False)
        cli(self.cwd, "dynamic", run_dir)
        ev.update({k: helpers.entry()[k] for k in ("path", "lines", "record_lines")})
        rc, text = self.add(run_dir, ev, gap)
        self.assertEqual(rc, 0, text)
        route = [r for r in self.evidence(run_dir) if r["kind"] == "log_route"][0]
        cor["static_refs"] = [{"id": re.search(r"追記した ID: (E-\d+)", text).group(1)}]
        cor["dynamic_refs"] = [{"id": route["id"]}]
        # 標準入力からの追記も同じ検証を通る
        import subprocess
        import sys
        script = "import sys; sys.path.insert(0, %r); import helpers, lu; sys.exit(lu.main(['add', %r, '-']))" % (
            os.path.dirname(__file__), run_dir)
        p = subprocess.run([sys.executable, "-c", script], input=json.dumps(cor, ensure_ascii=False),
                           capture_output=True, text=True, cwd=self.cwd)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("C-0001", p.stdout)

    def test_verified_needs_the_version_of_the_code_record(self):
        """版の証拠（code_version）を build_sha の静的な側に使えること。"""
        self.write_config(helpers.code_source(), helpers.logs_source())
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "all")
        run_dir = re.search(r"RUN_DIR=(\S+)", text).group(1)
        cli(self.cwd, "record", run_dir)
        self.add(run_dir, helpers.entry())
        s = helpers.FakeSession()
        s.stubs["logs"].add_response("filter_log_events", {"events": [
            event(1, json.dumps({"method": "POST", "path": "/orders", "status": 201, "commit": helpers.C1}))]})
        self.sessions.append(s)
        rc, text = cli(self.cwd, "dynamic", run_dir)
        self.assertEqual(rc, 0, text)
        ids = {r["kind"]: r["id"] for r in self.evidence(run_dir)}
        rc, text = self.add(run_dir, {
            "record": "correlation", "status": "verified",
            "static_refs": [{"id": ids["code_version"]}, {"id": ids["entrypoint"]}],
            "dynamic_refs": [{"id": ids["runtime_version"]}, {"id": ids["log_route"]}],
            "keys": [{"type": "build_sha", "normalization": "完全一致"}, {"type": "route_method", "normalization": "完全一致"}],
            "rationale": "版と入口の両方が一致する", "uncertainties": [], "gap_refs": []})
        self.assertEqual(rc, 0, text)

    def test_removed_code_collection_is_refused(self):
        """コードを集める手順は /legacy-decode だけが持つ。古い設定では接続せず、欠損にもならずに止まる。"""
        self.write_config({"id": "legacy-code", "type": "github", "enabled": True})
        self.assertEqual(cli(self.cwd, "init", "collection.json", "--mode", "all")[0], 2)
        for argv in (("init", "collection.json", "--mode", "static"), ("static", "x"), ("fetch", "x", "y", "z")):
            with self.assertRaises(SystemExit):
                cli(self.cwd, *argv)

    def test_refusals(self):
        self.write_config(helpers.code_source())  # 本番側のソースが無い
        for argv in (("plan", "collection.json"), ("init", "collection.json", "--mode", "all")):
            rc, text = cli(self.cwd, *argv)
            self.assertEqual(rc, 2)
            self.assertIn("本番側の有効なソース", text)
        self.write_config(helpers.code_source(enabled=False))
        rc, text = cli(self.cwd, "plan", "collection.json")
        self.assertEqual(rc, 2)
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "all")
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(os.path.join(self.cwd, "collection-runs")))
        rc, text = cli(self.cwd, "validate", "../outside")
        self.assertEqual(rc, 2)
        rc, text = cli(self.cwd, "plan", "../collection.json")
        self.assertEqual(rc, 2)

    def test_missing_boto3_is_a_gap(self):
        aws.versions = lambda: None
        run_dir = self.one_mode("dynamic", helpers.logs_source())
        rc, text = cli(self.cwd, "dynamic", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("skipped", text)
        gaps = jsonl(os.path.join(self.cwd, run_dir, "gaps.jsonl"))
        self.assertEqual(gaps[0]["reason"], "dependency_missing")
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("ラン状態: failed", text)


if __name__ == "__main__":
    unittest.main()
