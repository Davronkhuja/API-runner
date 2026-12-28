"""v3.0.4 UI: «Bekor qilish», timeout sozlamasi, tarixda yashirilgan token, retry belgisi, Runner javobini talab bo'yicha yuklash."""
import json

from playwright.sync_api import expect

from tests.e2e.conftest import eventually

T = lambda p, t: p.locator(f"[data-testid={t}]")  # noqa: E731


def seed(app, items):
    cid = app.api("POST", "/api/collections", {"name": "Col"})["id"]
    col = app.api("GET", f"/api/collections/{cid}")
    col["item"] = [{"id": i, "name": n, "request": r, "response": []} for i, n, r in items]
    app.api("PUT", f"/api/collections/{cid}", col)
    return cid


def start(app, page):
    page.goto(app.url)
    page.wait_for_selector("[data-testid=app]")


def open_req(p, name):
    p.locator(f"[data-name='{name}']").first.dblclick()
    expect(T(p, "request-editor")).to_be_visible()


def test_cancel_button_stops_slow_request(app, page, echo_server):
    seed(app, [("s", "Sekin", {"method": "GET", "header": [], "url": {"raw": echo_server + "/slow?s=20"}})])
    start(app, page)
    open_req(page, "Sekin")
    T(page, "send").click()
    expect(T(page, "resp-loading")).to_be_visible()
    T(page, "send-cancel").click()
    expect(T(page, "resp-cancelled")).to_be_visible(timeout=4000)
    expect(T(page, "send")).to_be_enabled()
    expect(T(page, "send-cancel")).to_have_count(0)
    page.wait_for_timeout(300)
    assert app.api("GET", "/api/history?kind=request") == []                       # bekor qilingan so'rov tarixga tushmaydi


def test_fast_request_never_shows_cancel(app, page, echo_server):
    seed(app, [("s", "Tez", {"method": "GET", "header": [], "url": {"raw": echo_server + "/slow?s=0.2"}})])
    start(app, page)
    open_req(page, "Tez")
    T(page, "send").dblclick()                                                    # ikki marta bosish so'rovni bekor qilmaydi
    expect(T(page, "resp-status")).to_have_text("200")


def test_request_timeout_setting_is_saved_and_used(app, page, echo_server):
    cid = seed(app, [("s", "Sekin", {"method": "GET", "header": [], "url": {"raw": echo_server + "/slow?s=4"}})])
    start(app, page)
    open_req(page, "Sekin")
    page.click("[data-section=settings]")
    expect(T(page, "set-timeout")).to_have_attribute("placeholder", "30")
    T(page, "set-timeout").fill("1")
    T(page, "send").click()
    expect(T(page, "resp-body")).to_contain_text("timed out (1s)")
    page.keyboard.press("ControlOrMeta+s")
    eventually(lambda: app.collection(cid)["item"][0]["x-apirunner"]["settings"] == {"timeout": 1})


def test_history_hides_token_and_restores_it_from_saved_request(app, page, echo_server):
    seed(app, [("a", "Auth", {"method": "GET", "header": [{"key": "X-Api-Key", "value": "KEY-9"}], "url": {"raw": echo_server + "/echo"},
                              "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "TOK-9", "type": "string"}]}})])
    start(app, page)
    open_req(page, "Auth")
    T(page, "send").click()
    expect(T(page, "resp-status")).to_have_text("200")
    eventually(lambda: len(app.api("GET", "/api/history?kind=request")) == 1)
    text = json.dumps(app.api("GET", "/api/history?kind=request"))
    assert "TOK-9" not in text and "KEY-9" not in text
    page.evaluate("document.querySelector('[data-testid=sb-history]')?.click()")
    T(page, "history-row").first.click()
    eventually(lambda: T(page, "tab").count() == 2)
    T(page, "send").click()                                                        # tarixdan ochilgan nusxa asl token bilan ishlaydi
    expect(T(page, "resp-body")).to_contain_text("Bearer TOK-9")
    expect(T(page, "resp-body")).to_contain_text("KEY-9")


def test_runner_loads_saved_body_on_expand_and_shows_retry_option(app, page, echo_server):
    seed(app, [("a", "A", {"method": "GET", "header": [], "url": {"raw": echo_server + "/echo?mark=salom77"}})])
    start(app, page)
    page.locator("[data-name='Col']").click(button="right")
    page.click("[data-act=runner]")
    expect(T(page, "runner-retry-unsafe")).to_have_count(0)
    T(page, "runner-retry").fill("1")
    expect(T(page, "runner-retry-unsafe")).not_to_be_checked()                     # sukut: yozuvchi so'rovlar takrorlanmaydi
    T(page, "runner-run").click()
    expect(T(page, "runner-row")).to_have_count(1)
    T(page, "runner-row").first.click()
    expect(page.locator("[data-testid=runner-tab]")).to_contain_text("salom77")


def test_eventually_waits_for_a_field_that_is_not_there_yet():
    """Regressiya: saqlash so'rovi hali yetib bormagan bo'lsa, KeyError testni darrov yiqitmasligi kerak."""
    meta, calls = {}, []

    def ready():
        calls.append(1)
        if len(calls) == 3:
            meta["safety"] = True
        return meta["safety"]

    eventually(ready, timeout=2, interval=0.01)
    assert len(calls) == 3


def test_text_typed_while_safety_settings_are_saving_is_kept(app, page):
    """Regressiya: birinchi maydon saqlanayotganda ikkinchisiga yozilgan matn server javobi bilan o'chib ketmaydi."""
    page.goto(app.url)
    page.click("[data-testid=settings-btn]")
    held = []
    page.route("**/api/workspace/meta", lambda r: r.continue_() if held else held.append(r))      # faqat birinchisi ushlab turiladi
    hosts, prod = page.locator("[data-testid=safety-hosts]"), page.locator("[data-testid=safety-prod-hosts]")
    hosts.fill("*.corp.test")
    with page.expect_request("**/api/workspace/meta"):
        hosts.blur()
    prod.fill("api.company.example")                                  # javob hali kelmagan, `change` ham bo'lmagan
    with page.expect_response(lambda r: r.url.endswith("/api/workspace") and r.request.method == "GET"):
        held[0].continue_()
    expect(page.locator("[data-testid=safety-saved]")).to_contain_text("Saqlandi")
    expect(prod).to_have_value("api.company.example")
    with page.expect_response("**/api/workspace/meta"):                # route handler faqat Playwright kutayotganda ishlaydi
        prod.blur()
    eventually(lambda: app.api("GET", "/api/workspace")["meta"]["safety"]["prod_hosts"] == ["api.company.example"])
