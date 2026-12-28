# ADR 0012 — Maxfiy qiymatlar: kalit Keychain'da, qiymatlar shifrlangan (v3.0.5)

**Holat:** Qabul qilingan

## Muammo
`type: secret` o'zgaruvchilar `workspace/**/*.json` da, Savatda va zaxiralarda ochiq matnda edi: papka nusxasi, bulutli sinxronizatsiya yoki `git add` ularni oshkor qilardi.

## Qaror
- Bitta 256-bitli kalit macOS login Keychain'da («API Runner» / `workspace-secrets`); qiymatlar JSON'da AES-256-GCM bilan `enc:v1:<kalit-id>:<base64>`.
- Shifrlash faqat disk chegarasida: `Workspace._read/_write` (`storage/vault.py`). Zaxira, Savat, rollback va git o'zgarishsiz ishlaydi.
- Mavjud ma'lumot har ishga tushishda tekshiriladi (`storage/protect.py`): zaxira → shifrlash → qayta o'qib solishtirish → xatoda hamma fayl asl holiga. Sxema versiyasi oshirilmaydi, chunki Keychain bor-yo'qligi kompyuterga bog'liq.

## Rad etilgan variantlar
- **Har qiymat alohida Keychain yozuvi:** zaxiradan tiklash, Savat va papkani nusxalash qiymatni yo'qotardi; o'chirilganlardan yetim yozuvlar qolardi.
- **`keyring` kutubxonasi:** yangi bog'liqlik, ruxsat Python binariga bog'lanadi (venv, `.app` va PM2 uchun alohida so'rovlar).

## Chegaralar
- Himoya qiladi: papka/zaxira/repo nusxasi, boshqa foydalanuvchi, diskni ko'chirish. **Himoya qilmaydi:** shu foydalanuvchi nomidan ishlayotgan dastur (`security` orqali kalitni so'rashi mumkin).
- Shifrlanmaydi: Auth tabidagi login/parol/token, «secret» deb belgilanmagan o'zgaruvchilar, `state.db` (javoblar), `imports/` va `saved_requests.json` xom nusxalari, 3.0.5 dan oldingi zaxiralar.
- Kalit yo'qolsa (login Keychain qayta yaratilsa) qiymatlar ochilmaydi. Zaxira yo'li: parolli workspace zip, maxfiy qiymatlar bilan.
- Linux/Windows: avvalgidek ochiq matn.
