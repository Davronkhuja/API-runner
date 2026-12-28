"""AI yordamchi, Telegram, fon monitori: sukut o'chiq, kalitlar chiqmaydi, maxfiy qiymatlar yashiriladi, tashqi tarmoqsiz (lokal soxta serverlar)."""
import datetime as dt
import json
import os
import stat
import threading
import time

import pytest
from flask import Flask, jsonify, request
from werkzeug.serving import make_server

from apirunner import ai, integrations, launch_agent, monitor, monitor_daemon, redact, telegram

BOT = "123456:" + "A" * 35


class Fake:
    """OpenAI bilan mos server va Telegram Bot API (bitta portda)."""
    def __init__(self):
        app = Flask("fake")
        self.seen, self.reply, self.tg_ok, self.reject_extra, self.finish = [], "```javascript\npm.test('Status 200', () => pm.response.to.have.status(200))\n```", True, False, "stop"

        @app.get("/v1/models")
        def models():
            return jsonify({"data": [{"id": "qwen"}, {"id": "a-model"}]})

        @app.post("/v1/chat/completions")
        def chat():
            d = request.get_json()
            self.seen.append({"auth": request.headers.get("Authorization"), "body": d})
            if self.reject_extra and "chat_template_kwargs" in d:
                return jsonify({"error": "unknown field"}), 400
            return jsonify({"choices": [{"message": {"content": self.reply}, "finish_reason": self.finish}]})

        @app.post("/bot<token>/<method>")
        def bot(token, method):
            self.seen.append({"method": method, "body": request.get_json()})
            if not self.tg_ok:
                return jsonify({"ok": False, "description": "Forbidden: bot was blocked"}), 403
            if method == "getUpdates":
                return jsonify({"ok": True, "result": [{"message": {"chat": {"id": 77, "first_name": "Ali"}}}, {"message": {"chat": {"id": 77, "first_name": "Ali"}}}, {"channel_post": {"chat": {"id": -100, "title": "Kanal"}}}]})
            return jsonify({"ok": True, "result": {}})
        self.srv = make_server("127.0.0.1", 0, app, threaded=True)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(telegram, "API", f.url)
    yield f
    f.srv.shutdown()


def root(client):
    return client.app.extensions["workspace"].root


def ai_on(client, fake, **kw):
    r = client.put("/api/integrations/ai", json={"enabled": True, "base_url": fake.url + "/v1/", "model": "qwen", "api_key": "sk-local-key-1", **kw})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


# ── sozlamalar ──
def test_everything_is_off_by_default_and_nothing_is_written(client):
    d = client.get("/api/integrations").get_json()
    assert not d["ai"]["enabled"] and not d["mcp"]["enabled"] and not d["telegram"]["enabled"]
    assert d["mcp"]["collections"] == [] and d["mcp"]["allow_writes"] is False
    assert not os.path.exists(integrations.path_for(root(client)))
    assert client.post("/api/ai/ask", json={"kind": "tests"}).status_code == 400


def test_keys_are_never_returned_and_file_is_private_and_not_exported(client, fake):
    from apirunner.exporters.workspace import export_zip, read_zip
    d = ai_on(client, fake)
    assert d["ai"]["has_api_key"] and "sk-local-key-1" not in json.dumps(d)
    d = client.put("/api/integrations/telegram", json={"bot_token": BOT, "chat_id": "77", "enabled": True}).get_json()
    assert d["telegram"]["has_bot_token"] and BOT not in json.dumps(d) and BOT not in client.get("/api/integrations").get_data(as_text=True)
    p = integrations.path_for(root(client))
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    data, _ = export_zip(client.app.extensions["workspace"], include_state=True, include_secrets=True)
    assert BOT.encode() not in data and read_zip(data)
    client.put("/api/integrations/ai", json={"model": "x"})                                    # kalit yuborilmasa eskisi qoladi
    assert integrations.load(root(client))["ai"]["api_key"] == "sk-local-key-1"
    assert client.put("/api/integrations/ai", json={"api_key": ""}).get_json()["ai"]["has_api_key"] is False


@pytest.mark.parametrize("sec,patch", [
    ("ai", {"enabled": True}), ("ai", {"base_url": "ftp://x"}), ("ai", {"base_url": "http://u:p@127.0.0.1/v1"}), ("ai", {"enabled": "ha"}),
    ("telegram", {"bot_token": "yaroqsiz"}), ("telegram", {"chat_id": "a b"}), ("telegram", {"enabled": True}), ("nope", {}), ("mcp", {"collections": [1]})])
def test_invalid_settings_are_rejected(client, sec, patch):
    assert client.put(f"/api/integrations/{sec}", json=patch).status_code == 400
    assert integrations.load(root(client)) == integrations.DEFAULTS


@pytest.mark.parametrize("url,private", [("http://127.0.0.1:8000/v1", True), ("http://192.168.0.2/v1", True), ("https://10.1.2.3", True), ("http://gpu:8000", True), ("http://llm.local", True), ("http://[::1]:1", True),
                                         ("https://api.openai.com/v1", False), ("http://8.8.8.8", False), ("http://192.168.0.2.evil.com", False), ("http://127.0.0.1@evil.com/", False), ("", False)])
def test_private_address_detection(url, private):
    assert integrations.is_private_url(url) is private


def test_external_ai_needs_explicit_permission_which_is_bound_to_the_address(client):
    base = {"enabled": True, "base_url": "https://api.example.com/v1", "model": "m"}
    r = client.put("/api/integrations/ai", json=base)
    assert r.status_code == 400 and "tashqi" in r.get_json()["error"]
    assert client.put("/api/integrations/ai", json={**base, "allow_external": True}).status_code == 200
    assert client.put("/api/integrations/ai", json={"base_url": "https://other.example.com/v1"}).status_code == 400
    with pytest.raises(ai.AIError):
        ai.chat({"base_url": "https://api.example.com/v1", "model": "m", "api_key": "", "allow_external": False}, [])


# ── AI ──
PAYLOAD = {"kind": "tests", "request": {"method": "POST", "url": "https://h/login?api_key=QUERYSECRET", "headers": {"Authorization": "Bearer HEADERSECRET1", "Accept": "json"}, "body": '{"password":"BODYSECRET","login":"ali"}'},
           "response": {"status": 200, "time_ms": 5, "headers": {"Set-Cookie": "sid=COOKIESECRET"}, "body": {"access_token": "RESPSECRET", "name": "Ali", "note": "env-secret-value ishlatildi"}}, "failed_tests": [{"name": "T", "error": "xato"}]}


def test_ai_writes_tests_and_no_secret_reaches_the_model(client, fake):
    ws = client.app.extensions["workspace"]
    ws.save_environment({"id": "e1", "name": "E", "values": [{"key": "k", "value": "env-secret-value", "type": "secret", "enabled": True}]})
    ai_on(client, fake)
    d = client.post("/api/ai/ask", json=PAYLOAD).get_json()
    assert d["code"].startswith("pm.test(") and "```" not in d["code"] and d["problem"] is None
    sent = json.dumps(fake.seen[-1]["body"], ensure_ascii=False)
    for s in ("QUERYSECRET", "HEADERSECRET1", "BODYSECRET", "COOKIESECRET", "RESPSECRET", "env-secret-value"):
        assert s not in sent, s
    assert "Ali" in sent and "Accept" in sent
    assert fake.seen[-1]["auth"] == "Bearer sk-local-key-1"


def test_ai_explains_strips_thinking_and_retries_without_unknown_field(client, fake):
    fake.reply, fake.reject_extra = "<think>o'ylayapman</think>\n**Sabab:** token eskirgan", True
    ai_on(client, fake)
    d = client.post("/api/ai/ask", json={**PAYLOAD, "kind": "explain"}).get_json()
    assert d == {"text": "**Sabab:** token eskirgan", "truncated": False}
    assert [("chat_template_kwargs" in s["body"]) for s in fake.seen] == [True, False]


@pytest.mark.parametrize("reply,word", [("pm.test('a', () => {", "sintaksis"), ("pm.test('a', () => pm.sendRequest('http://evil'))", "ruxsat etilmagan"), ("Bilmayman", "boshqa narsa")])
def test_unsafe_or_broken_generated_code_is_flagged(client, fake, reply, word):
    pytest.importorskip("quickjs")
    fake.reply = f"```js\n{reply}\n```"
    ai_on(client, fake)
    assert word in client.post("/api/ai/ask", json=PAYLOAD).get_json()["problem"]


def test_ai_models_test_and_clear_errors(client, fake):
    ai_on(client, fake)
    assert client.get("/api/ai/models").get_json()["models"] == ["a-model", "qwen"]
    assert client.post("/api/ai/test").get_json()["ok"]
    fake.reply = ""
    r = client.post("/api/ai/test")
    assert r.status_code == 502 and "bo'sh" in r.get_json()["error"]
    client.put("/api/integrations/ai", json={"base_url": "http://127.0.0.1:1/v1"})
    r = client.post("/api/ai/ask", json=PAYLOAD)
    assert r.status_code == 502 and "ulanib bo'lmadi" in r.get_json()["error"]


# ── yashirish ──
@pytest.mark.parametrize("src,leak", [("https://h/x?access_token=abc123&a=1", "abc123"), ("http://user:parol1@h/x", "parol1"), ("Authorization: Token abcdef", "abcdef"), ('{"password" : "p q"}', "p q"),
                                      ("x eyJhbGciOi.eyJzdWIiOjE.sig y", "eyJ"), ("Basic dXNlcjpwYXNz", "dXNl"), ("client_secret=zz11", "zz11"), ("Cookie: a=1; b=2", "b=2")])
def test_redaction_patterns(src, leak):
    assert leak not in redact.text(src)


def test_redaction_keeps_templates_and_ordinary_fields():
    assert redact.text("Authorization: Bearer {{token}}") == "Authorization: Bearer {{token}}"
    assert redact.value({"token_type": "bearer", "name": "Ali", "page": 2, "token": None}) == {"token_type": "bearer", "name": "Ali", "page": 2, "token": None}
    assert redact.headers({"X-Api-Key": "abc", "Accept": "*/*"}) == {"X-Api-Key": "***", "Accept": "*/*"}
    s = redact.clean(["a b/c+secret"])
    assert "secret" not in redact.text("q=a%20b%2Fc%2Bsecret", s) and redact.clean(["1", "{{x}}"]) == []


# ── Telegram ──
def mk(client, url, method="GET"):
    client.app.extensions["workspace"].save_collection({"info": {"_postman_id": "mon1", "name": "Col", "schema": "s"}, "item": [{"id": "r1", "name": "Ping", "request": {"method": method, "header": [], "url": {"raw": url}}}]})


def add(client, **kw):
    return client.post("/api/monitors", json={"name": "Sog'liq", "collection_id": "mon1", "cron": "* * * * *", **kw}).get_json()["id"]


def tg_on(client):
    assert client.put("/api/integrations/telegram", json={"bot_token": BOT, "chat_id": "77", "enabled": True}).status_code == 200


def run(client, mid):
    return client.post(f"/api/monitors/{mid}/run?wait=1").get_json()


def test_alert_is_sent_once_on_failure_and_once_on_recovery(client, fake, echo):
    tg_on(client)
    mk(client, "http://127.0.0.1:1/x?token=URLSECRET")
    mid = add(client, telegram=True)
    for _ in range(3):
        assert not run(client, mid)["ok"]
    assert len(fake.seen) == 1
    text = fake.seen[0]["body"]["text"]
    assert "Sog'liq" in text and "Ping" in text and "URLSECRET" not in text and fake.seen[0]["body"]["chat_id"] == "77"
    mk(client, echo + "/echo")
    assert run(client, mid)["ok"] and run(client, mid)["ok"]
    assert len(fake.seen) == 2 and "qayta ishlayapti" in fake.seen[1]["body"]["text"]


def test_failed_delivery_is_reported_without_token_and_retried(client, fake):
    tg_on(client)
    mk(client, "http://127.0.0.1:1/x")
    mid = add(client, telegram=True)
    fake.tg_ok = False
    last = run(client, mid)
    assert "/start" in last["telegram_error"] and BOT not in json.dumps(last)
    fake.tg_ok = True
    assert run(client, mid)["telegram_error"] is None
    assert [s["method"] for s in fake.seen] == ["sendMessage"] * 2


def test_no_message_unless_both_monitor_and_telegram_are_enabled(client, fake):
    mk(client, "http://127.0.0.1:1/x")
    run(client, add(client, telegram=True))                       # Telegram sozlanmagan
    tg_on(client)
    run(client, add(client))                                      # bu monitorda belgilanmagan (eski monitorlar ham shunday)
    assert fake.seen == []


def test_strict_monitor_treats_http_500_as_failure(client, fake, echo):
    tg_on(client)
    mk(client, echo + "/status/500")
    assert run(client, add(client))["ok"] is True                 # eski xatti-harakat: faqat test/tarmoq xatosi
    last = run(client, add(client, strict=True, telegram=True))
    assert not last["ok"] and last["failures"] == 1 and "HTTP 500" in fake.seen[0]["body"]["text"]


def test_telegram_chats_test_message_and_connection_error_hides_token(client, fake, monkeypatch):
    assert client.get("/api/telegram/chats").status_code == 400
    tg_on(client)
    assert client.get("/api/telegram/chats").get_json()["chats"] == [{"id": "77", "name": "Ali"}, {"id": "-100", "name": "Kanal"}]
    assert client.post("/api/telegram/test").status_code == 200
    monkeypatch.setattr(telegram, "API", "http://127.0.0.1:1")
    r = client.post("/api/telegram/test")
    assert r.status_code == 502 and BOT not in r.get_data(as_text=True)


# ── fon jarayoni ──
def test_only_one_process_runs_monitors_and_the_other_takes_over(client, echo):
    mk(client, echo + "/echo")
    mid = add(client)
    ws, sch = root(client), client.app.extensions["scheduler"]
    bg = monitor.Scheduler(monitor_daemon.build_context(ws), mode="background")
    t1, t2 = dt.datetime(2026, 3, 2, 10, 30), dt.datetime(2026, 3, 2, 10, 31)
    assert monitor.lease_holder(ws) is None
    assert bg.tick(t1) == [mid] and sch.tick(t1) == []
    assert monitor.lease_holder(ws)["mode"] == "background"
    while bg.busy:
        time.sleep(0.02)
    bg.lease.release()
    assert sch.tick(t2) == [mid] and bg.tick(t2) == []
    while sch.busy:
        time.sleep(0.02)
    sch.lease.release()


def test_same_minute_is_not_repeated_after_takeover(client, echo):
    mk(client, echo + "/echo")
    mid, sch = add(client), client.app.extensions["scheduler"]
    ran = dt.datetime(2026, 3, 2, 10, 30, 5)
    client.app.extensions["monitors"].set_last(mid, {"at": ran.timestamp(), "ok": True})
    assert sch.tick(ran) == []
    sch.lease.release()


def test_daemon_runs_due_monitor_without_the_app_and_follows_workspace_switch(client, echo):
    mk(client, echo + "/echo")
    mid = add(client)
    client.app.extensions["scheduler"].lease.release()
    reg, stop, log = client.app.extensions["registry"], threading.Event(), []
    t = threading.Thread(target=monitor_daemon.run, args=(reg.default_dir, stop, 0.05, log.append), daemon=True)
    t.start()

    def until(fn):
        end = time.monotonic() + 15
        while not fn():
            assert time.monotonic() < end, log
            time.sleep(0.05)
    until(lambda: (client.app.extensions["monitors"].get(mid)["last"] or {}).get("ok"))
    assert any(r["kind"] == "monitor" for r in client.app.extensions["runs"].list())
    wid = reg.create("Ikkinchi")
    reg.set_active(wid)
    until(lambda: any("topilmadi" in x for x in log))              # bo'sh papka: workspace hali yaratilmagan, jarayon tirik qoladi
    from apirunner.storage.workspace import Workspace
    Workspace(reg.active_dir())
    until(lambda: log[-1] == f"Kuzatilmoqda: {reg.active_dir()}")
    stop.set()
    t.join(10)
    assert not t.is_alive()


def test_monitor_runs_do_not_push_out_runner_history(client, monkeypatch):
    from apirunner.storage import runs as rs
    monkeypatch.setattr(rs, "RUN_KEEP", 3)
    store = client.app.extensions["runs"]
    keep, _ = store.create("c", "C", "runner", "", 1, {})
    for _ in range(10):
        store.create("c", "C", "monitor", "", 1, {})
    kinds = [r["kind"] for r in store.list()]
    assert kinds.count("monitor") == 3 and store.get(keep)


def test_launch_agent_install_status_uninstall(client, tmp_path, monkeypatch):
    calls = []

    class R:
        returncode, stderr, stdout = 0, "", ""
    monkeypatch.setattr(launch_agent, "supported", lambda: True)
    monkeypatch.setattr(launch_agent, "AGENTS_DIR", str(tmp_path / "LA"))
    monkeypatch.setattr(launch_agent, "LOG_FILE", str(tmp_path / "log" / "m.log"))
    monkeypatch.setattr(launch_agent, "_launchctl", lambda *a: calls.append(a[0]) or R())
    monkeypatch.setattr(launch_agent.time, "sleep", lambda s: None)
    assert client.get("/api/monitor-service").get_json()["installed"] is False
    d = client.put("/api/monitor-service", json={"enabled": True}).get_json()
    assert d["installed"] and d["current"] and calls == ["bootout", "bootstrap"]
    p = launch_agent.installed_plist()
    assert p["KeepAlive"] and p["RunAtLoad"] and p["ProgramArguments"][-3:-1] == ["monitor", "--workspace"]
    assert client.put("/api/monitor-service", json={"enabled": False}).get_json()["installed"] is False
    R.returncode, R.stderr = 5, "Input/output error"
    r = client.put("/api/monitor-service", json={"enabled": True})
    assert r.status_code == 400 and "Input/output" in r.get_json()["error"] and launch_agent.installed_plist() is None


def test_service_is_refused_outside_macos(client, monkeypatch):
    monkeypatch.setattr(launch_agent, "supported", lambda: False)
    assert client.put("/api/monitor-service", json={"enabled": True}).status_code == 400
