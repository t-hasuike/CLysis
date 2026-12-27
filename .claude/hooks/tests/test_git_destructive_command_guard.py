"""Tests for .claude/hooks/git-destructive-command-guard.sh.

The script is given a mock PreToolUse input on stdin; no command is executed and
nothing is written. Needs bash, jq, sed and grep.

Run from the repository root (CI also runs it on every pull request and push to main):
    python3 -m unittest discover -s .claude/hooks/tests

GUARD_TEST_SCRIPT can name another copy of the script to test (used to check that
these tests notice a script that answers "allow").
"""
import json
import os
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(os.environ.get("GUARD_TEST_SCRIPT")
              or Path(__file__).resolve().parents[1] / "git-destructive-command-guard.sh")

NOT_DENIED = (
    "git show HEAD",
    "git status",
    "git log --oneline",
    "git diff HEAD~1",
    "git switch -c feature/x origin/main",
    "ls",
    "rm -rf x",
    "touch marker.txt",
    # The denied words inside a quoted string, or as part of another word.
    'git commit -m "git checkout の使い方を追記"',
    "cat git_checkout.md",
)

DENIED = (
    ("git checkout main", "git checkout"),
    ("git checkout -b feature/x", "git checkout"),
    ("git --work-tree=/x status", "git --work-tree"),
    ("git clean -n .", "git clean"),
    ("git restore README.md", "git restore"),
    ("ls && git checkout main", "git checkout"),
    ("git -C /x restore README.md", "git restore"),
)


def run(stdin):
    return subprocess.run(["bash", str(SCRIPT)], input=stdin, capture_output=True, text=True)


def bash_input(command):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


class NotDeniedTest(unittest.TestCase):
    """No answer at all: the decision is left to the normal permission settings.

    An "allow" answer here would skip the confirmation before Bash runs.
    """

    def test_no_output_for_other_commands(self):
        for command in NOT_DENIED:
            with self.subTest(command=command):
                result = run(bash_input(command))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_no_output_without_a_command(self):
        for stdin in ("{}", json.dumps({"tool_name": "Bash", "tool_input": {}})):
            with self.subTest(stdin=stdin):
                result = run(stdin)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")


class DeniedTest(unittest.TestCase):
    def test_denies_the_four_git_subcommands(self):
        for command, label in DENIED:
            with self.subTest(command=command):
                result = run(bash_input(command))
                self.assertEqual(result.returncode, 0, result.stderr)
                out = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(out["hookEventName"], "PreToolUse")
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertIn(label, out["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
