from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

_PANEL_PATH = Path(__file__).resolve().parent / "dashboard_panel.html"


def create_dashboard_app(bot_app: Any) -> FastAPI:
    app = FastAPI(title="Polymarket Trading Bot — Control Panel")
    html_content = _PANEL_PATH.read_text(encoding="utf-8")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse(html_content)

    @app.get("/api/status")
    async def status() -> dict[str, Any]:
        return bot_app.snapshot()

    @app.post("/api/control/start")
    async def control_start() -> dict[str, bool]:
        from polymarket_bot.runtime_params import set_trading_active

        set_trading_active(bot_app.settings, True)
        bot_app.refresh_params()
        return {"ok": True}

    @app.post("/api/control/stop")
    async def control_stop() -> dict[str, bool]:
        from polymarket_bot.runtime_params import set_trading_active

        set_trading_active(bot_app.settings, False)
        bot_app.refresh_params()
        return {"ok": True}

    @app.post("/api/config")
    async def save_config(body: dict[str, Any]) -> dict[str, bool]:
        from polymarket_bot.runtime_params import apply_dashboard_overlay

        apply_dashboard_overlay(bot_app.settings, body)
        bot_app.refresh_params()
        return {"ok": True}

    @app.post("/api/risk/reset")
    async def reset_risk() -> dict[str, bool]:
        bot_app.state.reset_risk_counters()
        return {"ok": True}

    return app
