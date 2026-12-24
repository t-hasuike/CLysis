#!/bin/sh
# レビュー記録（code-reviewer / doc-reviewer）の本体が規定の形で書かれているかを検査する。
# 使い方: .claude/skills/review-code/bin/check_review_record.sh [--doc] reports/audit/<記録>.md
#   既定: code-reviewer の報告書。「# 検査記録」の部がある報告書（4 部構成。雛形の記入ルール 4）を、
#         同じディレクトリの check_review_record.py に渡す。部が無い報告書（以前の様式）は検査せずに違反として止め、
#         今の雛形で新しいファイルに書き直すよう伝える
#   --doc: doc-reviewer の監査記録（doc-reviewer.md「監査記録」）。本体（`# 根拠` より前）の `## ` 見出しが、
#          規定の 6 つと同じ名前・同じ順序であること
# 終了コード: 0 = 合格 / 1 = 違反あり / 2 = 使い方の誤り、または（既定で）ファイルを読めない・部の有無を判定できない
set -u

mode=code
if [ "${1:-}" = "--doc" ]; then
  mode=doc
  shift
fi
f="${1:-}"
if [ -z "$f" ] || [ ! -f "$f" ]; then
  echo "usage: $0 [--doc] <report.md>" >&2
  exit 2
fi

# code-reviewer の報告書: 4 部構成（「# 検査記録」の部がある）だけを Python の検査に渡す。
# 部があるかどうかは、Python の検査と同じフェンスの扱い（``` と ~~~、字下げ）で決める
if [ "$mode" = "code" ]; then
  # 読めないファイルで --detect が落ちると、終了コード 1（部が無い）と見分けられないため、先に止める
  if [ ! -r "$f" ]; then
    echo "読めない: ${f}" >&2
    exit 2
  fi
  python3 "$(dirname "$0")/check_review_record.py" --detect "$f"
  rc=$?
  if [ "$rc" -eq 0 ]; then
    exec python3 "$(dirname "$0")/check_review_record.py" "$f"
  fi
  if [ "$rc" -ne 1 ]; then
    echo "「# 検査記録」の部があるかを判定できない（終了コード ${rc}）: ${f}" >&2
    exit 2
  fi
  echo "NG: 「# 検査記録」の部が無い。以前の様式の報告書は検査しない。今の雛形（reference/review_report_template.md の 4 部構成）で新しいファイルに書き直す"
  echo "違反 1 件（${f}）"
  exit 1
fi

ng=0
# コードフェンス（```）の中は見出しとして数えない（引用した Markdown で誤検知しないため）
stripped=$(awk '/^```/{fence=!fence; print ""; next} fence{print ""; next} {print}' "$f")
body=$(printf '%s\n' "$stripped" | awk '/^# 根拠/{exit} {print}')
evid=$(printf '%s\n' "$stripped" | awk '/^# 根拠/{p=1} p')

if [ -z "$evid" ]; then
  echo "NG: 「# 根拠」の見出しが無い"
  ng=$((ng + 1))
fi

# 本体の 6 見出し
expected='## 取り込んでよいか
## 指摘
## 他の PR との順序
## 後で追うもの
## 見た head とその後のコミット
## 取り込んだ後に確かめること'
actual=$(printf '%s\n' "$body" | grep -E '^## ' || true)
if [ "$actual" != "$expected" ]; then
  echo "NG: 本体の見出しが規定と違う"
  echo "  期待:"; printf '%s\n' "$expected" | sed 's/^/    /'
  echo "  実際:"; printf '%s\n' "$actual" | sed 's/^/    /'
  ng=$((ng + 1))
fi

if [ "$ng" -eq 0 ]; then
  echo "OK: 本体の 6 見出しを確認した（${f}）"
  exit 0
fi
echo "違反 ${ng} 件（${f}）"
exit 1
