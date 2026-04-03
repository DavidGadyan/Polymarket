from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, cast

import websockets

from polymarket_bot.config import Settings

LOGGER = logging.getLogger(__name__)

EventHandler = Callable[[dict[str, Any]], Awaitable[None]]


class MarketStream:
    def __init__(self, settings: Settings, asset_ids: list[str]) -> None:
        self.settings = settings
        self.asset_ids = asset_ids
        self.last_message_at = ""

    async def run(self, handler: EventHandler) -> None:
        if not self.asset_ids:
            LOGGER.info("Strategy asset list is empty; websocket market stream will stay idle.")
            return

        while True:
            try:
                await self._run_once(handler)
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("Market stream disconnected: %s", exc)
                await asyncio.sleep(3)

    async def _run_once(self, handler: EventHandler) -> None:
        LOGGER.info("Connecting to Polymarket market websocket for %s assets.", len(self.asset_ids))
        async with websockets.connect(self.settings.POLYMARKET_WS_URL, ping_interval=None) as socket:
            await socket.send(
                json.dumps(
                    {
                        "assets_ids": self.asset_ids,
                        "type": "market",
                        "custom_feature_enabled": True,
                    }
                )
            )

            ping_task = asyncio.create_task(self._ping_loop(cast(Any, socket)))
            try:
                async for message in socket:
                    if message == "PONG":
                        continue
                    payload = json.loads(message)
                    self.last_message_at = str(payload.get("timestamp", ""))
                    await handler(payload)
            finally:
                ping_task.cancel()

    async def _ping_loop(self, socket: Any) -> None:
        while True:
            await asyncio.sleep(10)
            await socket.send("PING")
