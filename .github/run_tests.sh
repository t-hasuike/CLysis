#!/usr/bin/env bash
# Runs every test directory in the repository, the flow definition check and the skill check.
# A test directory is any tracked directory named "tests" that holds test_*.py.
# Usage (from anywhere): bash .github/run_tests.sh
# Needs the libraries in requirements.txt. Some tests also call jq.
# After changing this script, run .github/tests (this script runs it too).
# Exit code: 0 when everything passed, 1 when anything failed or no test directory was found.
set -u

PY="${PYTHON:-python3}"
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" || exit 1
cd "$ROOT" || exit 1

listing="$(git ls-files -- 'tests/test_*.py' '*/tests/test_*.py')" || exit 1
dirs="$(printf '%s\n' "$listing" | sed -n 's#/test_[^/]*\.py$##p' | sort -u)"
if [ -z "$dirs" ]; then
  echo "no test directory found (looked for tests/test_*.py)" >&2
  exit 1
fi

failed=""
count=0
while IFS= read -r d; do
  count=$((count + 1))
  echo "=== $d"
  # The tests get an empty stdin (/dev/null): the loop reads the directory list from stdin,
  # and a test that read it would swallow the directories not run yet.
  if ! "$PY" -m unittest discover -s "$d" </dev/null; then
    failed="$failed $d"
  fi
done <<EOF_DIRS
$dirs
EOF_DIRS

echo "=== flows/bin/check_flows.py"
if [ -f flows/bin/check_flows.py ]; then
  if ! "$PY" flows/bin/check_flows.py; then
    failed="$failed flows/bin/check_flows.py"
  fi
else
  echo "skipped: flows/bin/check_flows.py is not in this repository"
fi

# The skill check exits 1 on a hit and 2 when it cannot run. Both count as a failure here.
SKILL_CHECK=.claude/skills/review-skill/bin/check_skill.py
echo "=== $SKILL_CHECK"
if [ -f "$SKILL_CHECK" ]; then
  if ! "$PY" "$SKILL_CHECK" .claude/skills; then
    failed="$failed $SKILL_CHECK"
  fi
else
  echo "skipped: $SKILL_CHECK is not in this repository"
fi

echo "=== summary: $count test directories"
if [ -n "$failed" ]; then
  echo "FAILED:$failed" >&2
  exit 1
fi
echo "all passed"
