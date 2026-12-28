"""Fon monitorini macOS'da foydalanuvchi LaunchAgent'i sifatida o'rnatish (sudo kerak emas): kompyuterga kirilganda o'zi ishga tushadi, to'xtab qolsa qayta ko'tariladi.
Boshqa tizimda: `apirunner monitor` ni systemd/pm2 bilan ishga tushirish mumkin."""
import os
import plistlib
import subprocess
import sys
import time

LABEL = "uz.apirunner.monitor"
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.expanduser("~/Library/LaunchAgents")
LOG_FILE = os.path.expanduser("~/Library/Logs/api-runner-monitor.log")


class AgentError(RuntimeError):
    pass


def supported():
    return sys.platform == "darwin"


def self_command(*args):
    """Shu ilovani buyruq qatorida chaqirish: (argv, qo'shimcha env). `.app` ichida — paketning o'zi, aks holda venv Python'i."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args], {}
    return [sys.executable, "-m", "apirunner", *args], {"PYTHONPATH": ROOT_DIR}


def plist_path():
    return os.path.join(AGENTS_DIR, LABEL + ".plist")


def build_plist(workspace_dir):
    argv, env = self_command("monitor", "--workspace", os.path.abspath(workspace_dir))
    return {"Label": LABEL, "ProgramArguments": argv, "EnvironmentVariables": {**env, "PYTHONUNBUFFERED": "1"}, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,
            "ProcessType": "Background", "StandardOutPath": LOG_FILE, "StandardErrorPath": LOG_FILE}


def _launchctl(*args):
    if os.environ.get("APIRUNNER_TESTING"):
        raise AgentError("Testda launchctl taqiqlangan")
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=30, check=False)


def _target():
    return f"gui/{os.getuid()}"


def installed_plist():
    try:
        with open(plist_path(), "rb") as f:
            return plistlib.load(f)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None


def status(workspace_dir):
    cur = installed_plist() if supported() else None
    return {"supported": supported(), "installed": cur is not None, "current": bool(cur) and cur.get("ProgramArguments") == build_plist(workspace_dir)["ProgramArguments"]}


def install(workspace_dir):
    if not supported():
        raise AgentError("Fon xizmati hozircha faqat macOS'da o'rnatiladi")
    os.makedirs(AGENTS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    _launchctl("bootout", f"{_target()}/{LABEL}")                     # eskisi bo'lsa; yo'q bo'lsa xato kodi e'tiborsiz
    tmp = plist_path() + ".tmp"
    with open(tmp, "wb") as f:
        plistlib.dump(build_plist(workspace_dir), f)
    os.replace(tmp, plist_path())
    for _ in range(5):                                                # bootout asinxron: eski nusxa to'xtaguncha bootstrap vaqtincha rad etilishi mumkin
        r = _launchctl("bootstrap", _target(), plist_path())
        if not r.returncode:
            return
        time.sleep(0.5)
    if r.returncode:
        os.remove(plist_path())                                       # yarim o'rnatilgan holat qolmasin
        raise AgentError("Fon xizmati ishga tushmadi: " + ((r.stderr or r.stdout).strip() or f"launchctl kodi {r.returncode}"))


def uninstall():
    if not supported():
        raise AgentError("Fon xizmati hozircha faqat macOS'da ishlaydi")
    _launchctl("bootout", f"{_target()}/{LABEL}")
    if os.path.exists(plist_path()):
        os.remove(plist_path())
