# ROADMAP — Postman darajasiga olib chiqish

Batafsil vazifa: [`AGENT_PROMPT_postman_level.md`](AGENT_PROMPT_postman_level.md).
Branch: `feature/postman-level`. Testlar: `.venv/bin/python -m pytest` (dev: `pip install -r requirements-dev.txt && playwright install chromium`).

## Bosqich 0 — Xavfsiz boshlang'ich nuqta
- [x] `feature/postman-level` branch
- [x] pytest + characterization testlar (`/run`, `/run_one`, `/saved/*`, `replace_variables`)
- [x] cURL parse characterization (brauzerda, Playwright orqali — parser frontendda)
- [x] Playwright smoke test (sahifa, GET, natija)
- [x] Multi-tab va drag&drop e2e spetsifikatsiyasi (`tests/e2e/test_*_spec.py`, hozircha skip — Bosqich 2 da yoqiladi)
- [x] `docs/ROADMAP.md`

## Bosqich 1 — Refaktor va poydevor ⛔ (tugagach to'xta, hisobot)
- [x] ADR'lar (`docs/adr/0001–0007`; 0003 httpx, 0006 frontend — **tasdiq kutilmoqda**, 0007 sandbox — ochiq)
- [x] Monolitni `apirunner/{core,storage,api}` ga bo'lish
- [x] Yagona `execute()` engine; `job_worker`/`run_one` dublikati yo'q; concurrency hisobi tuzatilgan
- [x] Ma'lumot modeli: Workspace → Collection → ichma-ich Folder → Request (+Examples), Environment, Globals
- [x] Migratsiya: `saved_requests.json` (+`.bak`), localStorage bir martalik import (⇪ tugma)
- [x] Xavfsizlik: Host/Origin tekshiruvi, session token, fayl yuklash siyosati
- [ ] Frontend yangi stackka ko'chirish boshlanishi — **tasdiqni kutadi** (UI hozircha `apirunner/static/index.html`)
- [ ] (Bosqich 2 ga qoldi) UI env/tarixni localStorage o'rniga serverdan o'qishi

## Bosqich 2 — Frontend skeleti va PARITET (tasdiqlangan shartlar: ADR 0006)
Qoidalar: eski UI `/legacy` da ishlab turadi; paritet e2e yashil bo'lgach o'chiriladi. Tab store, tree store, `order` boshidan arxitekturada. Env va tarix serverdan o'qiladi (localStorage faqat UI sozlamalari: tema, panel kengligi). Build `apirunner/static/app/` ga commit qilinadi.

### Paritet checklisti (eski UI → yangi frontend; e2e: `tests/e2e/test_parity.py`)
Belgilar: [x] bajarildi va e2e bilan qoplangan · [~] qisman / ataylab boshqacha · [ ] qilinmagan
**URL bar:** [x] method select · [x] URL input · [x] Run/Stop (Stop — Batch bo'limida) · [x] cURL paste → parse · [x] URL ↔ Params ikki tomonlama sinxron · [x] URL tarixi dropdown · [x] Save (dirty bo'lmasa disabled, Save As dialog) · [x] Copy as cURL drawer · [x] cURL sintaksis ranglash · [x] metod rangi select'da
**Tablar:** [x] Params/Headers kv + checkbox + DnD · [x] 📎 fayl yuklash + rad etilgan yo'l xabari · [x] Auth None/Bearer/Basic/Custom (+ ko'z, preview) · [x] Body JSON/Raw/Form/Multipart · [x] Beautify (+Cmd/Ctrl+B) · [x] body sintaksis ranglash va Tab tugmasi (CodeMirror 6) · [x] Content-Type avtomatik ko'rsatish
**Runner:** [x] data fayl CSV/JSON · [x] data fayl preview jadvali va drop zona (oynaga tashlash Runner tabini ochadi) · [x] rows mode · [x] delay · [x] timeout · [x] parallel · [x] retry · [x] SSL · [x] collapse (karta bo'yicha va hammasi) · [x] Postman collection runner (import + Runner tabi, ketma-ket `/run_one`) · [x] `/run` + SSE + Stop · [x] status line
**Natijalar:** [x] progress · [x] stats (+2xx/4xx/5xx) · [x] filtrlar · [x] result kartalar (badge, vaqt, hajm, retry, headers, copy) · [x] JSON sintaksis ranglash · [x] fullscreen viewer (copy, TXT) · [x] Esc bilan yopish · [x] time chart (60) · [x] export JSON/CSV · [x] run'larni solishtirish (server tarixi) · [x] resizer (editor/javob vertikal)
**Sidebar:** [x] collapse + kenglik · [x] qidiruv · [x] daraxt (ichma-ich) · [x] yangi so'rov · [x] Save modal · [x] papka yaratish/qayta nomlash/o'chirish (confirm) · [x] Move (modal va DnD) · [x] kontekst menyu · [x] inline rename (+tab sarlavhasi) · [x] duplicate (" Copy") · [x] Postman/OpenAPI import (tugma va tashlash) · [x] Environments: ro'yxat, activate, yaratish, tahrirlash (tab), o'chirish (confirm), header selector, `env_vars` · [x] eski "Default" env va yagona o'zgaruvchilar → Globals (bir martalik xabar bilan) · [x] History: ro'yxat, yuklash, o'chirish, tozalash · [x] History drawer
**Umumiy:** [x] tema · [x] yorliqlar (Cmd+Enter/S/T/W/Tab) · [x] toast · [x] confirm · [x] dirty tracking · [x] ⇪ localStorage import · [x] versiya · [x] workspace → saved_requests.json eksport tugmasi

### Skelet va arxitektura
- [x] Backend: daraxt API (`order` = `item[]` tartibi, move/copy/cycle-guard), `/api/ui-state`, server tarixi, faol env
- [x] `web/` Vite+Vue3+TS+Pinia; stores: `tabs`, `tree`, `workspace`, `history` (+`lib/batch`) · [x] CodeMirror 6 (body)
- [x] Build → `apirunner/static/app/` (commit), `/` yangi UI, `/legacy` eski
- [x] Vitest unit (32) · [x] Playwright: multi-tab 31, DnD 27, paritet 40 · [ ] eski UI'ni o'chirish (paritet [ ]/[~] bandlari yopilgach)

### Oraliq hisobot → keyin yangi funksiyalar
## Bosqich 2b — Asosiy so'rov imkoniyatlari (paritetdan keyin)
### Multi-tab (majburiy) — e2e: `tests/e2e/test_multitab_spec.py`
- [x] 31 test (`test_multitab_spec.py`) — hammasi yashil
### Sidebar va drag&drop (majburiy) — e2e: `tests/e2e/test_dnd_spec.py`
- [x] 27 test (`test_dnd_spec.py`) — hammasi yashil
### Qolganlari
- [x] Collection/folder darajasidagi Auth, Variables, Description (meros) · Scripts saqlanadi, bajarilishi Bosqich 3 (v2.1.14)
- [x] Variable scope'lar (Globals<Collection<Papka<Env), path variables, dinamik o'zgaruvchilar, secret maskalash (v2.1.13–14); Data/Local — `pm.iterationData` / `pm.variables` (v2.2.4)
- [x] Auth turlari (API Key, Digest, OAuth 2.0 [CC/Password/Code/PKCE/Implicit], AWS SigV4, JWT HS*) — v2.1.15–16; JWT RS*/ES* ochiq
- [x] Body turlari (form-data, urlencoded jadval, binary, GraphQL) — v2.2.0
- [x] Qator checkbox/tavsif/bulk edit — v2.2.0
- [x] Sozlamalar (redirect, HTTP/2, proxy, client cert, CA, SSL, cookie jar) — v2.1.18–19; SOCKS proxy ochiq
- [x] Cookie jar (SQLite) + Cookie Manager + Response Cookies tabi — v2.1.18–19
- [x] Response paneli (Pretty/Raw/Preview, Headers, qidiruv, JSONPath, virtual scroll, Save as Example) — v2.1.17; Cookies/Test natijalari tablari keyingi bandlarda
- [x] Code snippet generatori (9 til) — v2.2.0
- [x] Server tomonda tarix (SQLite; v2.1.x)

## Bosqich 3 — Skriptlar va testlar
- [x] Pre-request / Tests skriptlari (meros tartibida), `pm.*` API, kutubxonalar — v2.2.4 (ADR 0007: quickjs-ng)
- [x] Avtoto'ldirish, snippet'lar, Postman skriptlari o'zgarishsiz (real namunalar bilan testlangan) — v2.3.0
- [x] **Console paneli** (status bardan ochiladi: so'rov/javob loglari, `console.log`, skript xatolari) — v2.3.0

## Bosqich 4 — Collection Runner v2
- [x] Runner sozlamalari, batch integratsiyasi, real-time SSE, SQLite, eksport (JSON/HTML/JUnit), solishtirish — v2.5.0
- [x] **Runner (dizayn maketidan qolganlari)** — v2.5.0: parallel so'rovlar, "o'zgaruvchi qiymatlarini saqlash", "javoblarni saqlash", natijalar jadvalida **Testlar** ustuni (Bosqich 3 test natijalariga bog'liq), run raqami/tarixi sarlavhasi (`run #14`), "avvalgi run bilan solishtirish" va "Eksport" tugmalari Runner sahifasida

## Qo'lda tekshiruvdan keyingi qo'shimchalar (Bosqich 4 bilan birga, v2.3.5–v2.3.8)
- [x] A: server/UI versiya ogohlantirishi (`/api/version`), saqlanmagan javob holati, ghost qatorda 📎 yo'q, izchil disabled holat, ⌘K Import/Runner — v2.3.5
- [x] B: muhit turi Dev/Test/Prod, PROD belgisi, yozuvchi so'rovlar tasdig'i, Runner sukut bo'yicha faqat GET, RunGuard — v2.3.6
- [x] Fayl biriktirish Postman uslubida (Body → form-data Turi/Content-Type, ko'p fayl, drop, topilmadi, binary, `workspace/files`, sxema 3 migratsiyasi, Sozlamalar → Fayllar) — v2.3.7
- [x] C: Folder/Collection Overview, Env (Initial/Current, secret, tur), Tarix (kunlar, ×N, filtr, diff), Ko'rinish (yonma-yon/ustma-ust, zich rejim), Body segmentlari (POST/PUT — raw JSON), Batch formasi 2 qatorli grid — v2.3.8
- [x] **Batch formasini Runner tabiga ko'chirish** (v2.5.0: yagona `RunSettings`) (ko'rib chiqildi: Runner v2 sozlamalari — parallel, kechikish, retry, timeout, data fayl — Batch bilan bir xil, shuning uchun Bosqich 4 da yagona "Run sozlamalari" paneliga birlashtiriladi; so'rov tabidagi "Batch / Runner" esa shu panelni bitta so'rov uchun ochuvchi qisqa yo'l bo'lib qoladi)
- [x] Folder Overview: "Eksport" tugmasi — v2.7.0
- [x] Folder Overview: "Hujjat yaratish" tugmasi (statik HTML) — v2.9.0

- [x] **UI audit va tuzatishlar** (v2.4.0): `docs/ui-audit.md`; yagona Dialog, Import dialogi, muhit popover, muharrirlar (qator raqami/fold/qidiruv/JSON xatosi), Headers tabi, Sozlamalar avtosaqlash, umumiy Tarix komponenti, nomlarni tozalash, dizayn tokenlari; himoya: vizual regressiya, layout, axe, fixed-height lint
- [ ] UI audit qoldiqlari: javob ko'rinishida fold (hozir qator raqami va ⌘F-siz qidiruv paneli), `.tabs-scroll` axe istisnosi

## Bosqich 4b — Kundalik qulayliklar (v2.6.0)
- [x] Muhit o'zgaruvchilarida **Initial / Current** qiymatlar (eksportga faqat Initial ketadi; skriptlar faqat Current'ni o'zgartiradi) — v2.3.8
- [x] Headerdagi "ko'z" quick-look (faol muhit + global qiymatlarni tez ko'rish va tahrirlash) — v2.4.0
- [x] **`{{` avtoto'ldirish** (URL, params, headers, body, auth maydonlarida; scope va qiymat ko'rsatiladi) va belgilangan matndan o'zgaruvchi yaratish ("Set as variable") — v2.6.0
- [x] **Example'lar ro'yxati** daraxtda so'rov ostida; ochish va tahrirlash (status, header, body)
- [x] **Docs paneli**: Markdown tavsif so'rov o'ng tomonida (collection/papka/so'rov)
- [x] **Trash**: o'chirilganlarni 30 kun saqlash va tiklash
- [x] **Workspace bo'ylab Find & Replace** (oldindan ko'rish va avtomatik zaxira bilan)
- [x] **So'rov javoblari tarixi** va ikki javobni solishtirish (diff) — v2.3.8 (javob matni tarixga 100 KB gacha saqlanadi)
- [x] **"Send and Download"** (javobni faylga saqlab yuborish)
- [x] Auth: **JWT RS\*/ES\*** (`cryptography` bilan), **NTLM**, **Hawk** — v2.6.0

## Bosqich 5 — Import/Export
- [x] Postman v2.0/2.1, env/globals, OpenAPI/Swagger, Insomnia, HAR, cURL; export (Postman, OpenAPI, workspace zip); round-trip testlar — v2.7.0 (`docs/adr/0008-import-export.md`)

## Bosqich 6 — Boshqa protokollar
- [x] GraphQL, WebSocket, SSE — v2.8.0 (`docs/adr/0009-protocols.md`)
- [ ] Socket.IO (ixtiyoriy)
- [ ] gRPC (ixtiyoriy)

## Bosqich 7 — Kengaytirilgan imkoniyatlar
- [x] **CLI** (`apirunner run`, newman analogi; cli/json/junit/html hisobot, `--bail`, `-d`, `-n`, exit code 1; pipx entry point) — v2.9.0
- [x] **Mock server** (collection Example'laridan; CLI va UI; port, kechikish, so'rovlar jurnali) — v2.9.0
- [x] **Hujjat generatsiyasi** (statik HTML; CLI `apirunner docs` va Overview tugmasi) — v2.9.0
- [x] GraphQL sxema keshi diskda (`workspace/schemas`) — v2.9.0
- [x] **Rejalashtirilgan run'lar (monitor)**: cron, macOS bildirishnomasi, natijalar run tarixida (`kind=monitor`) — v2.9.0
- [x] **Proxy capture**: lokal HTTP proxy, ushlangan so'rovlar ro'yxati, collection'ga saqlash — v2.9.0 (HTTPS faqat tunnel: ichi ko'rinmaydi; MITM sertifikati ochiq)
- [x] Cmd+K qidiruv palitrasi (v2.2.1)
- [x] **Workspace almashtirgich**: bir nechta izolyatsiyalangan workspace (yaratish, nomlash, almashtirish, o'chirish — Savatga) — v2.9.0

## Dizayn va yorliqlar (v2.2.1–2.2.2)
- [x] Yangi dizayn tizimi (`docs/design/*.dc.html` maketlari, tokenlar, lokal shriftlar, ⌘K, bosh sahifa, Runner maketi)
- [x] Import va Runner — ⌘K palitrasida (maketdagi ⌘O/⌘R, shuningdek ⌘⇧O/⌘⇧R Chrome'da "fayl ochish", "hard reload" va "bookmark manager" bilan to'qnashgani uchun yorliq berilmadi; v2.2.3)
- [x] Favikon (SVG + ICO 16/32/48 + apple-touch-icon + 192/512 + manifest), tab sarlavhasida holat (v2.2.3)

## Bosqich 8 — Sayqal va sifat
- [x] **Beqaror testlar:** sabab tahlili va tuzatish (docs/flaky-tests.md) — v3.0.0
- [x] **Ishlash tezligi** (o'lchovlar oldin/keyin, `docs/performance.md`, `tools/perf_bench.py`): katta JSON qotishi tuzatildi — v3.0.0
- [x] **UX sayqali:** sidebar «⋯» menyusi, bo'sh/xato/yuklanish holatlari (`StateBlock`), klaviatura yorliqlari (`?`), tanishtiruv — v3.0.0
- [x] **Xavfsizlik ko'rigi** (`docs/security-review.md`) — v3.0.0
- [x] **Hujjatlar:** `docs/user-guide.md`, README — v3.0.0
- [x] **Paketlash:** pywebview desktop rejimi, macOS `.app` build skripti (PyInstaller) — v3.0.0
- [x] Yakuniy UI audit (to'liq matritsa) — v3.0.0

## v3.0.5 — maxfiy qiymatlar
- [x] «Secret» o'zgaruvchilar diskda shifrlangan, kalit macOS Keychain'da; zaxira va rollback bilan ko'chirish
- [ ] Auth tabidagi token/parollarni ham shifrlash
- [ ] Linux (Secret Service) va Windows (DPAPI)

## v3.0.4 — audit tuzatishlari
- [x] Takroriy parametrlar, GET body, timeout sozlamasi va «Bekor qilish», retry faqat vaqtinchalik xatoda va xavfsiz metodlarda
- [x] `state.db` 0600, tarixda token/parollarni yashirish · [ ] secret'larni macOS Keychain'ga ko'chirish
- [x] Run javoblari uchun xotira/disk chegarasi, ulanishni qayta ishlatish (o'qiydigan so'rovlar)
- [x] JSON Schema (`jsonSchema`, `ajv`, `tv4`) · [ ] `pm.visualizer`, `cheerio`
- [x] CI (GitHub Actions), testlarda tashqi tarmoq bloki

## Ma'lumotlar xavfsizligi (doimiy qoida, v2.1.6)
- [x] Testlar faqat tmp (APIRUNNER_TESTING himoyasi) · [x] avtomatik zaxira (20 ta) · [x] schemaVersion + idempotent migratsiya + sonlar tekshiruvi + rollback · [x] atomik yozuv · [x] SQLite WAL · [x] qulf va rev (409) · [x] localStorage o'chirilmaydi, dublikatsiz import · [x] tiklash (UI + CLI) · [x] anonimlashtirilgan fixture testi
