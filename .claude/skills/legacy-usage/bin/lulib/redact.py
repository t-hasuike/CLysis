"""マスキング規則 v2（reference/redaction.md と一致させる）。

- mask_text: コード・設定・記述文から認証情報と個人情報の実値を置換する。置換結果は再適用しても変わらない。
- ログは「置換」ではなく「許可した形だけ取り出す」方式（template_path / safe_ident / template_message）。
"""
import re

MARK = "<REDACTED:%s>"

_SECRET_KEY = (r"(?:password|passwd|pass|pwd|secret|token|api[_-]?key|access[_-]?key|"
               r"private[_-]?key|credential)")
_PLACEHOLDER = re.compile(r"^(?:<.*>|\$\{.*\}|\{\{.*\}\}|%s|[xX*.]+)$", re.S)

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S)
_API_KEY = re.compile(r"\b(?:sk-(?:ant-)?|AKIA|ASIA|AIza)[A-Za-z0-9_-]{16,}")
_TOKEN = re.compile(r"\b(?:gh[pousr]_|github_pat_|xox[abprs]-)[A-Za-z0-9_-]{16,}")
_BEARER = re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{20,}", re.I)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_CONN = re.compile(r"\b([a-z][a-z0-9+.-]*://)[^/@\s<>:]+:[^/@\s<>]+@", re.I)
# 区切りの前後は同じ行の空白だけを許す（YAML の「secrets:」と次の行のキーをまたいで一致させない）
_ASSIGNED_Q = re.compile(
    r"(" + _SECRET_KEY + r"[A-Za-z0-9_]*[\"']?[ \t]*(?:=>|[=:])[ \t]*)([\"'])([^\"'\n]{6,})\2", re.I)
_ASSIGNED_U = re.compile(
    r"^([ \t]*(?:export[ \t]+)?[A-Za-z0-9_.-]*" + _SECRET_KEY + r"[A-Za-z0-9_.-]*[ \t]*[=:][ \t]*)"
    r"([^\s\"'#][^\s#]{5,})[ \t]*$", re.I | re.M)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_PHONE_JP = re.compile(r"(?<![\d-])0\d{1,4}-\d{1,4}-\d{4}(?![\d-])")
_CARD = re.compile(r"(?<![\dA-Za-z])\d(?:[ -]?\d){12,18}(?![\dA-Za-z])")

def _luhn(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def _skip_value(v):
    v = v.strip()
    return bool(_PLACEHOLDER.match(v)) or v.startswith(("$", "@", "arn:", "!", "ssm:", "<REDACTED:"))


def mask_text(text, config_like=False):
    """(置換後の文字列, {規則名: 件数}) を返す。"""
    counts = {}

    def hit(rule):
        counts[rule] = counts.get(rule, 0) + 1
        return MARK % rule

    def simple(rule):
        return lambda m: hit(rule)

    def assigned_q(m):
        if _skip_value(m.group(3)):
            return m.group(0)
        return m.group(1) + m.group(2) + hit("assigned_secret") + m.group(2)

    def assigned_u(m):
        if _skip_value(m.group(2)) or "(" in m.group(2):
            return m.group(0)
        return m.group(1) + hit("assigned_secret")

    def card(m):
        digits = re.sub(r"\D", "", m.group(0))
        return hit("card_number") if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)

    text = _PRIVATE_KEY.sub(simple("private_key"), text)
    text = _API_KEY.sub(simple("api_key"), text)
    text = _TOKEN.sub(simple("access_token"), text)
    text = _JWT.sub(simple("jwt"), text)
    text = _BEARER.sub(lambda m: m.group(1) + " " + hit("bearer"), text)
    text = _CONN.sub(lambda m: m.group(1) + hit("conn_credentials") + "@", text)
    text = _ASSIGNED_Q.sub(assigned_q, text)
    if config_like:
        text = _ASSIGNED_U.sub(assigned_u, text)
    text = _EMAIL.sub(simple("email"), text)
    text = _PHONE_JP.sub(simple("phone_jp"), text)
    text = _CARD.sub(card, text)
    return text, counts


def detect(text):
    """mask_text で置換対象になる規則と件数。"""
    return mask_text(text, config_like=True)[1]


def merge_counts(a, b):
    for k, v in b.items():
        a[k] = a.get(k, 0) + v
    return a


def redactions_list(counts):
    return [{"rule": k, "count": counts[k]} for k in sorted(counts)]


# ---- ログ用: 許可した形だけを取り出す ----

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SEG_OK = re.compile(r"^[A-Za-z0-9_.~-]{1,64}$")
_IDENT = re.compile(r"^[A-Za-z_$][A-Za-z0-9_.:/$@\\-]{0,79}$")
_VERSION = re.compile(r"^[A-Za-z0-9$][A-Za-z0-9_.+$-]{0,63}$")
_KEYNAME = re.compile(r"^[A-Za-z0-9_.@-]{1,40}$")
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def _seg(s):
    if not s:
        return s
    if s.isdigit():
        return "{n}"
    if _UUID.match(s):
        return "{uuid}"
    if "@" in s or "%40" in s.lower():
        return "{email}"
    has_digit = any(c.isdigit() for c in s)
    if re.fullmatch(r"[0-9a-fA-F]{8,}", s) and has_digit:
        return "{id}"
    if len(s) >= 20 or (has_digit and len(s) >= 12) or "%" in s:
        return "{id}"
    return s if _SEG_OK.match(s) else "{seg}"


def template_path(p):
    """URL パスをテンプレート化する。クエリ・フラグメントは捨て、ID らしい区間を置換する。"""
    if not isinstance(p, str) or not p:
        return None
    p = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]*", "", p, flags=re.I)
    p = re.split(r"[?#]", p, maxsplit=1)[0]
    if not p.startswith("/"):
        return None
    segs = p.split("/")[1:]
    out = [_seg(s) for s in segs[:12]]
    if len(segs) > 12:
        out.append("…")
    return "/" + "/".join(out)


def generalize_paths(keys, max_distinct=20):
    """同じ形の経路で、ある位置の値が多種類なら {var} にまとめる（名前やスラッグが残るのを防ぐ）。

    keys: (method, path) の集合。戻り値: {元のキー: まとめた後のキー}。
    """
    mapping = {k: k for k in keys}
    while True:
        buckets = {}
        for method, path in set(mapping.values()):
            segs = path.split("/")
            for i, s in enumerate(segs):
                if s and not s.startswith("{") and s != "…":
                    buckets.setdefault((method, len(segs), i, tuple(segs[:i] + segs[i + 1:])), set()).add(s)
        wide = {k for k, vals in buckets.items() if len(vals) > max_distinct}
        if not wide:
            return mapping
        for old, (method, path) in list(mapping.items()):
            segs = path.split("/")
            for i, s in enumerate(segs):
                if s and not s.startswith("{") and s != "…" and \
                        (method, len(segs), i, tuple(segs[:i] + segs[i + 1:])) in wide:
                    segs[i] = "{var}"
                    break
            mapping[old] = (method, "/".join(segs))


def safe_ident(v, kind="ident"):
    """識別子・版・キー名として許可できる形ならその値、そうでなければ None。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        v = str(v)
    if not isinstance(v, str):
        return None
    v = v.strip()
    rx = {"ident": _IDENT, "version": _VERSION, "key": _KEYNAME}[kind]
    if not rx.match(v) or detect(v):
        return None
    if kind == "ident" and (len(v) >= 40 and any(c.isdigit() for c in v)):
        return None
    return v


_T_RULES = [
    (re.compile(r"\?[^\s\"']*"), "?<q>"),
    (re.compile(r"\"[^\"\n]*\"|'[^'\n]*'"), "<str>"),
    (_EMAIL, "<email>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), "<ts>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "<ip>"),
    (re.compile(r"\b(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{8,}\b"), "<hex>"),
    (re.compile(r"\b(?=[A-Za-z0-9+/=_-]*\d)[A-Za-z0-9+/=_-]{24,}"), "<token>"),
    (re.compile(r"\d+(?:\.\d+)?"), "<n>"),
]


def template_message(s, limit=200):
    """自由文のログをテンプレートにする。可変値を型記号に置き換え、長さを切り詰める。"""
    s, _ = mask_text(str(s))
    for rx, rep in _T_RULES:
        s = rx.sub(rep, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]
