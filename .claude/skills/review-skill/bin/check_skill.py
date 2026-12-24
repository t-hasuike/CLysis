#!/usr/bin/env python3
"""スキルの Markdown に、機械的な検査のルール（reference/check_rules.json）を当てる。

使い方: check_skill.py <ファイルかディレクトリ>...
  ディレクトリは配下の *.md をすべて当てる。
出力: 当たり 1 件を 1 行（<ファイル>:<行>: [<ルール ID>] <メッセージ>）。最後に件数の 1 行。
終了コード: 0 当たり無し / 1 当たりあり / 2 使い方の誤り・読めないファイル・ルールの誤り。
挙げるのは候補で、是非は人が判断する。依存は Python の標準ライブラリだけ。
"""
import json
import pathlib
import re
import sys

RULES = pathlib.Path(__file__).resolve().parent.parent / "reference" / "check_rules.json"
BASH_LANGS = {"bash", "sh", "shell", "zsh"}
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\\\]|\\\\.)*\"")
FENCE = re.compile(r"^\s*(```+|~~~+)\s*([A-Za-z0-9_+-]*)")


def load_rules():
    data = json.loads(RULES.read_text(encoding="utf-8"))
    rules = []
    for r in data["rules"]:
        if r["kind"] not in ("regex", "chain-broken", "fetch-not-chained"):
            raise ValueError(f"未知の kind: {r['kind']}")
        if r["scope"] not in ("text", "bash"):
            raise ValueError(f"未知の scope: {r['scope']}")
        r["_re"] = re.compile(r["pattern"]) if "pattern" in r else None
        rules.append(r)
    return rules


def bash_blocks(lines):
    """bash のコードブロックを、(行番号, 行) の論理行の列として返す。行末の \\ は次の行とつなぐ。"""
    blocks, cur, fence, start, buf = [], None, None, None, ""
    for no, line in enumerate(lines, 1):
        m = FENCE.match(line)
        if fence is None:
            if m:
                fence = m.group(1)
                cur = [] if m.group(2).lower() in BASH_LANGS else None
            continue
        if m and m.group(1).startswith(fence[0]) and len(m.group(1)) >= len(fence) and not m.group(2):
            if cur is not None:
                if buf:
                    cur.append((start, buf))
                blocks.append(cur)
            fence, cur, buf = None, None, ""
            continue
        if cur is None:
            continue
        s = line.rstrip()
        if not buf:
            start = no
        if s.endswith("\\"):
            buf += s[:-1] + " "
            continue
        buf += s
        cur.append((start, buf))
        buf = ""
    return blocks


def is_command(text):
    t = text.strip()
    return bool(t) and not t.startswith("#")


def ends_chained(text):
    t = text.strip()
    return t.endswith("&&") or t.endswith("||") or t.endswith("|")


def check_file(path, rules):
    lines = path.read_text(encoding="utf-8").splitlines()
    hits = []
    blocks = bash_blocks(lines)
    for r in rules:
        if r["kind"] == "regex":
            if r["scope"] == "text":
                for no, line in enumerate(lines, 1):
                    if r["_re"].search(line):
                        hits.append((no, r))
            else:
                for b in blocks:
                    for no, text in b:
                        if r["_re"].search(text):
                            hits.append((no, r))
            continue
        for b in blocks:
            cmds = [(no, t) for no, t in b if is_command(t)]
            for i, (no, text) in enumerate(cmds):
                if i + 1 >= len(cmds) or ends_chained(text):
                    continue
                if r["kind"] == "chain-broken":
                    if i > 0 and cmds[i - 1][1].strip().endswith("&&"):
                        hits.append((no, r))
                elif r["_re"].search(QUOTED.sub("''", text)):
                    # 引用符の中（jq の式の > など）を、書き出しと取り違えないため
                    hits.append((no, r))
    return sorted(hits, key=lambda h: (h[0], h[1]["id"]))


def main(argv):
    if not argv:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    try:
        rules = load_rules()
    except (OSError, ValueError, KeyError, re.error) as e:
        print(f"ルールを読めない: {RULES}: {e}", file=sys.stderr)
        return 2
    files = []
    for a in argv:
        p = pathlib.Path(a)
        if p.is_dir():
            files.extend(sorted(p.rglob("*.md")))
        elif p.is_file():
            files.append(p)
        else:
            print(f"見つからない: {a}", file=sys.stderr)
            return 2
    total = 0
    for f in files:
        try:
            hits = check_file(f, rules)
        except (OSError, UnicodeDecodeError) as e:
            print(f"読めない: {f}: {e}", file=sys.stderr)
            return 2
        for no, r in hits:
            print(f"{f}:{no}: [{r['id']}] {r['message']}")
        total += len(hits)
    print(f"当たり {total} 件（ファイル {len(files)} 件・ルール {len(rules)} 本）")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
