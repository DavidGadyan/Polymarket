from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Any

import uvicorn

from polymarket_bot.config import Settings
from polymarket_bot.copy_trader import CopyTrader
from polymarket_bot.dashboard import create_dashboard_app
from polymarket_bot.event_log import log_price_change_event
from polymarket_bot.execution import ExecutionService
from polymarket_bot.logging_utils import setup_logging
from polymarket_bot.market_stream import MarketStream
from polymarket_bot.polymarket import PolymarketDataAPI, PolymarketTradingClient
from polymarket_bot.risk import RiskManager, portfolio_address_for
from polymarket_bot.runtime_params import BotRuntimeParams, merge_params
from polymarket_bot.state import StateStore
from polymarket_bot.strategy import MomentumStrategy

LOGGER = logging.getLogger(__name__)


class BotApplication:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = StateStore(settings.STATE_FILE)
        self._params = merge_params(settings)
        self.data_api = PolymarketDataAPI(settings)
        self.trading_client = PolymarketTradingClient(settings, self.get_params)
        self.risk_manager = RiskManager(settings, self.data_api, self.state)
        self.execution = ExecutionService(self.state, self.risk_manager, self.trading_client, self.get_params)
        self.copy_trader = CopyTrader(self.get_params, self.data_api, self.execution, self.state)
        self.strategy = MomentumStrategy(settings, self.state)
        self.market_stream = MarketStream(settings, settings.strategy_asset_ids_list)

    def get_params(self) -> BotRuntimeParams:
        return self._params

    def refresh_params(self) -> None:
        self._params = merge_params(self.settings)
        self.trading_client.reset_client()

    def snapshot(self) -> dict[str, Any]:
        p = self._params
        stats = dict(self.state.state.get("stats", {}))
        total = sum(
            int(stats.get(k, 0) or 0)
            for k in ("executed_trades", "dry_run_trades", "blocked_trades", "skipped_trades", "failed_trades")
        )
        return {
            "mode": "DRY_RUN" if p.dry_run else "LIVE",
            "trading_active": p.trading_active,
            "target_wallet": p.target_wallet,
            "funder_address": p.funder_address,
            "dry_run": p.dry_run,
            "order_execution_mode": p.order_execution_mode,
            "copy_trade_multiplier": p.copy_trade_multiplier,
            "copy_max_trade_size_usdc": p.copy_max_trade_size_usdc,
            "max_total_exposure_usdc": p.max_total_exposure_usdc,
            "max_daily_spend_usdc": p.max_daily_spend_usdc,
            "portfolio_address": portfolio_address_for(p),
            "signature_type": p.signature_type,
            "current_exposure_usdc": self.state.state.get("last_exposure_usdc", 0.0),
            "daily_spend_usdc": self.state.get_daily_spend(),
            "stats": stats,
            "dashboard_stats": {"total": total},
            "recent_actions": self.state.recent_actions(30),
            "strategy_enabled": self.settings.STRATEGY_ENABLED,
            "strategy_assets": self.settings.strategy_asset_ids_list,
            "price_log_enabled": self.settings.PRICE_EVENT_LOG_ENABLED,
            "last_copy_poll": self.copy_trader.last_poll_at,
            "last_market_message": self.market_stream.last_message_at,
            "last_execution_result": self.execution.last_execution_result,
            "private_key_configured": bool(p.private_key),
        }

    async def run(self) -> None:
        tasks = [asyncio.create_task(self.copy_trader.run(), name="copy-trader")]

        if self.settings.PRICE_EVENT_LOG_ENABLED and self.settings.price_event_asset_ids_list:
            tasks.append(asyncio.create_task(self.run_price_event_logger(), name="price-events"))

        if self.settings.STRATEGY_ENABLED:
            tasks.append(asyncio.create_task(self.run_strategy(), name="strategy-engine"))

        if self.settings.DASHBOARD_ENABLED:
            tasks.append(asyncio.create_task(self.run_dashboard(), name="dashboard"))

        try:
            await asyncio.gather(*tasks)
        finally:
            await self.data_api.close()

    async def run_price_event_logger(self) -> None:
        stream = MarketStream(self.settings, self.settings.price_event_asset_ids_list)

        async def handle(payload: dict[str, Any]) -> None:
            log_price_change_event(payload)

        await stream.run(handle)

    async def run_strategy(self) -> None:
        async def handle_event(payload: dict[str, Any]) -> None:
            requests = await self.strategy.on_event(payload)
            for request in requests:
                await self.execution.execute(request)

        await self.market_stream.run(handle_event)

    async def run_dashboard(self) -> None:
        app = create_dashboard_app(self)
        config = uvicorn.Config(
            app=app,
            host=self.settings.DASHBOARD_HOST,
            port=self.settings.DASHBOARD_PORT,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        await server.serve()


async def main_async() -> None:
    settings = Settings()
    setup_logging(settings)
    params = merge_params(settings)
    if not params.dry_run and not params.private_key:
        raise ValueError("PRIVATE_KEY is required when DRY_RUN=false (set in .env or dashboard).")
    LOGGER.info(
        "Starting Polymarket bot in %s mode. Dashboard=%s Strategy=%s PriceLog=%s",
        "DRY_RUN" if params.dry_run else "LIVE",
        settings.DASHBOARD_ENABLED,
        settings.STRATEGY_ENABLED,
        settings.PRICE_EVENT_LOG_ENABLED,
    )
    app = BotApplication(settings)
    await app.run()


def cli() -> None:
    parser = argparse.ArgumentParser(description="Polymarket copy-trading bot")
    parser.add_argument("--validate-config", action="store_true", help="Validate configuration and exit")
    args = parser.parse_args()

    settings = Settings()
    if args.validate_config:
        setup_logging(settings)
        params = merge_params(settings)
        LOGGER.info(
            "Configuration OK. Leader=%s Follower=%s dry_run=%s",
            params.target_wallet or "(unset)",
            portfolio_address_for(params) or "(unset)",
            params.dry_run,
        )
        return

    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    cli()
