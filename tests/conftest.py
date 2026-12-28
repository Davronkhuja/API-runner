"""Umumiy fixture'lar: lokal echo server va izolyatsiyalangan api_runner."""
import os
import sys

os.environ["APIRUNNER_TESTING"] = "1"      # create_app() faqat aniq (tmp) yo'llar bilan ishlaydi
import ipaddress
import socket
import threading

import pytest
from flask import Flask, Response, jsonify, request
from werkzeug.serving import make_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from apirunner.app import create_app  # noqa: E402

# ── testlarda tashqi tarmoq yo'q ──
# Testlar (va ular ichidagi server) faqat shu kompyuterga ulanadi: haqiqiy serverga tasodifan so'rov ketmasin, natija internetga bog'liq bo'lmasin.
for _k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(_k, None)
_real_getaddrinfo, _real_connect, _real_connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex


def _is_local(host):
    host = host.decode() if isinstance(host, bytes) else host
    if host in (None, "", "localhost", socket.gethostname()):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
        return ip.is_loopback or ip.is_unspecified
    except ValueError:
        return False


def _guard_getaddrinfo(host, *a, **kw):
    if not _is_local(host):
        raise socket.gaierror(socket.EAI_NONAME, f"testlarda tashqi tarmoq bloklangan: {host}")
    return _real_getaddrinfo(host, *a, **kw)


def _guarded(real):
    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_local(address[0]):
            raise ConnectionRefusedError(f"testlarda tashqi tarmoq bloklangan: {address[0]}")
        return real(self, address)
    return connect


socket.getaddrinfo = _guard_getaddrinfo
socket.socket.connect = _guarded(_real_connect)
socket.socket.connect_ex = _guarded(_real_connect_ex)

TOKEN = "test-token"


def _build_echo_app():
    app = Flask("echo")
    state = {"flaky": 0}

    @app.route("/echo", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def echo():
        return jsonify({
            "method": request.method,
            "args": request.args.to_dict(flat=False),
            "headers": {k: v for k, v in request.headers.items()},
            "json": request.get_json(silent=True),
            "data": request.get_data(as_text=True),
            "form": request.form.to_dict(flat=False),
            "files": {k: {"filename": f.filename, "content": f.read().decode("utf-8", "replace")}
                      for k, f in request.files.items()},
            "files_all": {k: [f.filename for f in request.files.getlist(k)] for k in request.files},
            "files_ct": {k: request.files.getlist(k)[0].mimetype for k in request.files},
        })

    @app.route("/postman.json")
    def postman_json():
        return jsonify({"info": {"name": "Uzoqdagi collection", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
                        "item": [{"name": "Papka", "item": [{"name": "A", "request": {"method": "GET", "url": {"raw": "http://x/a"}}}, {"name": "B", "request": {"method": "POST", "url": {"raw": "http://x/b"}}}]}]})

    @app.route("/bigtext")
    def bigtext():
        n = int(request.args.get("mb", "6"))
        return Response(("x" * 1023 + "\n") * (1024 * n), content_type="text/plain")

    @app.route("/png")
    def png():
        import struct
        import zlib
        w, h = 240, 150                                              # ko'rinadigan gradient rasm
        raw = b"".join(b"\x00" + b"".join(bytes((x * 255 // w, y * 255 // h, 160)) for x in range(w)) for y in range(h))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
        return Response(data, content_type="image/png")

    @app.route("/nocontent")
    def nocontent():
        return "", 204

    @app.route("/hits/<key>")
    def hits(key):
        return jsonify({"n": state.get("hit:" + key, 0)})

    @app.route("/status/<int:code>", methods=["GET", "POST", "PUT", "DELETE"])
    def status(code):
        if request.args.get("key"):                                 # so'rov serverga necha marta yetib keldi — /hits/<key>
            state["hit:" + request.args["key"]] = state.get("hit:" + request.args["key"], 0) + 1
        return jsonify({"code": code}), code

    @app.route("/text")
    def text():
        return "salom dunyo", 200, {"Content-Type": "text/plain; charset=utf-8"}

    @app.route("/flaky")
    def flaky():
        """Birinchi ikki chaqiruv 500, keyin 200."""
        state["flaky"] += 1
        return (jsonify({"n": state["flaky"]}), 500) if state["flaky"] <= 2 else jsonify({"n": state["flaky"]})

    @app.route("/flaky/reset")
    def flaky_reset():
        state["flaky"] = 0
        return "ok"

    @app.route("/slow")
    def slow():
        import time
        time.sleep(float(request.args.get("s", "0.3")))
        return jsonify({"slow": True})

    @app.route("/redirect")
    def redirect_():
        from flask import redirect
        return redirect("/echo")

    @app.route("/html")
    def html_page():
        return "<h1 id=hi>Salom HTML</h1>", 200, {"Content-Type": "text/html; charset=utf-8"}

    @app.route("/bigjson")
    def bigjson():
        n = int(request.args.get("n", "3000"))
        return jsonify({"items": list(range(n)), "tag": "needle"})

    @app.route("/cookie/set")
    def cookie_set():
        resp = jsonify({"set": request.args.get("name")})
        resp.set_cookie(request.args["name"], request.args.get("value", "1"), path="/", httponly=request.args.get("httponly") == "1")
        return resp

    @app.route("/cookie/echo")
    def cookie_echo():
        return jsonify(request.cookies.to_dict())

    @app.route("/cookie/setecho")
    def cookie_setecho():
        resp = jsonify(request.cookies.to_dict())
        resp.set_cookie("seen", "yes", path="/")
        return resp

    @app.route("/cookie/del")
    def cookie_del():
        resp = jsonify({"deleted": request.args["name"]})
        resp.delete_cookie(request.args["name"], path="/")
        return resp

    @app.route("/redir/<int:n>")
    def redir(n):
        from flask import redirect
        return redirect(f"/redir/{n - 1}" if n > 0 else "/echo")

    @app.route("/digest")
    def digest_endpoint():
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Digest ") and 'username="dan"' in auth and "response=" in auth:
            return jsonify({"digest": "ok"})
        return "", 401, {"WWW-Authenticate": 'Digest realm="r", nonce="abc123", qop="auth", algorithm=MD5, opaque="op"'}

    @app.route("/oauth/authorize")
    def oauth_authorize():
        from flask import redirect
        ru, st = request.args["redirect_uri"], request.args.get("state", "")
        if request.args.get("response_type") == "token":
            return redirect(f"{ru}#access_token=IMP-TOK&token_type=Bearer&expires_in=3600&state={st}")
        pk = "1" if request.args.get("code_challenge") and request.args.get("code_challenge_method") == "S256" else "0"
        return redirect(f"{ru}?code=CODE1&state={st}&pkce={pk}")

    @app.route("/oauth/token", methods=["POST"])
    def oauth_token():
        form = request.form.to_dict()
        if form.get("client_secret") == "bad" or request.authorization and request.authorization.password == "bad":
            return jsonify({"error": "invalid_client", "error_description": "bad creds"}), 401
        return jsonify({"access_token": "AT-" + form.get("grant_type", "?"), "token_type": "Bearer", "expires_in": 3600,
                        "refresh_token": "RT", "echo": form, "basic": bool(request.authorization)})

    @app.route("/big")
    def big():
        return "x" * 600_000, 200, {"Content-Type": "text/plain"}

    return app


@pytest.fixture(scope="session")
def echo_server():
    srv = make_server("127.0.0.1", 0, _build_echo_app(), threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def echo(echo_server):
    import requests
    requests.get(echo_server + "/flaky/reset")
    return echo_server


@pytest.fixture
def isolated(tmp_path):
    """Hamma narsa (workspace, saved fayl, uploads) vaqtinchalik papkada."""
    (tmp_path / "uploads").mkdir()
    return tmp_path


@pytest.fixture
def make_client(isolated):
    """make_client(legacy=<saved_requests.json matni | None>) -> test client (tokenli)."""
    def _make(legacy=None):
        saved = isolated / "saved_requests.json"
        if legacy is not None:
            saved.write_text(legacy, encoding="utf-8")
        app = create_app(workspace_dir=str(isolated / "workspace"), saved_file=str(saved),
                         upload_dir=str(isolated / "uploads"), session_token=TOKEN,
                         backup_dir=str(isolated / "backups"))
        app.config["TESTING"] = True
        c = app.test_client()
        c.environ_base["HTTP_X_SESSION_TOKEN"] = TOKEN
        c.app = app
        return c
    return _make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def run_batch(client):
    """/run + /stream ni to'liq o'qib, (results, summary) qaytaradi."""
    import json

    def _run(cfg, stop_after=None):
        r = client.post("/run", json=cfg)
        assert r.status_code == 200, r.get_data(as_text=True)
        job_id = r.get_json()["job_id"]
        if stop_after is not None:
            import time
            job = client.application.extensions["jobs"].get(job_id)
            end = time.monotonic() + 10
            while job["queue"].qsize() < 1 and time.monotonic() < end:     # kamida bitta natija kelguncha (shart)
                time.sleep(0.01)
            client.post(f"/stop/{job_id}")
        body = client.get(f"/stream/{job_id}").get_data(as_text=True)
        results, summary = [], None
        for block in body.split("\n\n"):
            if block.startswith("event: result"):
                results.append(json.loads(block.split("data: ", 1)[1]))
            elif block.startswith("event: done"):
                summary = json.loads(block.split("data: ", 1)[1])
        return results, summary

    return _run


@pytest.fixture(scope="session")
def ws_srv():
    from tests.servers import WsServer
    s = WsServer().start()
    yield s
    s.stop()


@pytest.fixture
def ws_server(ws_srv):
    ws_srv.connections = 0
    ws_srv.received.clear()
    return ws_srv


@pytest.fixture(scope="session")
def sse_srv():
    from tests.servers import FlaskServer, build_sse_app
    s = FlaskServer(build_sse_app())
    yield s
    s.stop()


@pytest.fixture
def sse_server(sse_srv):
    import requests
    requests.get(sse_srv.url + "/sse/reset")
    return sse_srv.url


@pytest.fixture(scope="session")
def gql_server():
    from tests.servers import FlaskServer, build_graphql_app
    s = FlaskServer(build_graphql_app())
    yield s.url
    s.stop()
