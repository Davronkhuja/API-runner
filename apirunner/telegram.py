"""Telegram Bot API: monitor xabarlari. Token hech qachon xato matniga yoki jurnalga chiqmaydi (u URL ichida ketadi, shuning uchun httpx xatosi o'zi ko'rsatilmaydi)."""
import os

import httpx

DEFAULT_API = "https://api.telegram.org"
API = DEFAULT_API                    # testlarda lokal server bilan almashtiriladi
LIMIT = 4000                         # Telegram chegarasi 4096 belgi


class TelegramError(RuntimeError):
    pass


def _call(token, method, payload):
    if os.environ.get("APIRUNNER_TESTING") and API == DEFAULT_API:
        raise TelegramError("Testda tashqi tarmoq taqiqlangan")
    try:
        r = httpx.post(f"{API}/bot{token}/{method}", json=payload, timeout=15)
        data = r.json()
    except httpx.TimeoutException:
        raise TelegramError("Telegram 15 soniyada javob bermadi") from None
    except (httpx.HTTPError, ValueError) as e:
        raise TelegramError(f"Telegram'ga ulanib bo'lmadi ({e.__class__.__name__})") from None
    if not isinstance(data, dict) or not data.get("ok"):
        d = data if isinstance(data, dict) else {}
        hint = {401: "bot tokeni noto'g'ri", 404: "bot tokeni noto'g'ri", 403: "bot bu chatga yoza olmaydi: avval botga /start yuboring"}.get(r.status_code)
        raise TelegramError("Telegram rad etdi: " + (hint or str(d.get("description") or f"HTTP {r.status_code}").replace(token, "***")))
    return data.get("result")


def send(cfg, message):
    _call(cfg["bot_token"], "sendMessage", {"chat_id": cfg["chat_id"], "text": message[:LIMIT], "link_preview_options": {"is_disabled": True}})


def find_chats(cfg):
    """Botga yaqinda yozgan chatlar: [{id, name}] — foydalanuvchi chat ID'ni qo'lda qidirmasin."""
    out = {}
    for u in _call(cfg["bot_token"], "getUpdates", {"timeout": 0}) or []:
        for key in ("message", "channel_post", "my_chat_member"):
            c = (u.get(key) or {}).get("chat")
            if c and c.get("id") is not None:
                name = c.get("title") or " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or c.get("username") or str(c["id"])
                out[str(c["id"])] = {"id": str(c["id"]), "name": name}
    return list(out.values())
