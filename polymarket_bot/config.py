from __future__ import annotations

from functools import cached_property

from eth_account import Account
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    POLYMARKET_HOST: str = "https://clob.polymarket.com"
    POLYMARKET_DATA_API_HOST: str = "https://data-api.polymarket.com"
    POLYMARKET_WS_URL: str = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    CHAIN_ID: int = 137

    PRIVATE_KEY: str = Field(default="", repr=False)
    API_KEY: str = Field(default="", repr=False)
    API_SECRET: str = Field(default="", repr=False)
    API_PASSPHRASE: str = Field(default="", repr=False)
    FUNDER_ADDRESS: str = ""
    SIGNATURE_TYPE: int = 0

    TARGET_WALLET: str = ""
    ORDER_EXECUTION_MODE: str = "MARKET"
    DRY_RUN: bool = True
    POLL_INTERVAL_SECONDS: int = 5
    COPY_TRADE_MULTIPLIER: float = 0.5
    COPY_MAX_TRADE_SIZE_USDC: float = 50.0
    MAX_TOTAL_EXPOSURE_USDC: float = 250.0
    MAX_DAILY_SPEND_USDC: float = 200.0

    STRATEGY_ENABLED: bool = False
    STRATEGY_NAME: str = "momentum"
    STRATEGY_ASSET_IDS: str = ""
    STRATEGY_ORDER_AMOUNT_USDC: float = 10.0
    STRATEGY_LOOKBACK_POINTS: int = 20
    STRATEGY_ENTRY_THRESHOLD_BPS: float = 100.0
    STRATEGY_COOLDOWN_SECONDS: int = 300

    PRICE_EVENT_LOG_ENABLED: bool = False
    PRICE_EVENT_ASSET_IDS: str = ""

    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "runtime/polymarket-bot.log"
    STATE_FILE: str = "runtime/state.json"

    DASHBOARD_ENABLED: bool = True
    DASHBOARD_HOST: str = "0.0.0.0"
    DASHBOARD_PORT: int = 8000

    @cached_property
    def portfolio_address(self) -> str:
        if self.FUNDER_ADDRESS:
            return self.FUNDER_ADDRESS
        if self.PRIVATE_KEY:
            return Account.from_key(self.PRIVATE_KEY).address
        return ""

    @cached_property
    def strategy_asset_ids_list(self) -> list[str]:
        return [item.strip() for item in self.STRATEGY_ASSET_IDS.split(",") if item.strip()]

    @cached_property
    def price_event_asset_ids_list(self) -> list[str]:
        raw = [item.strip() for item in self.PRICE_EVENT_ASSET_IDS.split(",") if item.strip()]
        if raw:
            return raw
        return self.strategy_asset_ids_list

    def trading_enabled(self) -> bool:
        return not self.DRY_RUN and bool(self.PRIVATE_KEY)
