"""Maxfiy qiymatlarni shifrlash: kalit Keychain'da (bu yerda soxta), qiymatlar diskda shifrlangan. Asosiy talab: ma'lumot hech qanday holatda yo'qolmaydi."""
import json
import os
import subprocess

import pytest

from apirunner.exporters import workspace as ws_export
from apirunner.storage import backup as bk
from apirunner.storage import protect
from apirunner.storage import vault as vt
from apirunner.storage.workspace import Workspace

TOK, CUR, COLSEC = "s3cr3t-initial", "s3cr3t-current-ў", "s3cr3t-collection"


class FakeStore:
    """Keychain o'rnida: xotiradagi bitta yozuv; `locked` — qulflangan."""
    def __init__(self, text=None, locked=False):
        self.text, self.locked, self.creates, self.reads = text, locked, 0, 0

    def read(self):
        self.reads += 1
        if self.locked:
            raise vt.KeyUnavailable("qulflangan")
        return self.text

    def create(self, text):
        self.creates += 1
        if self.text is None:
            self.text = text


@pytest.fixture
def store():
    s = FakeStore()
    vt.set_vault(vt.Vault(s))
    yield s
    vt.set_vault(None)


def reopen(store):
    """Jarayon qayta ishga tushdi: xotiradagi kalit yo'q, hammasi Keychain'dan."""
    vt.set_vault(vt.Vault(store))


def env_doc(eid="e1"):
    return {"id": eid, "name": "Dev", "values": [
        {"key": "token", "value": TOK, "current": CUR, "enabled": True, "type": "secret"},
        {"key": "empty", "value": "", "current": None, "enabled": True, "type": "secret"},
        {"key": "base", "value": "https://dev.example", "enabled": True, "type": "default"}]}


def col_doc():
    return {"info": {"_postman_id": "c1", "name": "Col"}, "variable": [{"key": "k", "value": COLSEC, "type": "secret"}, {"key": "p", "value": "ochiq"}],
            "item": [{"id": "f", "name": "F", "variable": [{"key": "fk", "value": COLSEC, "type": "secret"}], "item": [{"id": "r", "name": "R", "request": {"method": "GET", "header": [], "url": {"raw": "http://x"}}, "response": []}]}]}


def raw(ws, *parts):
    with open(os.path.join(ws.root, *parts), encoding="utf-8") as f:
        return f.read()


def disk(root):
    out = ""
    for r, _d, names in os.walk(root):
        for n in names:
            if n.endswith(".json"):
                with open(os.path.join(r, n), encoding="utf-8") as f:
                    out += f.read()
    return out


def plain_ws(root):
    """Eski versiya yozgan workspace: hammasi ochiq matnda."""
    ws = Workspace(root, vault=vt.Vault(None))
    ws.save_environment(env_doc())
    ws.save_environment(env_doc("e2"))
    ws.delete_environment("e2")                              # savatda ham maxfiy qiymat bor
    ws.save_globals({**ws.get_globals(), "values": [{"key": "g", "value": TOK, "enabled": True, "type": "secret"}]})
    ws.save_collection(col_doc())
    return ws


# ── saqlash ──
def test_secret_rows_are_encrypted_on_disk_and_plain_for_the_app(store, tmp_path):
    ws = Workspace(tmp_path / "w")
    doc, col = env_doc(), col_doc()
    ws.save_environment(doc)
    ws.save_collection(col)
    text = disk(ws.root)
    assert not any(s in text for s in (TOK, CUR, COLSEC)) and "s3cr3t" not in text
    assert "https://dev.example" in text and '"ochiq"' in text            # maxfiy bo'lmaganlar o'qiladigan holda qoladi
    assert doc["values"][0]["value"] == TOK and col["variable"][0]["value"] == COLSEC      # chaqiruvchining hujjati o'zgarmaydi
    reopen(store)
    ws = Workspace(tmp_path / "w")
    row = ws.get_environment("e1")["values"][0]
    assert (row["value"], row["current"]) == (TOK, CUR)
    assert ws.get_collection("c1")["item"][0]["variable"][0]["value"] == COLSEC
    assert store.creates == 1


def test_changing_type_to_default_writes_plain_value(store, tmp_path):
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    e = ws.get_environment("e1")
    e["values"][0]["type"] = "default"
    ws.save_environment(e)
    assert TOK in raw(ws, "environments", "e1.json")


def test_without_keychain_nothing_changes(tmp_path):
    ws = Workspace(tmp_path / "w", vault=vt.Vault(None))
    ws.save_environment(env_doc())
    assert TOK in raw(ws, "environments", "e1.json")
    assert protect.seal_existing(ws, "", "1", str(tmp_path / "b"))["status"] == "off" and not (tmp_path / "b").exists()
    assert protect.status(ws)["mode"] == "none"


# ── qulflangan Keychain: qiymat yo'qolmaydi ──
def test_locked_values_survive_edit_and_save(store, tmp_path):
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    before = json.loads(raw(ws, "environments", "e1.json"))["values"][0]
    store.locked = True
    reopen(store)
    ws = Workspace(tmp_path / "w")
    e = ws.get_environment("e1")
    assert vt.is_sealed(e["values"][0]["value"])
    e["values"][2]["value"] = "https://new.example"
    ws.save_environment(e)
    assert json.loads(raw(ws, "environments", "e1.json"))["values"][0] == before      # shifrlangan qiymat aynan saqlandi
    assert protect.status(ws)["locked"] == 2
    store.locked = False
    ws.vault.retry()
    e = ws.get_environment("e1")
    assert (e["values"][0]["value"], e["values"][0]["current"], e["values"][2]["value"]) == (TOK, CUR, "https://new.example")
    assert protect.status(ws)["locked"] == 0


def test_new_secret_while_locked_is_saved_plain_then_sealed(store, tmp_path):
    store.locked = True
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    assert TOK in raw(ws, "environments", "e1.json")                       # saqlash to'xtamaydi va qiymat yo'qolmaydi
    assert protect.seal_existing(ws, "", "1", str(tmp_path / "b"))["status"] == "unavailable"
    assert store.creates == 0                                              # qulflanganda yangi kalit YARATILMAYDI
    store.locked = False
    ws.vault.retry()
    assert protect.seal_existing(ws, "", "1", str(tmp_path / "b"))["sealed"] == 2
    assert TOK not in raw(ws, "environments", "e1.json")


def test_failed_keychain_is_not_asked_on_every_write(store, tmp_path):
    store.locked = True
    now = [0.0]
    v = vt.Vault(store, clock=lambda: now[0])
    ws = Workspace(tmp_path / "w", vault=v)
    for _ in range(5):
        ws.save_environment(env_doc())
    assert store.reads == 1
    now[0] = vt.RETRY_AFTER + 1
    ws.save_environment(env_doc())
    assert store.reads == 2


def test_other_computers_key_leaves_value_untouched(store, tmp_path):
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    other = Workspace(tmp_path / "w", vault=vt.Vault(FakeStore()))
    e = other.get_environment("e1")
    assert vt.is_sealed(e["values"][0]["value"])
    other.save_environment(e)
    assert ws.get_environment("e1")["values"][0]["value"] == TOK


def test_corrupt_key_or_ciphertext_never_raises(store):
    v = vt.get_vault()
    s = v.seal_text(TOK)
    broken = s[:-6] + ("AAAA" if s[-6:-2] != "AAAA" else "BBBB") + s[-2:]
    assert v.open_text(broken) == broken
    assert v.open_text("enc:v1:oddiy matn") == "enc:v1:oddiy matn"
    assert v.open_text(v.seal_text("enc:v1:oddiy matn")) == "enc:v1:oddiy matn"
    bad = vt.Vault(FakeStore(text="buzuq"))
    assert not bad.ready(create=True) and bad.seal_text(TOK) == TOK and bad.store.text == "buzuq"


# ── ko'chirish ──
def test_existing_plain_workspace_is_sealed_with_backup_first(store, tmp_path):
    before = plain_ws(tmp_path / "w")
    docs = [before.get_environment("e1"), before.get_globals(), before.get_collection("c1")]
    trash = before.trash._read_all()
    ws = Workspace(tmp_path / "w")
    r = protect.seal_existing(ws, "", "9", str(tmp_path / "b"))
    assert r["status"] == "ok" and r["sealed"] == 2 + 2 + 1 + 2
    assert "s3cr3t" not in disk(ws.root)
    reopen(store)
    ws = Workspace(tmp_path / "w")
    assert [ws.get_environment("e1"), ws.get_globals(), ws.get_collection("c1")] == docs      # rev ham o'zgarmagan
    assert ws.trash._read_all() == trash
    assert TOK in disk(os.path.join(tmp_path / "b", r["backup"]))                              # zaxira — ko'chirishdan OLDINGI holat
    assert protect.seal_existing(ws, "", "9", str(tmp_path / "b"))["status"] == "nothing" and len(os.listdir(tmp_path / "b")) == 1


@pytest.mark.parametrize("where", ["backup", "write", "verify"])
def test_failed_migration_leaves_original_files(store, tmp_path, monkeypatch, where):
    plain_ws(tmp_path / "w")
    before = disk(tmp_path / "w")
    ws = Workspace(tmp_path / "w")
    if where == "backup":
        monkeypatch.setattr(bk, "create_backup", lambda *a, **k: (_ for _ in ()).throw(OSError("disk to'la")))
    elif where == "write":
        real, n = protect.atomic_write_json, []

        def flaky(p, d):
            n.append(p)
            if len(n) == 3:
                raise OSError("disk to'la")
            real(p, d)
        monkeypatch.setattr(protect, "atomic_write_json", flaky)
    else:
        monkeypatch.setattr(ws.vault, "open_text", lambda t: "boshqa" if vt.is_sealed(t) else t)
    r = protect.seal_existing(ws, "", "9", str(tmp_path / "b"))
    assert r["status"] == "failed" and r["message"]
    assert disk(tmp_path / "w") == before


def test_turning_off_restores_plain_files_or_changes_nothing(store, tmp_path):
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    store.locked = True
    reopen(store)
    ws = Workspace(tmp_path / "w")
    with pytest.raises(vt.KeyUnavailable):
        protect.unseal_all(ws, "", "9", str(tmp_path / "b"))
    assert ws.sealing and TOK not in raw(ws, "environments", "e1.json")
    store.locked = False
    ws.vault.retry()
    assert protect.unseal_all(ws, "", "9", str(tmp_path / "b")) == 2
    assert TOK in raw(ws, "environments", "e1.json")
    ws = Workspace(tmp_path / "w")                                          # sozlama saqlanadi: qayta shifrlanmaydi
    ws.save_environment(ws.get_environment("e1"))
    assert protect.seal_existing(ws, "", "9", str(tmp_path / "b"))["status"] == "off" and TOK in raw(ws, "environments", "e1.json")


def test_cli_status_off_on(store, tmp_path, capsys):
    from apirunner.cli import main
    ws = Workspace(tmp_path / "w")
    ws.save_environment(env_doc())
    a = ["--workspace", str(tmp_path / "w"), "--backups", str(tmp_path / "b")]
    assert main(["secrets", *a]) == 0 and "Shifrlangan: 2" in capsys.readouterr().out
    assert main(["secrets", "off", *a]) == 0 and TOK in raw(ws, "environments", "e1.json")
    assert main(["secrets", "on", *a]) == 0 and TOK not in raw(ws, "environments", "e1.json")
    assert TOK not in capsys.readouterr().out


# ── ilova bilan birga ──
def test_api_send_run_export_and_restore(store, isolated, make_client, echo_server):
    plain_ws(isolated / "workspace")
    c = make_client()
    ws = c.app.extensions["workspace"]
    assert "s3cr3t" not in disk(ws.root)
    st = c.get("/api/secrets").get_json()
    assert st["mode"] == "keychain" and st["plain"] == 0 and st["locked"] == 0 and st["sealed"] == 7 and st["backup"]
    assert c.get("/api/environments/e1").get_json()["values"][0]["current"] == CUR
    # Postman eksporti bo'sh, to'liq zip — ochiq qiymat bilan (boshqa kompyuterda ochilishi uchun), sukut zip — bo'sh
    assert "enc:v1" not in c.get("/api/environments/e1/export").get_data(as_text=True)
    full = ws_export.read_zip(c.post("/api/workspace/export", json={"secrets": True}).data)
    assert full["environments"][0]["values"][0]["current"] == CUR
    bare = json.dumps({k: v for k, v in ws_export.read_zip(c.get("/api/workspace/export").data).items() if k != "files"})
    assert "s3cr3t" not in bare and "enc:v1" not in bare
    # ochiq matnli eski zaxiradan tiklash: qiymat joyida, diskda yana shifrlangan
    assert c.post("/api/backups/restore", json={"name": st["backup"]}).status_code == 200
    assert "s3cr3t" not in disk(ws.root) and ws.get_environment("e1")["values"][0]["value"] == TOK


def test_locked_secret_is_never_sent_or_exported(store, isolated, make_client, echo_server):
    from apirunner.core.scripted import load_scopes
    ws = Workspace(isolated / "workspace")
    ws.save_environment(env_doc())
    ws.update_meta(active_environment_id="e1")
    store.locked = True
    reopen(store)
    c = make_client()
    ws = c.app.extensions["workspace"]
    scopes = load_scopes(ws, "")[0]
    assert "token" not in scopes["environment"] and scopes["environment"]["base"] == "https://dev.example"
    assert c.get("/api/secrets").get_json()["locked"] == 2
    r = c.post("/api/workspace/export", json={"secrets": True})
    assert r.status_code == 409 and "Keychain" in r.get_json()["error"]
    store.locked = False
    assert c.post("/api/secrets/retry").get_json()["locked"] == 0
    assert load_scopes(ws, "")[0]["environment"]["token"] == CUR


def test_find_replace_skips_locked_values(store):
    from apirunner.storage.findreplace import _fields_of_env
    sealed = vt.get_vault().seal(env_doc())
    assert [f.label for f in _fields_of_env(sealed)] == ["base (Initial)"]


# ── `security` chaqiruvi ──
def test_keychain_command_keeps_key_out_of_argv(monkeypatch):
    calls = []

    def run(argv, input=None, **kw):
        calls.append((argv, input))
        return subprocess.CompletedProcess(argv, 0, "ab" * 32 + "\n", "")
    monkeypatch.setattr(vt.subprocess, "run", run)
    k = vt.MacKeychain()
    k.create("cd" * 32)
    assert k.read() == "ab" * 32
    assert not any("cd" * 32 in a for argv, _ in calls for a in argv) and "cd" * 32 in calls[0][1] and "-U" not in calls[0][1]


@pytest.mark.parametrize("code,ok", [(44, True), (51, False), (36, False), (128, False)])
def test_only_not_found_means_missing_key(monkeypatch, code, ok):
    monkeypatch.setattr(vt.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, code, "", ""))
    if ok:
        assert vt.MacKeychain().read() is None
    else:
        with pytest.raises(vt.KeyUnavailable):
            vt.MacKeychain().read()


def test_tests_never_touch_the_real_keychain():
    vt.set_vault(None)
    assert vt.get_vault().store is None
