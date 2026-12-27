"""Checks how .github/run_tests.sh collects results.

Each case builds a throwaway git repository, copies the script into it and
reads the exit code. Set RUN_TESTS_SCRIPT to check another copy of the script.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(
    os.environ.get("RUN_TESTS_SCRIPT")
    or pathlib.Path(__file__).resolve().parents[1] / "run_tests.sh"
)

REPO = pathlib.Path(__file__).resolve().parents[2]
GREEN_TEST = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1, 1)\n"
RED_TEST = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1, 2)\n"
READS_STDIN = (
    "import sys\nimport unittest\nclass T(unittest.TestCase):\n"
    "    def test_x(self):\n        sys.stdin.read()\n"
)


class RunTestsScriptTest(unittest.TestCase):
    def run_in_repo(self, files):
        """files: {path relative to the repository root: file content}."""
        with tempfile.TemporaryDirectory() as root:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["PYTHON"] = sys.executable
            subprocess.run(["git", "init", "-q", root], check=True, env=env)
            target = pathlib.Path(root, ".github", "run_tests.sh")
            target.parent.mkdir(parents=True)
            shutil.copy(SCRIPT, target)
            for rel, content in files.items():
                path = pathlib.Path(root, rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            subprocess.run(["git", "-C", root, "add", "-A"], check=True, env=env)
            return subprocess.run(
                ["bash", str(target)], capture_output=True, text=True,
                env=env, cwd=root, stdin=subprocess.DEVNULL,
            )

    def test_all_passing_exits_zero(self):
        p = self.run_in_repo({"a/tests/test_ok.py": GREEN_TEST, "b/tests/test_ok.py": GREEN_TEST})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("summary: 2 test directories", p.stdout)

    def test_one_failing_directory_exits_one_and_the_rest_still_run(self):
        p = self.run_in_repo({"a/tests/test_bad.py": RED_TEST, "b/tests/test_ok.py": GREEN_TEST})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("=== b/tests", p.stdout)
        self.assertIn("FAILED: a/tests", p.stderr)

    def test_no_test_directory_exits_one(self):
        p = self.run_in_repo({"README.md": "x\n"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("no test directory found", p.stderr)

    def test_a_test_that_reads_stdin_does_not_hide_later_directories(self):
        p = self.run_in_repo({"a/tests/test_stdin.py": READS_STDIN, "b/tests/test_bad.py": RED_TEST})
        self.assertIn("summary: 2 test directories", p.stdout, p.stdout + p.stderr)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("FAILED: b/tests", p.stderr)

    def test_a_skill_check_hit_exits_one(self):
        """The real check and rules, on a skill with a fetch that is not chained to the next line."""
        check = ".claude/skills/review-skill/"
        files = {"a/tests/test_ok.py": GREEN_TEST}
        for rel in ("bin/check_skill.py", "reference/check_rules.json"):
            files[check + rel] = (REPO / check / rel).read_text(encoding="utf-8")
        good = "```bash\ngit fetch origin main &&\ngit log -1 origin/main\n```\n"
        bad = good.replace(" &&", "")
        p = self.run_in_repo({**files, ".claude/skills/x/SKILL.md": good})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = self.run_in_repo({**files, ".claude/skills/x/SKILL.md": bad})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("fetch-not-chained", p.stdout)
        self.assertIn("FAILED: .claude/skills/review-skill/bin/check_skill.py", p.stderr)


if __name__ == "__main__":
    unittest.main()
