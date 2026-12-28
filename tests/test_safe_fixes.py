"""v3.0.4: takroriy parametrlar, GET body, timeout/bekor qilish, retry qoidasi, ulanishni qayta ishlatish, tarixda yashirish, ruxsatlar, run hajm chegaralari."""
import json
import os
import socket
import stat
import threading
import time

import pytest

from apirunner.core import run_engine
from apirunner.core.engine import CancelToken, ExecContext, TransportPool, execute
from apirunner.storage import db as dbmod
from apirunner.storage.backup import create_backup
from apirunner.storage.db import StateDB
from apirunner.storage.redact import MASK, redact_history
from apirunner.storage.runs import RunStore


def rows(*pairs):
    return [{"name": k, "value": v} for k, v in pairs]


# ── takroriy parametrlar ──
def test_repeated_query_params_are_all_sent_in_order(echo):
    r = execute({"method": "GET", "url": echo + "/echo", "params": rows(("id", "1"), ("tag", "a"), ("id", "{{x}}"))}, ExecContext(variables={"x": "2"}))
    assert r["response"]["args"] == {"id": ["1", "2"], "tag": ["a"]}
    assert r["url"].endswith("?id=1&tag=a&id=2")


def test_params_table_still_replaces_same_name_in_url(echo):
    r = execute({"method": "GET", "url": echo + "/echo?id=0&keep=1", "params": rows(("id", "1"), ("id", "2"))})
    assert r["response"]["args"] == {"id": ["1", "2"], "keep": ["1"]}


def test_repeated_params_with_query_auth(echo):
    r = execute({"method": "GET", "url": echo + "/echo", "params": rows(("id", "1"), ("id", "2"), ("k", "old")), "auth_config": {"type": "apikey", "in": "query", "key": "k", "value": "V"}})
    assert r["response"]["args"] == {"id": ["1", "2"], "k": ["V"]}


# ── GET body ──
@pytest.mark.parametrize("method", ["GET", "DELETE", "POST"])
def test_body_is_sent_with_any_method(echo, method):
    r = execute({"method": method, "url": echo + "/echo", "body": '{"query":{"match_all":{}}}', "body_type": "json"})
    assert r["response"]["json"] == {"query": {"match_all": {}}} and r["response"]["method"] == method


def test_get_without_body_sends_none(echo):
    r = execute({"method": "GET", "url": echo + "/echo", "body": "", "body_type": "json"})
    assert r["response"]["data"] == "" and "Content-Type" not in r["response"]["headers"]


# ── timeout ──
def test_timeout_setting_and_zero_means_unlimited(client, echo):
    slow = {"method": "GET", "url": echo + "/slow?s=0.6"}
    assert "timed out (0.2s)" in client.post("/run_one", json={**slow, "timeout": 0.2}).get_json()["response"]
    assert client.post("/run_one", json={**slow, "timeout": 0}).get_json()["status"] == 200


# ── bekor qilish ──
def test_cancel_stops_waiting_request_at_once(client, echo):
    out = {}

    def send():
        c = client.application.test_client()
        t = time.monotonic()
        out["r"] = c.post("/run_one", json={"method": "GET", "url": echo + "/slow?s=8", "request_id": "abc", "ref": "c:i"}, headers={"X-Session-Token": "test-token"}).get_json()
        out["t"] = time.monotonic() - t
    th = threading.Thread(target=send)
    th.start()
    time.sleep(0.5)
    assert client.post("/run_one/cancel", json={"request_id": "abc"}).get_json() == {"ok": True}
    th.join(5)
    assert out["r"]["cancelled"] is True and out["r"]["status"] == "ERR" and out["t"] < 3
    assert client.get("/api/last-results?refs=c:i").get_json()["results"] == {}                   # bekor qilingan so'rov "oxirgi natija" emas
    assert client.post("/run_one/cancel", json={"request_id": "abc"}).status_code == 404


def test_cancelled_request_is_not_sent_or_retried(echo):
    token = CancelToken()
    token.cancel()
    r = execute({"method": "GET", "url": echo + "/status/500?key=cancel"}, ExecContext(cancel=token, retry_count=3))
    assert r["error_code"] == "cancelled"
    assert execute({"method": "GET", "url": echo + "/hits/cancel"})["response"] == {"n": 0}


# ── retry ──
@pytest.mark.parametrize("method,code,unsafe,sent", [
    ("GET", 500, False, 3), ("GET", 429, False, 3), ("GET", 404, False, 1), ("GET", 304, False, 1),
    ("POST", 500, False, 1), ("POST", 400, False, 1), ("DELETE", 503, False, 1), ("POST", 503, True, 3), ("POST", 400, True, 1),
])
def test_retry_only_transient_errors_and_safe_methods(echo, method, code, unsafe, sent):
    key = f"{method}{code}{unsafe}"
    r = execute({"method": method, "url": f"{echo}/status/{code}?key={key}"}, ExecContext(retry_count=2, retry_pause=0, retry_unsafe=unsafe))
    assert r["status"] == code and r["retries"] == sent - 1
    assert execute({"method": "GET", "url": f"{echo}/hits/{key}"})["response"]["n"] == sent


def test_network_error_retries_get_but_not_post():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{s.getsockname()[1]}/"
    assert execute({"method": "GET", "url": url}, ExecContext(retry_count=2, retry_pause=0))["retries"] == 2
    assert execute({"method": "POST", "url": url}, ExecContext(retry_count=2, retry_pause=0))["retries"] == 0
    assert execute({"method": "GET", "url": "notaurl"}, ExecContext(retry_count=2, retry_pause=0))["retries"] == 0       # URL xatosi: takrorlash befoyda


# ── ulanishni qayta ishlatish ──
class KeepAlive:
    """Ulanishlarni sanaydigan HTTP/1.1 server. `close_after` — shuncha javobdan keyin ulanish (ogohlantirmasdan) yopiladi."""

    def __init__(self, close_after=10 ** 6):
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.url, self.close_after = f"http://127.0.0.1:{self.sock.getsockname()[1]}", close_after
        self.conns, self.methods = 0, []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.conns += 1
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        with c:
            for i in range(self.close_after + 1):
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = c.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                self.methods.append(data.split(b" ", 1)[0].decode())
                if i == self.close_after:
                    return                              # so'rov keldi, javobsiz yopildi (keep-alive poygasi)
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")


def test_pool_reuses_connection_for_reads_only():
    srv, pool = KeepAlive(), TransportPool()
    for _ in range(4):
        assert execute({"method": "GET", "url": srv.url}, ExecContext(pool=pool))["status"] == 200
    assert srv.conns == 1
    for _ in range(2):
        assert execute({"method": "POST", "url": srv.url}, ExecContext(pool=pool))["status"] == 200
    assert srv.conns == 3                                # yozuvchi so'rov har safar yangi ulanishda
    pool.close()


def test_pool_recovers_when_server_drops_idle_connection():
    srv, pool = KeepAlive(close_after=1), TransportPool()
    for _ in range(3):
        assert execute({"method": "GET", "url": srv.url}, ExecContext(pool=pool))["status"] == 200
    pool.close()


# ── tarixda yashirish ──
def test_history_masks_secrets_but_keeps_variables(client):
    p = {"method": "GET", "url": "https://u:pw@x.test/a?access_token=T1&page=2", "authorization": "Bearer eyJsecret",
         "headers": rows(("X-Api-Key", "K1"), ("Accept", "*/*"), ("Cookie", "sid=1"), ("X-Token", "{{tok}}")), "params": rows(("api_key", "K2"), ("page", "1"), ("tokenized", "")),
         "auth_config": {"type": "digest", "username": "ali", "password": "P1"}, "status": 200}
    client.post("/api/history", json={"kind": "request", "payload": p})
    got = client.get("/api/history?kind=request").get_json()[0]["payload"]
    assert got["authorization"] == "Bearer " + MASK and got["auth_config"] == {"type": "digest", "username": "ali", "password": MASK} and got["redacted"] is True
    assert got["url"] == f"https://u:{MASK}@x.test/a?access_token={MASK}&page=2"
    assert [h["value"] for h in got["headers"]] == [MASK, "*/*", MASK, "{{tok}}"] and [x["value"] for x in got["params"]] == [MASK, "1", ""]
    raw = b"".join(open(os.path.join(client.application.extensions["workspace"].root, f), "rb").read() for f in ("state.db", "state.db-wal") if os.path.exists(os.path.join(client.application.extensions["workspace"].root, f)))
    assert not [s for s in (b"eyJsecret", b"K1", b"K2", b"T1", b"P1") if b'"' + s in raw or b"=" + s in raw]


@pytest.mark.parametrize("auth", ["Bearer {{token}}", "{{auth}}", "", None])
def test_history_without_literal_secret_is_unchanged(auth):
    p = {"method": "GET", "url": "https://x.test/a?token={{t}}", "authorization": auth, "headers": rows(("Accept", "*/*"))}
    assert redact_history("request", p) == p


def test_url_history_drops_secret_params():
    assert redact_history("url", {"method": "GET", "url": "https://x.test/a?token=T&page=2&api_key=K#f"})["url"] == "https://x.test/a?page=2#f"
    assert redact_history("url", {"method": "GET", "url": "https://x.test/a?token={{t}}&page=2"})["url"] == "https://x.test/a?token={{t}}&page=2"


def test_localstorage_import_stays_deduplicated(tmp_path):
    db = StateDB(str(tmp_path / "state.db"))
    p = {"url": "https://x.test", "authorization": "Bearer T"}
    assert db.add_history("request", p, source="localstorage", dedupe=True) and not db.add_history("request", p, source="localstorage", dedupe=True)


# ── ruxsatlar ──
posix = pytest.mark.skipif(os.name != "posix", reason="POSIX ruxsatlari")
mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)  # noqa: E731


@posix
def test_state_db_and_backups_are_private(tmp_path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    path = str(ws / "state.db")
    old = os.umask(0o022)
    try:
        dbmod.connect(path).execute("CREATE TABLE t(x)")            # eski versiya yaratgan 0644 baza
        assert mode(path) == 0o644
        db = StateDB(path)
        db.add_history("url", {"url": "https://x.test"})
        assert mode(path) == 0o600 and all(mode(path + s) == 0o600 for s in ("-wal", "-shm") if os.path.exists(path + s))
        b = create_backup(str(ws), "", "9.9.9", str(tmp_path / "backups"))
    finally:
        os.umask(old)
    assert mode(tmp_path / "backups") == 0o700 and mode(b) == 0o700 and mode(os.path.join(b, "workspace", "state.db")) == 0o600
    assert StateDB(os.path.join(b, "workspace", "state.db")).count_history() == 1


# ── run hajm chegaralari ──
def res(i, body):
    return {"iter": i, "seq": 1, "name": "r", "status": 200, "body": body}


def test_run_bodies_are_capped_and_oldest_pruned(tmp_path, monkeypatch):
    monkeypatch.setattr("apirunner.storage.runs.RUN_BODY_BUDGET", 2500)
    monkeypatch.setattr("apirunner.storage.runs.RUNS_BODY_BUDGET", 5000)
    st = RunStore(StateDB(str(tmp_path / "state.db")))
    ids = []
    for _ in range(3):
        rid, _n = st.create("c", "", "runner", "", 1, {})
        ids.append(rid)
        for i in range(3):
            assert st.result(st.add_result(rid, res(i, "x" * 1000)))["iter"] == i
        st.finish(rid, "done", {})
    bodies = {r: [bool(x["body"]) for x in st.get(r, with_body=True)["results"]] for r in ids}
    assert bodies == {ids[0]: [False] * 3, ids[1]: [True, True, False], ids[2]: [True, True, False]}
    assert all(len(st.get(r)["results"]) == 3 and st.get(r)["results"][0]["status"] == "200" for r in ids)          # natijalarning o'zi yo'qolmaydi


def test_old_database_gets_body_bytes_column_without_data_loss(tmp_path):
    path = str(tmp_path / "state.db")
    st = RunStore(StateDB(path))
    rid, _ = st.create("c", "", "runner", "", 1, {})
    st.add_result(rid, res(1, "salom"))
    c = dbmod.connect(path)
    c.execute("ALTER TABLE runs DROP COLUMN body_bytes")            # v3.0.3 sxemasi
    c.commit()
    c.close()
    st = RunStore(StateDB(path))
    new, _ = st.create("c", "", "runner", "", 1, {})
    st.finish(new, "done", {})
    assert st.get(rid, with_body=True)["results"][0]["body"] == "salom"


class _Services:
    ws = None


def make_run():
    return run_engine.Run(1, 1, {"items": []}, _Services(), None, None)


def test_run_events_release_response_bodies(monkeypatch):
    monkeypatch.setattr(run_engine, "EVENT_BUDGET", 250)
    run = make_run()
    for i in range(5):
        run.emit("step", {"i": i, "response": "x" * 100})
    assert [e["data"].get("response_dropped", False) for e in run.events] == [True, True, True, False, False]
    run.emit("done", {})
    seen = [d for _k, d in run.stream()]
    assert [d["i"] for d in seen[:-1]] == list(range(5)) and seen[4]["response"] == "x" * 100                      # oqim hamma qadamni oladi
    assert run._held == 0 and not any(e["data"].get("response") for e in run.events)                               # tugagach xotira bo'shaydi


def test_runner_event_has_result_id_and_no_body_when_saved(client, echo):
    plan = {"scope": "c", "items": [{"id": "a", "name": "A", "method": "GET", "spec": {"method": "GET", "url": echo + "/echo"}}], "rows": [{}], "settings": {"include_response": False, "save_responses": True}}
    rid = client.post("/api/runs", json=plan).get_json()["id"]
    text = client.get(f"/api/runs/{rid}/stream").get_data(as_text=True)
    step = json.loads(text.split("event: step\ndata: ")[1].split("\n")[0])
    assert "response" not in step
    assert '"method": "GET"' in client.get(f"/api/runs/results/{step['result_id']}").get_json()["body"]


# ── test himoyasi ──
def test_external_network_is_blocked_in_tests():
    assert execute({"method": "GET", "url": "https://example.com/"})["status"] == "ERROR"
    with pytest.raises(OSError):
        socket.create_connection(("93.184.216.34", 80), timeout=1)
