"""Maxfiy qiymatlarni yashirish: AI modeliga, MCP orqali Claude'ga va Telegram'ga ketadigan matnlar shu yerdan o'tadi.

Uch qatlam: (1) workspace'dagi ma'lum maxfiy qiymatlar (secret o'zgaruvchi, auth) matnda qayerda uchrasa ham; (2) nomi maxfiy maydon/sarlavha/parametr; (3) JWT va Bearer/Basic naqshlari."""
import base64
import json
import re
from urllib.parse import quote, quote_plus

from .exporters.workspace import SENSITIVE_AUTH

MASK = "***"
_NAME = re.compile(r"(pass(word|wd|phrase)?$|^pwd$|parol|secret|token(?!_?(type|url|expires|count|s$))|api[-_]?key|access[-_]?key|private[-_]?key|auth[-_]?key|authorization|cookie|session[-_]?(id|key)?$|^sid$|signature|^sig$|credential|^jwt$|^otp$|^pin(code)?$)", re.I)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_SCHEME = re.compile(r"\b(Bearer|Basic|Digest|Hawk|NTLM)\s+[A-Za-z0-9+/=._~-]{8,}", re.I)
_PAIR = re.compile(r"""(["']?)([A-Za-z_][\w.-]{1,40})\1(\s*[:=]\s*)("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s"'&,;}<\])]+)""")
_LINE = re.compile(r"""\b((?:proxy-)?authorization|(?:set-)?cookie)(\s*:\s*)(?!["'\s])([^\n"']+)""", re.I)       # "Authorization: Token abc" — qator oxirigacha
_USERINFO = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^/\s@?#]+@", re.I)
MIN_LEN = 6                          # juda qisqa qiymat (masalan "1") butun matnni buzmasin


def is_sensitive(name):
    return bool(_NAME.search(str(name or "").strip()))


def _auth_values(auth, out):
    if not isinstance(auth, dict):
        return
    t = auth.get("type")
    rows = auth.get(t)
    if isinstance(rows, dict):
        rows = [{"key": k, "value": v} for k, v in rows.items()]
    got = {}
    for r in rows or []:
        if isinstance(r, dict) and isinstance(r.get("value"), str):
            got[r.get("key")] = r["value"]
            if (r.get("key") in SENSITIVE_AUTH or is_sensitive(r.get("key"))) and not (t == "apikey" and r.get("key") == "key"):
                out.add(r["value"])
    if t == "basic" and got.get("password"):
        out.add(base64.b64encode(f"{got.get('username', '')}:{got['password']}".encode()).decode())


def _var_values(rows, out):
    for v in rows or []:
        if isinstance(v, dict) and (v.get("type") == "secret" or is_sensitive(v.get("key"))):
            out.update(x for x in (v.get("value"), v.get("current")) if isinstance(x, str))


def known_secrets(ws):
    """Workspace'dagi hamma maxfiy qiymatlar (muhitlar, globals, collection o'zgaruvchilari, auth), uzunidan qisqasiga."""
    out = set()
    for e in ws.list_environments():
        _var_values(e.get("values"), out)
    _var_values(ws.get_globals().get("values"), out)

    def walk(items):
        for it in items or []:
            _auth_values(it.get("auth"), out)
            _var_values(it.get("variable"), out)
            if "item" in it:
                walk(it["item"])
            else:
                r = it.get("request") if isinstance(it.get("request"), dict) else {}
                _auth_values(r.get("auth"), out)
                out.update(str(h.get("value") or "") for h in r.get("header") or [] if isinstance(h, dict) and is_sensitive(h.get("key")))
    for m in ws.list_collections():
        col = ws.get_collection(m["id"])
        _auth_values(col.get("auth"), out)
        _var_values(col.get("variable"), out)
        walk(col.get("item"))
    return clean(out)


def clean(values):
    good = set()
    for v in values:
        v = v.strip() if isinstance(v, str) else ""
        if len(v) >= MIN_LEN and "{{" not in v:
            good.update({v, quote(v, safe=""), quote_plus(v), json.dumps(v, ensure_ascii=False)[1:-1], json.dumps(v)[1:-1]})
    return sorted(good, key=len, reverse=True)


def _template(v):
    """`{{token}}` — qiymat emas, nom: yashirilmaydi (foydali kontekst)."""
    return bool(re.fullmatch(r"((Bearer|Basic|Token)\s+)?\{\{[^{}]+\}\}", v.strip(), re.I))


def text(s, secrets=()):
    s = str(s if s is not None else "")
    for v in secrets:
        s = s.replace(v, MASK)
    s = _JWT.sub(MASK, s)
    s = _USERINFO.sub(r"\1" + MASK + "@", s)
    s = _SCHEME.sub(lambda m: f"{m.group(1)} {MASK}", s)

    s = _LINE.sub(lambda m: m.group(0) if _template(m.group(3)) else m.group(1) + m.group(2) + MASK, s)

    def pair(m):
        val = m.group(4)
        if not is_sensitive(m.group(2)):                                  # "http://h?token=x": qiymatning ichida ham juftlik bo'lishi mumkin
            return m.group(0)[:len(m.group(0)) - len(val)] + _PAIR.sub(pair, val)
        q = val[0] if val[0] in "\"'" else ""
        if _template(val.strip("\"'")) or val.lower() in ("null", "true", "false", "bearer", "basic", "token"):
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}{m.group(1)}{m.group(3)}{q}{MASK}{q}"
    return _PAIR.sub(pair, s)


def value(obj, secrets=(), depth=0):
    """JSON qiymat: maxfiy nomli maydonlar to'liq, qolgan satrlar `text` orqali."""
    if depth > 60:
        return MASK
    if isinstance(obj, dict):
        return {text(k, secrets): (MASK if is_sensitive(k) and v not in (None, "", True, False) and not isinstance(v, (dict, list)) and not (isinstance(v, str) and _template(v)) else value(v, secrets, depth + 1)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [value(x, secrets, depth + 1) for x in obj]
    return text(obj, secrets) if isinstance(obj, str) else obj


def headers(h, secrets=()):
    return {k: (str(v) if _template(str(v)) else MASK) if is_sensitive(k) else text(v, secrets) for k, v in (h or {}).items()}


def body(b, secrets=(), limit=20000):
    """Javob/so'rov tanasi → (yashirilgan matn, qisqartirildimi). JSON bo'lsa avval tuzilma bo'yicha yashiriladi, keyin qisqartiriladi."""
    if isinstance(b, str):
        try:
            b = json.loads(b)
        except ValueError:
            pass
    out = text(b, secrets) if isinstance(b, str) else json.dumps(value(b, secrets), ensure_ascii=False, indent=1)
    return (out[:limit], True) if len(out) > limit else (out, False)
