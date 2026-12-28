"""Qo'lda yozilgan Authorization header: ikki marta yuborilmasligi va importda Auth'ga ko'chishi."""
import base64
import json

from apirunner.core.engine import ExecContext, _build_kwargs
from apirunner.importers.common import lift_auth_headers
from apirunner.importers.registry import parse_source

B64 = base64.b64encode(b"sys_user:p@ss:1").decode()


def _auth_headers(kw):
    return [(k, v) for k, v in kw["headers"].items() if k.lower() == "authorization"]


def test_manual_header_overrides_auth_case_insensitive():
    spec = {"method": "GET", "url": "http://x/", "authorization": "Bearer FROM_AUTH",
            "headers": [{"name": "authorization", "value": "Basic " + B64}]}
    _, _, kw = _build_kwargs(spec, ExecContext(), [])
    assert _auth_headers(kw) == [("authorization", "Basic " + B64)]       # bitta, qo'lda yozilgani


def test_auth_used_when_no_manual_header():
    _, _, kw = _build_kwargs({"method": "GET", "url": "http://x/", "authorization": "Bearer T", "headers": [{"name": "Accept", "value": "*/*"}]}, ExecContext(), [])
    assert _auth_headers(kw) == [("Authorization", "Bearer T")]


def _col(headers, auth=None):
    req = {"method": "GET", "url": {"raw": "http://x/"}, "header": headers}
    if auth is not None:
        req["auth"] = auth
    return {"info": {"name": "c"}, "item": [{"name": "f", "item": [{"name": "r", "request": req}]}]}


def test_lift_basic_and_bearer():
    c = _col([{"key": "Accept", "value": "*/*"}, {"key": "Authorization", "value": "Basic " + B64}])
    assert lift_auth_headers(c) == 1
    req = c["item"][0]["item"][0]["request"]
    assert req["auth"]["type"] == "basic"
    assert {x["key"]: x["value"] for x in req["auth"]["basic"]} == {"username": "sys_user", "password": "p@ss:1"}
    assert [h["key"] for h in req["header"]] == ["Accept"]
    c2 = _col([{"key": "authorization", "value": "Bearer {{token}}"}])
    assert lift_auth_headers(c2) == 1
    assert c2["item"][0]["item"][0]["request"]["auth"]["bearer"][0]["value"] == "{{token}}"


def test_lift_skips_when_not_safe():
    for headers, auth in [
        ([{"key": "Authorization", "value": "Basic " + B64, "disabled": True}], None),          # o'chirilgan
        ([{"key": "Authorization", "value": "Digest username=x"}], None),                         # tanilmagan sxema
        ([{"key": "Authorization", "value": "Basic bm9jb2xvbg=="}], None),                        # ":" yo'q
        ([{"key": "Authorization", "value": "Basic {{creds}}"}], None),                           # o'zgaruvchi
        ([{"key": "Authorization", "value": "Basic " + B64}], {"type": "noauth"}),                # o'z auth'i bor
    ]:
        c = _col(headers, auth)
        assert lift_auth_headers(c) == 0
        assert c["item"][0]["item"][0]["request"]["header"] == headers


def test_import_curl_and_postman_lift():
    p = parse_source("curl -H 'Authorization: Basic " + B64 + "' https://api.example.test/v1/x")
    req = p["collections"][0]["item"][0]["request"]
    assert req["auth"]["type"] == "basic" and not any(h["key"].lower() == "authorization" for h in req["header"])
    assert any("Authorization" in w for w in p["warnings"])
    doc = {"info": {"name": "pm", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
           "item": [{"name": "r", "request": {"method": "GET", "url": "https://api.example.test/", "header": [{"key": "Authorization", "value": "Bearer abc"}]}}]}
    p2 = parse_source(json.dumps(doc))
    r2 = p2["collections"][0]["item"][0]["request"]
    assert r2["auth"] == {"type": "bearer", "bearer": [{"key": "token", "value": "abc", "type": "string"}]}
