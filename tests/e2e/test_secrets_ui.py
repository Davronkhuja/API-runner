"""Maxfiy qiymatlar: sozlamalardagi holat, Keychain qulflanganda ogohlantirish va qayta urinish."""
import pytest
from playwright.sync_api import expect

from apirunner.storage import vault as vt
from tests.e2e.conftest import eventually

T = lambda p, t: p.locator(f"[data-testid={t}]")  # noqa: E731


class Store:
    text, locked = None, False

    def read(self):
        if self.locked:
            raise vt.KeyUnavailable("qulflangan")
        return self.text

    def create(self, text):
        self.text = self.text or text


@pytest.fixture
def store():
    s = Store()
    vt.set_vault(vt.Vault(s))
    yield s
    vt.set_vault(None)


def test_status_and_unlock_flow(store, app, page, echo_server):
    app_ws = app.api("GET", "/api/secrets")
    assert app_ws["mode"] == "keychain"
    eid = app.api("POST", "/api/environments", {"name": "Dev", "values": [{"key": "tok", "value": "s3cr3t", "enabled": True, "type": "secret"}]})["id"]
    app.api("PUT", "/api/workspace/meta", {"active_environment_id": eid})
    cid = app.api("POST", "/api/collections", {"name": "Col"})["id"]
    col = app.api("GET", f"/api/collections/{cid}")
    col["item"] = [{"id": "r", "name": "Req", "request": {"method": "GET", "header": [{"key": "X-Tok", "value": "{{tok}}"}], "url": {"raw": echo_server + "/echo"}}, "response": []}]
    app.api("PUT", f"/api/collections/{cid}", col)
    # server qayta ishga tushdi, Keychain esa qulflangan
    store.locked = True
    v = vt.get_vault()
    v._key = None
    page.goto(app.url)
    expect(T(page, "secrets-locked")).to_contain_text("1 ta maxfiy qiymat ochilmadi")
    page.locator("[data-name=Req]").dblclick()
    T(page, "send").click()
    expect(T(page, "resp-status")).to_be_visible()
    assert "enc:v1" not in page.locator("[data-testid=response-panel], .resp, body").first.inner_text()      # shifrlangan matn serverga ketmadi
    T(page, "secrets-locked-retry").click()
    expect(page.get_by_text("Keychain ochilmadi")).to_be_visible()
    store.locked = False
    T(page, "secrets-locked-retry").click()
    expect(T(page, "secrets-locked")).to_have_count(0)
    T(page, "send").click()
    expect(page.locator("body")).to_contain_text("s3cr3t")
    T(page, "settings-btn").click()
    expect(T(page, "secrets-status")).to_contain_text("kaliti macOS Keychain'da")
    expect(T(page, "secrets-retry")).to_have_count(0)
    eventually(lambda: app.api("GET", "/api/secrets")["locked"] == 0)
