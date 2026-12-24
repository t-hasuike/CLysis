"""report.md のうちスクリプトが埋める部分（件数の行と表）。雛形の作成、更新、確定時の照合で同じものを使う。"""
import re

AUTO_NAMES = ("counts", "scope", "kinds", "usage", "correlations", "gaps")
_BLOCK = "<!-- AUTO:%s -->\n%s\n<!-- /AUTO:%s -->"
_BLOCK_RE = re.compile(r"<!-- AUTO:([a-z]+) -->\n(.*?)\n?<!-- /AUTO:\1 -->", re.S)


def _cell(v):
    return str(v).replace("|", "\\|").replace("\r", " ").replace("\n", " ").replace("<!--", "&lt;!--")


def build(meta, sources, ev, gaps, cors):
    """{名前: 本文}。meta は作業状態かマニフェスト、sources は {ソース ID: 状態}。"""
    cfg = {s["id"]: s for s in meta["effective_config"]["sources"]}
    run_id = meta["run_id"]
    out = {"counts": "- 件数: 証拠 %d、欠損 %d、照合 %d" % (len(ev), len(gaps), len(cors))}

    rows = ["| ソース | 種別 | 対象 | 固定した版・期間 | 状態 | 要求回数 |", "|---|---|---|---|---|---|"]
    for sid, s in sources.items():
        src, pin = cfg[sid], s.get("pinned") or {}
        target = src.get("repository") or "%s / %s" % (src.get("account_id"), src.get("region"))
        fixed = pin.get("commit_sha") or "%s 〜 %s" % (pin.get("window_start_utc"), pin.get("window_end_utc"))
        rows.append("| %s | %s | %s | %s | %s | %s / %s |" % (
            sid, s["type"], _cell(target), _cell(fixed), s.get("state"), s.get("requests_used"),
            src.get("limits", {}).get("max_requests", "-")))
    for inp in meta.get("input_runs", []):
        rows.append("| （入力ラン） | - | %s | - | %s | - |" % (inp["run_id"], inp.get("state")))
    out["scope"] = "\n".join(rows)

    by_kind = {}
    for r in ev:
        by_kind.setdefault(r["kind"], []).append(r["id"])
    rows = ["| 種別 | 件数 | ID の範囲 |", "|---|---|---|"]
    for kind in sorted(k for k in by_kind if k != "usage_metric"):
        ids = by_kind[kind]
        rows.append("| %s | %d | %s 〜 %s |" % (kind, len(ids), ids[0], ids[-1]))
    out["kinds"] = "\n".join(rows)

    rows = ["| ID | 観測 |", "|---|---|"]
    for r in ev:
        if r["kind"] in ("usage_metric", "invocation_summary"):
            rows.append("| %s | %s |" % (r["id"], _cell(r["observation"])))
    out["usage"] = "\n".join(rows)

    def ref(x):  # 入力ランの証拠は「ラン ID:証拠 ID」で書く
        return x["id"] if x["run_id"] == run_id else "%s:%s" % (x["run_id"], x["id"])

    rows = ["| ID | 状態 | 静的 | 動的 | 照合キー |", "|---|---|---|---|---|"]
    for c in cors:
        rows.append("| %s | %s | %s | %s | %s |" % (
            c["id"], c["status"], ", ".join(ref(x) for x in c["static_refs"]) or "-",
            ", ".join(ref(x) for x in c["dynamic_refs"]) or "-", ", ".join(k["type"] for k in c["keys"]) or "-"))
    out["correlations"] = "\n".join(rows)

    rows = ["| ID | ソース | 理由 | 範囲 | 影響 |", "|---|---|---|---|---|"]
    for g in gaps:
        rows.append("| %s | %s | %s | %s | %s |" % (g["id"], g["source_id"] or "-", g["reason"],
                                                    _cell(g["scope"]), _cell(g["impact"])))
    out["gaps"] = "\n".join(rows)
    return out


def block(name, body):
    return _BLOCK % (name, body, name)


def has_blocks(text):
    return bool(_BLOCK_RE.search(text))


def stale(text, blocks):
    """本文と合っていない（または無い）自動の部分の名前を返す。"""
    found = {m.group(1): m.group(2) for m in _BLOCK_RE.finditer(text)}
    return [n for n in AUTO_NAMES if found.get(n) != blocks[n]]


def refresh(text, blocks):
    """自動の部分だけを置き換えた本文と、置き換えた名前を返す。それ以外の文は変えない。"""
    changed = []

    def sub(m):
        name = m.group(1)
        if name in blocks and m.group(2) != blocks[name]:
            changed.append(name)
            return block(name, blocks[name])
        return m.group(0)

    return _BLOCK_RE.sub(sub, text), changed
