#!/bin/bash
# git-destructive-command-guard.sh
#
# PreToolUse hook（matcher: Bash）。
# 「git checkout」「git --work-tree」「git clean」「git restore」を含むコマンドの実行を拒否する。
# これらは追跡対象外ファイルを予告なく削除しうる破壊的操作であり、
# 定義文で禁止するだけでは遵守が確率的なため、ハーネス側で決定的に拒否する。
#
# 入力: stdin に JSON。実行対象コマンド文字列は .tool_input.command。
# 出力: stdout に hookSpecificOutput.permissionDecision（allow / deny）を含む JSON。
#       deny 判定は終了コードではなく JSON で表現し、常に exit 0 で終える。
#
# 判定条件（誤検知対策）:
#   1. シングルクオート・ダブルクオートで囲まれた部分文字列を除去してから判定する。
#      コミットメッセージ等の引用文字列内に対象語が現れるだけのケースを誤検知しない。
#   2. シェルの区切り文字（; & |）またはコマンド先頭から git が始まる位置を境界として判定する。
#      git_checkout.md や digital-checkout のような単語の一部は誤検知しない。
#   3. 既知の限界: 対象語（checkout/clean/restore/--work-tree）が git 起動と同一クローズ内に
#      空白区切りの単語として現れるかだけを見ており、argv 上のサブコマンド位置は検証していない。
#      git add checkout のように「checkout」という名のファイルを引数に渡す操作は誤検知しうる
#      （安全側に倒す設計）。

set -euo pipefail

emit_allow() {
  jq -n --arg reason "${1:-ok}" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "allow", permissionDecisionReason: $reason}}'
}

emit_deny() {
  jq -n --arg reason "$1" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $reason}}'
}

EVENT_DATA=$(cat)
CMD=$(printf '%s' "$EVENT_DATA" | jq -r '.tool_input.command // empty')

if [ -z "$CMD" ]; then
  emit_allow "skip: no command in tool_input"
  exit 0
fi

# 引用文字列内の文字列を除去してから判定する（誤検知対策1）
STRIPPED=$(printf '%s' "$CMD" | sed -E "s/'[^']*'/ /g; s/\"[^\"]*\"/ /g")

# gitコマンド起動位置の境界（コマンド先頭、または ; & | の直後）
BOUNDARY='(^|[;&|][|]?)[[:space:]]*git'

LABELS=("git checkout" "git --work-tree" "git clean" "git restore")
PATTERNS=(
  "${BOUNDARY}[^;&|]*[[:space:]]checkout([[:space:]]|\$)"
  "${BOUNDARY}[^;&|]*--work-tree([[:space:]=]|\$)"
  "${BOUNDARY}[^;&|]*[[:space:]]clean([[:space:]]|\$)"
  "${BOUNDARY}[^;&|]*[[:space:]]restore([[:space:]]|\$)"
)

for i in "${!PATTERNS[@]}"; do
  if printf '%s' "$STRIPPED" | grep -qE "${PATTERNS[$i]}"; then
    REASON="$(printf '%s\n\n%s\n\n%s\n%s\n%s\n' \
      "BLOCKED: ${LABELS[$i]} を含むコマンドは拒否されました。" \
      "理由: 追跡対象外ファイルを予告なく削除しうる破壊的操作のため、ハーネス側で決定的に拒否しています。" \
      "代替手段:" \
      "- 内容の読み取りのみが必要なら git show を使用してください。" \
      "- 新規ブランチの作成が必要なら git switch -c を使用してください。")"
    emit_deny "$REASON"
    exit 0
  fi
done

emit_allow "skip: no denied git subcommand detected"
exit 0
