from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from polymarket_bot.models import ActionRecord


class StateStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state = self._load()

    def _default_state(self) -> dict[str, Any]:
        return {
            "seen_trade_ids": [],
            "daily_spend": {},
            "recent_actions": [],
            "stats": {
                "copied_trades_detected": 0,
                "strategy_signals": 0,
                "executed_trades": 0,
                "dry_run_trades": 0,
                "blocked_trades": 0,
                "skipped_trades": 0,
                "failed_trades": 0,
                "risk_rejections": 0,
            },
        }

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            state = self._default_state()
            self._save(state)
            return state

        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if self._migrate_stats(state):
                self._save(state)
            return state
        except json.JSONDecodeError:
            state = self._default_state()
            self._save(state)
            return state

    def _migrate_stats(self, state: dict[str, Any]) -> bool:
        stats = state.setdefault("stats", {})
        dirty = False
        if "blocked_trades" not in stats and stats.get("risk_rejections"):
            stats["blocked_trades"] = int(stats["risk_rejections"])
            dirty = True
        for key, default in (
            ("blocked_trades", 0),
            ("skipped_trades", 0),
            ("failed_trades", 0),
        ):
            if key not in stats:
                stats[key] = default
                dirty = True
        if "risk_rejections" not in stats:
            stats["risk_rejections"] = int(stats.get("blocked_trades", 0))
            dirty = True
        return dirty

    def _save(self, state: dict[str, Any] | None = None) -> None:
        payload = state if state is not None else self.state
        self.path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    def has_seen_trade(self, trade_id: str) -> bool:
        return trade_id in self.state["seen_trade_ids"]

    def mark_trade_seen(self, trade_id: str) -> None:
        seen = self.state["seen_trade_ids"]
        if trade_id not in seen:
            seen.append(trade_id)
            self.state["seen_trade_ids"] = seen[-1000:]
            self._save()

    def get_daily_spend(self, date_key: str | None = None) -> float:
        if date_key is None:
            date_key = datetime.now(timezone.utc).date().isoformat()
        return float(self.state["daily_spend"].get(date_key, 0.0))

    def add_daily_spend(self, amount_usdc: float) -> None:
        date_key = datetime.now(timezone.utc).date().isoformat()
        current = self.get_daily_spend(date_key)
        self.state["daily_spend"][date_key] = round(current + amount_usdc, 6)
        self._save()

    def increment_stat(self, name: str, amount: int = 1) -> None:
        stats = self.state["stats"]
        stats[name] = int(stats.get(name, 0)) + amount
        if name == "blocked_trades":
            stats["risk_rejections"] = stats["blocked_trades"]
        self._save()

    def reset_risk_counters(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        self.state["daily_spend"][today] = 0.0
        self._save()

    def record_action(self, action: ActionRecord) -> None:
        records = self.state["recent_actions"]
        records.append(action.to_dict())
        self.state["recent_actions"] = records[-200:]
        self._save()

    def recent_actions(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(reversed(self.state["recent_actions"][-limit:]))
