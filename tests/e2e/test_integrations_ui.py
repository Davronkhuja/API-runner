"""AI va integratsiyalar UI: sukut bo'yicha o'chiq, sozlash oqimi, AI testlari o'zi ishga tushmaydi va saqlanmaydi, MCP va monitor maydonlari."""
import json
import subprocess

import pytest
from playwright.sync_api import expect

from apirunner import launch_agent, telegram
from tests.servers import IntegrationsFake

T = lambda p, t: p.locator(f"[data-testid={t}]")  # noqa: E731
BOT = "123456:" + "A" * 35


@pytest.fixture
def fake(monkeypatch):
    f = IntegrationsFake()
    monkeypatch.setattr(telegram, "API", f.url)
    yield f
    f.srv.shutdown()


@pytest.fixture
def ui(app, page, echo_server):
    cid = app.api("POST", "/api/collections", {"name": "Xizmat"})["id"]
    col = app.api("GET", f"/api/collections/{cid}")
    col["item"] = [{"id": "r1", "name": "Ping", "request": {"method": "GET", "header": [{"key": "X-Api-Key", "value": "juda-maxfiy-kalit"}], "url": {"raw": echo_server + "/echo"}}, "response": [],
                    "event": [{"listen": "test", "script": {"exec": ["pm.test('eski', () => {})"]}}]}]
    app.api("PUT", f"/api/collections/{cid}", col)
    page.goto(app.url)
    page.wait_for_selector("[data-testid=app]")
    page.cid = cid
    return page


def open_settings(p):
    T(p, "settings-btn").click()
    p.locator("[data-nav=s-integrations]").click()
    expect(T(p, "ai-url")).to_be_visible()


def fill(p, tid, v):
    T(p, tid).fill(v)
    T(p, tid).blur()


def send(p):
    p.locator("[data-name=Ping]").first.dblclick()
    T(p, "send").click()
    expect(T(p, "resp-status")).to_have_text("200")


def test_everything_is_off_by_default_and_ai_button_is_hidden(ui):
    send(ui)
    expect(T(ui, "ai-open")).to_have_count(0)
    open_settings(ui)
    for t in ("ai-enabled", "mcp-enabled", "mcp-writes", "tg-enabled", "mcp-col"):
        expect(T(ui, t)).not_to_be_checked()
    T(ui, "ai-enabled").click()                                                    # manzilsiz yoqib bo'lmaydi: belgi qaytadi, sabab ko'rinadi
    expect(T(ui, "ai-err")).to_contain_text("manzil")
    expect(T(ui, "ai-enabled")).not_to_be_checked()


def test_ai_setup_then_tests_are_appended_but_not_run_or_saved(ui, fake, app):
    open_settings(ui)
    fill(ui, "ai-url", fake.url + "/v1")
    expect(T(ui, "ai-ok")).to_contain_text("Saqlandi")
    T(ui, "ai-models-get").click()
    expect(T(ui, "ai-ok")).to_contain_text("2 ta model")
    fill(ui, "ai-model", "qwen")
    fill(ui, "ai-key", "kalit-1")
    expect(T(ui, "ai-key-clear")).to_be_visible()
    expect(T(ui, "ai-key")).to_have_value("")                                       # kalit ekranda qolmaydi
    T(ui, "ai-test").click()
    expect(T(ui, "ai-ok")).to_contain_text("Model javob berdi")
    T(ui, "ai-enabled").click()
    expect(T(ui, "ai-enabled")).to_be_checked()

    send(ui)
    T(ui, "ai-open").click()                                                       # 200 javob: darhol test yozish
    expect(T(ui, "ai-code")).to_contain_text("Status 200")
    sent = json.dumps(fake.seen[-1]["body"], ensure_ascii=False)
    assert "juda-maxfiy-kalit" not in sent and fake.seen[-1]["auth"] == "Bearer kalit-1"
    before = app.collection(ui.cid)
    T(ui, "ai-insert").click()
    expect(T(ui, "ai-dialog")).to_have_count(0)
    editor = ui.locator(".cm-content", has_text="Status 200")
    expect(editor).to_contain_text("eski")                                         # eski test joyida
    assert app.collection(ui.cid)["item"][0]["event"] == before["item"][0]["event"]   # foydalanuvchi saqlamaguncha collection o'zgarmaydi


def test_ai_broken_code_cannot_be_inserted_and_text_is_escaped(ui, fake, app):
    app.api("PUT", "/api/integrations/ai", {"enabled": True, "base_url": fake.url + "/v1", "model": "qwen"})
    ui.reload()
    fake.reply = "```javascript\npm.test('x', () => {\n```"
    send(ui)
    T(ui, "ai-open").click()
    expect(T(ui, "ai-problem")).to_be_visible()
    expect(T(ui, "ai-insert")).to_be_disabled()
    fake.reply = "**Sabab:** token <img src=x onerror=\"window.__xss=1\"> eskirgan"
    T(ui, "ai-kind-explain").click()
    expect(T(ui, "ai-text").locator("strong")).to_have_text("Sabab:")
    expect(T(ui, "ai-text").locator("img")).to_have_count(0)
    assert ui.evaluate("window.__xss") is None


def test_ai_external_address_needs_explicit_permission(ui):
    open_settings(ui)
    fill(ui, "ai-url", "https://api.example.com/v1")
    expect(T(ui, "ai-external")).not_to_be_checked()
    fill(ui, "ai-model", "m")
    expect(T(ui, "ai-ok")).to_contain_text("Saqlandi")
    T(ui, "ai-enabled").click()
    expect(T(ui, "ai-err")).to_contain_text("tashqi server")
    expect(T(ui, "ai-enabled")).not_to_be_checked()


def test_mcp_exposes_only_chosen_collections(ui, app):
    open_settings(ui)
    T(ui, "mcp-enabled").click()
    expect(T(ui, "mcp-none")).to_be_visible()
    expect(T(ui, "mcp-cmd")).to_contain_text("claude mcp add")
    T(ui, "mcp-col").first.click()
    expect(T(ui, "mcp-none")).to_have_count(0)
    assert app.api("GET", "/api/integrations")["mcp"]["collections"] == [ui.cid]


def test_telegram_setup_and_monitor_alert(ui, fake, app):
    T(ui, "monitor-open").click()
    T(ui, "mon-new").click()
    expect(T(ui, "mon-telegram")).to_be_disabled()
    expect(T(ui, "mon-strict")).to_be_checked()
    T(ui, "mon-telegram-setup").click()                                            # to'g'ri Sozlamalar bo'limiga olib boradi
    expect(T(ui, "tg-token")).to_be_in_viewport()
    fill(ui, "tg-token", BOT)
    T(ui, "tg-find").click()
    T(ui, "tg-pick").first.click()
    expect(T(ui, "tg-chat")).to_have_value("77")
    T(ui, "tg-test").click()
    expect(T(ui, "tg-ok")).to_contain_text("yuborildi")
    T(ui, "tg-enabled").click()
    expect(T(ui, "tg-enabled")).to_be_checked()
    col = app.collection(ui.cid)
    col["item"][0]["request"]["url"]["raw"] = "http://127.0.0.1:1/x"
    app.api("PUT", f"/api/collections/{ui.cid}", col)
    fake.tg_ok = False
    T(ui, "monitor-open").click()
    T(ui, "mon-new").click()
    expect(T(ui, "mon-telegram")).to_be_checked()
    T(ui, "mon-name").fill("Buzilgan")
    T(ui, "mon-save").click()
    T(ui, "mon-run").click()
    expect(T(ui, "mon-tg-error")).to_contain_text("/start yuboring", timeout=15000)         # yuborilmagan xabar jim yo'qolmaydi


def test_background_service_is_explained_where_unsupported(app, ui, monkeypatch):
    monkeypatch.setattr(launch_agent, "supported", lambda: False)                  # natija test yurgan tizimga bog'liq bo'lmasin
    open_settings(ui)
    expect(T(ui, "svc-enabled")).to_be_disabled()
    expect(T(ui, "svc-unsupported")).to_contain_text("macOS")


def test_background_service_can_be_switched_where_supported(app, ui, monkeypatch, tmp_path):
    monkeypatch.setattr(launch_agent, "supported", lambda: True)
    monkeypatch.setattr(launch_agent, "AGENTS_DIR", str(tmp_path / "agents"))       # haqiqiy LaunchAgents'ga tegilmaydi
    monkeypatch.setattr(launch_agent, "LOG_FILE", str(tmp_path / "logs" / "monitor.log"))
    monkeypatch.setattr(launch_agent, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 0, "", ""))
    open_settings(ui)
    expect(T(ui, "svc-unsupported")).to_have_count(0)
    T(ui, "svc-enabled").click()
    expect(T(ui, "svc")).to_contain_text("Fon xizmati yoqildi")
    assert (tmp_path / "agents" / "uz.apirunner.monitor.plist").exists()
    T(ui, "svc-enabled").click()
    expect(T(ui, "svc")).to_contain_text("Fon xizmati o'chirildi")
    assert not (tmp_path / "agents" / "uz.apirunner.monitor.plist").exists()
