from __future__ import annotations

from eth_account import Account

from polymarket_bot.config import Settings
from polymarket_bot.models import ExecutionRequest, RiskDecision
from polymarket_bot.polymarket import PolymarketDataAPI
from polymarket_bot.runtime_params import BotRuntimeParams
from polymarket_bot.state import StateStore


def portfolio_address_for(params: BotRuntimeParams) -> str:
    if params.funder_address:
        return params.funder_address
    if params.private_key:
        return Account.from_key(params.private_key).address
    return ""


class RiskManager:
    def __init__(self, settings: Settings, data_api: PolymarketDataAPI, state: StateStore) -> None:
        self.settings = settings
        self.data_api = data_api
        self.state = state

    async def current_exposure_usdc(self, params: BotRuntimeParams) -> float:
        wallet = portfolio_address_for(params)
        if not wallet:
            return 0.0
        positions = await self.data_api.get_positions(wallet)
        exposure = round(sum(float(position.get("currentValue", 0.0)) for position in positions), 6)
        self.state.state["last_exposure_usdc"] = exposure
        self.state._save()
        return exposure

    async def check(self, request: ExecutionRequest, params: BotRuntimeParams) -> RiskDecision:
        reasons: list[str] = []

        if request.amount_usdc <= 0:
            reasons.append("trade amount must be greater than zero")

        if request.amount_usdc > params.copy_max_trade_size_usdc:
            reasons.append("trade exceeds max trade size")

        current_exposure = await self.current_exposure_usdc(params)
        projected_exposure = current_exposure + request.amount_usdc
        if projected_exposure > params.max_total_exposure_usdc:
            reasons.append("trade exceeds max total exposure")

        daily_spend = self.state.get_daily_spend()
        projected_daily_spend = daily_spend + request.amount_usdc
        if projected_daily_spend > params.max_daily_spend_usdc:
            reasons.append("trade exceeds max daily spend")

        return RiskDecision(
            allowed=not reasons,
            reasons=reasons,
            current_exposure_usdc=current_exposure,
            projected_exposure_usdc=projected_exposure,
            projected_daily_spend_usdc=projected_daily_spend,
        )
