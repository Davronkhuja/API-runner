"""Tarix yozuvlaridagi token va parollarni yashirish. `{{o'zgaruvchi}}` havolalari qoladi: ularda maxfiy qiymatning o'zi yo'q."""
import re

MASK = "******"
_VAR = re.compile(r"\{\{[^}]*\}\}")
_SCHEME = re.compile(r"^\s*(bearer|basic|digest|token|apikey|hawk|ntlm|negotiate|aws4-hmac-sha256)\s+", re.I)
_NAME = (r"(?:[\w.\[\]-]*(?:token|secret|password|passwd|passphrase|api[-_]?key|access[-_]?key|private[-_]?key|signature|credential|session[-_]?id)[\w.\[\]-]*"
         r"|pwd|pass|sig|auth|jwt|authorization|proxy-authorization|cookie)")
SECRET_NAME = re.compile(rf"^{_NAME}$", re.I)
_QUERY = re.compile(rf"([?&]{_NAME}=)([^&#]*)", re.I)
_QUERY_DROP = re.compile(rf"(?<=[?&]){_NAME}=[^&#]*&?", re.I)
_USERINFO = re.compile(r"(://[^/?#:@\s]*:)([^/?#@\s]+)(@)")
_AUTH_KEYS = {"token", "password", "secret", "value", "privateKey", "passphrase", "secretKey", "sessionToken", "authKey", "accessToken", "refreshToken", "clientSecret"}


def _mask(value):
    if not isinstance(value, str):
        return value
    m = _SCHEME.match(value)
    head, rest = (value[:m.end()], value[m.end():]) if m else ("", value)
    return head + MASK if _VAR.sub("", rest).strip() else value


def redact_url(url, drop=False):
    """URL query'sidagi va login qismidagi maxfiy qiymatlar. `drop` — parametr butunlay olib tashlanadi (URL tarixi: tanlanganda buzuq qiymat tushmasin)."""
    if not isinstance(url, str):
        return url
    if drop:
        head, sep, frag = url.partition("#")
        head = _QUERY_DROP.sub(lambda m: m.group(0) if not _VAR.sub("", m.group(0).split("=", 1)[1].rstrip("&")) else "", head).rstrip("?&")
        url = head + sep + frag
    else:
        url = _QUERY.sub(lambda m: m.group(1) + _mask(m.group(2)), url)
    return _USERINFO.sub(lambda m: m.group(1) + _mask(m.group(2)) + m.group(3), url)


def _rows(rows):
    if not isinstance(rows, list):
        return rows
    return [{**r, "value": _mask(r.get("value"))} if isinstance(r, dict) and SECRET_NAME.match(str(r.get("name") or "").strip()) else r for r in rows]


def redact_history(kind, payload):
    """Yangi nusxa qaytaradi; biror narsa yashirilgan bo'lsa `redacted: True` belgisi qo'yiladi."""
    if not isinstance(payload, dict):
        return payload
    out = dict(payload)
    for k in ("url", "proxy"):
        if k in out:
            out[k] = redact_url(out[k], drop=(kind == "url"))
    for k in ("authorization", "cert_passphrase"):
        if k in out:
            out[k] = _mask(out[k])
    for k in ("headers", "params"):
        if k in out:
            out[k] = _rows(out[k])
    cfg = out.get("auth_config")
    if isinstance(cfg, dict):
        secret = _AUTH_KEYS | ({"key"} if cfg.get("type") == "hawk" else set())
        out["auth_config"] = {k: _mask(v) if k in secret else v for k, v in cfg.items()}
    if kind != "url" and out != payload:
        out["redacted"] = True
    return out
