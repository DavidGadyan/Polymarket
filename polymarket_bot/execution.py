from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from polymarket_bot.models import ActionRecord, ExecutionRequest, utc_now_iso
from polymarket_bot.polymarket import PolymarketTradingClient
from polymarket_bot.risk import RiskManager
from polymarket_bot.runtime_params import BotRuntimeParams
from polymarket_bot.state import StateStore

LOGGER = logging.getLogger(__name__)


class ExecutionService:
    def __init__(
        self,
        state: StateStore,
        risk_manager: RiskManager,
        trading_client: PolymarketTradingClient,
        get_params: Callable[[], BotRuntimeParams],
    ) -> None:
        self.state = state
        self.risk_manager = risk_manager
        self.trading_client = trading_client
        self.get_params = get_params
        self.last_execution_result: dict[str, Any] | None = None

    async def execute(self, request: ExecutionRequest) -> dict[str, Any]:
        params = self.get_params()
        risk = await self.risk_manager.check(request, params)
        if not risk.allowed:
            message = "; ".join(risk.reasons)
            LOGGER.warning("Rejected %s trade on %s: %s", request.source, request.asset_id, message)
            self.state.increment_stat("blocked_trades")
            self.state.record_action(
                ActionRecord(
                    timestamp=utc_now_iso(),
                    status="blocked",
                    source=request.source,
                    asset_id=request.asset_id,
                    side=request.side,
                    amount_usdc=request.amount_usdc,
                    message=message,
                    details={
                        "market_id": request.market_id,
                        "title": request.title,
                        "reason": request.reason,
                        "risk": risk.reasons,
                    },
                )
            )
            self.last_execution_result = {"status": "blocked", "reasons": risk.reasons}
            return self.last_execution_result

        if params.dry_run:
            LOGGER.info(
                "DRY RUN | %s | %s %.2f USDC on %s | %s",
                request.source,
                request.side,
                request.amount_usdc,
                request.asset_id,
                request.reason,
            )
            self.state.increment_stat("dry_run_trades")
            result = {"status": "dry_run", "request": request.metadata}
        else:
            mode = params.order_execution_mode.upper()
            if mode == "LIMIT" and (request.limit_price is None or request.size_shares is None):
                mode = "MARKET"
            LOGGER.info(
                "EXECUTE | %s | mode=%s | %s %.4f USDC on %s | %s",
                request.source,
                mode,
                request.side,
                request.amount_usdc,
                request.asset_id,
                request.reason,
            )
            try:
                if mode == "LIMIT":
                    if request.limit_price is None or request.size_shares is None:
                        raise ValueError("Limit order requires limit_price and size_shares")
                    trade_result = await self.trading_client.place_limit_order(
                        asset_id=request.asset_id,
                        price=float(request.limit_price),
                        size_shares=float(request.size_shares),
                        side=request.side,
                    )
                else:
                    trade_result = await self.trading_client.place_market_order(
                        asset_id=request.asset_id,
                        amount_usdc=float(request.amount_usdc),
                        side=request.side,
                        price=float(request.limit_price or 0.0),
                    )
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("Order placement raised: %s", exc)
                self.state.increment_stat("failed_trades")
                result = {"status": "failed", "message": str(exc)}
                self._record_result(request, result)
                self.last_execution_result = result
                return result

            if trade_result.get("success"):
                self.state.increment_stat("executed_trades")
                self.state.add_daily_spend(request.amount_usdc)
                result = {"status": "executed", "response": trade_result.get("response")}
            else:
                self.state.increment_stat("failed_trades")
                result = {
                    "status": "failed",
                    "message": trade_result.get("message", "unknown error"),
                }

        self._record_result(request, result)
        self.last_execution_result = result
        return result

    def _record_result(self, request: ExecutionRequest, result: dict[str, Any]) -> None:
        self.state.record_action(
            ActionRecord(
                timestamp=utc_now_iso(),
                status=str(result.get("status", "")),
                source=request.source,
                asset_id=request.asset_id,
                side=request.side,
                amount_usdc=request.amount_usdc,
                message=request.reason or str(result.get("status", "")),
                details={
                    "market_id": request.market_id,
                    "title": request.title,
                    "outcome": request.outcome,
                    "limit_price": request.limit_price,
                    "size_shares": request.size_shares,
                    "metadata": request.metadata,
                    "result": result,
                },
            )
        )
