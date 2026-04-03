from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from polymarket_bot.config import Settings


@dataclass
class BotRuntimeParams:
    """Live bot parameters (env + dashboard overrides)."""

    target_wallet: str = ""
    funder_address: str = ""
    private_key: str = ""
    api_key: str = ""
    api_secret: str = ""
    api_passphrase: str = ""
    signature_type: int = 0
    dry_run: bool = True
    order_execution_mode: str = "MARKET"
    poll_interval_seconds: int = 5
    copy_trade_multiplier: float = 0.5
    copy_max_trade_size_usdc: float = 50.0
    max_total_exposure_usdc: float = 250.0
    max_daily_spend_usdc: float = 200.0
    trading_active: bool = True

    @classmethod
    def from_settings(cls, settings: Settings) -> BotRuntimeParams:
        return cls(
            target_wallet=settings.TARGET_WALLET,
            funder_address=settings.FUNDER_ADDRESS,
            private_key=settings.PRIVATE_KEY,
            api_key=settings.API_KEY,
            api_secret=settings.API_SECRET,
            api_passphrase=settings.API_PASSPHRASE,
            signature_type=settings.SIGNATURE_TYPE,
            dry_run=settings.DRY_RUN,
            order_execution_mode=str(settings.ORDER_EXECUTION_MODE).upper(),
            poll_interval_seconds=settings.POLL_INTERVAL_SECONDS,
            copy_trade_multiplier=settings.COPY_TRADE_MULTIPLIER,
            copy_max_trade_size_usdc=settings.COPY_MAX_TRADE_SIZE_USDC,
            max_total_exposure_usdc=settings.MAX_TOTAL_EXPOSURE_USDC,
            max_daily_spend_usdc=settings.MAX_DAILY_SPEND_USDC,
            trading_active=True,
        )

    def to_public_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("private_key", None)
        data.pop("api_secret", None)
        data["private_key_configured"] = bool(self.private_key)
        data["api_secret_configured"] = bool(self.api_secret)
        return data


def _runtime_path(settings: Settings) -> Path:
    base = Path(settings.STATE_FILE).parent
    base.mkdir(parents=True, exist_ok=True)
    return base / "bot_runtime.json"


def _secrets_path(settings: Settings) -> Path:
    base = Path(settings.STATE_FILE).parent
    base.mkdir(parents=True, exist_ok=True)
    return base / "secrets.json"


def load_runtime_overlay(settings: Settings) -> dict[str, Any]:
    path = _runtime_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def load_secrets(settings: Settings) -> dict[str, str]:
    path = _secrets_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {k: str(v) for k, v in data.items() if isinstance(v, str)}
    except json.JSONDecodeError:
        pass
    return {}


def save_runtime_overlay(settings: Settings, overlay: dict[str, Any]) -> None:
    path = _runtime_path(settings)
    path.write_text(json.dumps(overlay, indent=2, sort_keys=True), encoding="utf-8")


def save_secrets(settings: Settings, secrets: dict[str, str]) -> None:
    path = _secrets_path(settings)
    path.write_text(json.dumps(secrets, indent=2, sort_keys=True), encoding="utf-8")


def set_trading_active(settings: Settings, active: bool) -> None:
    overlay = load_runtime_overlay(settings)
    overlay["trading_active"] = bool(active)
    save_runtime_overlay(settings, overlay)


def merge_params(settings: Settings) -> BotRuntimeParams:
    params = BotRuntimeParams.from_settings(settings)
    overlay = load_runtime_overlay(settings)
    secrets = load_secrets(settings)

    allowed = {f.name for f in fields(BotRuntimeParams)}
    for key, value in overlay.items():
        if key not in allowed or key == "private_key":
            continue
        if key == "signature_type":
            setattr(params, key, int(value))
        elif key == "trading_active":
            setattr(params, key, bool(value))
        elif key == "dry_run":
            setattr(params, key, bool(value))
        elif key == "poll_interval_seconds":
            setattr(params, key, int(value))
        elif key in {
            "copy_trade_multiplier",
            "copy_max_trade_size_usdc",
            "max_total_exposure_usdc",
            "max_daily_spend_usdc",
        }:
            setattr(params, key, float(value))
        elif key == "order_execution_mode":
            setattr(params, key, str(value).upper())
        else:
            setattr(params, key, value)

    if secrets.get("private_key"):
        params.private_key = secrets["private_key"]
    if secrets.get("api_key"):
        params.api_key = secrets["api_key"]
    if secrets.get("api_secret"):
        params.api_secret = secrets["api_secret"]
    if secrets.get("api_passphrase"):
        params.api_passphrase = secrets["api_passphrase"]

    return params


def apply_dashboard_overlay(settings: Settings, body: dict[str, Any]) -> None:
    overlay = load_runtime_overlay(settings)
    if "trading_active" in body and body["trading_active"] is not None:
        overlay["trading_active"] = bool(body["trading_active"])

    key_map = {
        "target_wallet": "target_wallet",
        "funder_address": "funder_address",
        "dry_run": "dry_run",
        "order_execution_mode": "order_execution_mode",
        "poll_interval_seconds": "poll_interval_seconds",
        "copy_trade_multiplier": "copy_trade_multiplier",
        "copy_max_trade_size_usdc": "copy_max_trade_size_usdc",
        "max_total_exposure_usdc": "max_total_exposure_usdc",
        "max_daily_spend_usdc": "max_daily_spend_usdc",
        "signature_type": "signature_type",
    }
    for incoming, internal in key_map.items():
        if incoming in body and body[incoming] is not None:
            overlay[internal] = body[incoming]

    save_runtime_overlay(settings, overlay)

    secrets = load_secrets(settings)
    if body.get("private_key"):
        secrets["private_key"] = str(body["private_key"]).strip()
    if body.get("api_key") is not None:
        secrets["api_key"] = str(body.get("api_key") or "").strip()
    if body.get("api_secret"):
        secrets["api_secret"] = str(body["api_secret"]).strip()
    if body.get("api_passphrase"):
        secrets["api_passphrase"] = str(body["api_passphrase"]).strip()
    if any(k in body for k in ("private_key", "api_key", "api_secret", "api_passphrase")):
        save_secrets(settings, secrets)
