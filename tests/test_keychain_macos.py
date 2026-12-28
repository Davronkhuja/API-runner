"""Haqiqiy macOS Keychain bilan: vaqtinchalik keychain faylida (foydalanuvchining login keychain'iga tegilmaydi)."""
import os
import subprocess
import sys

import pytest

from apirunner.storage import vault as vt
from apirunner.storage.workspace import Workspace

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="faqat macOS")


def sec(*a):
    return subprocess.run([vt.MacKeychain.TOOL, *a], capture_output=True, text=True, timeout=30)


@pytest.fixture
def keychain(tmp_path):
    path = str(tmp_path / "test papka" / "t.keychain-db")
    os.makedirs(os.path.dirname(path))
    assert sec("create-keychain", "-p", "pw", path).returncode == 0
    assert sec("unlock-keychain", "-p", "pw", path).returncode == 0
    yield path
    sec("delete-keychain", path)


def test_key_is_created_once_and_read_back(keychain, tmp_path):
    k = vt.MacKeychain(keychain=keychain)
    assert k.read() is None
    ws = Workspace(tmp_path / "w", vault=vt.Vault(k))
    ws.save_environment({"id": "e", "name": "E", "values": [{"key": "t", "value": "maxfiy-ў", "enabled": True, "type": "secret"}]})
    with open(os.path.join(ws.root, "environments", "e.json"), encoding="utf-8") as f:
        assert "maxfiy" not in f.read()
    key = k.read()
    assert len(bytes.fromhex(key)) == 32
    k.create("00" * 32)                                      # bor yozuv ustidan yozilmaydi
    assert k.read() == key
    again = Workspace(tmp_path / "w", vault=vt.Vault(vt.MacKeychain(keychain=keychain)))
    assert again.get_environment("e")["values"][0]["value"] == "maxfiy-ў"


@pytest.mark.skipif(not os.environ.get("CI"), reason="qulflangan keychain ekranda parol oynasini chiqarishi mumkin")
def test_locked_keychain_is_reported_not_treated_as_missing(keychain):
    k = vt.MacKeychain(keychain=keychain, timeout=10)
    vt.Vault(k).seal_text("x")
    assert sec("lock-keychain", keychain).returncode == 0
    with pytest.raises(vt.KeyUnavailable):
        k.read()
