from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from polymarket_bot.execution import ExecutionService
from polymarket_bot.models import ExecutionRequest, LeaderTrade
from polymarket_bot.polymarket import PolymarketDataAPI
from polymarket_bot.runtime_params import BotRuntimeParams
from polymarket_bot.state import StateStore

LOGGER = logging.getLogger(__name__)


class CopyTrader:
    def __init__(
        self,
        get_params: Callable[[], BotRuntimeParams],
        data_api: PolymarketDataAPI,
        execution: ExecutionService,
        state: StateStore,
    ) -> None:
        self.get_params = get_params
        self.data_api = data_api
        self.execution = execution
        self.state = state
        self.boot_timestamp = int(time.time())
        self.last_poll_at = ""

    @staticmethod
    def trade_key(trade: dict[str, object]) -> str:
        tx_hash = str(trade.get("transactionHash", ""))
        timestamp = str(trade.get("timestamp", ""))
        asset = str(trade.get("asset", ""))
        side = str(trade.get("side", ""))
        outcome = str(trade.get("outcome", ""))
        return f"{tx_hash}:{timestamp}:{asset}:{side}:{outcome}"

    async def bootstrap(self) -> None:
        params = self.get_params()
        if not params.target_wallet:
            LOGGER.warning("TARGET_WALLET not configured; copy trader will stay idle.")
            return

        recent = await self.data_api.get_user_trades(params.target_wallet, limit=50)
        for trade in recent:
            self.state.mark_trade_seen(self.trade_key(trade))
        LOGGER.info("Bootstrapped copy trader with %s recent trades to avoid replaying history.", len(recent))

    async def run(self) -> None:
        await self.bootstrap()
        while True:
            try:
                await self.poll_once()
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("Copy trader poll failed: %s", exc)
            params = self.get_params()
            await asyncio.sleep(params.poll_interval_seconds)

    async def poll_once(self) -> None:
        params = self.get_params()
        if not params.target_wallet:
            return

        trades = await self.data_api.get_user_trades(params.target_wallet, limit=100)
        self.last_poll_at = str(int(time.time()))
        parsed: list[LeaderTrade] = []

        for trade in trades:
            trade_id = self.trade_key(trade)
            parsed.append(
                LeaderTrade(
                    trade_id=trade_id,
                    wallet=str(trade.get("proxyWallet", params.target_wallet)),
                    side=str(trade.get("side", "")).upper(),
                    asset_id=str(trade.get("asset", "")),
                    condition_id=str(trade.get("conditionId", "")),
                    outcome=str(trade.get("outcome", "")),
                    size=float(trade.get("size", 0.0)),
                    price=float(trade.get("price", 0.0)),
                    timestamp=int(trade.get("timestamp", 0)),
                    title=str(trade.get("title", "")),
                    slug=str(trade.get("slug", "")),
                    event_slug=str(trade.get("eventSlug", "")),
                    transaction_hash=str(trade.get("transactionHash", "")),
                )
            )

        for trade in sorted(parsed, key=lambda item: item.timestamp):
            if trade.timestamp < self.boot_timestamp:
                continue
            if self.state.has_seen_trade(trade.trade_id):
                continue

            self.state.mark_trade_seen(trade.trade_id)
            self.state.increment_stat("copied_trades_detected")
            await self.handle_trade(trade)

    async def handle_trade(self, trade: LeaderTrade) -> None:
        params = self.get_params()
        LOGGER.info(
            "Detected leader trade | %s | %s %.4f @ %.4f | %s",
            trade.side,
            trade.outcome or trade.asset_id,
            trade.size,
            trade.price,
            trade.title or trade.condition_id,
        )

        if trade.side != "BUY":
            LOGGER.info("Skipping non-BUY trade %s (only BUY entries are mirrored).", trade.trade_id)
            self.state.increment_stat("skipped_trades")
            return

        if not params.trading_active:
            LOGGER.info("Trading paused; skipping mirror for %s", trade.trade_id)
            self.state.increment_stat("skipped_trades")
            return

        mode = params.order_execution_mode.upper()
        leader_notional = trade.notional_usdc

        if mode == "LIMIT":
            if trade.price <= 0:
                LOGGER.info("Skipping limit mirror for %s: invalid leader price.", trade.trade_id)
                self.state.increment_stat("skipped_trades")
                return
            size_shares = round(trade.size * params.copy_trade_multiplier, 8)
            max_shares = params.copy_max_trade_size_usdc / trade.price
            size_shares = min(size_shares, max_shares)
            amount_usdc = round(size_shares * trade.price, 6)
            if amount_usdc <= 0 or size_shares <= 0:
                LOGGER.info("Skipping %s because limit size rounded to zero.", trade.trade_id)
                self.state.increment_stat("skipped_trades")
                return
            limit_price = trade.price
        else:
            amount_usdc = min(
                round(leader_notional * params.copy_trade_multiplier, 6),
                params.copy_max_trade_size_usdc,
            )
            size_shares = None
            limit_price = None
            if amount_usdc <= 0:
                LOGGER.info("Skipping %s because mirrored size rounded to zero.", trade.trade_id)
                self.state.increment_stat("skipped_trades")
                return

        await self.execution.execute(
            ExecutionRequest(
                source="copy_trader",
                side="BUY",
                asset_id=trade.asset_id,
                amount_usdc=amount_usdc,
                limit_price=limit_price,
                size_shares=size_shares,
                outcome=trade.outcome,
                market_id=trade.condition_id,
                title=trade.title,
                reason=(
                    f"Mirroring leader BUY ({mode}) at {trade.price:.4f} with {params.copy_trade_multiplier}x multiplier"
                ),
                metadata={
                    "leader_wallet": trade.wallet,
                    "leader_trade_id": trade.trade_id,
                    "leader_size": trade.size,
                    "leader_price": trade.price,
                    "leader_notional_usdc": leader_notional,
                    "slug": trade.slug,
                    "event_slug": trade.event_slug,
                    "execution_mode": mode,
                },
            )
        )
