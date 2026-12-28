"""Tashqi integratsiyalar sozlamalari (AI yordamchi, MCP server, Telegram): `workspace/integrations.json`, ruxsati 0600.

Hammasi sukut bo'yicha O'CHIQ. Kalit va tokenlar API javoblarida hech qachon qaytmaydi (faqat bor/yo'qligi), workspace zip eksportiga kirmaydi."""
import copy
import ipaddress
import json
import os
import re
from urllib.parse import urlsplit

from .storage.atomic import atomic_write_json
from .storage.lock import WorkspaceLock

NAME = "integrations.json"
DEFAULTS = {
    "ai": {"enabled": False, "base_url": "", "model": "", "api_key": "", "ca_file": "", "allow_external": False},
    "mcp": {"enabled": False, "collections": [], "allow_writes": False},
    "telegram": {"enabled": False, "bot_token": "", "chat_id": ""},
}
SECRETS = {"ai": "api_key", "telegram": "bot_token"}
_TOKEN = re.compile(r"^\d{3,}:[A-Za-z0-9_-]{20,}$")
_CHAT = re.compile(r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{3,})$")


class SettingsError(ValueError):
    pass


def path_for(ws_root):
    return os.path.join(ws_root, NAME)


def load(ws_root):
    out = copy.deepcopy(DEFAULTS)
    try:
        with open(path_for(ws_root), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    for sec, vals in out.items():
        got = data.get(sec) if isinstance(data, dict) else None
        if isinstance(got, dict):
            vals.update({k: got[k] for k in vals if k in got and isinstance(got[k], type(vals[k]))})
    return out


def is_private_url(url):
    """Manzil shu kompyuterda yoki ichki tarmoqdami (loopback, xususiy IP, `*.local`, `*.localhost`, nuqtasiz nom)."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return "." not in host or host.endswith((".local", ".localhost", ".lan", ".internal"))


def _check(sec, c):
    if sec == "ai":
        c["base_url"] = c["base_url"].strip().rstrip("/")
        if c["base_url"]:
            u = urlsplit(c["base_url"])
            if u.scheme not in ("http", "https") or not u.hostname:
                raise SettingsError("AI manzili http:// yoki https:// bilan boshlansin, masalan http://127.0.0.1:8000/v1")
            if u.username or u.password or u.query or u.fragment:
                raise SettingsError("AI manzilida login, parol yoki parametr bo'lmasin: kalitni alohida maydonga kiriting")
        if c["enabled"]:
            if not c["base_url"] or not c["model"].strip():
                raise SettingsError("AI yordamchini yoqish uchun manzil va model nomini kiriting")
            if not is_private_url(c["base_url"]) and not c["allow_external"]:
                raise SettingsError("Bu manzil ichki tarmoqda emas: so'rov va javoblar tashqi serverga ketadi. Yoqish uchun avval ruxsat belgisini qo'ying")
    elif sec == "mcp":
        if not all(isinstance(x, str) for x in c["collections"]):
            raise SettingsError("Collection ro'yxati noto'g'ri")
    elif sec == "telegram":
        c["bot_token"], c["chat_id"] = c["bot_token"].strip(), c["chat_id"].strip()
        if c["bot_token"] and not _TOKEN.match(c["bot_token"]):
            raise SettingsError("Bot tokeni noto'g'ri ko'rinishda (BotFather bergan to'liq token kerak)")
        if c["chat_id"] and not _CHAT.match(c["chat_id"]):
            raise SettingsError("Chat ID son (masalan 123456789) yoki @kanal_nomi bo'lsin")
        if c["enabled"] and not (c["bot_token"] and c["chat_id"]):
            raise SettingsError("Telegram xabarlarini yoqish uchun bot tokeni va chat ID kerak")


def update(ws_root, sec, patch):
    """Bir bo'limni qisman yangilaydi. Kalit/token maydoni yuborilmasa eskisi qoladi; bo'sh satr — o'chiradi."""
    if sec not in DEFAULTS:
        raise SettingsError("Noma'lum bo'lim")
    if not isinstance(patch, dict):
        raise SettingsError("Sozlama noto'g'ri")
    with WorkspaceLock(os.path.join(ws_root, ".integrations.lock")):
        data = load(ws_root)
        cur = data[sec]
        for k, v in patch.items():
            if k not in cur:
                continue
            if not isinstance(v, type(cur[k])):
                raise SettingsError(f"{k}: qiymat turi noto'g'ri")
            cur[k] = v
        if sec == "ai" and "base_url" in patch and "allow_external" not in patch and not is_private_url(cur["base_url"]):
            old = load(ws_root)["ai"]
            if urlsplit(old["base_url"]).netloc != urlsplit(cur["base_url"].strip()).netloc:
                cur["allow_external"] = False                    # ruxsat aynan bitta tashqi manzilga berilgan: manzil o'zgarsa qayta so'raladi
        _check(sec, cur)
        atomic_write_json(path_for(ws_root), data)               # mkstemp + replace: fayl 0600 bo'lib qoladi
    return data


def public(data):
    """UI uchun ko'rinish: kalit/token o'rniga `has_<nom>`."""
    out = copy.deepcopy(data)
    for sec, key in SECRETS.items():
        out[sec]["has_" + key] = bool(out[sec].pop(key))
    out["ai"]["external"] = bool(out["ai"]["base_url"]) and not is_private_url(out["ai"]["base_url"])
    return out
