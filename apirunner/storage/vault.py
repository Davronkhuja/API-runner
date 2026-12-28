"""Maxfiy (`type: secret`) o'zgaruvchilarni diskda shifrlash. Kalit macOS Keychain'da, qiymatlar JSON'da `enc:v1:<kalit-id>:<base64>`.

Shifrlash faqat disk chegarasida (`Workspace._read/_write`): ilovaning qolgan qismi oddiy matn bilan ishlaydi. Shu sababli zaxira, Savat va
rollback o'zgarishsiz ishlaydi: ularda ham shifrlangan qiymat turadi.

Ma'lumot yo'qolmasligi qoidalari:
- kalit ochilmasa qiymat `enc:…` holida qoladi va qayta yozilganda AYNAN shundayligicha saqlanadi (bo'sh matnga aylanmaydi);
- Keychain bo'lmasa (Linux, Windows, qulflangan) yozuv to'xtamaydi: qiymat avvalgidek ochiq matnda saqlanadi, keyingi `seal_existing` shifrlaydi;
- yangi kalit faqat Keychain aniq «topilmadi» deganda yaratiladi va qayta o'qib tekshiriladi.
"""
import base64
import binascii
import hashlib
import os
import re
import subprocess
import sys
import threading
import time

PREFIX = "enc:v1:"
SEALED = re.compile(r"enc:v1:([0-9a-f]{8}):([A-Za-z0-9+/]+={0,2})")
_AAD = b"apirunner-secret-v1"
_ROWS = ("values", "variable")                   # muhit/globals qatorlari va collection/papka o'zgaruvchilari
_FIELDS = ("value", "current")
RETRY_AFTER = 60                                 # muvaffaqiyatsiz urinishdan keyin har yozuvda Keychain oynasi chiqavermasin


class KeyUnavailable(RuntimeError):
    """Keychain qulflangan, ruxsat berilmagan yoki javob bermayapti."""


def is_sealed(v):
    return isinstance(v, str) and v.startswith(PREFIX) and SEALED.fullmatch(v) is not None


class MacKeychain:
    """`/usr/bin/security` orqali. Kalit argv'da emas, stdin orqali beriladi (`ps` da ko'rinmasin)."""
    name = "keychain"
    TOOL = "/usr/bin/security"
    NOT_FOUND = 44                               # errSecItemNotFound

    def __init__(self, service="API Runner", account="workspace-secrets", keychain=None, timeout=30):
        self.service, self.account, self.keychain, self.timeout = service, account, keychain, timeout

    def _run(self, args, stdin=None):
        try:
            return subprocess.run([self.TOOL, *args], input=stdin, capture_output=True, text=True, timeout=self.timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise KeyUnavailable("Keychain javob bermadi") from e

    def read(self):
        """Saqlangan matn yoki None (hali yaratilmagan). Boshqa har qanday holat — KeyUnavailable."""
        r = self._run(["find-generic-password", "-s", self.service, "-a", self.account, "-w", *([self.keychain] if self.keychain else [])])
        if r.returncode == self.NOT_FOUND:
            return None
        if r.returncode != 0:
            raise KeyUnavailable("Keychain kalitni bermadi (qulflangan yoki ruxsat yo'q)")
        return r.stdout.strip()

    def create(self, text):
        """Yangi yozuv; bor bo'lsa ustidan YOZMAYDI (-U berilmaydi). Natijani chaqiruvchi `read()` bilan tekshiradi."""
        tail = f' "{self.keychain}"' if self.keychain else ""
        self._run(["-i"], stdin=f'add-generic-password -s "{self.service}" -a "{self.account}" -l "{self.service}" -w "{text}"{tail}\n')


def default_store():
    if os.environ.get("APIRUNNER_TESTING") or os.environ.get("APIRUNNER_KEYCHAIN") == "0":
        return None                              # testlar haqiqiy Keychain'ga tegmaydi
    if sys.platform == "darwin" and os.path.exists(MacKeychain.TOOL):
        return MacKeychain()
    return None


class Vault:
    def __init__(self, store=None, clock=time.monotonic):
        self.store, self.clock = store, clock
        self._key = None
        self._failed_at = None
        self._lock = threading.RLock()

    # ── kalit ──
    @staticmethod
    def _decode(text):
        try:
            key = bytes.fromhex(text)
        except ValueError:
            key = b""
        if len(key) != 32:
            raise KeyUnavailable("Keychain'dagi kalit buzilgan")
        return key

    def _load(self, create):
        """Kalit yoki None. Xotirada bir marta saqlanadi; xatodan keyin RETRY_AFTER soniya qayta so'ralmaydi."""
        if self._key or self.store is None:
            return self._key
        with self._lock:
            if self._key or (self._failed_at is not None and self.clock() - self._failed_at < RETRY_AFTER):
                return self._key
            try:
                text = self.store.read()
                if text is None and create:
                    self.store.create(os.urandom(32).hex())
                    text = self.store.read()     # boshqa jarayon oldinroq yaratgan bo'lsa — o'shaniki olinadi
                    if text is None:
                        raise KeyUnavailable("Kalit Keychain'ga yozilmadi")
                if text is not None:
                    self._key = self._decode(text)
                self._failed_at = None
            except KeyUnavailable:
                self._failed_at = self.clock()
            return self._key

    def retry(self):
        """Foydalanuvchi so'rovi bilan darhol qayta urinish."""
        with self._lock:
            self._failed_at = None

    def ready(self, create=False):
        return self._load(create) is not None

    # ── bitta qiymat ──
    @staticmethod
    def _kid(key):
        return hashlib.sha256(b"kid" + key).hexdigest()[:8]

    def seal_text(self, text):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if not isinstance(text, str) or not text or is_sealed(text):
            return text
        key = self._load(create=True)
        if key is None:
            return text
        nonce = os.urandom(12)
        return f"{PREFIX}{self._kid(key)}:{base64.b64encode(nonce + AESGCM(key).encrypt(nonce, text.encode('utf-8', 'surrogatepass'), _AAD)).decode()}"

    def open_text(self, text):
        """Ochilmasa (kalit yo'q, boshqa kalit, buzilgan) — matn o'zgarishsiz qaytadi."""
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        m = SEALED.fullmatch(text) if isinstance(text, str) and text.startswith(PREFIX) else None
        key = self._load(create=False) if m else None
        if key is None or m[1] != self._kid(key):
            return text
        try:
            raw = base64.b64decode(m[2], validate=True)
            return AESGCM(key).decrypt(raw[:12], raw[12:], _AAD).decode("utf-8", "surrogatepass")
        except (InvalidTag, ValueError, binascii.Error):
            return text

    # ── hujjat (muhit, globals, collection, savat yozuvi) ──
    def seal(self, doc):
        return _map_rows(doc, lambda row, v: self.seal_text(v) if row.get("type") == "secret" else v)

    def open(self, doc):
        return _map_rows(doc, lambda _row, v: self.open_text(v))


def _map_rows(node, fn, rows=False):
    """O'zgaruvchi qatorlarining qiymatlariga `fn` ni qo'llaydi. Asl hujjat o'zgarmaydi; o'zgarmagan qismlar nusxalanmaydi."""
    if isinstance(node, list):
        new = [_map_rows(x, fn, rows) for x in node]
        return new if any(a is not b for a, b in zip(new, node)) else node
    if not isinstance(node, dict):
        return node
    out = None
    for k, v in node.items():
        if rows and k in _FIELDS and isinstance(v, str):
            n = fn(node, v)
        elif isinstance(v, (dict, list)):
            n = _map_rows(v, fn, k in _ROWS)
        else:
            continue
        if n is not v:
            out = dict(node) if out is None else out
            out[k] = n
    return node if out is None else out


def count_values(doc):
    """(ochiq matndagi maxfiy qiymatlar, shifrlangan qiymatlar)."""
    n = [0, 0]

    def see(row, v):
        if is_sealed(v):
            n[1] += 1
        elif v and row.get("type") == "secret":
            n[0] += 1
        return v
    _map_rows(doc, see)
    return n[0], n[1]


_vault = None


def get_vault():
    global _vault
    if _vault is None:
        _vault = Vault(default_store())
    return _vault


def set_vault(v):
    """Testlar uchun. None — sukutga qaytadi."""
    global _vault
    _vault = v
