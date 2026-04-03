from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

LOGGER = logging.getLogger("polymarket_bot.price_events")


def _fmt_num(value: str | float | int) -> str:
    try:
        return f"{float(value):.6f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(value)


def log_price_change_event(payload: dict[str, Any]) -> None:
    if payload.get("event_type") != "price_change":
        return

    market = str(payload.get("market", ""))
    ts_raw = str(payload.get("timestamp", ""))
    try:
        ts_ms = int(ts_raw)
        ts_human = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%H:%M:%S")
    except (TypeError, ValueError):
        ts_human = ts_raw

    lines = [
        "",
        "-" * 60,
        "PRICE CHANGE EVENT",
        f"  Market: {market[:20]}...{market[-8:]}" if len(market) > 36 else f"  Market: {market}",
        f"  Timestamp: {ts_human}",
        "-" * 60,
    ]

    for change in payload.get("price_changes") or []:
        asset_id = str(change.get("asset_id", ""))
        side = str(change.get("side", ""))
        price = _fmt_num(change.get("price", ""))
        size = _fmt_num(change.get("size", ""))
        best_bid = _fmt_num(change.get("best_bid", "0") or 0)
        best_ask = _fmt_num(change.get("best_ask", "0") or 0)
        try:
            bb = float(change.get("best_bid", 0) or 0)
            ba = float(change.get("best_ask", 0) or 0)
            spread = abs(ba - bb)
            mid = (bb + ba) / 2 if bb and ba else 0.0
        except (TypeError, ValueError):
            spread = 0.0
            mid = 0.0

        short_asset = f"{asset_id[:12]}...{asset_id[-8:]}" if len(asset_id) > 24 else asset_id
        h = str(change.get("hash", ""))[:10]

        lines.extend(
            [
                f"  [{short_asset}]",
                f"    Side: {side} | Price: {price} | Size: {size}",
                f"    Best Bid: {best_bid} | Best Ask: {best_ask} | Spread: {_fmt_num(spread)} | Mid: {_fmt_num(mid)}",
                f"    Hash: {h}",
            ]
        )

    lines.append("-" * 60)
    LOGGER.info("\n".join(lines))
