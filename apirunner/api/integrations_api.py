"""AI yordamchi, MCP va Telegram sozlamalari; AI so'rovlari; fon monitori xizmati."""
import json
import shlex

from flask import Blueprint, current_app, jsonify, request

from .. import ai, integrations, launch_agent, monitor, redact, telegram

bp = Blueprint("integrations", __name__, url_prefix="/api")


def _ws():
    return current_app.extensions["workspace"]


def _body():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


@bp.errorhandler(integrations.SettingsError)
@bp.errorhandler(launch_agent.AgentError)
def _bad(e):
    return jsonify({"error": str(e)}), 400


@bp.errorhandler(ai.AIError)
@bp.errorhandler(telegram.TelegramError)
def _upstream(e):
    return jsonify({"error": str(e)}), 502


def _mcp_setup():
    """Claude'ga ulash uchun tayyor buyruq va JSON."""
    argv, env = launch_agent.self_command("mcp", "--workspace", current_app.extensions["registry"].default_dir)
    cmd = ["claude", "mcp", "add", "--scope", "user", *[x for k, v in env.items() for x in ("--env", f"{k}={v}")], "--transport", "stdio", "api-runner", "--", *argv]
    return {"command": shlex.join(cmd), "json": json.dumps({"mcpServers": {"api-runner": {"command": argv[0], "args": argv[1:], **({"env": env} if env else {})}}}, ensure_ascii=False, indent=2)}


@bp.get("/integrations")
def get_all():
    return jsonify({**integrations.public(integrations.load(_ws().root)), "mcp_setup": _mcp_setup()})


@bp.put("/integrations/<section>")
def put_section(section):
    return jsonify({**integrations.public(integrations.update(_ws().root, section, _body())), "mcp_setup": _mcp_setup()})


# ── AI ──
def _ai_cfg(need_enabled=True):
    cfg = integrations.load(_ws().root)["ai"]
    if need_enabled and not cfg["enabled"]:
        raise integrations.SettingsError("AI yordamchi o'chiq: Sozlamalar → AI va integratsiyalar")
    return cfg


@bp.get("/ai/models")
def ai_models():
    return jsonify({"models": ai.models(_ai_cfg(False))})


@bp.post("/ai/test")
def ai_test():
    cfg = _ai_cfg(False)
    if not cfg["model"]:
        raise integrations.SettingsError("Model nomini kiriting")
    out, _ = ai.chat(cfg, [{"role": "user", "content": "Faqat bitta so'z bilan javob ber: tayyor"}], max_tokens=300, timeout=60)
    return jsonify({"ok": True, "reply": out[:200]})


@bp.post("/ai/ask")
def ai_ask():
    d = _body()
    return jsonify(ai.ask(_ai_cfg(), d.get("kind"), d, redact.known_secrets(_ws())))


# ── Telegram ──
@bp.get("/telegram/chats")
def tg_chats():
    cfg = integrations.load(_ws().root)["telegram"]
    if not cfg["bot_token"]:
        raise integrations.SettingsError("Avval bot tokenini kiriting")
    return jsonify({"chats": telegram.find_chats(cfg)})


@bp.post("/telegram/test")
def tg_test():
    cfg = integrations.load(_ws().root)["telegram"]
    if not (cfg["bot_token"] and cfg["chat_id"]):
        raise integrations.SettingsError("Bot tokeni va chat ID kerak")
    telegram.send(cfg, "✅ API Runner: sinov xabari. Monitor xabarlari shu yerga keladi.")
    return jsonify({"ok": True})


# ── fon monitori ──
@bp.get("/monitor-service")
def service_status():
    return jsonify({**launch_agent.status(current_app.extensions["registry"].default_dir), "holder": monitor.lease_holder(_ws().root)})


@bp.put("/monitor-service")
def service_set():
    if _body().get("enabled"):
        launch_agent.install(current_app.extensions["registry"].default_dir)
    else:
        launch_agent.uninstall()
    return service_status()
