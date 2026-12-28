"""MCP server: protokol (ikki avlod), ruxsatlar, yozuvchi so'rov va boshqa serverga burish himoyasi, maxfiy qiymatlar."""
import json
import os
import subprocess
import sys

import pytest

from apirunner import integrations
from apirunner.mcp_server import Server
from apirunner.mcp_tools import TOOLS, Tools, is_test_host

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}}


def script(kind, src):
    return {"listen": kind, "script": {"exec": src.split("\n")}}


@pytest.fixture
def world(client, echo):
    ws = client.app.extensions["workspace"]
    rq = lambda i, n, m, u, **k: {"id": i, "name": n, "request": {"method": m, "header": k.pop("header", []), "url": {"raw": u}, **k.pop("req", {})}, **k}  # noqa: E731
    ws.save_collection({"info": {"_postman_id": "c1", "name": "Ochiq", "schema": "s"}, "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "COLLECTIONTOKEN"}]}, "item": [
        {"id": "f", "name": "Papka", "item": [rq("g", "Olish", "GET", "{{base}}/echo?id={{id}}", header=[{"key": "X-Api-Key", "value": "LITERALKEY1"}],
                                                 event=[script("test", "pm.test('ok', () => pm.response.to.have.status(200))\npm.environment.set('id', '999')")])]},
        rq("p", "Yozish", "POST", "{{base}}/echo", req={"body": {"mode": "raw", "raw": "{\"a\":1}"}}), rq("pp", "Prod yozish", "DELETE", "https://prod.example.uz/x"),
        rq("s", "Skriptli", "GET", "{{base}}/echo", event=[script("prerequest", "pm.sendRequest({url: pm.variables.get('base') + '/echo', method: 'POST'}, (e, r) => { pm.environment.set('seen', e ? String(e.message || e) : 'sent') })"),
                                                           script("test", "pm.test('bloklandi: ' + pm.environment.get('seen'), () => {})")])]})
    ws.save_collection({"info": {"_postman_id": "c2", "name": "Yopiq", "schema": "s"}, "item": [rq("z", "Z", "GET", echo + "/echo")]})
    ws.save_environment({"id": "e1", "name": "Dev", "values": [{"key": "base", "value": echo, "enabled": True}, {"key": "id", "value": "1", "enabled": True}, {"key": "pw", "value": "ENVSECRETVALUE", "type": "secret", "enabled": True}]})
    ws.update_meta(active_environment_id="e1")
    integrations.update(ws.root, "mcp", {"enabled": True, "collections": ["c1"]})
    srv = Server(Tools(ws.root))

    def call(name, **args):
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return t if r["isError"] else json.loads(t)
    call.ws, call.srv, call.echo = ws, srv, echo
    return call


def test_off_by_default_and_turning_off_takes_effect_immediately(world):
    assert world("list_collections")["collections"][0]["name"] == "Ochiq"
    integrations.update(world.ws.root, "mcp", {"enabled": False})
    assert all("o'chiq" in world(t, **a) for t, a in [("list_collections", {}), ("run_request", {"collection": "c1", "request": "g"}), ("recent_runs", {})])


def test_only_selected_collections_are_visible(world):
    assert [c["id"] for c in world("list_collections")["collections"]] == ["c1"]
    for t, a in [("list_requests", {}), ("run_request", {"request": "z"}), ("get_request", {"request": "z"})]:
        assert "ochilmagan" in world(t, collection="c2", **a)
    assert "Yopiq" not in world("list_variables")["collections"]


def test_list_and_get_hide_secrets(world):
    d = world("list_requests", collection="ochiq")
    assert {r["id"]: r["runnable"] for r in d["requests"]} == {"g": True, "p": False, "pp": False, "s": True}
    got = json.dumps([d, world("get_request", collection="c1", request="Olish"), world("list_variables")])
    assert "{{base}}/echo" in got and "pm.test" in got
    for s in ("COLLECTIONTOKEN", "LITERALKEY1", "ENVSECRETVALUE"):
        assert s not in got


def test_run_get_sends_real_auth_but_returns_masked_and_leaves_workspace_unchanged(world):
    before = world.ws.get_environment("e1")
    d = world("run_request", collection="c1", request="g", variables={"id": 42})
    assert d["status"] == 200 and d["tests"] == [{"name": "ok", "passed": True}]
    assert '"42"' in d["body"]
    assert "COLLECTIONTOKEN" not in json.dumps(d) and "LITERALKEY1" not in json.dumps(d) and "***" in d["body"]
    assert world.ws.get_environment("e1") == before
    runs = world("recent_runs")["runs"]
    assert runs[0]["kind"] == "mcp" and runs[0]["problems"] == []


def test_writes_are_blocked_until_allowed_and_only_for_test_hosts(world):
    assert "bloklandi" in world("run_request", collection="c1", request="p")
    integrations.update(world.ws.root, "mcp", {"allow_writes": True})
    assert world("run_request", collection="c1", request="p")["status"] == 200                     # 127.0.0.1 — test host
    assert "test/dev" in world("run_request", collection="c1", request="pp")


def test_script_cannot_write_behind_a_get(world):
    pytest.importorskip("quickjs")
    d = world("run_request", collection="c1", request="s")
    assert "sent" not in d["tests"][0]["name"] and "bloklandi" in d["tests"][0]["name"].lower().split(":", 1)[1]


def test_variables_cannot_redirect_the_request_to_another_server(world):
    assert "boshqa serverga" in world("run_request", collection="c1", request="g", variables={"base": "http://127.0.0.2:9"})
    assert "ishlatib bo'lmaydi" in world("run_request", collection="c1", request="g", variables={"id": "{{pw}}"})


def test_argument_validation(world):
    assert "kerak" in world("run_request", collection="c1")
    assert "Noma'lum parametr" in world("run_request", collection="c1", request="g", method="DELETE")
    assert "turi" in world("run_request", collection="c1", request="g", variables="x")


@pytest.mark.parametrize("host,ok", [("localhost", True), ("a.test", True), ("api.staging.x.uz", True), ("staging.x.uz", True), ("x.uz", False), ("evilstaging.x.uz", False), (None, False)])
def test_test_host_rule_matches_ui(host, ok):
    assert is_test_host(host, ["*.staging.x.uz"]) is ok


# ── protokol ──
def rpc(srv, method, params=None, **kw):
    return srv.handle({"jsonrpc": "2.0", "id": 7, "method": method, **({"params": params} if params is not None else {}), **kw})


def test_protocol_modern_and_legacy(world):
    s = world.srv
    d = rpc(s, "server/discover", META)["result"]
    assert d["supportedVersions"][0] == "2026-07-28" and d["resultType"] == "complete" and d["cacheScope"] == "private" and "ttlMs" in d
    assert rpc(s, "tools/list", META)["result"]["resultType"] == "complete"
    bad = rpc(s, "tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}})["error"]
    assert bad["code"] == -32022 and bad["data"]["requested"] == "1900-01-01"
    i = rpc(s, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}})["result"]
    assert i["protocolVersion"] == "2025-06-18" and i["serverInfo"]["name"] == "api-runner"
    assert rpc(s, "initialize", {"protocolVersion": "2099-01-01"})["result"]["protocolVersion"] == "2025-11-25"
    assert "resultType" not in rpc(s, "tools/list", {})["result"] and rpc(s, "ping", {})["result"] == {}
    assert rpc(s, "nope", {})["error"]["code"] == -32601 and rpc(s, "tools/call", {"name": "nope"})["error"]["code"] == -32602
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None and s.handle([])["error"]["code"] == -32600


def test_stdio_process_keeps_stdout_clean(world):
    lines = [b"{buzuq", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": META}).encode(),
             json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "run_request", "arguments": {"collection": "c1", "request": "g"}}}).encode()]
    r = subprocess.run([sys.executable, "-m", "apirunner", "mcp", "--workspace", world.ws.root], input=b"\n".join(lines) + b"\n", capture_output=True, timeout=60, cwd=ROOT)
    out = [json.loads(x) for x in r.stdout.splitlines()]
    assert r.returncode == 0 and out[0]["error"]["code"] == -32700
    assert [t["name"] for t in out[1]["result"]["tools"]] == [t["name"] for t in TOOLS]
    assert json.loads(out[2]["result"]["content"][0]["text"])["status"] == 200


def test_setup_snippet_contains_no_secret_and_points_to_this_app(client):
    d = client.get("/api/integrations").get_json()["mcp_setup"]
    srv = json.loads(d["json"])["mcpServers"]["api-runner"]
    assert srv["args"][:3] == ["-m", "apirunner", "mcp"] and d["command"].startswith("claude mcp add") and "test-token" not in json.dumps(d)
