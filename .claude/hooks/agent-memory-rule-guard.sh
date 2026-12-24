#!/bin/bash
# agent-memory-rule-guard.sh
#
# PreToolUse hook（matcher: Write|Edit|MultiEdit|NotebookEdit）。
# `.claude/agent-memory/doc-reviewer/` と `code-reviewer/` への書き込みを、`followup_open_items.md` と
# `MEMORY.md` 以外はすべて拒否する（許可リスト形。レビュー手順の規則はエージェント定義「事実確認の原則」が正本）。
#
# 入力: stdin に JSON。対象パスは .tool_input.file_path。
# 出力: 拒否時のみ stdout に hookSpecificOutput.permissionDecision=deny の JSON を出す。それ以外は何も出さず exit 0
#       （判定を通常の権限設定に委ねる）。

input=$(cat)
path=$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty')
[ -z "$path" ] && exit 0

case "$path" in
  */.claude/agent-memory/doc-reviewer/*|*/.claude/agent-memory/code-reviewer/*|.claude/agent-memory/doc-reviewer/*|.claude/agent-memory/code-reviewer/*)
    base=${path##*/}
    case "$base" in
      followup_open_items.md|MEMORY.md) exit 0 ;;
    esac
    jq -n --arg reason "レビュアーのメモリに書けるのは followup_open_items.md と MEMORY.md だけ（レビュー手順の規則はエージェント定義「事実確認の原則」が正本。原則から導けない事実は監査記録の knowledge 候補に書く）: $path" \
      '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $reason}}'
    ;;
esac
exit 0
