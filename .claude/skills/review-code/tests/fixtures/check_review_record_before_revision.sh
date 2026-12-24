#!/bin/sh
# レビュー記録（code-reviewer / doc-reviewer）の本体が規定の見出しで書かれているかを検査する。
# 使い方: .claude/skills/review-code/bin/check_review_record.sh [--doc] reports/audit/<記録>.md
#   既定: code-reviewer の報告書（雛形の記入ルール 1）
#   --doc: doc-reviewer の監査記録（doc-reviewer.md「監査記録」）。見出しの名前が 2 つ違い、(2) は行わない（根拠に番号付きの章が無いため）
# 検査:
#   (1) 本体（`# 根拠` より前）の `## ` 見出しが、規定の 6 つと同じ名前・同じ順序であること
#   (2) 根拠の各章（`## N. `）と節（`### N-X`）が、本体からその識別子で参照されていること
#       （常に書く 見なかった観点・0 章・先行結論との比較・8 章・付録 は対象外）
# 終了コード: 0 = 合格 / 1 = 違反あり / 2 = 使い方の誤り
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

ng=0
# コードフェンス（```）の中は見出しとして数えない（引用した Markdown で誤検知しないため）
stripped=$(awk '/^```/{fence=!fence; print ""; next} fence{print ""; next} {print}' "$f")
body=$(printf '%s\n' "$stripped" | awk '/^# 根拠/{exit} {print}')
evid=$(printf '%s\n' "$stripped" | awk '/^# 根拠/{p=1} p')

if [ -z "$evid" ]; then
  echo "NG: 「# 根拠」の見出しが無い"
  ng=$((ng + 1))
fi

# (1) 本体の 6 見出し
if [ "$mode" = "doc" ]; then
  expected='## 取り込んでよいか
## 指摘
## 他の PR との順序
## 後で追うもの
## 見た head とその後のコミット
## 取り込んだ後に確かめること'
else
  expected='## マージしてよいか
## 指摘
## 他の PR との順序
## 後で追うもの
## 見た head とその後のコミット
## リリース時に見るもの'
fi
actual=$(printf '%s\n' "$body" | grep -E '^## ' || true)
if [ "$actual" != "$expected" ]; then
  echo "NG: 本体の見出しが規定と違う"
  echo "  期待:"; printf '%s\n' "$expected" | sed 's/^/    /'
  echo "  実際:"; printf '%s\n' "$actual" | sed 's/^/    /'
  ng=$((ng + 1))
fi

# (2) 根拠の章・節が本体から参照されているか（code-reviewer の報告書のみ）
headings=""
[ "$mode" = "code" ] && headings=$(printf '%s\n' "$evid" | grep -E '^##+ ' || true)
while IFS= read -r h; do
  [ -n "$h" ] || continue
  case "$h" in
    "## 見なかった観点"*|"## 先行結論との比較"*|"## 付録"*|"## 0. "*|"## 8. "*) continue ;;
  esac
  n=$(printf '%s' "$h" | sed -nE 's/^## ([0-9])\. .*/\1/p')
  if [ -n "$n" ]; then
    id="$n 章"
    # 前に数字や - が無いことを求め、日付（2026-11-07 の 1-0 など）に当たらないようにする
    pat="(^|[^0-9-])($n ?章|$n-[A-C0-9])"
    [ "$n" = "1" ] && pat="$pat|根拠 [0-9]+"
  else
    s=$(printf '%s' "$h" | sed -nE 's/^### ([0-9]-[A-C0-9]).*/\1/p')
    [ -n "$s" ] || continue
    id="$s"
    pat="(^|[^0-9-])$s"
  fi
  if ! printf '%s\n' "$body" | grep -qE "$pat"; then
    echo "NG: 根拠「${id}」は本体から参照されていない（${h}）"
    ng=$((ng + 1))
  fi
done <<EOF_HEADINGS
$headings
EOF_HEADINGS

if [ "$ng" -eq 0 ]; then
  if [ "$mode" = "doc" ]; then
    echo "OK: 本体の 6 見出しを確認した（${f}）"
  else
    echo "OK: 本体の 6 見出しと、根拠の参照を確認した（${f}）"
  fi
  exit 0
fi
echo "違反 ${ng} 件（${f}）"
exit 1
