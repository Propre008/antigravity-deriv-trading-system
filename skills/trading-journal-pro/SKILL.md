---
name: trading-journal-pro
description: >-
  Logs, closes, and audits live prop-firm trades ($10 capital, $2/trade = 1R) in
  TradingJournal_Pro (CSV, Markdown sheets, screenshots, HTML dashboard). Not for live chart scanning.
---

# Purpose

Operate the user's local prop-firm trading journal at `c:\Users\vaned\Desktop\TradingJournal_Pro` using `scripts/journal.py` to log validated trades, attach TradingView Before/After screenshots, close positions with exact `R` / `USD` / discipline grading, enforce `$10` capital (`$2/trade = 1R`) risk guardrails, and regenerate the interactive `dashboard.html`.

# Account Rules (`config.json`)

- Initial capital: `$10.00` (100% dedicated risk capital, floor `$0.00`)
- Fixed unit risk (`1R`): `$2.00` per trade (5 initial bullets)
- Max trades/day: Dynamic — strictly driven by `SETUP VALIDÉ` quality (soft tilt warning at `-2R` daily or `2` consecutive losses; hard `STOP` if equity `< $2.00`)
- Minimum planned `R:R`: `≥ 2.0` (`TP2`)

# Steps

## 1. Logging a New Trade (`open`)
ONLY log a trade after the user confirms they took (or explicitly asks to record) the position:
1. Run `python "c:\Users\vaned\Desktop\TradingJournal_Pro\scripts\journal.py" open` with exact `--symbol`, `--direction`, `--entry`, `--sl`, `--tp1`, `--tp2`, `--timeframe`, `--session`, `--mode` (`INDICATEURS_PA` or `PA_PUR_TRACES`), `--quantum-score`, `--adx`, `--mtf`, `--screenshot-before` (if a host-verified TradingView capture exists), and `--notes`.
2. Report the assigned `trade_id`, planned `R:R`, remaining `$2` bullets, and any guardrail warning emitted by the CLI.

## 2. Closing a Trade (`close`) or Cancelling (`cancel`)
1. Run `python "c:\Users\vaned\Desktop\TradingJournal_Pro\scripts\journal.py" close --id <TRADE_ID>` with `--exit` (or exact `--pnl-usd` / `--realized-r` when partial TP1/BE or slippage applies), `--grade` (`A+`..`F`), `--rule-followed` (`YES`/`NO`), `--mistake-tag`, optional `--mfe-r` / `--mae-r`, `--screenshot-after`, and post-mortem `--notes`.
2. For unfilled pending orders, run `cancel --id <TRADE_ID>` so PnL stays untouched.

## 3. Prop-Firm Audit & Dashboard (`stats` / `build-dashboard`)
1. Run `python "c:\Users\vaned\Desktop\TradingJournal_Pro\scripts\journal.py" stats` (or `--json` for deep breakdowns by index, Jump vs Smooth family, session, mode, and mistake cost).
2. `open`, `close`, and `cancel` automatically rebuild `c:\Users\vaned\Desktop\TradingJournal_Pro\dashboard.html`. Provide a clickable `file://` link to `dashboard.html` and the generated Markdown sheet in `entries/`.

# Do NOT

- Do NOT log hypothetical or unexecuted scanner setups into `data/trades.csv` without user confirmation.
- Do NOT coerce missing exit/MFE/MAE/ADX values (`N/D` / empty) to `0`.
- Do NOT edit `data/trades.csv` blindly when `scripts/journal.py` handles atomic updates, Markdown sync, and dashboard regeneration.
- Do NOT use this skill to scan TradingView charts (use `tradingview-multi-scanner`) or run Python backtests (use `trading-sniper-v8`).
