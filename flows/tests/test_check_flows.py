"""flows/bin/check_flows.py のテスト。python3 -m unittest discover -s flows/tests"""
import contextlib
import io
import os
import re
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "flows", "bin"))
import check_flows  # noqa: E402

VALID = """\
name: sample
description: 例の流れ
use_when: テストのとき
inputs: [Issue の番号]
max_steps: 10
initial_step: first
steps:
  - name: first
    run: {skill: alpha}
    args: --mode x
    receives: [Issue の番号]
    passes: [記録]
    rules:
      - {when: できた, next: second}
      - {when: できない, next: ABORT}
  - name: second
    run:
      parallel: [{skill: alpha}, {skill: alpha}]
    skippable_when: 調べるだけのとき
    max_visits: 2
    rules:
      - {when: 済んだ, next: COMPLETE}
      - {when: やり直す, next: second}
"""


class CheckFlowsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, ".claude", "skills", "alpha"))
        open(os.path.join(self.root, ".claude", "skills", "alpha", "SKILL.md"), "w").close()
        os.makedirs(os.path.join(self.root, ".claude", "agents"))
        open(os.path.join(self.root, ".claude", "agents", "beta.md"), "w").close()
        os.makedirs(os.path.join(self.root, "flows"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, text, stem="sample"):
        path = os.path.join(self.root, "flows", stem + ".yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_flows.main(["--root", self.root, path])
        return code, out.getvalue()

    def assert_error(self, text, fragment, stem="sample"):
        code, out = self.run_check(text, stem)
        self.assertEqual(code, 1, out)
        self.assertIn(fragment, out)

    def test_valid(self):
        code, out = self.run_check(VALID)
        self.assertEqual(code, 0, out)
        self.assertEqual(out, "")

    def test_all_files_when_no_argument(self):
        self.run_check(VALID)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_flows.main(["--root", self.root]), 0)

    def test_yaml_syntax_error(self):
        self.assert_error("name: sample\nsteps: [\n", "YAML として読めない")

    def test_missing_required(self):
        self.assert_error(VALID.replace("use_when: テストのとき\n", ""), "必須の欄 'use_when' が無い")

    def test_missing_rules(self):
        text = VALID.replace(
            "    rules:\n      - {when: できた, next: second}\n      - {when: できない, next: ABORT}\n", "")
        self.assert_error(text, "必須の欄 'rules' が無い")

    def test_unknown_key(self):
        self.assert_error(VALID.replace("    skippable_when:", "    skip_when:"), "知らない欄 'skip_when'")

    def test_wrong_type(self):
        self.assert_error(VALID.replace("max_steps: 10", 'max_steps: "10"'), "max_steps は 1 以上の整数")

    def test_name_differs_from_file(self):
        self.assert_error(VALID, "ファイル名", stem="other")

    def test_duplicate_step(self):
        self.assert_error(VALID.replace("  - name: second", "  - name: first"), "工程の名前が重なる")

    def test_missing_skill(self):
        self.assert_error(VALID.replace("run: {skill: alpha}", "run: {skill: gone}"), "skill 'gone' が無い")

    def test_missing_agent(self):
        self.assert_error(VALID.replace("run: {skill: alpha}\n    args: --mode x", "run: {agent: gone}\n    args: 頼みごと"),
                          "agent 'gone' が無い")

    def test_agent_not_in_parallel(self):
        self.assert_error(VALID.replace("[{skill: alpha}, {skill: alpha}]", "[{skill: alpha}, {agent: beta}]"),
                          "parallel に agent は入れられない")

    def test_parallel_needs_two(self):
        self.assert_error(VALID.replace("parallel: [{skill: alpha}, {skill: alpha}]", "parallel: [{skill: alpha}]"),
                          "2 つ以上")

    def test_unknown_next(self):
        self.assert_error(VALID.replace("next: second}\n      - {when: できない", "next: secnd}\n      - {when: できない"),
                          "next 'secnd' が無い工程")

    def test_unknown_initial_step(self):
        self.assert_error(VALID.replace("initial_step: first", "initial_step: zero"), "initial_step 'zero' が無い工程")

    def test_unreachable_step(self):
        text = VALID + "  - name: orphan\n    run: {skill: alpha}\n    rules:\n      - {when: 済んだ, next: COMPLETE}\n"
        self.assert_error(text, "工程 'orphan': initial_step からたどり着けない")

    def test_cannot_reach_complete(self):
        self.assert_error(VALID.replace("{when: 済んだ, next: COMPLETE}", "{when: 済んだ, next: ABORT}"),
                          "COMPLETE にたどり着けない")

    def test_loop_needs_max_visits(self):
        self.assert_error(VALID.replace("    max_visits: 2\n", ""), "max_visits が要る")

    def test_missing_file_exits_2(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_flows.main(["--root", self.root, os.path.join(self.root, "flows", "none.yaml")]), 2)

    def test_abort_only_step(self):
        text = VALID.replace("    rules:\n      - {when: できた, next: second}\n      - {when: できない, next: ABORT}\n",
                             "    rules:\n      - {when: できない, next: ABORT}\n")
        text = text.replace("initial_step: first", "initial_step: second")
        text = text.replace("{when: 済んだ, next: COMPLETE}", "{when: 済んだ, next: COMPLETE}\n      - {when: 戻る, next: first}")
        self.assert_error(text, "工程 'first': COMPLETE にたどり着けない")

    def test_no_flows_dir_exits_2(self):
        os.rmdir(os.path.join(self.root, "flows"))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_flows.main(["--root", self.root]), 2)

    def test_not_utf8_exits_2(self):
        path = os.path.join(self.root, "flows", "sample.yaml")
        with open(path, "wb") as f:
            f.write("name: サンプル\n".encode("cp932"))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_flows.main(["--root", self.root, path]), 2)

    def test_yml_is_an_error(self):
        with open(os.path.join(self.root, "flows", "broken.yml"), "w") as f:
            f.write("name: [\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_flows.main(["--root", self.root]), 1)
        self.assertIn("拡張子は .yaml にする", out.getvalue())

    def test_args_not_on_parallel(self):
        text = VALID.replace("    max_visits: 2\n", "    max_visits: 2\n    args: --mode y\n")
        self.assert_error(text, "args は run が skill か agent の工程にだけ書ける")

    def test_agent_needs_args(self):
        self.assert_error(VALID.replace("run: {skill: alpha}\n    args: --mode x", "run: {agent: beta}"),
                          "args（頼みごと）が要る")

    def test_args_on_agent(self):
        text = VALID.replace("run: {skill: alpha}\n    args: --mode x", "run: {agent: beta}\n    args: 文書を監査する")
        code, out = self.run_check(text)
        self.assertEqual(code, 0, out)

    def test_args_must_be_text(self):
        self.assert_error(VALID.replace("args: --mode x", "args: [--mode, x]"), "args が空か文でない")

    def test_repo_flows_are_valid(self):
        """リポジトリの flows/*.yaml が、本物のスキルとエージェントで検査を通る。"""
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = check_flows.main(["--root", REPO])
        self.assertEqual(code, 0, out.getvalue())

    def test_readme_example_is_valid(self):
        """flows/README.md の例が、本物のスキルとエージェントで検査を通る。"""
        import yaml
        with open(os.path.join(REPO, "flows", "README.md"), encoding="utf-8") as f:
            m = re.search(r"```yaml\n(.*?)```", f.read(), re.S)
        self.assertIsNotNone(m)
        errs = check_flows.check_flow(yaml.safe_load(textwrap.dedent(m.group(1))), "example", REPO)
        self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
