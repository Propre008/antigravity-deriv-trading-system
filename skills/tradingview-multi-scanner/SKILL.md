---
name: tradingview-multi-scanner
description: >-
  Scans multiple indices live on TradingView via browser using Antigravity SMC Pro
  V2.1, Ichimoku, or naked PA with manual S/R/SMC drawings. Not for CLI backtests.
---

# Purpose

Scan a targeted basket of indices and assets live on the user's logged-in TradingView account using the `browser` subagent, combining the `SMC QUANTUM PRO V3.0` dashboard (`Antigravity SMC - Universal Pro V2.1`) and `Ichimoku (9, 26, 52, 26)` — with full ability to hide inconsistent/noisy indicators and draw clean Support/Resistance, Orderflow liquidity, and SMC zones directly on the chart — ranking candidates and returning only verified, high-confluence trade plans.

# Stack & References

- Exact 2-indicator daily stack and 16 input parameters: [references/indicator_preset.md](references/indicator_preset.md)
- Default customizable multi-index watchlist: [references/watchlist.yaml](references/watchlist.yaml)

# Steps

## 1. Pre-flight Chart Verification (Once per Session)

1. Reuse any active TradingView `browser` subagent via `send_message`; otherwise launch `invoke_subagent` (`TypeName: "browser"`, `Model: "flash"`) on `https://www.tradingview.com/chart/`.
2. Confirm the user is logged into TradingView (`vaneduracell15`) so personal Pine script `Antigravity SMC - Universal Pro V2.1` is accessible. If in guest mode, pause and ask the user to sign in directly in the browser pane.
3. Confirm ONLY the 2 daily indicators are loaded (respecting TradingView Basic's 2-indicator limit; remove default `Vol` / `Vol · Ticks` if present):
   - Built-in `Ichimoku (9, 26, 52, 26)` with `Lagging Span` (Chikou) hidden.
   - `Antigravity SMC - Universal Pro V2.1` aligned to the exact parameters in [references/indicator_preset.md](references/indicator_preset.md).
4. Confirm the symbol list to scan (3 to 8 symbols per pass — use the user's requested list, or ask / fall back to [references/watchlist.yaml](references/watchlist.yaml) if confirmed).

## 2. Pass 1 — Fast `5m` Triage Across the Basket

Switch symbols directly inside the open TradingView tab (never reload the page or reset indicators). On **`5m`**, wait 2–3 seconds per symbol for `SMC QUANTUM PRO V3.0` to compute and record:
- Exact live price and candle OHLC.
- `Ichimoku`: price vs Kumo (`Above` / `Inside` / `Below`, cloud color) and `Tenkan` vs `Kijun`.
- `SMC QUANTUM PRO V3.0`: `Session & Timing`, `Cycle SMC`, `Quantum Score`, `ADX`, `Inst. Volume`, `MTF Alignment`, `Confluence (FVG+Disp)`.
- Nearest unmitigated `BEAR FVG` / `BULL FVG` / `OB` and yellow structural pivot.

Classify every scanned symbol:
- **`HOT` (drill down in Pass 2):** `Cycle SMC` ≠ `1. ZONE NEUTRE`, OR `Confluence = ACTIVE`, OR (`ADX ≥ 23` + `Quantum Score ≥ 65%` + price reacting at an active FVG/OB aligned with Kumo and `MTF Alignment`).
- **`EN CHAUFFE` (watchlist):** Aligned HTF bias near a key FVG/OB or pivot, missing 1–2 confirmations (e.g., `ADX < 23` or `Zone Neutre`).
- **`NO-TRADE` (skip):** Inside Kumo chop, `ADX < 18`, conflicting `MTF Alignment`, or far from any SMC zone.

## 3. Pass 2 — Deep MTF Drill-Down on Top 1–2 `HOT` Candidates

For the Top 1–2 `HOT` symbols only:
1. Inspect **`4h` → `1h` → `15m` → `5m` → `1m`** in sequence (2–3s settle per timeframe).
2. Leave the tab unobstructed on the active execution timeframe (`5m`, or `1m` if an active Step 4 / pullback trigger is occurring) so `BROWSER_HOST_FACTS` captures `latest_screenshot`.
3. **Mandatory visual verification:** Read `latest_screenshot` via `read_file` and cross-check every metric against `BROWSER_HOST_FACTS` before emitting a verdict.

## 3B. Fallback / Override — Mode Price Action Pur & Tracés Manuels

When indicators become inconsistent, contradictory, lagging, or visually cluttered (e.g., `MTF Alignment` contradicts clear HTF swing structure, `Cycle SMC` remains stuck in `1. ZONE NEUTRE` despite a clean BOS/CHoCH/liquidity sweep, flat Kumo twist, or stacked boxes obscuring candles — or whenever requested by the user):
1. **HIDE, NEVER REMOVE** one or both indicators via the **eye icon** (`Hide`) in the top-left legend so all 16 custom `Antigravity SMC` parameters stay intact.
2. Read naked Price Action across HTF (`4h`/`1h`/`15m`) and LTF (`5m`/`1m`), then use TradingView's native drawing tools to plot directly on the chart:
   - **Supports & Résistances clés** (Horizontal Line / Ray: swing highs/lows, major flip levels, session highs/lows).
   - **Zones Orderflow & Liquidité** (Equal Highs `EQH` / Equal Lows `EQL`, liquidity sweeps / stop hunts, range POC / extremes).
   - **Structure SMC manuelle** (Rectangle for unmitigated Order Blocks, Fair Value Gaps, Breaker Blocks, Supply/Demand; Trendline / BOS-CHoCH markers; Long/Short Position tool for Entry/SL/TP on validated setups).
3. Optionally re-show indicators (eye icon) to compare confluence, or keep them hidden if naked PA + manual drawings provide cleaner execution clarity. Always capture a fresh `latest_screenshot` and inspect it via `read_file`.

## 4. Strict Setup Validation Matrix (`precision-absolue`)

Assign one explicit status per symbol (and explicitly tag the analysis mode: `Indicateurs + PA` or `Price Action Pur / Tracés Manuels`):
- **`SETUP VALIDÉ`** — ALL conditions must hold simultaneously:
  1. **HTF Confluence:** `15m` and `1h` structure (Kumo + `MTF Alignment`, OR verified naked HTF BOS/trend/S&R when indicators are hidden for inconsistency) agree with trade direction (strict counter-trend veto against strong HTF trend).
  2. **Confirmed Trigger:** Execution TF (`5m`, or `1m` aligned with `5m`) shows either:
     - *Mode Indicateurs :* `Antigravity SMC` Step 4 / `Confluence (FVG+Disp) = ACTIVE` / active signal, OR confirmed candle close rejecting/breaking an FVG, OB, or yellow structural pivot with `Tenkan` aligned with `Kijun` and price cleanly outside Kumo (`ADX ≥ 23`).
     - *Mode Price Action Pur (indicateurs masqués pour incohérence) :* clear liquidity sweep (`EQH`/`EQL` or key S/R sweep) + impulsive displacement / CHoCH or BOS candle close + retest/rejection on a drawn OB, FVG, or Orderflow S/R level (never dead low-volatility chop).
  3. **Risk/Reward:** Executable `R:R ≥ 1:2` to `TP2` with structural SL (beyond swept swing / OB / FVG + `1 × ATR` buffer), `TP1` (Break-Even), and `TP2` (HTF liquidity/FVG/S&R).
  4. **Host Evidence:** Visual screenshot verified via `read_file`.
- **`EN CHAUFFE`:** Directional bias valid, but ≥ 1 trigger or filter missing (state exact missing condition and invalidation level).
- **`NO-TRADE`:** Compression/chop (`ADX < 20`, flat inside Kumo, or indecisive micro-range), conflicting MTF, or no clean structural zone.

## 5. Autonomous A+ Execution & Continuous Hunt Mode (`/goal` or `/schedule`)

- **Proactive execution (default):** Whenever an **A+ high-probability setup** (`SETUP VALIDÉ`) or imminent A+ trigger zone (`EN CHAUFFE`) is found, act **directly without asking permission first** — switch to Mode Price Action Pur (hide via eye icon if indicators conflict/clutter), plot exact S/R, Orderflow liquidity, OB/FVG, and the Long/Short Position tool directly on TradingView, and monitor until closed-candle confirmation. (Still enforce strict zero-false-signal criteria and never promise guaranteed outcomes; always respect fixed `$2 = 1R` SL discipline.)
- When running under `/goal` (or recurring `/schedule`) and no symbol is `SETUP VALIDÉ` yet:
  - Use the zero-quota Python sentinel (Section 5B) or `schedule` (`DurationSeconds: 180` to `300`, `TimerCondition: "any"`) synced to `5m` candle closes rather than repeating expensive 14-symbol browser passes.

## 5B. Zero-Quota Sentinel + Zero-Latency Alert & Anti-Chase Protocol (`A+` / `B+`)

For continuous monitoring of the 14 verified Deriv indices without burning browser/vision quota or missing fast impulses (especially on Jump / high-volatility indices):

1. **Stage 1 — Local WebSocket Sentinel (`0%` browser quota):**
   - Run `c:\Users\vaned\Desktop\TradingJournal_Pro\scripts\scan_14_deriv.py --watch` (checks 200×5m + 50×1h bars at each `5m` candle close in ~2–5s). Keep the browser closed/idle while `A+: 0 | B+: 0`.
   - **Pre-Staging (`PULLBACK`):** Whenever an index enters `PULLBACK` (`ADX ≥ 23`, outside Kumo, pulling back into FVG/OB/Tenkan), report its `pre_stage_watch` level immediately so the trader can prepare that single chart *before* the breakout fires.
2. **Zero-Latency Alert First (`<15s`, Same Turn):**
   - The instant Stage 1 wakes on a closed `5m` **`A+`** (`score ≥ 85`) or **`B+`** (`1` soft tolerance + full safety core `outside Kumo + DI aligned + closed trigger + R:R ≥ 2.0`), **NEVER stall 5–6 minutes drawing on TradingView first**.
   - In the **very same turn**, immediately output the **Instant Price Ticket** (`Actif`, `Tier A+/B+`, `Entry`, `SL`, `TP1`, `TP2`, `R:R`, `Extension ATR`, `1R = $2` risk reminder) while waking the idle `browser` subagent in parallel for a **lean Stage 2 check (`MAX 4 steps`)** on that 1 ticker only.
3. **Anti-Chase & Auto-Expiry Guard (`MANQUÉ / EXPIRÉ`):**
   - Check live drift before plotting or validating entry: if `TP1` was already touched during loading, live price drifted **`> 0.40 × ATR(15)`** past `entry_est` (dropping executable `R:R < 2.0`), or `Tenkan`/`Kijun` already trailed past the old entry/SL zone, immediately mark **`MANQUÉ / EXPIRÉ — NE PAS CHASSER`**, do NOT plot a stale chase setup, keep `trades.csv` untouched, and re-arm `--watch`.
4. **Beginner Pedagogy & Truthfulness (`precision-absolue`):**
   - Explain key levels (`Kumo`, `Tenkan/Kijun`, `FVG/OB`, `Plafond/Sol`, `ADX`, `Spread`, `R:R`) intuitively as if coaching a beginner, strictly distinguishing verified facts (`CONFIRMÉ`) from unverified broker lot/ticket items (`À VALIDER`).

## 6. Structured Output Format

Always deliver:
1. **Ranking Table** (sorted `SETUP VALIDÉ` → `EN CHAUFFE` → `NO-TRADE`):
   `| Symbole | Prix | UT | Mode | Cycle SMC / Structure | Score / ADX | MTF | Statut |`
2. **Detailed Trade Plan** for every `SETUP VALIDÉ` (and conditional plan for the #1 `EN CHAUFFE` candidate): Mode (`Indicateurs + PA` vs `PA Pur / Tracés Manuels`), Direction, Trigger/Entry, Structural SL, TP1 (BE), TP2, Invalidation, and Evidence Status (`CONFIRMÉ` / `EN ATTENTE`).

# Do NOT

- Do NOT emit `SETUP VALIDÉ` without reading the host-verified `latest_screenshot` via `read_file`.
- Do NOT remove (delete) indicators when switching to naked PA — ALWAYS **hide** them via the eye icon so custom inputs are preserved.
- Do NOT validate setups during dead compression/chop (`ADX < 23` in Mode Indicateurs, or flat indecisive range in Mode PA Pur) or against a strong HTF trend.
- Do NOT delete, rename, or overwrite the user's saved TradingView layout (`Anonyme`) without explicit permission.
- Do NOT kill the idle `browser` subagent between scans; reuse it via `send_message`.
- Do NOT bypass TradingView login walls, upgrade paywalls, or CAPTCHAs.
- Do NOT use shell `sleep` loops inside agent turns for monitoring; use `scan_14_deriv.py --watch` (background local sentinel) or `schedule`.
- Do NOT wait 5+ minutes plotting in the browser before notifying the user of an `A+`/`B+` sentinel alert; send the Instant Price Ticket in the same turn first, then run a lean Stage 2 check.
- Do NOT plot or validate an `A+`/`B+` signal after an impulse has already tagged `TP1`, drifted `> 0.40 × ATR(15)` past entry (executable `R:R < 2.0`), or been overtaken by `Tenkan`/`Kijun` — mark it `MANQUÉ / EXPIRÉ — NE PAS CHASSER` and re-arm `--watch`.
- Do NOT use this skill for Python CLI backtests, CSV files, or offline quantitative analysis (use `trading-sniper-v8`).
