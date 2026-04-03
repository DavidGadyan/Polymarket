from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from typing import Any

from polymarket_bot.config import Settings
from polymarket_bot.models import ExecutionRequest
from polymarket_bot.state import StateStore

LOGGER = logging.getLogger(__name__)


class MomentumStrategy:
    def __init__(self, settings: Settings, state: StateStore) -> None:
        self.settings = settings
        self.state = state
        self.history: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=self.settings.STRATEGY_LOOKBACK_POINTS)
        )
        self.last_signal_at: dict[str, float] = defaultdict(float)

    async def on_event(self, payload: dict[str, Any]) -> list[ExecutionRequest]:
        if payload.get("event_type") != "best_bid_ask":
            return []

        asset_id = str(payload.get("asset_id", ""))
        best_bid = float(payload.get("best_bid", 0.0) or 0.0)
        best_ask = float(payload.get("best_ask", 0.0) or 0.0)
        if best_bid <= 0 or best_ask <= 0:
            return []

        midpoint = round((best_bid + best_ask) / 2, 6)
        history = self.history[asset_id]
        history.append(midpoint)
        if len(history) < self.settings.STRATEGY_LOOKBACK_POINTS:
            return []

        moving_average = sum(history) / len(history)
        threshold = moving_average * (1 + (self.settings.STRATEGY_ENTRY_THRESHOLD_BPS / 10_000))
        now = time.time()
        if now - self.last_signal_at[asset_id] < self.settings.STRATEGY_COOLDOWN_SECONDS:
            return []

        if midpoint < threshold:
            return []

        self.last_signal_at[asset_id] = now
        self.state.increment_stat("strategy_signals")
        LOGGER.info(
            "Momentum signal | asset=%s midpoint=%.4f moving_average=%.4f threshold=%.4f",
            asset_id,
            midpoint,
            moving_average,
            threshold,
        )
        return [
            ExecutionRequest(
                source="strategy",
                side="BUY",
                asset_id=asset_id,
                amount_usdc=self.settings.STRATEGY_ORDER_AMOUNT_USDC,
                reason="Momentum breakout over moving-average threshold",
                metadata={
                    "event_type": payload.get("event_type"),
                    "market": payload.get("market"),
                    "best_bid": best_bid,
                    "best_ask": best_ask,
                    "midpoint": midpoint,
                    "moving_average": round(moving_average, 6),
                    "threshold": round(threshold, 6),
                },
            )
        ]
