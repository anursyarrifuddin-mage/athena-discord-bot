"""
Router publik FastAPI untuk Athenaa v1.5.1:
- Health & Readiness Probes: GET /healthz, GET /readyz
- API Publik: GET /api/public/stats, GET /api/public/commands
- Halaman Web: GET /, GET /home, GET /commands, GET /console
"""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import APP_VERSION

try:
    from fastapi import APIRouter, Request
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
    FASTAPI_ROUTER_AVAILABLE = True
except ImportError:  # pragma: no cover
    APIRouter = None  # type: ignore
    Request = Any  # type: ignore
    HTMLResponse = None  # type: ignore
    JSONResponse = None  # type: ignore
    RedirectResponse = None  # type: ignore
    FASTAPI_ROUTER_AVAILABLE = False

NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


def create_public_router(db_manager: Any, static_dir: Path) -> Any:
    """Bangun APIRouter untuk rute publik, katalog perintah, dan health/readiness probe."""
    if not FASTAPI_ROUTER_AVAILABLE or APIRouter is None:
        return None

    router = APIRouter(tags=["public"])

    @router.get("/healthz")
    async def healthz():
        return {
            "status": "ok",
            "service": "athenaa",
            "version": APP_VERSION,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @router.get("/readyz")
    async def readyz(request: Request):
        db_ok = False
        try:
            with db_manager.transaction() as conn:
                conn.execute("SELECT 1").fetchone()
            db_ok = True
        except Exception:
            db_ok = False
        live_bot = getattr(request.app.state, "bot", None)
        bot_ready = bool(live_bot.is_ready()) if live_bot is not None and hasattr(live_bot, "is_ready") else False
        payload = {
            "status": "ready" if db_ok else "degraded",
            "version": APP_VERSION,
            "database": "ok" if db_ok else "error",
            "discord_bot_ready": bot_ready,
        }
        return JSONResponse(payload, status_code=200 if db_ok else 503)

    @router.get("/api/public/commands")
    async def api_public_commands():
        from app.bot.allinone_commands import build_public_command_catalog
        cmds = build_public_command_catalog()
        return {"version": APP_VERSION, "total": len(cmds), "commands": cmds}

    @router.get("/api/public/stats")
    async def api_public_stats(request: Request):
        g_stats = db_manager.get_global_public_stats()
        live_bot = getattr(request.app.state, "bot", None)
        live_guilds = 0
        ping_ms = 0
        active_voices = 0
        bot_online = False
        if live_bot is not None:
            try:
                bot_online = bool(live_bot.is_ready())
                live_guilds = len(getattr(live_bot, "guilds", []) or [])
                lat = float(getattr(live_bot, "latency", 0.0) or 0.0)
                ping_ms = int(round(lat * 1000)) if lat > 0 else 0
                active_voices = len(getattr(live_bot, "voice_clients", []) or [])
            except Exception:
                pass
        return {
            "online": bot_online,
            "servers": max(live_guilds, g_stats.get("total_guilds_db", 0)),
            "total_plays": g_stats.get("total_plays", 0),
            "total_users": g_stats.get("total_users_rpg", 0),
            "active_voices": active_voices,
            "ping_ms": ping_ms,
            "version": APP_VERSION,
        }

    @router.get("/")
    async def serve_root_redirect(request: Request):
        st_tok = request.query_params.get("session_token")
        if st_tok:
            return RedirectResponse(url=f"/console?session_token={urllib.parse.quote(st_tok)}", status_code=302)
        return RedirectResponse(url="/home", status_code=302)

    @router.get("/home")
    @router.get("/home/")
    async def serve_landing_page():
        home_html = static_dir / "home.html"
        if home_html.exists():
            return HTMLResponse(home_html.read_text(encoding="utf-8", errors="ignore"), headers=NO_CACHE_HEADERS)
        return RedirectResponse(url="/console", status_code=302)

    @router.get("/commands")
    @router.get("/commands/")
    async def serve_commands_catalog():
        cmd_html = static_dir / "commands.html"
        if cmd_html.exists():
            return HTMLResponse(cmd_html.read_text(encoding="utf-8", errors="ignore"), headers=NO_CACHE_HEADERS)
        return RedirectResponse(url="/home", status_code=302)

    @router.get("/console")
    @router.get("/console/")
    async def serve_web_console():
        index_html = static_dir / "index.html"
        if index_html.exists():
            return HTMLResponse(index_html.read_text(encoding="utf-8", errors="ignore"), headers=NO_CACHE_HEADERS)
        return JSONResponse({"status": "Athenaa API Running", "version": APP_VERSION})

    return router
