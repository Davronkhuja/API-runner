"""Yagona request engine: bitta so'rov, batch, runner va (keyin) CLI shu funksiyadan o'tadi.

    execute(spec, ctx) -> result

`spec`  — so'rov tavsifi (URL/header/body shablonlari, `{{var}}` bilan).
`ctx`   — bajarilish konteksti (o'zgaruvchilar, retry, stop, fayl siyosati).
HTTP kutubxonasi `_send()` ichida ajratilgan (ADR 0003: keyin httpx ga almashtirish mumkin).
"""
import json
import mimetypes
import os
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.request import getproxies

import httpx

from .auth import apply_auth_config, merge_query
from .variables import apply_path_variables, replace_variables, resolve_form_body

MAX_TEXT_RESPONSE = 500_000
DEFAULT_TIMEOUT = 120
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")          # takrorlash serverdagi ma'lumotni o'zgartirmaydi
CANCELLED = "So'rov bekor qilindi"


class Cancelled(Exception):
    """Foydalanuvchi so'rovni bekor qildi."""


class CancelToken:
    """Bitta so'rovni bekor qilish: `cancel()` kutayotgan socket'ni yopadi, shuning uchun javob kutilayotgan bo'lsa ham darhol to'xtaydi."""

    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._sock = None

    def is_set(self):
        return self._event.is_set()

    def attach(self, sock):
        with self._lock:
            self._sock = sock
        if self.is_set():
            raise Cancelled()

    def cancel(self):
        self._event.set()
        with self._lock:
            sock = self._sock
        if sock is not None:
            try:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)       # SSLSocket'da ham xom ulanish darajasida: o'qib turgan oqim uyg'onadi
            except (OSError, ValueError):
                pass


class TransportPool:
    """Run davomida ulanishlarni qayta ishlatadi (har so'rovga yangi TCP/TLS ochilmaydi). Faqat xavfsiz metodlar uchun:
    serverda yopilgan ulanishga tushgan POST'ni qayta yuborish mumkin emas (dublikat yozuv xavfi)."""

    def __init__(self):
        self._items = {}
        self._lock = threading.Lock()

    def get(self, key, make):
        with self._lock:
            if key not in self._items:
                self._items[key] = make()
            return self._items[key]

    def close(self):
        with self._lock:
            items, self._items = list(self._items.values()), {}
        for t in items:
            t.close()


class FilePolicyError(PermissionError):
    pass


class FileMissingError(FilePolicyError):
    """Biriktirilgan fayl diskda yo'q (yo'l eskirgan yoki vaqtinchalik papka tozalangan)."""


@dataclass
class ExecContext:
    variables: dict = field(default_factory=dict)
    retry_count: int = 0
    retry_pause: float = 0.5
    retry_unsafe: bool = False                         # True: POST/PUT/PATCH/DELETE ham takrorlanadi (sukut: yo'q — dublikat yozuv xavfi)
    stop: Optional[Callable[[], bool]] = None          # True bo'lsa — to'xta
    cancel: Optional[CancelToken] = None               # yakka so'rovni bekor qilish
    pool: Optional[TransportPool] = None               # run: ulanishlarni qayta ishlatish
    allowed_file_roots: tuple = ()                     # fayl parametrlari uchun ruxsat etilgan papkalar
    allowed_files: frozenset = frozenset()             # foydalanuvchi aniq tanlagan fayllar
    cookies: object = None                             # CookieStore (None = cookie jar o'chiq)
    keep_raw: bool = False                             # natijaga xom javob baytlari (`_raw`) — faqat /run_one saqlash uchun
    keep_text: bool = False                            # natijaga xom javob matnini (`body_text`) qo'shish — skriptlar uchun

    def stopped(self):
        return bool((self.stop and self.stop()) or (self.cancel and self.cancel.is_set()))


def _sleep_interruptible(seconds, ctx):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not ctx.stopped():
        time.sleep(min(0.1, max(0.0, end - time.monotonic())))


def _resolve_file(path, ctx):
    """Fayl yo'li siyosati: faqat ruxsat etilgan papkalar yoki aniq tanlangan fayllar."""
    real = os.path.realpath(path)
    if real in ctx.allowed_files:
        return real
    for root in ctx.allowed_file_roots:
        root_real = os.path.realpath(root)
        if real == root_real or real.startswith(root_real + os.sep):
            return real
    raise FilePolicyError("Fayl yo'liga ruxsat yo'q: " + path + ". 📎 orqali faylni qayta tanlang")


def timeout_of(spec):
    """So'rov timeout'i (soniya); 0 — cheklanmagan (None), berilmagan — DEFAULT_TIMEOUT."""
    raw = spec.get("timeout")
    if raw in (None, ""):
        return float(DEFAULT_TIMEOUT)
    return float(raw) or None


def _build_kwargs(spec, ctx, opened):
    v = ctx.variables
    method = spec.get("method", "GET").upper()
    body_type = spec.get("body_type", "raw")
    timeout = timeout_of(spec)

    headers = {}
    auth = replace_variables(spec.get("authorization", ""), v).strip()
    if auth:
        headers["Authorization"] = auth
    for item in spec.get("headers") or []:
        n = (item.get("name") or "").strip()
        if n:
            # katta-kichik harf farqsiz: qo'lda yozilgan header (masalan "authorization") Auth'dan kelganini almashtiradi, ikki marta ketmaydi
            for k in [k for k in headers if k.lower() == n.lower()]:
                del headers[k]
            headers[n] = replace_variables(item.get("value", ""), v)

    params, file_params = [], []                 # ro'yxat: `?id=1&id=2` kabi takroriy nomlar saqlanadi
    for item in spec.get("params") or []:
        n = (item.get("name") or "").strip()
        if not n:
            continue
        val = replace_variables(item.get("value", ""), v)
        (file_params if item.get("type") == "file" else params).append((n, val))

    body = resolve_form_body(spec.get("body", ""), v) if body_type == "form" else replace_variables(spec.get("body", ""), v)
    ctype = spec.get("content_type", "")
    has_ct = lambda: "content-type" in {k.lower() for k in headers}  # noqa: E731
    if body and ctype and not has_ct():
        headers["Content-Type"] = ctype

    kw = {"params": params, "headers": headers, "timeout": timeout,
          "verify": bool(spec.get("ssl_verify", True)),
          "http2": bool(spec.get("http2", False))}       # sukut: HTTP/1.1

    if file_params:
        files = []
        for fname, fval in file_params:
            # qiymat: "yo'l::AslNom.ext" yoki shunchaki yo'l
            if "::" in fval:
                fpath, orig = fval.split("::", 1)
            else:
                fpath, orig = fval, os.path.basename(fval)
            fpath = fpath.strip()
            if os.path.isfile(fpath):
                fh = open(_resolve_file(fpath, ctx), "rb")
                opened.append(fh)
                files.append((fname, (orig, fh, "application/octet-stream")))
            else:
                files.append((fname, (None, fpath)))
        kw["files"] = files
        kw["headers"] = {k: x for k, x in headers.items() if k.lower() != "content-type"}
    elif spec.get("body_file"):
        # binary body: faylning xom baytlari (fayl siyosati bo'yicha tekshiriladi)
        bpath = spec["body_file"]
        bname = spec.get("body_file_name") or os.path.basename(bpath)
        if not os.path.isfile(bpath):
            raise FileMissingError("Fayl topilmadi: %s — qayta tanlang" % bname)
        with open(_resolve_file(bpath, ctx), "rb") as fh:
            kw["data"] = fh.read()
        if not has_ct():
            headers["Content-Type"] = ctype or mimetypes.guess_type(bname)[0] or "application/octet-stream"
    elif body or body_type == "multipart":            # Postman kabi: body kiritilgan bo'lsa GET/HEAD bilan ham yuboriladi
        if body_type == "multipart":
            parts = []                          # ro'yxat: bitta kalitga bir nechta fayl, matn va fayl tartibi saqlanadi
            for fld in spec.get("multipart_fields") or []:
                fn = replace_variables(fld.get("name", ""), v).strip()
                if not fn:
                    continue
                if fld.get("type") == "file":
                    for f in fld.get("files") or []:
                        path = (f.get("path") or "").strip()
                        label = f.get("name") or os.path.basename(path) or "file"
                        if not path or not os.path.isfile(path):
                            raise FileMissingError("Fayl topilmadi: %s — qayta tanlang" % label)
                        fh = open(_resolve_file(path, ctx), "rb")
                        opened.append(fh)
                        parts.append((fn, (label, fh, fld.get("content_type") or mimetypes.guess_type(label)[0] or "application/octet-stream")))
                else:
                    parts.append((fn, (None, replace_variables(fld.get("value", ""), v))))
            if parts:
                kw["files"] = parts
            kw["headers"] = {k: x for k, x in headers.items() if k.lower() != "content-type"}
        else:
            if body_type == "json" and not has_ct():
                headers["Content-Type"] = "application/json"
            kw["data"] = body.encode("utf-8") if body else b""   # xom matn, qayta serializatsiyasiz
    url = apply_path_variables(replace_variables(spec.get("url", ""), v), [
        {"name": p.get("name"), "value": replace_variables(p.get("value", ""), v)} for p in spec.get("path_variables") or []])
    cfg = spec.get("auth_config")
    if cfg:
        payload = kw.get("data") if "files" not in kw else None      # multipart: SigV4 UNSIGNED-PAYLOAD
        url, auth_obj = apply_auth_config(cfg, v, method, url, kw["headers"], kw["params"], payload if payload is not None else (b"" if "files" not in kw else None))
        if auth_obj is not None:
            kw["auth"] = auth_obj
    return method, url, kw


class _Trace:
    """httpcore trace hodisalaridan timing yig'adi. Olinmagan qiymat None qoladi (UI: "—").

    httpcore DNS'ni alohida ko'rsatmaydi, shuning uchun `dns` doim None; `connect` DNS'ni ham o'z ichiga oladi.
    """

    def __init__(self, cancel=None):
        self.t0 = time.perf_counter()
        self.marks = {}
        self.cancel = cancel

    def __call__(self, name, info):
        self.marks[name] = time.perf_counter()
        if self.cancel is not None and name.endswith((".connect_tcp.complete", ".start_tls.complete")):
            stream = info.get("return_value")
            self.cancel.attach(stream.get_extra_info("socket") if stream is not None else None)

    @property
    def reused(self):
        """Ulanish pool'dan olingan (yangi TCP ochilmagan)."""
        return "connection.connect_tcp.started" not in self.marks

    def _span(self, a, b):
        if a in self.marks and b in self.marks:
            return round(self.marks[b] - self.marks[a], 6)
        return None

    def result(self, total):
        m, now = self.marks, self.t0
        first_byte = next((m[k] for k in m if k.endswith("receive_response_headers.complete")), None)
        return {
            "dns": None,
            "connect": self._span("connection.connect_tcp.started", "connection.connect_tcp.complete"),
            "tls": self._span("connection.start_tls.started", "connection.start_tls.complete"),
            "ttfb": round(first_byte - now, 6) if first_byte else None,
            "total": round(total, 6),
        }


def _tls_verify(spec):
    """verify: bool yoki ssl.SSLContext (CA to'plami / mijoz sertifikati berilganda)."""
    verify = bool(spec.get("ssl_verify", True))
    ca, cert, key = (spec.get("ca_bundle") or "").strip(), (spec.get("cert") or "").strip(), (spec.get("cert_key") or "").strip()
    if not (ca or cert):
        return verify
    for label, p in (("CA fayli", ca), ("Sertifikat fayli", cert), ("Sertifikat kaliti", key)):
        if p and not os.path.isfile(p):
            raise ValueError(f"{label} topilmadi: {p}")
    ctx = ssl.create_default_context(cafile=ca or None)
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT      # Python 3.13+ qat'iy rejimi: xususiy CA sertifikatlarida AKI yo'q bo'lishi mumkin (requests/Postman kabi yumshoq)
    if not verify:
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    if cert:
        ctx.load_cert_chain(cert, key or None, spec.get("cert_passphrase") or None)
    return ctx


def _pooled_transport(method, spec, ctx, http2):
    """Run uchun umumiy transport yoki None (oddiy, bir martalik ulanish)."""
    proxy = (spec.get("proxy") or "").strip()
    if not (ctx and ctx.pool) or method not in SAFE_METHODS or (spec.get("auth_config") or {}).get("type") == "ntlm":     # NTLM ulanishning o'ziga bog'langan
        return None
    if not proxy and any(getproxies().get(k) for k in ("http", "https", "all")):                       # tizim proksisini httpx faqat o'z transporti bilan hisobga oladi
        return None
    key = (http2, proxy, bool(spec.get("ssl_verify", True))) + tuple(str(spec.get(k) or "") for k in ("ca_bundle", "cert", "cert_key", "cert_passphrase"))
    return ctx.pool.get(key, lambda: httpx.HTTPTransport(http2=http2, verify=_tls_verify(spec), proxy=proxy or None))


def _send(method, url, kw, spec=None, ctx=None):
    spec = spec or {}
    kw = dict(kw)
    params = kw.pop("params", None)
    url = merge_query(url, params)
    http2 = kw.pop("http2", False)
    timeout, kw_verify = kw.pop("timeout"), kw.pop("verify")
    if "data" in kw:
        kw["content"] = kw.pop("data")
    opts = {"follow_redirects": bool(spec.get("follow_redirects", True))}
    if spec.get("max_redirects") not in (None, ""):
        opts["max_redirects"] = max(0, int(spec["max_redirects"]))
    if (spec.get("proxy") or "").strip():
        opts["proxy"] = spec["proxy"].strip()
    store = ctx.cookies if ctx and spec.get("use_cookies", True) else None
    jar, loaded = store.load_jar() if store else (None, set())
    if jar is not None:
        opts["cookies"] = httpx.Cookies(jar)
    trace = _Trace(ctx.cancel if ctx else None)

    def go(client):
        try:
            return client.request(method, url, extensions={"trace": trace}, **kw)
        finally:
            if store:
                store.save_jar(client.cookies.jar, loaded)

    shared = _pooled_transport(method, spec, ctx, http2)
    if shared is not None:
        opts.pop("proxy", None)
        client = httpx.Client(transport=shared, timeout=timeout, **opts)      # yopilmaydi: transport umumiy, uni pool yopadi
        try:
            return go(client), trace
        except (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError):
            if not trace.reused or ctx.stopped() or "files" in kw:
                raise
            trace = _Trace(ctx.cancel)                                        # server bo'sh ulanishni yopib qo'ygan: yangi ulanishda bir marta
        if (spec.get("proxy") or "").strip():
            opts["proxy"] = spec["proxy"].strip()
    with httpx.Client(http2=http2, verify=_tls_verify(spec) if (spec.get("ca_bundle") or spec.get("cert")) else kw_verify, timeout=timeout, **opts) as client:
        return go(client), trace


def _parse_body(resp):
    try:
        return resp.json()
    except Exception:
        text = resp.text
        if len(text) > MAX_TEXT_RESPONSE:
            text = text[:MAX_TEXT_RESPONSE] + f"\n\n... [{len(text)/1024/1024:.1f} MB, qisqartirildi]"
        return text


def _transient(status):
    """Vaqtinchalik server xatosi: takrorlash foyda berishi mumkin (4xx — so'rovning o'zi noto'g'ri, takrorlash befoyda)."""
    return status == 429 or status >= 500


def execute(spec, ctx=None):
    """Bitta so'rovni (retry bilan) bajaradi. Hech qachon exception tashlamaydi.

    Qaytaradi: {status, time, size, url, response, resp_headers, error, retries}
    `status` — son yoki "ERROR" (tarmoq/timeout/siyosat xatosi; bekor qilingan bo'lsa `error_code="cancelled"`).
    Retry faqat vaqtinchalik xatoda (tarmoq, 429, 5xx) va sukut bo'yicha faqat GET/HEAD/OPTIONS uchun (`ctx.retry_unsafe` — hammasi).
    """
    ctx = ctx or ExecContext()
    last_err, last_elapsed, error_code = "Unknown error", 0.0, None
    retries = ctx.retry_count if ctx.retry_unsafe or (spec.get("method") or "GET").upper() in SAFE_METHODS else 0
    attempt = 0
    url_for_error = replace_variables(spec.get("url", ""), ctx.variables)

    for attempt in range(retries + 1):
        if ctx.stopped():
            last_err, error_code = CANCELLED, "cancelled"
            break
        if attempt > 0:
            _sleep_interruptible(ctx.retry_pause, ctx)
            if ctx.stopped():
                last_err, error_code = CANCELLED, "cancelled"
                break
        opened = []
        start = time.perf_counter()
        try:
            method, url, kw = _build_kwargs(spec, ctx, opened)
            url_for_error = url
            resp, trace = _send(method, url, kw, spec, ctx)
            elapsed = last_elapsed = time.perf_counter() - start
            ok = 200 <= resp.status_code < 300
            if attempt < retries and _transient(resp.status_code):
                last_err = f"HTTP {resp.status_code}"
                continue
            return {"status": resp.status_code, "time": elapsed, "size": len(resp.content),
                    "url": str(resp.url), "response": _parse_body(resp),
                    "resp_headers": dict(resp.headers), "error": not ok, "retries": attempt,
                    "timing": trace.result(elapsed), "http_version": resp.http_version,
                    "set_cookies": resp.headers.get_list("set-cookie"), "redirects": len(resp.history),
                    **({"body_text": resp.text} if ctx.keep_text else {}),
                    **({"_raw": resp.content} if ctx.keep_raw else {})}
        except httpx.TimeoutException:
            last_elapsed = time.perf_counter() - start
            last_err = "Request timed out ({:g}s)".format(timeout_of(spec) or 0)
        except FilePolicyError as exc:
            last_elapsed = time.perf_counter() - start
            last_err = str(exc)
            error_code = "file_missing" if isinstance(exc, FileMissingError) else "file_policy"
            break                                   # siyosat xatosini qayta urinish bema'ni
        except Exception as exc:                    # noqa: BLE001 — engine hech qachon tashlamaydi
            last_elapsed = time.perf_counter() - start
            if ctx.cancel is not None and ctx.cancel.is_set():
                last_err, error_code = CANCELLED, "cancelled"
                break
            last_err = str(exc) or type(exc).__name__
            if not isinstance(exc, httpx.TransportError) or isinstance(exc, (httpx.UnsupportedProtocol, httpx.LocalProtocolError)):
                break                               # sozlama/URL xatosi: qayta urinish bema'ni
        finally:
            for fh in opened:
                try:
                    fh.close()
                except OSError:
                    pass

    return {"status": "ERROR", "time": last_elapsed, "size": 0, "url": url_for_error,
            "response": last_err, "resp_headers": {}, "error": True, "retries": attempt,
            "timing": None, "http_version": None, "error_code": error_code}
