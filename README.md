# Polymarket Bot

Small Python bot for Polymarket that combines:

- Wallet copy-trading
- Configurable algorithmic strategy execution
- Risk controls
- Console and file logging
- Lightweight monitoring dashboard

It uses Polymarket's official APIs:

- `https://data-api.polymarket.com` for public trades and positions
- `py-clob-client` against `https://clob.polymarket.com` for authenticated order execution
- Official Polymarket market websocket for real-time strategy inputs

## Features

- Monitors a target wallet and mirrors newly detected `BUY` trades
- Supports a copy size multiplier such as `0.25x`, `0.5x`, or `1x`
- Enforces:
  - max trade size
  - max total exposure
  - max daily spend
- Supports `DRY_RUN=true` to log trades without placing them
- Logs to both stdout and `runtime/polymarket-bot.log`
- Persists bot state in `runtime/state.json`
- Includes a **control panel** at `/` (default port `8000`): start/stop trading, edit wallets and risk limits, dry-run toggle, market vs limit execution mode, live status tiles (total / executed / dry run / blocked / skipped / failed), and an activity feed. Settings persist under `runtime/bot_runtime.json`; optional `runtime/secrets.json` stores keys saved from the UI (gitignored).
- Optional **PRICE CHANGE EVENT** console logging when `PRICE_EVENT_LOG_ENABLED=true` and `PRICE_EVENT_ASSET_IDS` are set (see `polymarket_bot/event_log.py`).
- Includes a sample websocket-driven momentum strategy for experimentation

## Architecture

- `polymarket_bot/copy_trader.py`
  Polls Polymarket's public trade feed for the leader wallet and generates mirror signals.
- `polymarket_bot/strategy.py`
  Sample momentum strategy driven by the market websocket.
- `polymarket_bot/risk.py`
  Blocks trades that violate configured risk limits.
- `polymarket_bot/execution.py`
  Runs risk checks, dry-run mode, **market or limit** orders via `py-clob-client`, and records actions.
- `polymarket_bot/polymarket.py`
  CLOB client wrapper with structured `{success, message, response}` results.
- `polymarket_bot/runtime_params.py`
  Merges `.env` with dashboard-saved runtime config.
- `polymarket_bot/dashboard.py` + `dashboard_panel.html`
  Control panel UI and REST endpoints (`/api/status`, `/api/config`, `/api/control/start|stop`, `/api/risk/reset`).

## Setup

1. Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

2. Create a `.env` file from the example:

```bash
cp .env.example .env
```

3. Fill in the required values:

- `TARGET_WALLET`
- `PRIVATE_KEY`
- `FUNDER_ADDRESS` if you use a proxy wallet / safe
- `SIGNATURE_TYPE`
- risk limits and multiplier

## Configuration

Key settings from `.env`:

- `DRY_RUN`
  If `true`, the bot only logs what it would do.
- `COPY_TRADE_MULTIPLIER`
  Mirrors leader size as a USDC notional multiplier.
- `COPY_MAX_TRADE_SIZE_USDC`
  Per-trade cap.
- `MAX_TOTAL_EXPOSURE_USDC`
  Total exposure cap using live position values from Polymarket's public positions API.
- `MAX_DAILY_SPEND_USDC`
  Daily spend cap tracked in local bot state.
- `STRATEGY_ENABLED`
  Enables the built-in sample momentum strategy.
- `STRATEGY_ASSET_IDS`
  Comma-separated Polymarket token IDs to subscribe to on the websocket.

## Run

Validate config:

```bash
.venv/bin/python -m polymarket_bot.main --validate-config
```

Run the bot:

```bash
.venv/bin/python -m polymarket_bot.main
```

Or, after editable install:

```bash
.venv/bin/polymarket-bot
```

## Linux VPS

Example `systemd` service:

```ini
[Unit]
Description=Polymarket Trading Bot
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/polymarket-bot
ExecStart=/opt/polymarket-bot/.venv/bin/python -m polymarket_bot.main
Restart=always
RestartSec=5
EnvironmentFile=/opt/polymarket-bot/.env

[Install]
WantedBy=multi-user.target
```

## Notes

- The copy-trader mirrors newly detected `BUY` trades only. That matches the requirement to copy newly opened positions and avoids unsafe assumptions around automatically mirroring exits.
- The built-in strategy is intentionally simple and is meant as a clean starting point for experimentation and refinement.
- Live trading requires careful wallet, proxy, and signature configuration on Polymarket.
