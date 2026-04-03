from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import httpx
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds, MarketOrderArgs, OrderArgs, OrderType

from polymarket_bot.config import Settings
from polymarket_bot.runtime_params import BotRuntimeParams

LOGGER = logging.getLogger(__name__)


class PolymarketDataAPI:
    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.POLYMARKET_DATA_API_HOST.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=20.0)

    async def get_user_trades(self, wallet: str, limit: int = 50) -> list[dict[str, Any]]:
        response = await self.client.get(
            "/trades",
            params={"user": wallet, "limit": limit, "offset": 0},
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list):
            return data
        return []

    async def get_positions(self, wallet: str) -> list[dict[str, Any]]:
        response = await self.client.get(
            "/positions",
            params={"user": wallet, "limit": 500, "offset": 0, "sizeThreshold": 0},
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list):
            return data
        return []

    async def close(self) -> None:
        await self.client.aclose()


def _resolve_order_type(order_type_name: str) -> OrderType:
    name = (order_type_name or "FOK").upper()
    mapping: dict[str, OrderType] = {
        "FOK": OrderType.FOK,
        "FAK": OrderType.FAK,
        "GTC": OrderType.GTC,
        "GTD": OrderType.GTD,
    }
    return mapping.get(name, OrderType.FOK)


class PolymarketTradingClient:
    def __init__(self, settings: Settings, get_params: Callable[[], BotRuntimeParams]) -> None:
        self.settings = settings
        self.get_params = get_params
        self.client: ClobClient | None = None
        self._client_key_fingerprint: str = ""

    def _fingerprint(self, params: BotRuntimeParams) -> str:
        parts = [
            params.private_key[-12:] if params.private_key else "",
            params.funder_address or "",
            str(params.signature_type),
            params.api_key or "",
        ]
        return "|".join(parts)

    async def initialize(self) -> None:
        params = self.get_params()
        if not params.private_key:
            return

        fp = self._fingerprint(params)
        if self.client is not None and fp == self._client_key_fingerprint:
            return

        def build_client() -> ClobClient:
            bootstrap_client = ClobClient(
                self.settings.POLYMARKET_HOST,
                key=params.private_key,
                chain_id=self.settings.CHAIN_ID,
            )

            if params.api_key and params.api_secret and params.api_passphrase:
                creds = ApiCreds(
                    api_key=params.api_key,
                    api_secret=params.api_secret,
                    api_passphrase=params.api_passphrase,
                )
            else:
                LOGGER.info("Deriving Polymarket API credentials from the configured wallet.")
                creds = bootstrap_client.create_or_derive_api_creds()

            return ClobClient(
                host=self.settings.POLYMARKET_HOST,
                chain_id=self.settings.CHAIN_ID,
                key=params.private_key,
                creds=creds,
                signature_type=params.signature_type,
                funder=params.funder_address or None,
            )

        self.client = await asyncio.to_thread(build_client)
        self._client_key_fingerprint = fp

    def reset_client(self) -> None:
        self.client = None
        self._client_key_fingerprint = ""

    async def place_market_order(
        self,
        asset_id: str,
        amount_usdc: float,
        side: str,
        price: float = 0.0,
        order_type_name: str = "FOK",
    ) -> dict[str, Any]:
        params = self.get_params()
        if not params.private_key:
            return {"success": False, "message": "Missing private key for order placement"}

        if not asset_id:
            return {"success": False, "message": "Missing token_id"}

        if float(amount_usdc) <= 0:
            return {"success": False, "message": "Order amount must be greater than zero"}

        try:
            await self.initialize()
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Failed to initialize CLOB client")
            return {"success": False, "message": str(exc)}

        assert self.client is not None
        resolved = _resolve_order_type(order_type_name)

        def post_order() -> dict[str, Any]:
            mo = MarketOrderArgs(
                token_id=asset_id,
                amount=float(amount_usdc),
                side=side,
                price=float(price or 0),
                order_type=resolved,
            )
            signed_order = self.client.create_market_order(mo)
            return self.client.post_order(signed_order, resolved)

        try:
            response = await asyncio.to_thread(post_order)
            return {"success": True, "response": response}
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Market order failed")
            return {"success": False, "message": str(exc)}

    async def place_limit_order(
        self,
        asset_id: str,
        price: float,
        size_shares: float,
        side: str,
        order_type_name: str = "GTC",
    ) -> dict[str, Any]:
        params = self.get_params()
        if not params.private_key:
            return {"success": False, "message": "Missing private key for order placement"}

        if not asset_id or price <= 0 or size_shares <= 0:
            return {"success": False, "message": "Invalid limit order parameters"}

        try:
            await self.initialize()
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Failed to initialize CLOB client")
            return {"success": False, "message": str(exc)}

        assert self.client is not None
        resolved = _resolve_order_type(order_type_name)

        def post_limit() -> dict[str, Any]:
            args = OrderArgs(token_id=asset_id, price=float(price), size=float(size_shares), side=side)
            signed = self.client.create_order(args)
            return self.client.post_order(signed, resolved)

        try:
            response = await asyncio.to_thread(post_limit)
            return {"success": True, "response": response}
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Limit order failed")
            return {"success": False, "message": str(exc)}
