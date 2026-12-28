"""Fon monitori: ilova yopiq bo'lsa ham monitorlarni yurgizadigan oynasiz jarayon (`apirunner monitor`).

Faol workspace'ni kuzatadi (almashtirilsa — yangisiga o'tadi). Ilova va fon jarayoni bir vaqtda ishlasa, `SchedulerLease` tufayli har monitorni faqat bittasi yurgizadi.
Migratsiya qilmaydi: sxema eskirgan bo'lsa, ilova ochilishini kutadi."""
import os
import signal
import sys
import threading
from types import SimpleNamespace

from .core.run_engine import RunManager
from .monitor import MonitorStore, Scheduler
from .storage.cookies import CookieStore
from .storage.db import StateDB
from .storage.registry import WorkspaceRegistry
from .storage.runs import RunStore
from .storage.workspace import CURRENT_SCHEMA, Workspace

INTERVAL = 15


def active_workspace(default_dir):
    """Ilovada tanlangan (faol) workspace papkasi: reestr har safar diskdan o'qiladi."""
    default_dir = os.path.abspath(default_dir)
    return WorkspaceRegistry(os.path.join(os.path.dirname(default_dir), "workspaces.json"), default_dir).active_dir()


def open_workspace(ws_dir):
    """Mavjud workspace'ni yaratmasdan va migratsiyasiz ochadi. Muammo bo'lsa ValueError."""
    if not os.path.isfile(os.path.join(ws_dir, "workspace.json")):
        raise ValueError(f"Workspace topilmadi: {ws_dir}")
    ws = Workspace(ws_dir)
    if ws.schema_version() != CURRENT_SCHEMA:
        raise ValueError("Workspace sxemasi boshqa versiyada: avval API Runner ilovasini bir marta oching")
    return ws


def build_context(ws_dir):
    """`monitor.execute` va `Scheduler` kutadigan `app.extensions` (Flask'siz)."""
    ws = open_workspace(ws_dir)
    db = StateDB(os.path.join(ws.root, "state.db"))
    runs = RunStore(db)
    mgr = RunManager(runs, db, ws, CookieStore(os.path.join(ws.root, "state.db")), (os.path.join(ws.root, "files"),))
    return SimpleNamespace(extensions={"workspace": ws, "db": db, "runs": runs, "run_manager": mgr, "monitors": MonitorStore(ws.root)})


def _code_stamp():
    try:
        return os.stat(os.path.join(os.path.dirname(os.path.abspath(__file__)), "__init__.py")).st_mtime_ns
    except OSError:
        return None


def run(default_dir, stop=None, interval=INTERVAL, log=None):
    """`stop` hodisasigacha ishlaydi. Ilova yangilansa (kod o'zgarsa) o'zi chiqadi — launchd yangi versiya bilan qayta ko'taradi."""
    stop = stop or threading.Event()
    log = log or (lambda m: print(m, file=sys.stderr, flush=True))
    sched, bound, last_err, stamp = None, None, None, _code_stamp()
    while True:
        try:
            ws_dir = active_workspace(default_dir)
            if ws_dir != bound:
                ctx = build_context(ws_dir)
                if sched:
                    sched.lease.release()
                sched, bound = Scheduler(ctx, interval, mode="background"), ws_dir
                log(f"Kuzatilmoqda: {ws_dir}")
            open_workspace(ws_dir)
            sched.tick()
            last_err = None
        except Exception as e:      # noqa: BLE001 — disk vaqtincha uzilsa ham jarayon tirik qolsin
            if str(e) != last_err:
                last_err = str(e)
                log(f"Xato: {last_err}")
        if stop.wait(interval):
            break
        if _code_stamp() != stamp and not (sched and sched.busy):
            log("Yangi versiya aniqlandi, qayta ishga tushiriladi")
            break
    if sched:
        sched.lease.release()
    return 0


def main(default_dir):
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    return run(default_dir, stop)
