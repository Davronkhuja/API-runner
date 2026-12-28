"""Mavjud workspace'dagi ochiq matnli maxfiy qiymatlarni shifrlash va (ixtiyoriy) qaytarish: zaxira → yozish → qayta o'qib tekshirish → xatoda rollback.

Sxema migratsiyasi emas: Keychain bor-yo'qligi kompyuterga bog'liq. Har ishga tushishda tekshiriladi, qiladigan ish bo'lmasa hech narsa yozilmaydi.
"""
import json
import os

from . import backup as bk
from . import vault as vt
from .atomic import atomic_write_json, atomic_write_text

PLAIN = "plain"                                  # workspace.json → secrets_storage: foydalanuvchi shifrlashni o'chirgan


def _files(ws):
    out = [ws._p("globals.json")]
    for sub in ("environments", "collections", "trash"):
        d = ws._p(sub)
        if os.path.isdir(d):
            out += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith(".json")]
    return [p for p in out if os.path.isfile(p)]


def _scan(ws):
    """[(yo'l, asl matn, hujjat, ochiq soni, shifrlangan soni)] — faqat maxfiy qiymati bor fayllar. Buzuq fayl tegilmaydi."""
    rows = []
    for path in _files(ws):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if '"secret"' not in text and vt.PREFIX not in text:
                continue
            doc = json.loads(text)
        except (OSError, ValueError):
            continue
        plain, sealed = vt.count_values(doc)
        if plain or sealed:
            rows.append((path, text, doc, plain, sealed))
    return rows


def _rewrite(rows, convert, same):
    """Fayllarni almashtiradi; bittasi ham tekshiruvdan o'tmasa — hammasi asl matniga qaytariladi."""
    done = []
    try:
        for path, text, doc, *_ in rows:
            new = convert(doc)
            if not same(new, doc):
                raise RuntimeError("tekshiruv mos kelmadi")
            done.append((path, text))
            atomic_write_json(path, new)
            with open(path, encoding="utf-8") as f:
                if json.load(f) != new:
                    raise RuntimeError("diskdan qayta o'qilgan qiymat mos kelmadi")
    except BaseException:
        for path, text in done:
            atomic_write_text(path, text)
        raise


def seal_existing(ws, saved_file, version, backup_dir, backup=True):
    """Ochiq maxfiy qiymatlarni shifrlaydi. Qaytaradi: {status: off | nothing | unavailable | ok | failed, sealed, backup, message}. Xato tashlamaydi."""
    res = {"status": "nothing", "sealed": 0, "backup": None, "message": ""}
    v = ws.vault
    if v.store is None or not ws.sealing:
        return {**res, "status": "off"}
    try:
        with ws.lock:
            rows = [r for r in _scan(ws) if r[3]]
            if not rows:
                return res
            if not v.ready(create=True):
                return {**res, "status": "unavailable"}
            if backup:                            # HAR QANDAY o'zgarishdan oldin; zaxira olinmasa — boshlanmaydi
                res["backup"] = os.path.basename(bk.create_backup(ws.root, saved_file, version, backup_dir, suffix="pre-keychain"))
            _rewrite(rows, v.seal, lambda new, doc: vt.count_values(new)[0] == 0 and v.open(new) == v.open(doc))
            return {**res, "status": "ok", "sealed": sum(r[3] for r in rows)}
    except Exception as exc:                      # noqa: BLE001 — ilova baribir ochilsin, ma'lumot asl holida
        return {**res, "status": "failed", "message": f"Maxfiy qiymatlar shifrlanmadi, avvalgi holat saqlandi: {exc}"}


def unseal_all(ws, saved_file, version, backup_dir):
    """Shifrlashni o'chiradi: qiymatlar diskda yana ochiq matnda (masalan eski versiyaga qaytishdan oldin). Bittasi ham ochilmasa — hech narsa o'zgarmaydi."""
    with ws.lock:
        rows = [r for r in _scan(ws) if r[4]]
        opened = [ws.vault.open(r[2]) for r in rows]
        locked = sum(vt.count_values(d)[1] for d in opened)
        if locked:
            raise vt.KeyUnavailable(f"{locked} ta qiymat ochilmadi: Keychain qulflangan yoki kalit boshqa kompyuterda. Hech narsa o'zgartirilmadi")
        if rows:
            bk.create_backup(ws.root, saved_file, version, backup_dir, suffix="pre-unseal")
            _rewrite(rows, ws.vault.open, lambda new, _doc: vt.count_values(new)[1] == 0)
        ws.set_sealing(False)
        return sum(r[4] for r in rows)


def status(ws):
    """UI/CLI uchun: {mode: keychain | plain | none, plain, sealed, locked}. `locked` — shifrlangan, lekin hozir ochilmayotganlar."""
    with ws.lock:
        rows = _scan(ws)
    plain, sealed = sum(r[3] for r in rows), sum(r[4] for r in rows)
    locked = sum(vt.count_values(ws.vault.open(r[2]))[1] for r in rows if r[4])
    mode = "none" if ws.vault.store is None else "keychain" if ws.sealing else PLAIN
    return {"mode": mode, "plain": plain, "sealed": sealed, "locked": locked}
