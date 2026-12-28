#!/bin/bash
# git-destructive-command-guard.sh
#
# PreToolUse hook（matcher: Bash）。
# 「git checkout」「git --work-tree」「git clean」「git restore」を含むコマンドの実行を拒否する。
# これらは追跡対象外ファイルを予告なく削除しうる破壊的操作であり、
# 定義文で禁止するだけでは遵守が確率的なため、ハーネス側で決定的に拒否する。
#
# 入力: stdin に JSON。実行対象コマンド文字列は .tool_input.command。
# 出力: 拒否するときだけ、stdout に hookSpecificOutput.permissionDecision（deny）を含む JSON。
#       deny 判定は終了コードではなく JSON で表現し、入力から .tool_input.command を引ければ exit 0 で終える
#       （入力が JSON として読めないとき・オブジェクトでないとき・tool_input がオブジェクトでないときは、
#       何も出さず jq の終了コードで終わる）。
#       拒否しないときは何も出さず、通常の権限の確認に任せる。allow を返すと確認が省かれ、
#       pip install や npm install なども確認なしで実行されるため、返さない。
#
# このスクリプトを変えたら、リポジトリのルートで python3 -m unittest discover -s .claude/hooks/tests を流す
# （CI でも PR と main への push のたびに走る）。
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
#
# 止めない書き方（止めそこなう側の限界）:
#   止めるのは、git が、コマンドの文字列の各行の先頭か、区切り文字（; & |）の直後にある書き方である
#   （git checkout . や cd x && git clean -fd）。次の書き方は拒否せず、何も出さずに終わる。
#     - 同じ行で git の前に、引用符で囲まれていない別の語がある: sudo git ...、env X=1 git ...、command git ...、xargs git ...、/usr/bin/git ...
#     - かっこ・コマンド置換の開きかっこの直後: (git ...)、$(git ...)
#     - 制御の構文の語（then・do など）の直後（同じ行）: if ...; then git ...; fi、for ...; do git ...; done
#     - 1 行の中で閉じる引用符の中の文字列を別のシェルに渡す: bash -c "git ..."（判定条件 1 が引用符の中を除くため）
#   かっこや構文の中でも、git が行の先頭か区切り文字の直後にあれば止める（(cd x; git ...)、then の次の行の git ...）。
#   引用符の中を除くのも行ごとなので、引用符つきの語だけが git の前にあるとき（'x' git ...）と、
#   行をまたぐ引用符の中の行の先頭に git があるとき（複数行の -m "..." や bash -c "..." の中の行）も止める。
#   ヒアドキュメントの本文の行も同じ見方で見るので、文として書いた行を止めることがある（誤って止める側）。
#   ここに挙げたものが全部ではない。拒否しなかったコマンドは、通常の権限の確認（人への確認）に回る。
#   Bash を広く許可している設定では、その確認が出ずに実行される。人への確認を出さない権限のモードでは、
#   代わりの検査が止めるとは限らない。auto モードで、上の書き方（env X=1 を前に置く形）の、
#   追跡外のファイルを消すコマンドが、確認なしで実行された（一時の場所の、消してよいファイルで 1 回確かめた。
#   2026-12）。大事なファイルのある場所で同じ扱いになるかは、確かめていない。
#   この hook は、うっかり書かれたふつうの書き方を止めるもので、わざと避ける書き方までは止めない。

set -euo pipefail

emit_deny() {
  jq -n --arg reason "$1" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $reason}}'
}

EVENT_DATA=$(cat)
CMD=$(printf '%s' "$EVENT_DATA" | jq -r '.tool_input.command // empty')

if [ -z "$CMD" ]; then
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

exit 0
