"""Qo'lda yozilgan Authorization header: Auth'ga ko'chirish, tayyor tokenni joylashtirish, konfliktda bitta header."""
import base64
import json

import pytest
from playwright.sync_api import expect

T = lambda p, t: p.locator(f"[data-testid={t}]")  # noqa: E731
B64 = base64.b64encode(b"sys_user:p@ss:1").decode()


@pytest.fixture
def ui(app, page):
    page.goto(app.url)
    page.wait_for_selector("[data-testid=app]")
    return page


def new_req_with_header(p, url, value):
    T(p, "new-tab").click()
    p.fill("[data-testid=url]", url)
    p.click("[data-section=headers]")
    p.locator("[data-testid=headers-table] [data-cell='0:0']").fill("Authorization")
    p.locator("[data-testid=headers-table] [data-cell='0:1']").fill(value)


def sent_spec(p):
    with p.expect_request(lambda r: r.url.endswith("/run_one")) as req, p.expect_response(lambda r: r.url.endswith("/run_one")) as resp:
        T(p, "send").click()
    return json.loads(req.value.post_data), resp.value.json()


def test_basic_header_moves_to_auth(ui, echo):
    new_req_with_header(ui, echo + "/echo", "Basic " + B64)
    expect(T(ui, "headers-auth-hint")).to_be_visible()
    ui.click("[data-section=auth]")
    expect(T(ui, "auth-header-hint")).to_contain_text("Basic")
    T(ui, "auth-header-move").click()
    expect(ui.locator("[data-testid=auth-type]")).to_have_value("basic")
    expect(T(ui, "auth-user")).to_have_value("sys_user")
    expect(T(ui, "auth-pass")).to_have_value("p@ss:1")
    expect(T(ui, "auth-header-hint")).to_have_count(0)
    ui.click("[data-section=headers]")
    expect(ui.locator("[data-testid=headers-table] [data-cell='0:0']")).to_have_value("")     # header qatori olib tashlandi
    spec, res = sent_spec(ui)
    assert spec["authorization"] == "Basic " + B64
    assert not any(h["name"].lower() == "authorization" for h in spec["headers"])
    assert res["response"]["headers"]["Authorization"] == "Basic " + B64


def test_bearer_header_moves_to_auth(ui, echo):
    new_req_with_header(ui, echo + "/echo", "Bearer {{token}}")
    ui.click("[data-section=auth]")
    T(ui, "auth-header-move").click()
    expect(ui.locator("[data-testid=auth-type]")).to_have_value("bearer")
    expect(T(ui, "auth-token")).to_have_value("{{token}}")


def test_manual_header_wins_and_is_sent_once(ui, echo):
    new_req_with_header(ui, echo + "/echo", "Digest username=x")       # tanilmagan sxema: ko'chirish taklif qilinmaydi
    ui.click("[data-section=auth]")
    ui.select_option("[data-testid=auth-type]", "bearer")
    T(ui, "auth-token").fill("FROM_AUTH")
    expect(T(ui, "auth-header-hint")).to_contain_text("e'tiborsiz")
    expect(T(ui, "auth-header-move")).to_have_count(0)
    spec, res = sent_spec(ui)
    assert spec["authorization"] == ""                                   # Auth yuborilmaydi, qo'lda yozilgani ustun
    assert res["response"]["headers"]["Authorization"] == "Digest username=x"


def test_paste_basic_token_splits_into_fields(ui):
    T(ui, "new-tab").click()
    ui.fill("[data-testid=url]", "http://x")
    ui.click("[data-section=auth]")
    ui.select_option("[data-testid=auth-type]", "basic")
    T(ui, "auth-paste-open").click()
    T(ui, "auth-paste-input").fill("nonsense")
    T(ui, "auth-paste-apply").click()
    expect(T(ui, "auth-paste-err")).to_be_visible()
    T(ui, "auth-paste-input").fill("Basic " + B64)
    T(ui, "auth-paste-apply").click()
    expect(T(ui, "auth-user")).to_have_value("sys_user")
    expect(T(ui, "auth-pass")).to_have_value("p@ss:1")
    expect(T(ui, "auth-paste")).to_have_count(0)
