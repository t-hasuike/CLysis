"""Tests for the plugin parts: .claude-plugin/plugin.json and plugin/context.sh.

The hook commands are taken from plugin.json and run as written, so a change to
plugin.json is exercised by these tests without copying the command here.
The one exception is test_no_output_without_plugin_root, which calls
plugin/context.sh directly (the command in plugin.json cannot be run without
the plugin root it is addressed by).
Needs bash, jq and sed. Nothing is written; the hooks only read the JSON on stdin.

Run from the repository root:
    python3 -m unittest discover -s plugin/tests

PLUGIN_TEST_MANIFEST can name another plugin.json to test (used to check that
these tests notice a broken manifest).
"""
import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(os.environ.get("PLUGIN_TEST_MANIFEST") or ROOT / ".claude-plugin" / "plugin.json")
SETTINGS = ROOT / ".claude" / "settings.json"
PLUGIN_NAME = "clysis"


def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def commands(event, matcher=None):
    """The command strings registered in plugin.json for an event (and matcher)."""
    found = []
    for entry in manifest()["hooks"].get(event, []):
        if matcher is not None and entry.get("matcher") != matcher:
            continue
        found.extend(h["command"] for h in entry["hooks"])
    return found


def run(command, stdin="", plugin_root=str(ROOT)):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=plugin_root)
    return subprocess.run(
        ["bash", "-c", command], input=stdin, env=env,
        capture_output=True, text=True, timeout=30,
    )


def decision(stdout):
    if not stdout.strip():
        return None
    return json.loads(stdout)["hookSpecificOutput"]["permissionDecision"]


def hook_scripts(hooks):
    """{(event, matcher): sorted names of the .claude/hooks/ scripts registered there}.

    Every event is read. Entries that call no script under .claude/hooks/ are left
    out (the plugin's own SessionStart and SubagentStart hooks call plugin/context.sh).
    """
    table = {}
    for event, entries in hooks.items():
        for entry in entries:
            names = []
            for h in entry["hooks"]:
                names.extend(
                    part.strip('"').rsplit("/", 1)[-1]
                    for part in h["command"].split()
                    if ".claude/hooks/" in part
                )
            if names:
                key = (event, entry.get("matcher", ""))
                table[key] = sorted(table.get(key, []) + names)
    return table


# The two differences README.md allows between the two registrations of a .claude/hooks/
# script. A plugin.json command with these two undone must read exactly as the
# settings.json command does.
MEMORY_RENAME = f"sed 's#agent-memory/{PLUGIN_NAME}-#agent-memory/#g' | "


def as_settings_command(plugin_command):
    """A plugin.json command, rewritten to the form .claude/settings.json registers it in."""
    if plugin_command.startswith(MEMORY_RENAME):
        plugin_command = plugin_command[len(MEMORY_RENAME):]
    return plugin_command.replace("${CLAUDE_PLUGIN_ROOT}", "$CLAUDE_PROJECT_DIR")


def hook_commands(hooks):
    """{(event, matcher): sorted commands that call a script under .claude/hooks/}."""
    table = {}
    for event, entries in hooks.items():
        for entry in entries:
            found = [h["command"] for h in entry["hooks"] if ".claude/hooks/" in h["command"]]
            if found:
                key = (event, entry.get("matcher", ""))
                table[key] = sorted(table.get(key, []) + found)
    return table


class BashGuardTest(unittest.TestCase):
    """The guard for Bash answers only when it stops a command."""

    def setUp(self):
        self.cmds = commands("PreToolUse", "Bash")
        self.assertEqual(len(self.cmds), 1, "one Bash hook is expected in plugin.json")

    def ask(self, bash_command):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": bash_command}})
        result = run(self.cmds[0], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_allowed_commands_get_no_answer(self):
        # An "allow" answer here would let Bash run without the user's permission prompt.
        for bash_command in ("touch MARKER.txt", "git status", "ls -la"):
            with self.subTest(command=bash_command):
                self.assertEqual(self.ask(bash_command).strip(), "")

    def test_destructive_git_commands_are_denied(self):
        for bash_command in ("git clean -n .", "git checkout main", "git restore README.md",
                             "git --work-tree=/x status"):
            with self.subTest(command=bash_command):
                self.assertEqual(decision(self.ask(bash_command)), "deny")


class MemoryGuardTest(unittest.TestCase):
    """The guard for the reviewers' memory also covers the plugin's memory folders."""

    def setUp(self):
        self.cmds = commands("PreToolUse", "Write|Edit|MultiEdit|NotebookEdit")
        self.assertEqual(len(self.cmds), 1, "one write hook is expected in plugin.json")

    def ask(self, file_path):
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": file_path, "content": "x"}})
        result = run(self.cmds[0], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_other_files_in_reviewer_memory_are_denied(self):
        for agent in ("code-reviewer", "doc-reviewer"):
            for folder in (agent, f"{PLUGIN_NAME}-{agent}"):
                path = f"/work/project/.claude/agent-memory/{folder}/feedback_x.md"
                with self.subTest(path=path):
                    self.assertEqual(decision(self.ask(path)), "deny")

    def test_allowed_files_and_other_paths_get_no_answer(self):
        paths = [
            f"/work/project/.claude/agent-memory/{PLUGIN_NAME}-code-reviewer/MEMORY.md",
            f"/work/project/.claude/agent-memory/{PLUGIN_NAME}-doc-reviewer/followup_open_items.md",
            f"/work/project/.claude/agent-memory/{PLUGIN_NAME}-investigator/note.md",
            "/work/project/reports/note.md",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.ask(path).strip(), "")


class ContextNoteTest(unittest.TestCase):
    """The note that tells a session and a subagent where the plugin root is."""

    def test_note_names_the_plugin_root(self):
        for event in ("SessionStart", "SubagentStart"):
            cmds = commands(event)
            self.assertEqual(len(cmds), 1, f"one {event} hook is expected in plugin.json")
            with self.subTest(event=event):
                result = run(cmds[0])
                self.assertEqual(result.returncode, 0, result.stderr)
                out = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(out["hookEventName"], event)
                self.assertIn(str(ROOT), out["additionalContext"])
                note = out["additionalContext"]
                for agent in ("code-reviewer", "doc-reviewer", "investigator"):
                    self.assertIn(f"{PLUGIN_NAME}:{agent}", note)
                # Terms from both lists of the note (read under the plugin root / stay in the
                # user's project). Only checks that each term appears somewhere in the note,
                # not which of the two lists it is on.
                for term in ("flows/", ".claude/skills/", ".claude/agents/", "IMPACT_AXES.md",
                             "CLAUDE.md", "knowledge/README.md",
                             "reports/", "workspace/", ".claude/agent-memory/", "CONVENTIONS.md",
                             "DOMAIN.md", "review_targets.yml", "collection.json"):
                    self.assertIn(term, note)

    def test_no_output_without_plugin_root(self):
        result = run(f'bash "{ROOT}/plugin/context.sh" SessionStart', plugin_root="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")


class ManifestTest(unittest.TestCase):
    def test_name_and_paths_exist(self):
        data = manifest()
        self.assertEqual(data["name"], PLUGIN_NAME)
        for rel in data["skills"] + data["agents"]:
            with self.subTest(path=rel):
                self.assertTrue((ROOT / rel).exists(), f"{rel} is named in plugin.json but does not exist")
        for names in hook_scripts(data["hooks"]).values():
            for name in names:
                with self.subTest(script=name):
                    self.assertTrue((ROOT / ".claude" / "hooks" / name).is_file())

    def test_same_hooks_as_settings_json(self):
        # The hooks are registered twice: .claude/settings.json (clone) and plugin.json (plugin).
        # Only hooks that call a script under .claude/hooks/ are compared.
        settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        in_settings = hook_scripts(settings["hooks"])
        in_plugin = hook_scripts(manifest()["hooks"])
        self.assertEqual(
            in_plugin, in_settings,
            "the .claude/hooks/ scripts differ between .claude-plugin/plugin.json and "
            ".claude/settings.json; register the same scripts for the same events and matchers in both",
        )

    def test_same_commands_as_settings_json(self):
        # README.md ("プラグインとして使う") allows two differences between the two
        # registrations: how the script is addressed, and the memory folder rename.
        # Anything else (a filter after the script, another rewrite before it) fails here.
        settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        in_settings = hook_commands(settings["hooks"])
        in_plugin = {
            key: sorted(as_settings_command(c) for c in cmds)
            for key, cmds in hook_commands(manifest()["hooks"]).items()
        }
        self.assertEqual(
            in_plugin, in_settings,
            "a .claude/hooks/ script is called differently in .claude-plugin/plugin.json and "
            ".claude/settings.json; call it the same way in both. If the plugin needs another "
            "difference, add it to the table in README.md and to as_settings_command in the same change",
        )


if __name__ == "__main__":
    unittest.main()
