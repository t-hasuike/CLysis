#!/usr/bin/env python3
"""flows/*.yaml（流れの定義）を検査する。形式は flows/README.md。

終了コード: 0 = 誤り無し、1 = 誤りあり、2 = 実行できない。
"""
import argparse
import os
import re
import sys

TERMINALS = ("COMPLETE", "ABORT")
FLOW_KEYS = {"name", "description", "use_when", "inputs", "max_steps", "initial_step", "steps"}
FLOW_REQUIRED = ("name", "description", "use_when", "max_steps", "initial_step", "steps")
STEP_KEYS = {"name", "run", "args", "receives", "passes", "rules", "skippable_when", "max_visits"}
STEP_REQUIRED = ("name", "run", "rules")
RULE_KEYS = {"when", "next"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _is_text(v):
    return isinstance(v, str) and v.strip() != ""


def _is_pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def _is_text_list(v):
    return isinstance(v, list) and all(_is_text(x) for x in v)


def _check_target(target, root, where, errors):
    """run の 1 つ（skill か agent）を検査する。"""
    if not isinstance(target, dict) or len(target) != 1:
        errors.append(f"{where}: skill か agent のどちらか 1 つを書く")
        return
    kind, name = next(iter(target.items()))
    if kind not in ("skill", "agent"):
        errors.append(f"{where}: 知らない種類 '{kind}'（skill か agent）")
        return
    if not _is_text(name):
        errors.append(f"{where}: {kind} の名前が空")
        return
    path = (os.path.join(root, ".claude", "skills", name, "SKILL.md") if kind == "skill"
            else os.path.join(root, ".claude", "agents", name + ".md"))
    if not os.path.isfile(path):
        errors.append(f"{where}: {kind} '{name}' が無い（{os.path.relpath(path, root)}）")


def _check_run(run, root, where, errors):
    if isinstance(run, dict) and set(run) == {"parallel"}:
        items = run["parallel"]
        if not isinstance(items, list) or len(items) < 2:
            errors.append(f"{where}.parallel: 2 つ以上を並べる")
            return
        for i, t in enumerate(items):
            _check_target(t, root, f"{where}.parallel[{i}]", errors)
            if isinstance(t, dict) and set(t) == {"agent"}:
                errors.append(f"{where}.parallel[{i}]: parallel に agent は入れられない（頼みごとの args を渡せない）")
    else:
        _check_target(run, root, where, errors)


def _reachable(start, edges):
    seen, stack = set(), [start]
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack.extend(edges.get(n, ()))
    return seen


def _on_cycle(edges, names):
    """自分に戻ってこられる工程の集合。"""
    out = set()
    for n in names:
        for m in edges.get(n, ()):
            if n in _reachable(m, edges):
                out.add(n)
                break
    return out


def check_flow(data, file_stem, root):
    """1 つの定義の誤りを文の一覧で返す。"""
    errors = []
    if not isinstance(data, dict):
        return ["最上位が対応表（key: value）でない"]
    for k in sorted(set(data) - FLOW_KEYS):
        errors.append(f"知らない欄 '{k}'")
    for k in FLOW_REQUIRED:
        if k not in data:
            errors.append(f"必須の欄 '{k}' が無い")
    name = data.get("name")
    if "name" in data:
        if not _is_text(name) or not NAME_RE.match(name):
            errors.append("name は英小文字・数字・ハイフン")
        elif name != file_stem:
            errors.append(f"name '{name}' がファイル名 '{file_stem}' と違う")
    for k in ("description", "use_when"):
        if k in data and not _is_text(data[k]):
            errors.append(f"{k} が空か文でない")
    if "inputs" in data and not _is_text_list(data["inputs"]):
        errors.append("inputs は文の一覧")
    if "max_steps" in data and not _is_pos_int(data["max_steps"]):
        errors.append("max_steps は 1 以上の整数")

    steps = data.get("steps")
    if "steps" in data and (not isinstance(steps, list) or not steps):
        errors.append("steps は 1 件以上の一覧")
        steps = []
    steps = steps or []

    names, edges, visits = [], {}, {}
    for i, st in enumerate(steps):
        where = f"steps[{i}]"
        if not isinstance(st, dict):
            errors.append(f"{where}: 対応表でない")
            continue
        sname = st.get("name")
        if _is_text(sname):
            where = f"steps[{i}] '{sname}'"
        for k in sorted(set(st) - STEP_KEYS):
            errors.append(f"{where}: 知らない欄 '{k}'")
        for k in STEP_REQUIRED:
            if k not in st:
                errors.append(f"{where}: 必須の欄 '{k}' が無い")
        if not _is_text(sname):
            if "name" in st:
                errors.append(f"{where}: name が空")
            continue
        if sname in TERMINALS:
            errors.append(f"{where}: 工程の名前に {sname} は使えない")
        if sname in names:
            errors.append(f"{where}: 工程の名前が重なる")
        names.append(sname)
        if "run" in st:
            _check_run(st["run"], root, f"{where}.run", errors)
        if isinstance(st.get("run"), dict) and set(st["run"]) == {"agent"} and "args" not in st:
            errors.append(f"{where}: run が agent の工程には args（頼みごと）が要る")
        if "args" in st:
            if not _is_text(st["args"]):
                errors.append(f"{where}: args が空か文でない")
            elif not (isinstance(st.get("run"), dict) and set(st["run"]) in ({"skill"}, {"agent"})):
                errors.append(f"{where}: args は run が skill か agent の工程にだけ書ける（parallel には書けない）")
        for k in ("receives", "passes"):
            if k in st and not _is_text_list(st[k]):
                errors.append(f"{where}: {k} は文の一覧")
        if "skippable_when" in st and not _is_text(st["skippable_when"]):
            errors.append(f"{where}: skippable_when が空か文でない")
        if "max_visits" in st:
            if _is_pos_int(st["max_visits"]):
                visits[sname] = st["max_visits"]
            else:
                errors.append(f"{where}: max_visits は 1 以上の整数")
        nexts = []
        rules = st.get("rules")
        if "rules" in st and (not isinstance(rules, list) or not rules):
            errors.append(f"{where}: rules は 1 件以上の一覧")
            rules = []
        for j, r in enumerate(rules or []):
            rw = f"{where}.rules[{j}]"
            if not isinstance(r, dict):
                errors.append(f"{rw}: 対応表でない")
                continue
            for k in sorted(set(r) - RULE_KEYS):
                errors.append(f"{rw}: 知らない欄 '{k}'")
            if not _is_text(r.get("when")):
                errors.append(f"{rw}: when が無いか空")
            nx = r.get("next")
            if not _is_text(nx):
                errors.append(f"{rw}: next が無いか空")
            else:
                nexts.append(nx)
        edges[sname] = nexts

    known = set(names)
    for s, nexts in edges.items():
        for nx in nexts:
            if nx not in known and nx not in TERMINALS:
                errors.append(f"工程 '{s}': next '{nx}' が無い工程")
    init = data.get("initial_step")
    if "initial_step" in data:
        if not _is_text(init) or init not in known:
            errors.append(f"initial_step '{init}' が無い工程")
        else:
            reach = _reachable(init, edges)
            for s in names:
                if s not in reach:
                    errors.append(f"工程 '{s}': initial_step からたどり着けない")
    for s in names:
        if "COMPLETE" not in _reachable(s, edges):
            errors.append(f"工程 '{s}': COMPLETE にたどり着けない")
    for s in sorted(_on_cycle(edges, names)):
        if s not in visits:
            errors.append(f"工程 '{s}': 往復に入るので max_visits が要る")
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="流れの定義（flows/*.yaml）を検査する")
    ap.add_argument("files", nargs="*", help="検査するファイル。省くと flows/*.yaml をすべて")
    ap.add_argument("--root", help="リポジトリのルート。省くとこのスクリプトの 2 つ上")
    args = ap.parse_args(argv)
    try:
        import yaml
    except ImportError:
        print("PyYAML が無い。CLysis の直下で python3 -m pip install --require-hashes --only-binary :all: -r requirements.txt を実行して入れる", file=sys.stderr)
        return 2
    root = os.path.abspath(args.root or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    files = args.files
    wrong_ext = 0
    if not files:
        d = os.path.join(root, "flows")
        if not os.path.isdir(d):
            print(f"flows/ が無い: {d}", file=sys.stderr)
            return 2
        files = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".yaml"))
        for f in sorted(os.listdir(d)):
            if f.endswith(".yml"):
                print(f"{os.path.join(d, f)}: 拡張子は .yaml にする（.yml は検査しない）")
                wrong_ext += 1
    missing = [f for f in files if not os.path.isfile(f)]
    if missing:
        for f in missing:
            print(f"ファイルが無い: {f}", file=sys.stderr)
        return 2
    total = 0
    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0]
        try:
            with open(f, encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
        except UnicodeDecodeError:
            print(f"UTF-8 で読めない: {f}", file=sys.stderr)
            return 2
        except yaml.YAMLError as e:
            errs = [f"YAML として読めない: {str(e).splitlines()[0]}"]
        else:
            errs = check_flow(data, stem, root)
        for e in errs:
            print(f"{f}: {e}")
        total += len(errs)
    total += wrong_ext
    print(f"検査した定義 {len(files)} 件、誤り {total} 件", file=sys.stderr)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
