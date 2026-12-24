"""スキルが約束していることを、壊したら落ちる形で確かめる。boto3 は使わない（コード側は架空の記録だけ）。

- マスキング規則 v2 の表に挙げた形は、写しにも出力にも残らない
- 規則に当たる値が出力に残っていたら確定しない
- 作業領域の外には書かない
- 途中で止まった追記は取り消され、再実行しても記録が重複しない
- 雛形を作った後に記録を足したら、件数の行と表が合うまで確定しない
"""
import json
import os
import re
import tempfile
import unittest

import helpers

from lulib.common import LUError
from lulib import aws
from lulib.store import Run

from test_e2e import cli, jsonl, read

V = helpers.FAKE_VALUE          # 架空の値
OTHER = "zq" + "x7Kp" + "m2Wd9"  # 架空の値。検査式に当たらないよう分割して書く

# マスキング規則 v2 の表の形（reference/redaction.md「置換の規則」）。名前は規則名
DECIDED_FORMS = {
    "assigned_secret 引用符つき": ("const password = \"%s\";\n" % V),
    "assigned_secret 引用符つき =>": ("<?php return ['db_password' => '%s'];\n" % V),
    "assigned_secret 設定ファイルの引用符なし": ("db:\n  password: %s\n" % V),
    "assigned_secret export つき": ("export API_TOKEN=%s\n" % V),
    "conn_credentials": ("const url = 'mysql://root:%s@db.internal/app';\n" % V),
    "api_key": ("const k = '%s';\n" % helpers.AWS_KEY),
    "access_token": ("const t = '%s';\n" % ("ghp_" + "a" * 36)),
    "email": ("const to = 'owner@example.co.jp';\n"),
}
SECRETS = (V, helpers.AWS_KEY, "ghp_" + "a" * 36, "owner@example.co.jp")


class Base(unittest.TestCase):
    def setUp(self):
        self.cwd = tempfile.mkdtemp()
        helpers.write_record(self.cwd)
        saved = (aws.default_session, aws.versions)
        self.addCleanup(lambda: [setattr(aws, n, v) for n, v in zip(("default_session", "versions"), saved)])
        aws.versions = lambda: {"boto3": "test", "botocore": "test"}
        aws.default_session = self.empty_logs

    @staticmethod
    def empty_logs(profile, region):
        s = helpers.FakeSession()
        s.stubs["logs"].add_response("filter_log_events", {"events": []})
        return s

    def collect(self, run_dir):
        for cmd in ("record", "dynamic"):
            rc, text = cli(self.cwd, cmd, run_dir)
            self.assertEqual(rc, 0, text)

    def init(self, **over):
        with open(os.path.join(self.cwd, "collection.json"), "w", encoding="utf-8") as f:
            json.dump(helpers.make_config(helpers.code_source(**over), helpers.logs_source()), f)
        rc, text = cli(self.cwd, "init", "collection.json", "--mode", "all")
        self.assertEqual(rc, 0, text)
        return re.search(r"RUN_DIR=(\S+)", text).group(1)

    def path(self, run_dir, *parts):
        return os.path.join(self.cwd, run_dir, *parts)

    def add(self, run_dir, *records):
        with open(self.path(run_dir, "_work", "inbox.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r, ensure_ascii=False) for r in records))
        return cli(self.cwd, "add", run_dir, os.path.join(run_dir, "_work", "inbox.jsonl"))

    def fill_report(self, run_dir):
        p = self.path(run_dir, "report.md")
        text = re.sub(r"<!-- TODO.*?-->", "記入済み。", read(p), flags=re.S)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def gap(self, n=1):
        return {"record": "gap", "source_id": "legacy-code", "scope": "追加の欠損 %d" % n,
                "reason": "unverified", "impact": "未確認", "next_check": "確認する"}


class Masking(Base):
    def test_decided_forms_do_not_reach_the_copies(self):
        for name, form in DECIDED_FORMS.items():
            helpers.write_record(self.cwd, helpers.RECORD + "\n```\n" + form + "```\n")
            run_dir = self.init()
            rc, text = cli(self.cwd, "record", run_dir)
            self.assertEqual(rc, 0, text)
            copy = read(self.path(run_dir, "_work", "records", "legacy-code", "record.md"))
            for s in SECRETS:
                self.assertNotIn(s, copy, "%s の形が写しに残った" % name)
            self.assertIn("<REDACTED:", copy, name)

    def test_decided_forms_do_not_reach_the_output(self):
        run_dir = self.init()
        cli(self.cwd, "record", run_dir)
        before = len(jsonl(self.path(run_dir, "evidence.jsonl")))
        entry = helpers.entry(
            observation="password = \"%s\" を使って接続している" % V,
            data={"entry_type": "http_route", "method": "POST", "path": "/orders",
                  "handler": "mysql://root:%s@db.internal/app" % V})
        rc, text = self.add(run_dir, entry, dict(self.gap(), impact="連絡先は owner@example.co.jp"))
        self.assertEqual(rc, 0, text)
        ev = jsonl(self.path(run_dir, "evidence.jsonl"))
        self.assertEqual(len(ev), before + 1)
        out = helpers.all_output_text(self.path(run_dir)).replace(
            read(self.path(run_dir, "_work", "inbox.jsonl")), "")
        for s in SECRETS:
            self.assertNotIn(s, out)
        self.assertTrue(ev[-1]["redactions"], "置換した規則名が redactions に残る")

    def test_value_left_in_output_blocks_finalize(self):
        run_dir = self.init()
        self.collect(run_dir)
        p = self.path(run_dir, "evidence.jsonl")
        rows = jsonl(p)
        rows[-1]["observation"] = "token = \"%s\"" % OTHER  # 追記の検査を通らずに入った値
        with open(p, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1, text)
        self.assertIn("マスキングされていない値が残っている", text)
        self.assertFalse(os.path.exists(self.path(run_dir, "manifest.json")))

    def test_work_area_boundary(self):
        run_dir = self.init()
        run = Run.open(run_dir, self.cwd)
        for parts in (("..", "x"), ("records", "..", "..", "x"), ("/etc", "x")):
            with self.assertRaises(LUError, msg=parts):
                run.work_file(*parts)
        self.assertTrue(str(run.work_file("records", "a", "b.txt")).startswith(str(run.work)))
        run.close()


class Interrupted(Base):
    def test_failed_collect_is_undone_and_can_be_rerun(self):
        run_dir = self.init()
        sizes = {n: os.path.getsize(self.path(run_dir, n)) for n in ("evidence.jsonl", "gaps.jsonl")}
        real = Run.set_state

        def breaking(*a, **kw):  # 写しと証拠を書いた後に、受け取りが捕まえない例外を出す
            self.assertTrue(os.path.exists(self.path(run_dir, "_work", "records", "legacy-code", "record.md")))
            self.assertGreater(os.path.getsize(self.path(run_dir, "evidence.jsonl")), sizes["evidence.jsonl"])
            raise RuntimeError("stop")
        Run.set_state = breaking
        self.addCleanup(setattr, Run, "set_state", real)
        rc, text = cli(self.cwd, "record", run_dir)
        self.assertEqual(rc, 2, text)
        self.assertIn("途中で止まった", text)
        self.assertIn("取り消した", text)
        for n, size in sizes.items():
            self.assertEqual(os.path.getsize(self.path(run_dir, n)), size, "%s が始める前に戻っていない" % n)
        self.assertFalse(os.path.exists(self.path(run_dir, "_work", "records", "legacy-code")))
        state = json.loads(read(self.path(run_dir, "_work", "state.json")))
        self.assertIsNone(state["sources"]["legacy-code"]["state"])
        self.assertNotIn("pending", state)

        Run.set_state = real
        rc, text = cli(self.cwd, "record", run_dir)
        self.assertEqual(rc, 0, text)
        ids = [r["id"] for r in jsonl(self.path(run_dir, "evidence.jsonl"))]
        self.assertEqual(len(ids), len(set(ids)), "証拠の ID が重複した")
        self.assertEqual(ids[0], "E-0001")
        rc, text = cli(self.cwd, "validate", run_dir)
        self.assertNotIn("ID が重複", text)

    def test_killed_process_is_undone_on_next_open(self):
        run_dir = self.init()
        cli(self.cwd, "record", run_dir)
        before = read(self.path(run_dir, "evidence.jsonl"))
        run = Run.open(run_dir, self.cwd)
        counters = dict(run.state["counters"])
        run.begin("追記")
        run.add_gap("legacy-code", "止まる前に書いた欠損", "unverified", "x", "y")
        run.add_evidence("legacy-code", "job", {"type": "code"}, "止まる前に書いた証拠")
        run.close()  # commit せずに終わる（プロセスが止まると OS が排他を外す。それと同じ状態）

        self.assertNotEqual(read(self.path(run_dir, "evidence.jsonl")), before)
        rc, text = cli(self.cwd, "status", run_dir)  # status は読むだけで、取り消さない
        rc, text = self.add(run_dir, self.gap())
        self.assertEqual(rc, 0, text)
        self.assertIn("途中で止まっていた", text)
        self.assertEqual(read(self.path(run_dir, "evidence.jsonl")), before)
        gaps = jsonl(self.path(run_dir, "gaps.jsonl"))
        self.assertEqual([g["scope"] for g in gaps if "止まる前" in g["scope"]], [])
        self.assertEqual(gaps[-1]["id"], "G-%04d" % (counters["G"] + 1))

    def test_running_collect_is_not_undone_by_another_command(self):
        run_dir = self.init()
        cli(self.cwd, "record", run_dir)
        run = Run.open(run_dir, self.cwd)  # 別の実行がこのランを使っている状態
        run.begin("ソース legacy-code の収集")
        run.add_gap("legacy-code", "実行中に書いた欠損", "unverified", "x", "y")
        before = read(self.path(run_dir, "gaps.jsonl"))
        for cmd in ("report", "record", "finalize", "clean"):
            rc, text = cli(self.cwd, cmd, run_dir)
            self.assertEqual(rc, 2, cmd + text)
            self.assertIn("実行中", text)
        rc, text = self.add(run_dir, self.gap())
        self.assertEqual(rc, 2, text)
        self.assertEqual(read(self.path(run_dir, "gaps.jsonl")), before, "実行中の記録を取り消してはいけない")
        self.assertIn("pending", json.loads(read(self.path(run_dir, "_work", "state.json"))))
        run.commit()
        run.close()
        rc, text = self.add(run_dir, self.gap(2))  # 終われば使える。実行中の記録は残る
        self.assertEqual(rc, 0, text)
        self.assertIn("実行中に書いた欠損", read(self.path(run_dir, "gaps.jsonl")))

    def test_stale_pending_from_a_dead_run_never_blocks(self):
        # 止まった実行の記録が残っていても（以前の版の pid つきを含む）、排他が取れれば取り消して進む
        run_dir = self.init()
        cli(self.cwd, "record", run_dir)
        before = read(self.path(run_dir, "gaps.jsonl"))
        run = Run.open(run_dir, self.cwd)
        run.begin("追記")
        run.add_gap("legacy-code", "止まる前に書いた欠損", "unverified", "x", "y")
        state_path = self.path(run_dir, "_work", "state.json")
        state = json.loads(read(state_path))
        state["pending"]["pid"] = 1  # どのホストでも生きている pid
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f)
        run.close()
        for cmd in ("report", "clean"):
            rc, text = cli(self.cwd, cmd, run_dir)
            self.assertEqual(rc, 0, cmd + text)
            if cmd == "report":
                self.assertIn("途中で止まっていた", text)
                self.assertEqual(read(self.path(run_dir, "gaps.jsonl")), before)

    def test_rollback_touches_only_run_files(self):
        run_dir = self.init()
        victim = os.path.join(self.cwd, "victim.txt")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("0123456789")
        run = Run.open(run_dir, self.cwd)
        run.begin("追記")
        run.close()
        state_path = self.path(run_dir, "_work", "state.json")
        state = json.loads(read(state_path))
        state["pending"]["sizes"]["../../victim.txt"] = 0
        state["pending"]["sizes"]["gaps.jsonl"] = 10 ** 9  # 今より長い値では伸ばさない
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f)
        size = os.path.getsize(self.path(run_dir, "gaps.jsonl"))
        Run.open(run_dir, self.cwd).close()
        self.assertEqual(read(victim), "0123456789")
        self.assertEqual(os.path.getsize(self.path(run_dir, "gaps.jsonl")), size)

    def test_rejected_add_leaves_no_trace(self):
        run_dir = self.init()
        cli(self.cwd, "record", run_dir)
        before = {n: read(self.path(run_dir, n)) for n in ("evidence.jsonl", "gaps.jsonl")}
        rc, text = self.add(run_dir, self.gap(), dict(self.gap(), reason="no_such_reason"))
        self.assertEqual(rc, 1, text)
        self.assertEqual({n: read(self.path(run_dir, n)) for n in before}, before)
        self.assertNotIn("pending", json.loads(read(self.path(run_dir, "_work", "state.json"))))


class ReportTables(Base):
    def test_report_tables_follow_later_additions(self):
        run_dir = self.init()
        self.collect(run_dir)
        rc, text = cli(self.cwd, "report", run_dir)
        self.assertEqual(rc, 0, text)
        self.fill_report(run_dir)
        p = self.path(run_dir, "report.md")
        n_gaps = len(jsonl(self.path(run_dir, "gaps.jsonl")))
        self.assertIn("欠損 %d、" % n_gaps, read(p))

        rc, text = self.add(run_dir, self.gap())
        self.assertEqual(rc, 0, text)
        gid = re.search(r"追記した ID: (G-\d+)", text).group(1)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1, text)
        self.assertIn("件数の行か表が出力と合っていない", text)
        self.assertFalse(os.path.exists(self.path(run_dir, "manifest.json")))

        rc, text = cli(self.cwd, "report", run_dir)
        self.assertEqual(rc, 0, text)
        self.assertIn("更新した", text)
        report = read(p)
        self.assertIn("欠損 %d、" % (n_gaps + 1), report)
        self.assertIn("| %s |" % gid, report)
        self.assertIn("記入済み。", report, "本文は残る")
        rc, text = cli(self.cwd, "report", run_dir)
        self.assertIn("更新する箇所は無い", text)

        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        rc, text = cli(self.cwd, "validate", run_dir)  # 確定後（マニフェストから組み立てた表）でも合う
        self.assertEqual(rc, 0, text)

    def test_cells_with_cr_or_marker_text_can_be_finalized(self):
        run_dir = self.init()
        self.collect(run_dir)
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        rc, text = self.add(run_dir, dict(self.gap(), impact="line1\rline2\r\nline3"),
                            dict(self.gap(2), scope="印に似た文 <!-- /AUTO:gaps --> を含む"))
        self.assertEqual(rc, 0, text)
        rc, text = cli(self.cwd, "report", run_dir)
        self.assertEqual(rc, 0, text)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 0, text)
        rc, text = cli(self.cwd, "validate", run_dir)
        self.assertEqual(rc, 0, text)

    def test_report_without_markers_blocks_finalize(self):
        run_dir = self.init()
        self.collect(run_dir)
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        p = self.path(run_dir, "report.md")
        text = re.sub(r"<!-- /?AUTO:[a-z]+ -->\n?", "", read(p))  # 本文を丸ごと書き直して印が消えた
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1, text)
        self.assertIn("印（AUTO）が無い", text)
        self.assertFalse(os.path.exists(self.path(run_dir, "manifest.json")))

    def test_hand_edited_count_blocks_finalize(self):
        run_dir = self.init()
        self.collect(run_dir)
        cli(self.cwd, "report", run_dir)
        self.fill_report(run_dir)
        p = self.path(run_dir, "report.md")
        text = re.sub(r"- 件数: 証拠 \d+", "- 件数: 証拠 999", read(p))
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        rc, text = cli(self.cwd, "finalize", run_dir)
        self.assertEqual(rc, 1, text)
        self.assertIn("counts", text)


if __name__ == "__main__":
    unittest.main()
