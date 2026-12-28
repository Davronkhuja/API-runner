"""MCP vositalari: Claude saqlangan so'rovlarni ko'radi va ishga tushiradi.

Cheklovlar (hammasi server tomonida, model so'zi bilan chetlab o'tilmaydi):
- faqat Sozlamalar'da yoqilgan va tanlangan collection'lar;
- sukut bo'yicha faqat GET/HEAD/OPTIONS; yozuvchi metod — alohida ruxsat bilan va faqat test/dev host'larga; skriptdagi `pm.sendRequest` ham shu qoidada;
- `variables` bilan so'rovni boshqa serverga burib bo'lmaydi (token begona joyga ketmasin);
- maxfiy qiymatlar javobdan oldin yashiriladi; workspace o'zgarmaydi, har chaqiruv run tarixiga (kind=mcp) yoziladi."""
import json
import os
import re
import threading
import time

import httpx

from . import integrations, redact
from .core import planner
from .core.scripted import Services, load_scopes, merged, run_item
from .core.variables import replace_variables
from .monitor_daemon import active_workspace, open_workspace
from .storage import files, model
from .storage.cookies import CookieStore
from .storage.db import StateDB
from .storage.runs import RunStore

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
BODY_LIMIT = 20000
LIST_LIMIT = 300
SETTING_KEYS = ("follow_redirects", "max_redirects", "http2", "ssl_verify", "proxy", "cert", "cert_key", "ca_bundle", "use_cookies")
_URL = re.compile(r"https?://[^\s\"'`<>\\]+", re.I)


class ToolError(ValueError):
    """Model ko'radigan, tushunarli xato."""


def host_of(url):
    """engine (httpx) ulanadigan host bilan bir xil tahlil."""
    if not url or "{{" in url:
        return None
    try:
        return (httpx.URL(url).host or "").lower() or None
    except (httpx.InvalidURL, ValueError):
        return None


def is_test_host(host, extra):
    """web/src/lib/safety.ts `isTestHost` bilan bir xil qoida."""
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith((".localhost", ".local", ".test")):
        return True
    pats = [p.strip().lower() for p in extra or [] if isinstance(p, str) and p.strip()]
    return any(host == p[2:] or host.endswith(p[1:]) if p.startswith("*.") else host == p for p in pats)


STR = {"type": "string"}
TOOLS = [
    {"name": "list_collections", "title": "Collection'lar", "description": "API Runner'da Claude uchun ochilgan collection'lar ro'yxati (id, nom, so'rovlar soni).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}, "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "list_requests", "title": "So'rovlar", "description": "Collection ichidagi saqlangan so'rovlar: id, papka yo'li, metod, URL. `runnable: false` bo'lsa run_request uni hozirgi sozlamada ishga tushirmaydi.",
     "inputSchema": {"type": "object", "properties": {"collection": {**STR, "description": "Collection nomi yoki id"}, "query": {**STR, "description": "Nom yoki URL bo'yicha filtr"}}, "required": ["collection"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "get_request", "title": "So'rov tafsiloti", "description": "Bitta saqlangan so'rov: URL, sarlavhalar, tana, tavsif, test skripti. Maxfiy qiymatlar *** bilan yashirilgan.",
     "inputSchema": {"type": "object", "properties": {"collection": STR, "request": {**STR, "description": "So'rov id yoki nomi"}}, "required": ["collection", "request"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "list_variables", "title": "O'zgaruvchilar", "description": "Muhitlar, qaysi biri faol va ulardagi o'zgaruvchi nomlari. Qiymatlar ko'rsatilmaydi.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}, "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "run_request", "title": "So'rovni ishga tushirish",
     "description": "Saqlangan so'rovni haqiqiy serverga yuboradi (faol muhit, auth va skriptlar bilan) va status, sarlavhalar, tana hamda test natijalarini qaytaradi. "
                    "Yozuvchi metodlar (POST/PUT/PATCH/DELETE) sukut bo'yicha taqiqlangan. `variables` faqat shu bajarish uchun o'zgaruvchilarni almashtiradi; server manzilini o'zgartirib bo'lmaydi.",
     "inputSchema": {"type": "object", "properties": {"collection": STR, "request": {**STR, "description": "So'rov id yoki nomi"},
                                                      "variables": {"type": "object", "additionalProperties": {"type": ["string", "number", "boolean"]}, "description": "Masalan {\"id\": \"42\"}"}},
                     "required": ["collection", "request"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}},
    {"name": "recent_runs", "title": "Oxirgi run'lar", "description": "Oxirgi run'lar (Runner, monitor, Claude) natijasi: vaqt, tur, yiqilgan so'rov va testlar.",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}}, "additionalProperties": False}, "annotations": {"readOnlyHint": True, "openWorldHint": False}},
]


class Tools:
    def __init__(self, default_dir):
        self.default_dir = default_dir
        self.lock = threading.Lock()

    # ── kirish ──
    def _open(self):
        """Sozlama va workspace har chaqiruvda diskdan o'qiladi: ilovada o'chirilsa, darhol kuchga kiradi."""
        try:
            ws = open_workspace(active_workspace(self.default_dir))
        except ValueError as e:
            raise ToolError(str(e)) from None
        cfg = integrations.load(ws.root)["mcp"]
        if not cfg["enabled"]:
            raise ToolError("MCP server o'chiq. Foydalanuvchi uni API Runner → Sozlamalar → AI va integratsiyalar bo'limida yoqishi kerak.")
        return ws, cfg

    def _collections(self, ws, cfg):
        return [c for c in ws.list_collections() if c["id"] in cfg["collections"]]

    def _col(self, ws, cfg, key):
        cols = self._collections(ws, cfg)
        hit = [c for c in cols if c["id"] == key] or [c for c in cols if c["name"].lower() == str(key).strip().lower()]
        if not hit:
            raise ToolError(f"Collection topilmadi yoki Claude uchun ochilmagan: {key}. Ochiqlari: {', '.join(c['name'] for c in cols) or 'hech biri'}")
        if len(hit) > 1:
            raise ToolError("Bu nomda bir nechta collection bor, id bering: " + ", ".join(c["id"] for c in hit))
        return ws.get_collection(hit[0]["id"])

    @staticmethod
    def _item(col, key):
        flat = planner.flatten(col)
        hit = [x for x in flat if x[0]["id"] == key] or [x for x in flat if x[0]["name"].lower() == str(key).strip().lower()]
        if not hit:
            raise ToolError(f"So'rov topilmadi: {key}. list_requests bilan ro'yxatni oling.")
        if len(hit) > 1:
            raise ToolError("Bu nomda bir nechta so'rov bor, id bering: " + ", ".join(f"{i['id']} ({' / '.join(f['name'] for f in t)})" for i, t in hit[:10]))
        return hit[0]

    @staticmethod
    def _test_hosts(ws):
        return (ws.meta().get("safety") or {}).get("test_hosts") or []

    def _blocked(self, cfg, test_hosts, method, url):
        """Ruxsat berilmagan bo'lsa sababi, aks holda None."""
        if method in SAFE_METHODS:
            return None
        if not cfg["allow_writes"]:
            return f"{method} so'rovi bloklandi: Claude uchun faqat o'qish (GET/HEAD/OPTIONS) yoqilgan"
        if not is_test_host(host_of(url), test_hosts):
            return f"{method} so'rovi bloklandi: yozuvchi so'rovlar faqat test/dev host'larga ruxsat etilgan ({host_of(url) or 'host aniqlanmadi'}). Ro'yxat: Sozlamalar → Xavfsizlik"
        return None

    # ── vositalar ──
    def list_collections(self):
        ws, cfg = self._open()
        cols = self._collections(ws, cfg)
        return {"collections": cols, **({} if cols else {"note": "Hech bir collection ochilmagan: Sozlamalar → AI va integratsiyalar → Claude (MCP)"})}

    def list_requests(self, collection, query=""):
        ws, cfg = self._open()
        col, hosts, sec = self._col(ws, cfg, collection), self._test_hosts(ws), redact.known_secrets(ws)
        out, q = [], str(query or "").strip().lower()
        for it, trail in planner.flatten(col):
            spec = planner.build_spec(it, col, trail, [])
            if q and q not in it["name"].lower() and q not in spec["url"].lower():
                continue
            url = spec["url"]
            if spec["method"] not in SAFE_METHODS:
                url = replace_variables(url, merged(load_scopes(ws, f"{model.collection_id(col)}:{it['id']}")[0]))
            out.append({"id": it["id"], "name": redact.text(it["name"], sec), "folder": " / ".join(f["name"] for f in trail), "method": spec["method"], "url": redact.text(spec["url"], sec), "runnable": not self._blocked(cfg, hosts, spec["method"], url)})
        return {"requests": out[:LIST_LIMIT], "total": len(out)}

    def get_request(self, collection, request):
        ws, cfg = self._open()
        col = self._col(ws, cfg, collection)
        it, trail = self._item(col, request)
        sec, spec = redact.known_secrets(ws), planner.build_spec(it, col, trail, [])
        body = json.dumps([{"name": f["name"], "value": f.get("value"), "type": f.get("type", "text")} for f in spec.get("multipart_fields") or []], ensure_ascii=False) if spec.get("multipart_fields") else spec.get("body") or ""
        shown, cut = redact.body(body, sec, BODY_LIMIT)
        scripts = planner.scripts_for(col, trail, it) or {}
        desc = (it.get("request") or {}).get("description") or ""
        return {"id": it["id"], "name": redact.text(it["name"], sec), "folder": " / ".join(f["name"] for f in trail), "method": spec["method"], "url": redact.text(spec["url"], sec),
                "params": [{"name": p["name"], "value": redact.MASK if redact.is_sensitive(p["name"]) and "{{" not in p["value"] else redact.text(p["value"], sec)} for p in spec["params"]],
                "headers": redact.headers({h["name"]: h["value"] for h in spec["headers"]}, sec), "auth": (spec.get("auth_config") or {}).get("type") or ("header" if spec.get("authorization") else "none"),
                "body": shown, "body_truncated": cut, "description": redact.text(desc if isinstance(desc, str) else (desc or {}).get("content", ""), sec),
                "tests": redact.text("\n".join(s["source"] for s in scripts.get("test") or []), sec), "has_prerequest_script": bool(scripts.get("prerequest"))}

    def list_variables(self):
        ws, cfg = self._open()
        active = ws.meta().get("active_environment_id")
        names = lambda rows: [v["key"] for v in rows or [] if v.get("key") and v.get("enabled", True)]  # noqa: E731
        return {"environments": [{"name": e.get("name"), "active": e["id"] == active, "variables": names(e.get("values"))} for e in ws.list_environments()], "globals": names(ws.get_globals().get("values")),
                "collections": {c["name"]: names(ws.get_collection(c["id"]).get("variable")) for c in self._collections(ws, cfg)}}

    def run_request(self, collection, request, variables=None):
        ws, cfg = self._open()
        col = self._col(ws, cfg, collection)
        it, trail = self._item(col, request)
        row = {}
        for k, v in (variables or {}).items():
            v = str(v).lower() if isinstance(v, bool) else str(v)
            if "{{" in v:
                raise ToolError(f"variables.{k}: qiymat ichida {{{{...}}}} ishlatib bo'lmaydi")
            row[str(k)] = v
        cid = model.collection_id(col)
        ref, warnings, st = f"{cid}:{it['id']}", [], ws.meta().get("settings") or {}
        spec = files.resolve_spec(planner.build_spec(it, col, trail, warnings, ws.root, 30), ws.root)
        own = (it.get("x-apirunner") or {}).get("settings") or {}
        for k in SETTING_KEYS:
            v = own.get(k) if own.get(k) not in (None, "") else st.get(k)
            if v not in (None, ""):
                spec[k] = v
        scripts = planner.scripts_for(col, trail, it)
        base = merged(load_scopes(ws, ref)[0])
        home = host_of(replace_variables(spec["url"], base))
        if not home:
            raise ToolError("So'rov manzili to'liq emas: URL'dagi o'zgaruvchi faol muhitda aniqlanmagan (list_variables bilan tekshiring)")
        sources = [replace_variables(s["source"], base) for kind in (scripts or {}).values() for s in kind] + [str(v) for v in base.values()]
        known_hosts = {home} | {host_of(u) for s in sources for u in _URL.findall(s)}
        test_hosts = self._test_hosts(ws)

        def guard(method, url):
            why = self._blocked(cfg, test_hosts, method, url)
            if not why and row and host_of(url) not in known_hosts:
                why = f"Bloklandi: `variables` so'rovni boshqa serverga ({host_of(url) or 'aniqlanmadi'}) burdi"
            return why
        spec_method = spec["method"]
        if spec_method not in SAFE_METHODS:
            spec["follow_redirects"] = False                                    # test host'dan boshqa joyga 307/308 bilan yozib yubormasin
        db = StateDB(os.path.join(ws.root, "state.db"))
        services = Services(ws=ws, cookies=CookieStore(os.path.join(ws.root, "state.db")), allowed_file_roots=(os.path.join(ws.root, "files"),), guard=guard, persist_vars=False)
        with self.lock:
            res = run_item(spec, services, scripts=scripts, ref=ref, row=row, info={"requestName": it["name"], "requestId": it["id"]}, ctx_kwargs={"retry_count": 0})
        sc = res.get("scripts") or {}
        fresh = [v for vals in (sc.get("variables") or {}).values() for k, v in vals.items() if redact.is_sensitive(k)]            # skript hozir olgan tokenlar
        sec = sorted({*redact.known_secrets(ws), *redact.clean(fresh)}, key=len, reverse=True)
        if res["status"] == "ERROR" and res.get("error_code") == "blocked":
            raise ToolError(str(res["response"]))
        tests = [{"name": redact.text(t.get("name"), sec), "passed": bool(t.get("passed")), **({"skipped": True} if t.get("skipped") else {}), **({"error": redact.text((t.get("error") or {}).get("message"), sec)} if t.get("error") else {})} for t in sc.get("tests") or []]
        self._log(RunStore(db), col, cid, it, spec_method, ref, res, tests, redact.text(res.get("url"), sec))
        if res["status"] == "ERROR":
            raise ToolError("So'rov bajarilmadi: " + redact.text(res["response"], sec))
        body, cut = redact.body(res.get("response"), sec, BODY_LIMIT)
        return {"status": res["status"], "time_ms": round(res.get("time", 0) * 1000), "size": res.get("size"), "url": redact.text(res.get("url"), sec), "headers": redact.headers(res.get("resp_headers"), sec), "body": body, "body_truncated": cut,
                "tests": tests, "script_errors": [redact.text(e.get("message"), sec) for e in sc.get("errors") or []], "warnings": [redact.text(w, sec) for w in warnings]}

    @staticmethod
    def _log(store, col, cid, it, method, ref, res, tests, url):
        """Foydalanuvchi Claude nima yuborganini run tarixida ko'radi (javob matnisiz)."""
        status, bad = "ERR" if res["status"] == "ERROR" else res["status"], sum(1 for t in tests if not t["passed"])
        ok = isinstance(res["status"], int) and res["status"] < 400
        try:
            rid, _n = store.create(cid, f"Claude · {col['info']['name']}", "mcp", "", 1, {"items": [{"id": it["id"], "name": it["name"], "method": method}]})
            store.add_result(rid, {"iter": 1, "seq": 1, "id": it["id"], "name": it["name"], "method": method, "url": url, "status": status, "time": res.get("time"), "size": res.get("size"), "error": not ok, "tests": tests, "ref": ref})
            store.finish(rid, "done", {"planned": 1, "completed": 1, "successful": int(ok), "failed": int(not ok), "skipped": 0, "tests_passed": len(tests) - bad, "tests_failed": bad, "min_time": res.get("time"), "max_time": res.get("time"), "avg_time": res.get("time"), "stopped": False, "error": None})
        except Exception:      # noqa: BLE001 — jurnal xatosi natijani yo'qotmasin
            pass

    def recent_runs(self, limit=10):
        ws, cfg = self._open()
        sec, store, out = redact.known_secrets(ws), RunStore(StateDB(os.path.join(ws.root, "state.db"))), []
        for r in store.list(limit=200):
            if r["scope"].split(":")[0] not in cfg["collections"]:
                continue
            full = store.get(r["id"])
            bad = [{"name": redact.text(x["name"], sec), "status": x["status"], "failed_tests": [redact.text(t["name"], sec) for t in x["tests"] if not t["passed"]]} for x in full["results"] if x["error"] or any(not t["passed"] for t in x["tests"])]
            out.append({"kind": r["kind"], "name": redact.text(r["scope_name"], sec), "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["started"])), "status": r["status"], "requests": len(full["results"]), "problems": bad[:20]})
            if len(out) >= max(1, min(50, int(limit or 10))):
                break
        return {"runs": out}

    def call(self, name, args):
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if not spec:
            raise KeyError(name)
        props, args = spec["inputSchema"]["properties"], args or {}
        if not isinstance(args, dict):
            raise ToolError("arguments obyekt bo'lishi kerak")
        for k in spec["inputSchema"].get("required", []):
            if not args.get(k):
                raise ToolError(f"`{k}` kerak")
        for k, v in args.items():
            if k not in props:
                raise ToolError(f"Noma'lum parametr: {k}")
            want = {"string": str, "object": dict, "integer": int}[props[k]["type"]]
            if not isinstance(v, want):
                raise ToolError(f"`{k}` turi noto'g'ri")
        return getattr(self, name)(**args)
