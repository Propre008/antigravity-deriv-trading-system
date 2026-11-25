#!/usr/bin/env python3
"""
Zero-Quota 14-Index Deriv Pre-Scanner & Autonomous Sentinel v2.1.

Features:
  - Fetches 200 x 5m bars + 50 x 1h bars for all 14 verified Deriv indices over
    TradingView's WebSocket (`0%` browser/LLM quota while monitoring).
  - Exact Antigravity SMC V2.1 parity: ADX(14), ATR(15), Ichimoku (9,26,52,26),
    RSI 1h(9) [25..68], 180-bar unmitigated FVG/OB zones (`High/Low + 0.5*ATR15`),
    closed-candle confirmation, and structural obstacle R:R >= 2.0.
  - Strict `N/D` preservation (`None`, never silently coerced to `0`).
  - Validates both `A+` (strict) and `B+` (1 soft tolerance + full safety core).
  - `--watch` mode: monitors every 5m candle close silently and exits with code 0
    the moment an `A+` or `B+` setup is confirmed to wake the agent.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import websockets

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

TV_WS_URL = "wss://data.tradingview.com/socket.io/websocket?type=chart"
ROOT_DIR = Path(__file__).resolve().parent.parent
LOCAL_WATCHLIST_PATH = ROOT_DIR / "skills" / "tradingview-multi-scanner" / "references" / "watchlist.yaml"
HOME_WATCHLIST_PATH = (
    Path.home() / ".gemini" / "config" / "skills" / "tradingview-multi-scanner" / "references" / "watchlist.yaml"
)
WATCHLIST_PATH = LOCAL_WATCHLIST_PATH if LOCAL_WATCHLIST_PATH.exists() else HOME_WATCHLIST_PATH
OUTPUT_PATH = ROOT_DIR / "data" / "latest_scan_14.json"
WATCHER_LOG_PATH = ROOT_DIR / "data" / "watcher.log"

MAX_MIN_LOT_RISK_USD = 6.00
TARGET_RISK_USD = 2.50
ADX_STRICT_MIN = 22.0
ADX_1H_MIN = 18.0
EXTENSION_MAX_ATR = 0.40
BOS_OPEN_MAX_TENKAN_ATR = 1.15
BOS_CLOSE_MAX_TENKAN_ATR = 2.00
BOS_CLOSE_MAX_KIJUN_ATR = 3.55
PULLBACK_CLOSE_MAX_TENKAN_ATR = 1.35
RSI_5M_BUY_MAX = 69.0
RSI_5M_SELL_MIN = 31.0
RSI_5M_SELL_CRASH_MIN = 24.0
RSI_1H_MIN = 22.0
RSI_1H_MAX = 75.0
RSI_1H_TREND_MIN = 20.0
RSI_1H_TREND_MAX = 80.0
ALERT_COOLDOWN_S = 1800

FALLBACK_WATCHLIST = [
    {"rank": 1, "name": "Volatility 50 (1s) Index", "symbol": "DERIV:VOLATILITY_50_1S_INDEX", "deriv_code": "1HZ50V", "min_lot": 0.005, "contract_size": 1.0},
    {"rank": 2, "name": "Volatility 100 Index", "symbol": "DERIV:VOLATILITY_100_INDEX", "deriv_code": "R_100", "min_lot": 1.0, "contract_size": 1.0},
    {"rank": 3, "name": "Step Index", "symbol": "DERIV:STEP_INDEX", "deriv_code": "STEP_INDEX", "min_lot": 0.1, "contract_size": 10.0},
    {"rank": 4, "name": "Volatility 10 (1s) Index", "symbol": "DERIV:VOLATILITY_10_1S_INDEX", "deriv_code": "1HZ10V", "min_lot": 0.5, "contract_size": 1.0},
    {"rank": 5, "name": "Volatility 15 (1s) Index", "symbol": "DERIV:VOLATILITY_15_1S_INDEX", "deriv_code": "1HZ15V", "min_lot": 0.2, "contract_size": 1.0},
    {"rank": 6, "name": "Volatility 30 (1s) Index", "symbol": "DERIV:VOLATILITY_30_1S_INDEX", "deriv_code": "1HZ30V", "min_lot": 0.2, "contract_size": 1.0},
    {"rank": 7, "name": "Volatility 25 Index", "symbol": "DERIV:VOLATILITY_25_INDEX", "deriv_code": "R_25", "min_lot": 0.5, "contract_size": 1.0},
    {"rank": 8, "name": "Volatility 75 Index", "symbol": "DERIV:VOLATILITY_75_INDEX", "deriv_code": "R_75", "min_lot": 0.01, "contract_size": 1.0},
    {"rank": 9, "name": "Volatility 10 Index", "symbol": "DERIV:VOLATILITY_10_INDEX", "deriv_code": "R_10", "min_lot": 0.5, "contract_size": 1.0},
    {"rank": 10, "name": "Volatility 50 Index", "symbol": "DERIV:VOLATILITY_50_INDEX", "deriv_code": "R_50", "min_lot": 4.0, "contract_size": 1.0},
    {"rank": 11, "name": "Volatility 75 (1s) Index", "symbol": "DERIV:VOLATILITY_75_1S_INDEX", "deriv_code": "1HZ75V", "min_lot": 0.05, "contract_size": 1.0},
    {"rank": 12, "name": "Jump 10 Index", "symbol": "DERIV:JUMP_10_INDEX", "deriv_code": "JD10", "min_lot": 0.01, "contract_size": 1.0},
    {"rank": 13, "name": "Jump 75 Index", "symbol": "DERIV:JUMP_75_INDEX", "deriv_code": "JD75", "min_lot": 0.01, "contract_size": 1.0},
    {"rank": 14, "name": "Jump 100 Index", "symbol": "DERIV:JUMP_100_INDEX", "deriv_code": "JD100", "min_lot": 0.1, "contract_size": 1.0},
    {"rank": 15, "name": "Volatility 150 (1s) Index", "symbol": "DERIV:VOLATILITY_150_1S_INDEX", "deriv_code": "1HZ150V", "min_lot": 1.0, "max_lot": 50.0, "contract_size": 1.0},
    {"rank": 16, "name": "Volatility 5 (1s) Index", "symbol": "DERIV:VOLATILITY_5_1S_INDEX", "deriv_code": "1HZ5V", "min_lot": 0.05, "max_lot": 150.0, "contract_size": 1.0},
    {"rank": 17, "name": "Volatility 250 (1s) Index", "symbol": "DERIV:VOLATILITY_250_1S_INDEX", "deriv_code": "1HZ250V", "min_lot": 10.0, "max_lot": 50.0, "contract_size": 1.0},
]

_FALLBACK_SPECS_BY_CODE = {
    item["deriv_code"]: (
        float(item["min_lot"]),
        float(item["contract_size"]),
        float(item["max_lot"]) if item.get("max_lot") is not None else None,
    )
    for item in FALLBACK_WATCHLIST
}

_TWO_SEC_TWINS = {"R_5", "R_10", "R_15", "R_25", "R_30", "R_50", "R_75", "R_90", "R_100"}
_ONE_SEC_TWINS = {"1HZ5V", "1HZ10V", "1HZ15V", "1HZ25V", "1HZ30V", "1HZ50V", "1HZ75V", "1HZ90V", "1HZ100V"}
_ONE_SEC_ONLY = {"1HZ150V", "1HZ250V"}


def get_mt5_asset_meta(meta: dict[str, Any]) -> dict[str, str]:
    """Return exact Deriv MT5 symbol name, explicit tick-speed badge ([2s]/[1s]), and twin warning."""
    code = str(meta.get("deriv_code", "")).upper().strip()
    name = str(meta.get("name", code)).strip()
    symbol = str(meta.get("symbol", "")).upper().strip()

    if code in _TWO_SEC_TWINS or (symbol.startswith("DERIV:VOLATILITY_") and "_1S_" not in symbol):
        return {
            "mt5_name": name,
            "tick_badge": "2s",
            "twin_warning": "2s STANDARD — PAS le (1s) !",
        }
    if code in _ONE_SEC_TWINS or (code.startswith("1HZ") and code not in _ONE_SEC_ONLY):
        return {
            "mt5_name": name,
            "tick_badge": "1s",
            "twin_warning": "1s — PAS le 2s !",
        }
    if code in _ONE_SEC_ONLY or "_1S_" in symbol or "(1S)" in name.upper():
        return {
            "mt5_name": name,
            "tick_badge": "1s",
            "twin_warning": "1s",
        }
    if code == "STEP_INDEX" or "STEP" in symbol:
        return {
            "mt5_name": name or "Step Index",
            "tick_badge": "STEP",
            "twin_warning": "Step 0.1",
        }
    if code.startswith("JD") or "JUMP" in symbol:
        return {
            "mt5_name": name,
            "tick_badge": "JUMP",
            "twin_warning": "Jump Index",
        }
    return {"mt5_name": name, "tick_badge": "", "twin_warning": ""}


def make_alert_key(symbol: str, closed_bar_ts: float | int, direction: str) -> str:
    """Build canonical dedup/cooldown key `SYMBOL|BAR_TS|DIRECTION`."""
    return f"{symbol}|{int(float(closed_bar_ts))}|{direction.upper()}"


def is_signal_in_cooldown(
    sent_keys: list[str],
    symbol: str,
    direction: str,
    closed_bar_ts: float | int,
    cooldown_s: float = ALERT_COOLDOWN_S,
) -> bool:
    """Return True if exact bar was alerted or same symbol+direction fired within `cooldown_s` (30m)."""
    target_sym = str(symbol)
    target_dir = str(direction or "").upper()
    target_ts = float(closed_bar_ts)
    for raw_key in sent_keys:
        parts = str(raw_key).split("|")
        if len(parts) < 2 or parts[0] != target_sym:
            continue
        try:
            prev_ts = float(parts[1])
        except ValueError:
            continue
        prev_dir = parts[2].upper() if len(parts) >= 3 else ""
        if int(prev_ts) == int(target_ts):
            return True
        if prev_dir and target_dir and prev_dir != target_dir:
            continue
        if abs(target_ts - prev_ts) < cooldown_s:
            return True
    return False


def compute_lot_risk(
    meta: dict[str, Any],
    entry_est: float | None,
    sl_est: float | None,
    target_risk_usd: float = TARGET_RISK_USD,
    max_min_lot_risk_usd: float = MAX_MIN_LOT_RISK_USD,
) -> dict[str, Any]:
    """Compute real Deriv min-lot USD risk and suggested lot size (capped by MT5 max_lot) for a 1R=$2.50 budget (max $6.00)."""
    code = str(meta.get("deriv_code", ""))
    fb_lot, fb_cs, fb_max = _FALLBACK_SPECS_BY_CODE.get(code, (None, None, None))
    min_lot = float(meta["min_lot"]) if meta.get("min_lot") is not None else fb_lot
    cs = float(meta["contract_size"]) if meta.get("contract_size") is not None else fb_cs
    max_lot = float(meta["max_lot"]) if meta.get("max_lot") is not None else fb_max
    if min_lot is None or cs is None or entry_est is None or sl_est is None:
        return {
            "min_lot": min_lot,
            "max_lot": max_lot,
            "contract_size": cs,
            "min_lot_risk_usd": None,
            "suggested_lot_2usd": None,
            "est_risk_at_suggested_lot": None,
            "risk_ok_2usd": None,
        }
    sl_dist = abs(entry_est - sl_est)
    if sl_dist <= 0 or min_lot <= 0 or cs <= 0:
        return {
            "min_lot": min_lot,
            "max_lot": max_lot,
            "contract_size": cs,
            "min_lot_risk_usd": None,
            "suggested_lot_2usd": None,
            "est_risk_at_suggested_lot": None,
            "risk_ok_2usd": None,
        }
    min_lot_risk = round(sl_dist * min_lot * cs, 2)
    raw_lot = target_risk_usd / (sl_dist * cs)
    steps = max(1, int(raw_lot // min_lot))
    lot_decimals = len(f"{min_lot:g}".split(".")[1]) if "." in f"{min_lot:g}" else 0
    suggested_lot = round(steps * min_lot, lot_decimals)
    if max_lot is not None and max_lot >= min_lot and suggested_lot > max_lot:
        max_steps = max(1, int(max_lot // min_lot))
        suggested_lot = round(max_steps * min_lot, lot_decimals)
    est_risk = round(suggested_lot * cs * sl_dist, 2)
    return {
        "min_lot": min_lot,
        "max_lot": max_lot,
        "contract_size": cs,
        "min_lot_risk_usd": min_lot_risk,
        "suggested_lot_2usd": suggested_lot,
        "est_risk_at_suggested_lot": est_risk,
        "risk_ok_2usd": bool(min_lot_risk <= max_min_lot_risk_usd),
    }


def load_verified_deriv_watchlist(path: Path = WATCHLIST_PATH) -> list[dict[str, Any]]:
    """Parse verified `DERIV:*` entries from local `skills/` or home `.gemini` `watchlist.yaml`."""
    candidates = [path, LOCAL_WATCHLIST_PATH, HOME_WATCHLIST_PATH]
    resolved = next((p for p in candidates if p.exists()), None)
    if resolved is None:
        return FALLBACK_WATCHLIST
    path = resolved

    items: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    in_deriv_section = False

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("deriv_cfd_under_1usd:"):
            in_deriv_section = True
            continue
        if in_deriv_section and stripped and not stripped.startswith("#") and raw_line.startswith("  ") and not raw_line.startswith("    "):
            break
        if not in_deriv_section or not stripped or stripped.startswith("#"):
            continue

        if stripped.startswith("- rank:"):
            if current and current.get("verified") is True and str(current.get("symbol", "")).startswith("DERIV:"):
                items.append(current)
            current = {"rank": int(stripped.split(":", 1)[1].strip())}
        elif current is not None and ":" in stripped:
            key, val = [p.strip() for p in stripped.split(":", 1)]
            val = val.strip('"').strip("'")
            if key in ("name", "symbol", "deriv_code"):
                current[key] = val
            elif key in ("min_lot", "max_lot", "contract_size"):
                current[key] = float(val)
            elif key == "verified":
                current[key] = val.lower() == "true"

    if current and current.get("verified") is True and str(current.get("symbol", "")).startswith("DERIV:"):
        items.append(current)

    return items if len(items) >= len(FALLBACK_WATCHLIST) else FALLBACK_WATCHLIST


def _tv_wrap(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, separators=(",", ":"))
    return f"~m~{len(body)}~m~{body}"


async def _fetch_socket_batch(
    requests_spec: list[tuple[str, str, int]],
    timeout_s: float = 18.0,
) -> dict[tuple[str, str], list[dict[str, float]]]:
    """Fetch `(symbol, timeframe, count)` series over a single TradingView WebSocket with full receive deadline."""
    results: dict[tuple[str, str], list[dict[str, float]]] = {}
    for attempt in range(3):
        remaining_specs = [s for s in requests_spec if (s[0], s[1]) not in results]
        if not remaining_specs:
            break
        session_map: dict[str, tuple[str, str]] = {}
        try:
            async with websockets.connect(
                TV_WS_URL,
                origin="https://www.tradingview.com",
                user_agent_header="Mozilla/5.0",
                open_timeout=20,
                max_size=16 * 1024 * 1024,
            ) as ws:
                await ws.recv()
                await ws.send(_tv_wrap({"m": "set_auth_token", "p": ["unauthorized_user_token"]}))

                for idx, (symbol, tf, count) in enumerate(remaining_specs, 1):
                    cs = f"cs_{attempt}_{tf}_{idx}"
                    session_map[cs] = (symbol, tf)
                    sym_arg = "=" + json.dumps({"symbol": symbol, "adjustment": "splits"})
                    await ws.send(_tv_wrap({"m": "chart_create_session", "p": [cs, ""]}))
                    await ws.send(_tv_wrap({"m": "resolve_symbol", "p": [cs, "sds_sym_1", sym_arg]}))
                    await ws.send(_tv_wrap({"m": "create_series", "p": [cs, "sds_1", "s1", "sds_sym_1", tf, count, ""]}))

                deadline = time.monotonic() + timeout_s
                while len(results) < len(requests_spec):
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=rem)
                    except asyncio.TimeoutError:
                        break

                    for part in re.split(r"~m~\d+~m~", raw)[1:]:
                        if part.startswith("~h~"):
                            await ws.send(f"~m~{len(part)}~m~{part}")
                            continue
                        pkt = json.loads(part)
                        if pkt.get("m") == "timescale_update":
                            cs = pkt["p"][0]
                            raw_bars = pkt["p"][1].get("sds_1", {}).get("s", [])
                            if cs in session_map and raw_bars:
                                parsed = [
                                    {
                                        "ts": float(b["v"][0]),
                                        "open": float(b["v"][1]),
                                        "high": float(b["v"][2]),
                                        "low": float(b["v"][3]),
                                        "close": float(b["v"][4]),
                                        "volume": float(b["v"][5]) if len(b["v"]) > 5 else 1.0,
                                    }
                                    for b in raw_bars
                                ]
                                parsed.sort(key=lambda x: x["ts"])
                                results[session_map[cs]] = parsed
        except (TimeoutError, asyncio.TimeoutError, OSError, websockets.exceptions.WebSocketException):
            if attempt == 2 and not results:
                raise
            await asyncio.sleep(0.8)

    return results


async def fetch_all_market_data(items: list[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, float]]]:
    """Fetch 5m (600 bars ~50h) and 60m (250 bars ~10d) for all symbols with automatic retry."""
    specs = []
    for item in items:
        specs.append((item["symbol"], "5", 600))
        specs.append((item["symbol"], "60", 250))

    combined = await _fetch_socket_batch(specs, timeout_s=20.0)
    missing = [s for s in specs if (s[0], s[1]) not in combined]
    if missing:
        combined.update(await _fetch_socket_batch(missing, timeout_s=14.0))
    return combined


def wilder_rma(values: list[float], period: int) -> list[float | None]:
    """Compute TradingView-compatible Wilder's RMA (`alpha = 1 / period`)."""
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out

    avg = sum(values[:period]) / period
    out[period - 1] = avg
    for i in range(period, len(values)):
        avg = (avg * (period - 1) + values[i]) / period
        out[i] = avg
    return out


def compute_dmi_and_atr15(bars: list[dict[str, float]], dmi_period: int = 14, atr_period: int = 15) -> dict[str, Any]:
    """Compute Wilder's ADX(14)/DI(14) and ATR(15), returning None on missing inputs."""
    n = len(bars)
    tr = [bars[0]["high"] - bars[0]["low"]]
    plus_dm = [0.0]
    minus_dm = [0.0]

    for i in range(1, n):
        hi, lo, prev_c = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        tr.append(max(hi - lo, abs(hi - prev_c), abs(lo - prev_c)))
        up = hi - bars[i - 1]["high"]
        dn = bars[i - 1]["low"] - lo
        plus_dm.append(up if (up > dn and up > 0) else 0.0)
        minus_dm.append(dn if (dn > up and dn > 0) else 0.0)

    tr_rma14 = wilder_rma(tr, dmi_period)
    pdm_series = wilder_rma(plus_dm, dmi_period)
    mdm_series = wilder_rma(minus_dm, dmi_period)
    atr15_series = wilder_rma(tr, atr_period)

    dx_vals: list[float] = []
    plus_di: float | None = None
    minus_di: float | None = None
    for i in range(n):
        a, p, m = tr_rma14[i], pdm_series[i], mdm_series[i]
        if a is None or p is None or m is None or a <= 0:
            continue
        plus_di = 100.0 * p / a
        minus_di = 100.0 * m / a
        denom = plus_di + minus_di
        dx_vals.append(100.0 * abs(plus_di - minus_di) / denom if denom > 0 else 0.0)

    adx_series = wilder_rma(dx_vals, dmi_period)
    adx_raw = adx_series[-1] if adx_series else None
    atr15_raw = atr15_series[-1] if atr15_series else None
    return {
        "adx": round(adx_raw, 2) if adx_raw is not None else None,
        "plus_di": round(plus_di, 2) if plus_di is not None else None,
        "minus_di": round(minus_di, 2) if minus_di is not None else None,
        "atr15": atr15_raw,
        "atr15_series": atr15_series,
    }


def compute_rsi(closes: list[float], period: int = 9) -> float | None:
    """Compute Wilder's RSI matching TradingView `ta.rsi(close, period)`."""
    if len(closes) <= period:
        return None
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    avg_g = wilder_rma(gains, period)[-1]
    avg_l = wilder_rma(losses, period)[-1]
    if avg_g is None or avg_l is None:
        return None
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _donchian_mid(bars: list[dict[str, float]], end_idx: int, length: int) -> float:
    start_idx = max(0, end_idx - length + 1)
    window = bars[start_idx : end_idx + 1]
    return (max(b["high"] for b in window) + min(b["low"] for b in window)) / 2.0


def compute_ichimoku_series(bars: list[dict[str, float]], future_bars: int = 15) -> dict[str, list[float | None]]:
    """Compute historical Tenkan/Kijun and forward-shifted Kumo Span A/B series."""
    n = len(bars)
    tenkan_s: list[float | None] = [None] * n
    kijun_s: list[float | None] = [None] * n
    total = n + max(0, future_bars)
    span_a_s: list[float | None] = [None] * total
    span_b_s: list[float | None] = [None] * total

    for i in range(n):
        tenkan_s[i] = _donchian_mid(bars, i, 9)
        kijun_s[i] = _donchian_mid(bars, i, 26)

    for j in range(total):
        cloud_idx = j - 25
        if 0 <= cloud_idx < n:
            span_a_s[j] = (_donchian_mid(bars, cloud_idx, 9) + _donchian_mid(bars, cloud_idx, 26)) / 2.0
            span_b_s[j] = _donchian_mid(bars, cloud_idx, 52)
        elif cloud_idx < 0 and n > 0:
            span_a_s[j] = (_donchian_mid(bars, 0, 9) + _donchian_mid(bars, 0, 26)) / 2.0
            span_b_s[j] = _donchian_mid(bars, 0, 52)

    return {
        "tenkan": tenkan_s,
        "kijun": kijun_s,
        "span_a": span_a_s,
        "span_b": span_b_s,
    }


def compute_ichimoku(bars: list[dict[str, float]]) -> dict[str, Any]:
    """Compute Ichimoku (9, 26, 52, 26) at the last closed bar (`len - 1`)."""
    c = len(bars) - 1
    tenkan = _donchian_mid(bars, c, 9)
    kijun = _donchian_mid(bars, c, 26)

    cloud_idx = max(0, c - 25)
    span_a = (_donchian_mid(bars, cloud_idx, 9) + _donchian_mid(bars, cloud_idx, 26)) / 2.0
    span_b = _donchian_mid(bars, cloud_idx, 52)
    kumo_top = max(span_a, span_b)
    kumo_bottom = min(span_a, span_b)

    close_c = bars[c]["close"]
    if close_c > kumo_top:
        state = "ABOVE_KUMO"
    elif close_c < kumo_bottom:
        state = "BELOW_KUMO"
    else:
        state = "IN_KUMO"

    return {
        "tenkan": tenkan,
        "kijun": kijun,
        "kumo_top": kumo_top,
        "kumo_bottom": kumo_bottom,
        "state": state,
        "tk_bull": tenkan > kijun,
        "tk_bear": tenkan < kijun,
    }


def detect_smc_zones_180(
    bars: list[dict[str, float]],
    atr15_series: list[float | None],
    lookback: int = 550,
) -> dict[str, Any]:
    """Scan up to 550 closed bars (~46h) for unmitigated FVGs, Order Blocks, and swings."""
    n = len(bars)
    start = max(5, n - lookback)
    last_close = bars[-1]["close"]

    bull_fvgs: list[dict[str, Any]] = []
    bear_fvgs: list[dict[str, Any]] = []
    bull_obs: list[dict[str, Any]] = []
    bear_obs: list[dict[str, Any]] = []

    for i in range(start, n):
        b0, b1, b2 = bars[i - 2], bars[i - 1], bars[i]
        subsequent = bars[i + 1 :]

        if b2["low"] > b0["high"] and b1["close"] > b1["open"]:
            bottom, top = b0["high"], b2["low"]
            if not any(s["low"] <= bottom for s in subsequent):
                bull_fvgs.append({"bottom": bottom, "top": top, "idx": i})

        if b2["high"] < b0["low"] and b1["close"] < b1["open"]:
            bottom, top = b2["high"], b0["low"]
            if not any(s["high"] >= top for s in subsequent):
                bear_fvgs.append({"bottom": bottom, "top": top, "idx": i})

        atr_i = atr15_series[i]
        if atr_i is None or atr_i <= 0:
            continue
        body_i = abs(bars[i]["close"] - bars[i]["open"])
        if body_i <= 1.2 * atr_i:
            continue

        prev_5_high = max(b["high"] for b in bars[i - 5 : i])
        prev_5_low = min(b["low"] for b in bars[i - 5 : i])

        if bars[i]["close"] > bars[i]["open"] and bars[i]["close"] > prev_5_high:
            for m in range(i - 1, max(i - 6, 0), -1):
                if bars[m]["close"] < bars[m]["open"]:
                    atr_m = atr15_series[m] if atr15_series[m] is not None else atr_i
                    bottom = bars[m]["low"] - 0.5 * atr_m
                    top = bars[m]["high"] + 0.5 * atr_m
                    if not any(s["close"] < bottom for s in subsequent):
                        bull_obs.append({"bottom": bottom, "top": top, "idx": m})
                    break
        elif bars[i]["close"] < bars[i]["open"] and bars[i]["close"] < prev_5_low:
            for m in range(i - 1, max(i - 6, 0), -1):
                if bars[m]["close"] > bars[m]["open"]:
                    atr_m = atr15_series[m] if atr15_series[m] is not None else atr_i
                    bottom = bars[m]["low"] - 0.5 * atr_m
                    top = bars[m]["high"] + 0.5 * atr_m
                    if not any(s["close"] > top for s in subsequent):
                        bear_obs.append({"bottom": bottom, "top": top, "idx": m})
                    break

    prev_already_bos_buy = bool(n >= 22 and bars[-2]["close"] > max(b["high"] for b in bars[-22:-2]))
    prev_already_bos_sell = bool(n >= 22 and bars[-2]["close"] < min(b["low"] for b in bars[-22:-2]))
    same_dir_bull_7 = sum(1 for b in bars[-7:] if b["close"] > b["open"])
    same_dir_bear_7 = sum(1 for b in bars[-7:] if b["close"] < b["open"])
    recent_low_2 = min(bars[-1]["low"], bars[-2]["low"]) if n >= 2 else bars[-1]["low"]
    recent_high_2 = max(bars[-1]["high"], bars[-2]["high"]) if n >= 2 else bars[-1]["high"]

    return {
        "swing_high_20": max(b["high"] for b in bars[-20:]),
        "swing_low_20": min(b["low"] for b in bars[-20:]),
        "prior_high_20": max(b["high"] for b in bars[-21:-1]),
        "prior_low_20": min(b["low"] for b in bars[-21:-1]),
        "int_high_5": max(b["high"] for b in bars[-6:-1]),
        "int_low_5": min(b["low"] for b in bars[-6:-1]),
        "recent_low_2": recent_low_2,
        "recent_high_2": recent_high_2,
        "prev_already_bos_buy": prev_already_bos_buy,
        "prev_already_bos_sell": prev_already_bos_sell,
        "same_dir_bull_7": same_dir_bull_7,
        "same_dir_bear_7": same_dir_bear_7,
        "session_high_180": max(b["high"] for b in bars[-lookback:]),
        "session_low_180": min(b["low"] for b in bars[-lookback:]),
        "bull_fvgs": bull_fvgs,
        "bear_fvgs": bear_fvgs,
        "bull_obs": bull_obs,
        "bear_obs": bear_obs,
        "nearest_bull_fvg": min(bull_fvgs, key=lambda z: abs(last_close - (z["bottom"] + z["top"]) / 2.0), default=None),
        "nearest_bear_fvg": min(bear_fvgs, key=lambda z: abs(last_close - (z["bottom"] + z["top"]) / 2.0), default=None),
    }


def detect_htf_obstacles_1h(
    bars_60m: list[dict[str, float]],
    lookback: int = 240,
    min_fvg_atr: float = 0.25,
) -> dict[str, list[dict[str, Any]]]:
    """Detect unmitigated 1h institutional FVGs (>=0.25*ATR1h) and strict 1h OBs (~10d HTF walls)."""
    n = len(bars_60m)
    if n < 5:
        return {"bull_fvgs": [], "bear_fvgs": [], "bull_obs": [], "bear_obs": []}

    dmi_1h = compute_dmi_and_atr15(bars_60m, dmi_period=14, atr_period=15)
    atr_series = dmi_1h["atr15_series"]
    fallback_atr = dmi_1h["atr15"]
    start = max(2, n - lookback)

    bull_fvgs: list[dict[str, Any]] = []
    bear_fvgs: list[dict[str, Any]] = []
    bull_obs: list[dict[str, Any]] = []
    bear_obs: list[dict[str, Any]] = []

    for i in range(start, n):
        b0, b1, b2 = bars_60m[i - 2], bars_60m[i - 1], bars_60m[i]
        subsequent = bars_60m[i + 1 :]
        atr_i = atr_series[i] if atr_series[i] is not None else fallback_atr
        min_gap = (min_fvg_atr * atr_i) if (atr_i is not None and atr_i > 0) else 0.0

        if b2["low"] > b0["high"] and b1["close"] > b1["open"]:
            bottom, top = b0["high"], b2["low"]
            if (top - bottom) >= min_gap and not any(s["low"] <= bottom for s in subsequent):
                bull_fvgs.append({"bottom": bottom, "top": top, "idx": i, "kind": "1h FVG"})

        if b2["high"] < b0["low"] and b1["close"] < b1["open"]:
            bottom, top = b2["high"], b0["low"]
            if (top - bottom) >= min_gap and not any(s["high"] >= top for s in subsequent):
                bear_fvgs.append({"bottom": bottom, "top": top, "idx": i, "kind": "1h FVG"})

        if i < 5 or atr_i is None or atr_i <= 0:
            continue
        body_i = abs(bars_60m[i]["close"] - bars_60m[i]["open"])
        if body_i <= 1.5 * atr_i:
            continue

        prev_5_high = max(b["high"] for b in bars_60m[i - 5 : i])
        prev_5_low = min(b["low"] for b in bars_60m[i - 5 : i])

        if bars_60m[i]["close"] > bars_60m[i]["open"] and bars_60m[i]["close"] > prev_5_high:
            for m in range(i - 1, max(i - 6, 0), -1):
                if bars_60m[m]["close"] < bars_60m[m]["open"]:
                    bottom, top = bars_60m[m]["low"], bars_60m[m]["high"]
                    if not any(s["close"] < bottom for s in subsequent):
                        bull_obs.append({"bottom": bottom, "top": top, "idx": m, "kind": "1h OB"})
                    break
        elif bars_60m[i]["close"] < bars_60m[i]["open"] and bars_60m[i]["close"] < prev_5_low:
            for m in range(i - 1, max(i - 6, 0), -1):
                if bars_60m[m]["close"] > bars_60m[m]["open"]:
                    bottom, top = bars_60m[m]["low"], bars_60m[m]["high"]
                    if not any(s["close"] > top for s in subsequent):
                        bear_obs.append({"bottom": bottom, "top": top, "idx": m, "kind": "1h OB"})
                    break

    return {
        "bull_fvgs": bull_fvgs,
        "bear_fvgs": bear_fvgs,
        "bull_obs": bull_obs,
        "bear_obs": bear_obs,
    }


def _evaluate_direction(
    direction: str,
    closed_bar: dict[str, float],
    ichi: dict[str, Any],
    dmi: dict[str, Any],
    rsi_1h: float | None,
    smc: dict[str, Any],
    smc_1h: dict[str, Any] | None = None,
    rsi_5m: float | None = None,
    htf_trend: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate closed-candle confirmation, v3.0 Anti-FOMO/1h gates, A+/B+ tier, and structural obstacle R:R."""
    is_buy = direction == "BUY"
    o, h, l, c = closed_bar["open"], closed_bar["high"], closed_bar["low"], closed_bar["close"]
    adx = dmi["adx"]
    atr = dmi["atr15"]
    plus_di = dmi["plus_di"]
    minus_di = dmi["minus_di"]

    if adx is None or atr is None or atr <= 0 or plus_di is None or minus_di is None:
        return {
            "direction": direction,
            "cycle_status": "NO-TRADE",
            "score": 0,
            "candle_ok": False,
            "has_confirm_trigger": False,
            "fomo_blocked": False,
            "htf_1h_ok": False,
            "rsi_5m_ok": False,
            "dist_tenkan_atr": None,
            "trigger_kind": "N/D",
            "entry_est": c,
            "sl_est": None,
            "tp1_est": None,
            "tp2_est": None,
            "obstacle": None,
            "htf_obstacle": None,
            "rr_struct": None,
        }

    bar_range = h - l
    body = abs(c - o)
    opposing_wick = (h - max(o, c)) if is_buy else (min(o, c) - l)
    candle_dir_ok = (c > o) if is_buy else (c < o)
    candle_ok = bool(bar_range > 0 and candle_dir_ok and body >= 0.30 * bar_range and opposing_wick <= 0.40 * bar_range)

    outside_kumo = ichi["state"] == ("ABOVE_KUMO" if is_buy else "BELOW_KUMO")
    di_aligned = (plus_di > minus_di) if is_buy else (minus_di > plus_di)

    tk_strict = ichi["tk_bull"] if is_buy else ichi["tk_bear"]
    tk_soft_ok = bool(
        outside_kumo
        and (
            tk_strict
            or (is_buy and c > max(ichi["tenkan"], ichi["kijun"]))
            or (not is_buy and c < min(ichi["tenkan"], ichi["kijun"]))
        )
    )
    adx_strict = adx >= ADX_STRICT_MIN
    adx_soft_ok = adx >= 18.0

    # v3.1 Lock #4: 1h Kumo + ADX(14) >= 18 + DI alignment
    adx_1h_val = float(htf_trend["adx"]) if (htf_trend and htf_trend.get("adx") is not None) else None
    strong_htf_momentum = bool(adx_1h_val is not None and adx_1h_val >= 35.0)
    trending_htf = bool(adx_1h_val is not None and adx_1h_val >= 25.0)
    rsi_1h_lo = RSI_1H_TREND_MIN if trending_htf else RSI_1H_MIN
    rsi_1h_hi = RSI_1H_TREND_MAX if trending_htf else RSI_1H_MAX
    rsi_strict = rsi_1h is not None and rsi_1h_lo <= rsi_1h <= rsi_1h_hi
    rsi_soft_ok = rsi_1h is not None and (rsi_1h_lo - 4.0) <= rsi_1h <= (rsi_1h_hi + 4.0)
    if htf_trend is not None:
        expected_1h = "ABOVE_KUMO" if is_buy else "BELOW_KUMO"
        p1h, m1h = htf_trend.get("plus_di"), htf_trend.get("minus_di")
        di_1h_ok = True if (p1h is None or m1h is None) else ((p1h > m1h) if is_buy else (m1h > p1h))
        htf_1h_ok = bool(
            htf_trend.get("state") == expected_1h
            and adx_1h_val is not None
            and adx_1h_val >= ADX_1H_MIN
            and di_1h_ok
        )
    else:
        htf_1h_ok = True

    # v3.0 Lock #3: 5m RSI(14) anti-exhaustion gate
    if rsi_5m is not None:
        rsi_5m_ok = (
            bool(rsi_5m <= RSI_5M_BUY_MAX)
            if is_buy
            else bool(rsi_5m >= RSI_5M_SELL_MIN or (strong_htf_momentum and rsi_5m >= RSI_5M_SELL_CRASH_MIN))
        )
    else:
        rsi_5m_ok = True

    # v3.0 Lock #1: Ichimoku Tenkan/Kijun equilibrium stretch distances
    open_tenkan_atr = abs(o - ichi["tenkan"]) / atr
    dist_tenkan_atr = abs(c - ichi["tenkan"]) / atr
    dist_kijun_atr = abs(c - ichi["kijun"]) / atr

    # Tap detection for FVG / OB / Tenkan / Kijun
    fvgs = smc["bull_fvgs"] if is_buy else smc["bear_fvgs"]
    obs = smc["bull_obs"] if is_buy else smc["bear_obs"]

    def _find_tap(zones: list[dict[str, Any]]) -> dict[str, Any] | None:
        hits = [
            z for z in zones
            if (is_buy and l <= z["top"] + 0.25 * atr and c >= z["bottom"])
            or (not is_buy and h >= z["bottom"] - 0.25 * atr and c <= z["top"])
        ]
        return min(hits, key=lambda z: abs(c - (z["bottom"] + z["top"]) / 2.0), default=None)

    tapped_ob = _find_tap(obs)
    tapped_fvg = _find_tap(fvgs)
    tapped_zone = tapped_ob if tapped_ob is not None else tapped_fvg
    tap_label = "OB" if tapped_ob is not None else ("FVG" if tapped_fvg is not None else "")

    tapped_tenkan = (l <= ichi["tenkan"] + 0.25 * atr and c > ichi["tenkan"]) if is_buy else (
        h >= ichi["tenkan"] - 0.25 * atr and c < ichi["tenkan"]
    )
    tapped_kijun = (l <= ichi["kijun"] + 0.25 * atr and c > ichi["kijun"]) if is_buy else (
        h >= ichi["kijun"] - 0.25 * atr and c < ichi["kijun"]
    )

    raw_pullback_bounce = bool(
        candle_ok
        and (((tapped_zone is not None or tapped_tenkan) and (c > ichi["kijun"] if is_buy else c < ichi["kijun"])) or tapped_kijun)
    )
    pullback_stretch_ok = bool(
        (dist_tenkan_atr <= PULLBACK_CLOSE_MAX_TENKAN_ATR and dist_kijun_atr <= 2.60)
        or (tapped_zone is not None and dist_tenkan_atr <= BOS_CLOSE_MAX_TENKAN_ATR and dist_kijun_atr <= BOS_CLOSE_MAX_KIJUN_ATR)
    )
    pullback_bounce = bool(raw_pullback_bounce and pullback_stretch_ok)

    tight_wick = bar_range > 0 and opposing_wick <= 0.30 * bar_range
    bos_body_ok = bar_range > 0 and body >= 0.40 * bar_range
    raw_bos_20 = bool(
        candle_ok
        and bos_body_ok
        and tight_wick
        and ((is_buy and c > smc["prior_high_20"]) or (not is_buy and c < smc["prior_low_20"]))
    )
    raw_bos_5 = bool(
        candle_ok
        and bos_body_ok
        and tight_wick
        and ((is_buy and c > smc["int_high_5"]) or (not is_buy and c < smc["int_low_5"]))
    )

    # v3.0 Lock #1 & #2: First-bar BOS originating near Tenkan (no chasing 6th/7th parabolic bar)
    bos_stretch_ok = bool(
        open_tenkan_atr <= BOS_OPEN_MAX_TENKAN_ATR
        and dist_tenkan_atr <= BOS_CLOSE_MAX_TENKAN_ATR
        and dist_kijun_atr <= BOS_CLOSE_MAX_KIJUN_ATR
    )
    prev_bos = bool(smc.get("prev_already_bos_buy" if is_buy else "prev_already_bos_sell", False))
    same_7 = int(smc.get("same_dir_bull_7" if is_buy else "same_dir_bear_7", 0))
    bos_fresh_ok = bool(
        (not prev_bos or (strong_htf_momentum and open_tenkan_atr <= 0.80))
        and (same_7 < 6 or strong_htf_momentum)
    )

    clean_bos_20 = bool(raw_bos_20 and bos_stretch_ok and bos_fresh_ok)
    clean_bos_5 = bool(raw_bos_5 and bos_stretch_ok and bos_fresh_ok)
    has_confirm_trigger = bool(pullback_bounce or clean_bos_20 or clean_bos_5)
    fomo_blocked = bool(
        (raw_pullback_bounce or raw_bos_20 or raw_bos_5)
        and (not has_confirm_trigger or not rsi_5m_ok)
    )

    near_pullback = bool(tapped_fvg or tapped_ob or tapped_tenkan or tapped_kijun) or (
        abs(c - ichi["tenkan"]) <= 1.2 * atr
        or (smc["nearest_bull_fvg"] is not None and is_buy and 0 <= c - smc["nearest_bull_fvg"]["top"] <= 1.5 * atr)
        or (smc["nearest_bear_fvg"] is not None and not is_buy and 0 <= smc["nearest_bear_fvg"]["bottom"] - c <= 1.5 * atr)
    )

    # v3.0 Lock #5: Structural SL anchored under Tenkan & 2-bar launch base (never floating in mid-air)
    htf_bear = (smc_1h.get("bear_fvgs", []) + smc_1h.get("bear_obs", [])) if smc_1h else []
    htf_bull = (smc_1h.get("bull_fvgs", []) + smc_1h.get("bull_obs", [])) if smc_1h else []
    nearest_htf: dict[str, Any] | None = None
    if is_buy:
        base_sl = (
            min(tapped_zone["bottom"], l)
            if tapped_zone is not None
            else min(float(smc.get("recent_low_2", l)), ichi["tenkan"], l)
        )
        sl_est = base_sl - 1.0 * atr
        risk = max(c - sl_est, 1.0 * atr)
        obstacle_candidates: list[tuple[float, dict[str, Any] | None]] = (
            [(max(z["bottom"], c), None) for z in smc["bear_fvgs"] if z["top"] > c]
            + [(max(z["bottom"], c), None) for z in smc["bear_obs"] if z["top"] > c]
            + [(max(z["bottom"], c), z) for z in htf_bear if z["top"] > c]
        )
        if not (raw_bos_20 or clean_bos_20) and smc["swing_high_20"] > c + 0.05 * atr:
            obstacle_candidates.append((smc["swing_high_20"], None))
        if obstacle_candidates:
            nearest_raw, nearest_htf = min(obstacle_candidates, key=lambda x: (x[0], 0 if x[1] is not None else 1))
        else:
            nearest_raw = None
        obstacle = nearest_raw if nearest_raw is not None else (c + 2.5 * risk)
        room = max(obstacle - c, 0.0)
        room_unclamped = (nearest_raw - c) if nearest_raw is not None else float("inf")
    else:
        base_sl = (
            max(tapped_zone["top"], h)
            if tapped_zone is not None
            else max(float(smc.get("recent_high_2", h)), ichi["tenkan"], h)
        )
        sl_est = base_sl + 1.0 * atr
        risk = max(sl_est - c, 1.0 * atr)
        obstacle_candidates = (
            [(min(z["top"], c), None) for z in smc["bull_fvgs"] if z["bottom"] < c]
            + [(min(z["top"], c), None) for z in smc["bull_obs"] if z["bottom"] < c]
            + [(min(z["top"], c), z) for z in htf_bull if z["bottom"] < c]
        )
        if not (raw_bos_20 or clean_bos_20) and smc["swing_low_20"] < c - 0.05 * atr:
            obstacle_candidates.append((smc["swing_low_20"], None))
        if obstacle_candidates:
            nearest_raw, nearest_htf = max(obstacle_candidates, key=lambda x: (x[0], 1 if x[1] is not None else 0))
        else:
            nearest_raw = None
        obstacle = nearest_raw if nearest_raw is not None else (c - 2.5 * risk)
        room = max(c - obstacle, 0.0)
        room_unclamped = (c - nearest_raw) if nearest_raw is not None else float("inf")

    rr_struct = round(room / risk, 2) if risk > 0 else 0.0
    tp1_est = c + (2.0 * risk if is_buy else -2.0 * risk)
    tp2_est = obstacle if rr_struct >= 2.0 else (c + (2.5 * risk if is_buy else -2.5 * risk))
    tp3_est = c + (3.5 * risk if is_buy else -3.5 * risk)
    tp4_est = c + (5.0 * risk if is_buy else -5.0 * risk)
    runner_clear = (risk > 0) and (room_unclamped >= 3.5 * risk)

    safety_core = bool(
        outside_kumo and di_aligned and adx_strict and htf_1h_ok and rsi_5m_ok and has_confirm_trigger and rr_struct >= 2.0
    )
    soft_misses = sum([not tk_strict, not rsi_strict])
    all_soft_ok = bool(tk_soft_ok and rsi_soft_ok)

    is_a_plus = bool(safety_core and soft_misses == 0)
    is_b_plus = bool(safety_core and all_soft_ok and soft_misses == 1)

    if ichi["state"] == "IN_KUMO" or adx < 20.0:
        cycle_status = "NO-TRADE"
    elif is_a_plus:
        cycle_status = f"A+_{direction}"
    elif is_b_plus:
        cycle_status = f"B+_{direction}"
    elif outside_kumo and di_aligned and adx_strict and rsi_strict and htf_1h_ok and (
        (not has_confirm_trigger and near_pullback) or fomo_blocked
    ):
        cycle_status = "PULLBACK"
    elif outside_kumo and di_aligned and adx_soft_ok:
        cycle_status = "WATCH"
    else:
        cycle_status = "NO-TRADE"

    # Weighted score consistent with A+ (85..100) / B+ (75..84) / PULLBACK / WATCH
    score = 0
    if outside_kumo:
        score += 25
    if tk_strict:
        score += 15
    elif tk_soft_ok:
        score += 8
    if adx_strict and di_aligned:
        score += 25
    elif adx_soft_ok and di_aligned:
        score += 15
    if rsi_strict:
        score += 15
    elif rsi_soft_ok:
        score += 8
    if has_confirm_trigger and rsi_5m_ok and htf_1h_ok:
        score += 20
    elif near_pullback or fomo_blocked:
        score += 10

    if cycle_status.startswith("A+"):
        score = max(score, 90)
    elif cycle_status.startswith("B+"):
        score = min(max(score, 75), 84)
    elif cycle_status == "PULLBACK":
        score = min(max(score, 70), 84)
    elif cycle_status == "NO-TRADE":
        score = min(score, 59)

    trigger_kind = (
        "BOS_20"
        if clean_bos_20
        else ("BOS_5" if clean_bos_5 else (f"Rebond {tap_label or ('Tenkan' if tapped_tenkan else 'Kijun')}" if pullback_bounce else "Aucun"))
    )

    return {
        "direction": direction,
        "cycle_status": cycle_status,
        "score": int(score),
        "candle_ok": candle_ok,
        "has_confirm_trigger": has_confirm_trigger,
        "fomo_blocked": fomo_blocked,
        "htf_1h_ok": htf_1h_ok,
        "rsi_5m_ok": rsi_5m_ok,
        "dist_tenkan_atr": round(dist_tenkan_atr, 2),
        "trigger_kind": trigger_kind,
        "entry_est": c,
        "sl_est": sl_est,
        "tp1_est": tp1_est,
        "tp2_est": tp2_est,
        "tp3_est": tp3_est,
        "tp4_est": tp4_est,
        "runner_clear": runner_clear,
        "obstacle": obstacle,
        "htf_obstacle": nearest_htf,
        "rr_struct": rr_struct,
    }


def _precision_for(price: float) -> int:
    if price >= 1000:
        return 2
    if price >= 100:
        return 3
    if price < 1.0:
        return 5
    return 4


def _fmt_num(val: float | None, prec: int) -> str:
    return f"{val:.{prec}f}" if val is not None else "N/D"


def _analyze_with_context(
    meta: dict[str, Any],
    bars_5m: list[dict[str, float]],
    bars_60m: list[dict[str, float]],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Evaluate closed 5m + 1h bars and optionally return internal series context for chart rendering."""
    mt5_meta = get_mt5_asset_meta(meta)
    if len(bars_5m) < 90 or len(bars_60m) < 12:
        empty_result = {
            "rank": meta.get("rank"),
            "name": meta["name"],
            "mt5_name": mt5_meta["mt5_name"],
            "tick_badge": mt5_meta["tick_badge"],
            "twin_warning": mt5_meta["twin_warning"],
            "symbol": meta["symbol"],
            "deriv_code": meta["deriv_code"],
            "status": "NO-TRADE",
            "score": 0,
            "closed_bar_ts": None,
            "closed_price": None,
            "kumo_state": "N/D",
            "adx": None,
            "rsi_1h": None,
            "rr_struct": None,
            "note": "Données insuffisantes (N/D)",
        }
        return empty_result, None

    closed_5m = bars_5m[:-1]
    live_5m = bars_5m[-1]
    closed_bar = closed_5m[-1]
    closed_60m = bars_60m[:-1]

    ichi = compute_ichimoku(closed_5m)
    dmi = compute_dmi_and_atr15(closed_5m, dmi_period=14, atr_period=15)
    rsi_5m = compute_rsi([b["close"] for b in closed_5m], period=14)
    rsi_1h = compute_rsi([b["close"] for b in closed_60m], period=9)
    if rsi_1h is None:
        rsi_1h = compute_rsi([b["close"] for b in bars_60m], period=9)
    htf_trend: dict[str, Any] | None = None
    if len(closed_60m) >= 30:
        ichi_1h = compute_ichimoku(closed_60m)
        dmi_1h = compute_dmi_and_atr15(closed_60m, dmi_period=14, atr_period=15)
        htf_trend = {
            "state": ichi_1h["state"],
            "adx": dmi_1h["adx"],
            "plus_di": dmi_1h["plus_di"],
            "minus_di": dmi_1h["minus_di"],
        }
    smc = detect_smc_zones_180(closed_5m, dmi["atr15_series"], lookback=550)
    smc_1h = detect_htf_obstacles_1h(closed_60m, lookback=240, min_fvg_atr=0.25)

    buy_eval = _evaluate_direction("BUY", closed_bar, ichi, dmi, rsi_1h, smc, smc_1h=smc_1h, rsi_5m=rsi_5m, htf_trend=htf_trend)
    sell_eval = _evaluate_direction("SELL", closed_bar, ichi, dmi, rsi_1h, smc, smc_1h=smc_1h, rsi_5m=rsi_5m, htf_trend=htf_trend)

    rank_order = {"A+_BUY": 5, "A+_SELL": 5, "B+_BUY": 4, "B+_SELL": 4, "PULLBACK": 3, "WATCH": 2, "NO-TRADE": 1}
    best = max(
        (buy_eval, sell_eval),
        key=lambda e: (rank_order.get(e["cycle_status"], 0), e["score"], e["rr_struct"] if e["rr_struct"] is not None else -1.0),
    )
    status = best["cycle_status"]
    prec = _precision_for(closed_bar["close"])

    atr15 = dmi["atr15"]
    entry_est = best["entry_est"]
    extension_atr: float | None = None
    is_extended: bool | None = None
    if atr15 is not None and atr15 > 0 and entry_est is not None:
        drift = (live_5m["close"] - entry_est) if best["direction"] == "BUY" else (entry_est - live_5m["close"])
        extension_atr = round(drift / atr15, 2)
        is_extended = bool(extension_atr > EXTENSION_MAX_ATR)

    lot_info = compute_lot_risk(meta, entry_est, best["sl_est"])
    score_final = best["score"]
    blocked_by_risk = bool(status.startswith(("A+", "B+")) and lot_info["risk_ok_2usd"] is False)
    if blocked_by_risk:
        status = "WATCH"
        score_final = min(score_final, 80)

    # Pre-stage trigger zone for PULLBACK candidates (prepare chart BEFORE breakout)
    pre_stage_watch: str | None = None
    if status == "PULLBACK":
        if best["direction"] == "BUY":
            zone = smc["nearest_bull_fvg"]
            zone_txt = f"FVG {zone['bottom']:.{prec}f}-{zone['top']:.{prec}f}" if zone else f"Tenkan {ichi['tenkan']:.{prec}f}"
            pre_stage_watch = f"Rebond {zone_txt} (Tenkan {ichi['tenkan']:.{prec}f}) ou cassure {smc['swing_high_20']:.{prec}f}"
        else:
            zone = smc["nearest_bear_fvg"]
            zone_txt = f"FVG {zone['bottom']:.{prec}f}-{zone['top']:.{prec}f}" if zone else f"Tenkan {ichi['tenkan']:.{prec}f}"
            pre_stage_watch = f"Rejet {zone_txt} (Tenkan {ichi['tenkan']:.{prec}f}) ou cassure {smc['swing_low_20']:.{prec}f}"

    if status.startswith(("A+", "B+")):
        ext_warn = f" [ÉTIRE {extension_atr:+.2f} ATR]" if is_extended else ""
        lot_txt = (
            f" | Lot ${TARGET_RISK_USD:.2f}={lot_info['suggested_lot_2usd']} (Min ${lot_info['min_lot_risk_usd']:.2f})"
            if lot_info["min_lot_risk_usd"] is not None
            else ""
        )
        note = f"VALIDÉ ({best['trigger_kind']}) | SL {_fmt_num(best['sl_est'], prec)} -> TP1 {_fmt_num(best['tp1_est'], prec)}{lot_txt}{ext_warn}"
    elif blocked_by_risk:
        note = f"Risque lot min ${lot_info['min_lot_risk_usd']:.2f}>${MAX_MIN_LOT_RISK_USD:.2f} (plafond)"
    elif status == "PULLBACK":
        if best.get("fomo_blocked"):
            dt_txt = f"{best['dist_tenkan_atr']:.1f} ATR" if best.get("dist_tenkan_atr") is not None else "étiré"
            rsi5_txt = f", RSI5m={rsi_5m:.0f}" if rsi_5m is not None else ""
            note = f"Anti-FOMO ({dt_txt} > Tenkan{rsi5_txt}) -> attend repli Tenkan {ichi['tenkan']:.{prec}f} | {pre_stage_watch}"
        else:
            need = "bougie VERTE fermée" if best["direction"] == "BUY" else "bougie ROUGE fermée"
            note = f"Repli {best['direction']} -> attend {need} | {pre_stage_watch}"
    else:
        reasons = []
        if ichi["state"] == "IN_KUMO":
            reasons.append("Brouillard (Nuage)")
        if dmi["adx"] is None:
            reasons.append("ADX N/D")
        elif dmi["adx"] < ADX_STRICT_MIN:
            adx_str = f"{dmi['adx']:.2f}" if dmi["adx"] >= (ADX_STRICT_MIN - 0.10) else f"{dmi['adx']:.1f}"
            reasons.append(f"ADX {adx_str}<{int(ADX_STRICT_MIN)}")
        if htf_trend is not None and not best.get("htf_1h_ok", True):
            st1h = htf_trend.get("state", "N/D")
            adx1h = htf_trend.get("adx")
            if st1h == "IN_KUMO":
                reasons.append("1h IN_KUMO")
            elif st1h != ("ABOVE_KUMO" if best["direction"] == "BUY" else "BELOW_KUMO"):
                reasons.append(f"Contre-1h ({st1h})")
            elif adx1h is not None and adx1h < ADX_1H_MIN:
                reasons.append(f"ADX1h {adx1h:.1f}<{int(ADX_1H_MIN)}")
            else:
                reasons.append("DI 1h opposé")
        if rsi_1h is None:
            reasons.append("RSI1h N/D")
        elif not (RSI_1H_TREND_MIN <= rsi_1h <= RSI_1H_TREND_MAX) or (
            (htf_trend is None or (htf_trend.get("adx") or 0) < 25.0) and not (RSI_1H_MIN <= rsi_1h <= RSI_1H_MAX)
        ):
            reasons.append(f"RSI 1h={rsi_1h:.0f}")
        if best.get("fomo_blocked"):
            reasons.append(f"Anti-FOMO ({best.get('dist_tenkan_atr', 0):.1f}ATR)")
        if best["has_confirm_trigger"] and best["rr_struct"] is not None and best["rr_struct"] < 2.0:
            hz = best.get("htf_obstacle")
            if hz is not None:
                reasons.append(
                    f"Obstacle {hz['kind']} {_fmt_num(hz['bottom'], prec)}-{_fmt_num(hz['top'], prec)} (R:R {best['rr_struct']:.1f}<2)"
                )
            else:
                reasons.append(f"Obstacle {_fmt_num(best['obstacle'], prec)} (R:R {best['rr_struct']:.1f}<2)")
        elif not best["has_confirm_trigger"] and not reasons:
            reasons.append("Attente bougie fermée")
        note = ", ".join(reasons)

    closed_ts = datetime.fromtimestamp(closed_bar["ts"], tz=timezone.utc).strftime("%H:%M UTC")
    hz_out = best.get("htf_obstacle")
    htf_obstacle_summary = (
        {
            "kind": hz_out["kind"],
            "bottom": round(hz_out["bottom"], prec),
            "top": round(hz_out["top"], prec),
        }
        if hz_out is not None
        else None
    )
    analysis = {
        "rank": meta.get("rank"),
        "name": meta["name"],
        "mt5_name": mt5_meta["mt5_name"],
        "tick_badge": mt5_meta["tick_badge"],
        "twin_warning": mt5_meta["twin_warning"],
        "symbol": meta["symbol"],
        "deriv_code": meta["deriv_code"],
        "status": status,
        "bias": best["direction"],
        "score": score_final,
        "closed_bar_ts": int(closed_bar["ts"]),
        "closed_bar_utc": closed_ts,
        "closed_price": round(closed_bar["close"], prec),
        "live_price": round(live_5m["close"], prec),
        "kumo_state": ichi["state"],
        "tenkan": round(ichi["tenkan"], prec),
        "kijun": round(ichi["kijun"], prec),
        "adx": dmi["adx"],
        "atr15": round(atr15, prec) if atr15 is not None else None,
        "rsi_5m": rsi_5m,
        "rsi_1h": rsi_1h,
        "kumo_1h": htf_trend["state"] if htf_trend else "N/D",
        "adx_1h": htf_trend["adx"] if htf_trend else None,
        "dist_tenkan_atr": best.get("dist_tenkan_atr"),
        "ceiling_20": round(smc["swing_high_20"], prec),
        "floor_20": round(smc["swing_low_20"], prec),
        "obstacle": round(best["obstacle"], prec) if best["obstacle"] is not None else None,
        "htf_obstacle": htf_obstacle_summary,
        "entry_est": round(entry_est, prec) if entry_est is not None else None,
        "sl_est": round(best["sl_est"], prec) if best["sl_est"] is not None else None,
        "tp1_est": round(best["tp1_est"], prec) if best["tp1_est"] is not None else None,
        "tp2_est": round(best["tp2_est"], prec) if best["tp2_est"] is not None else None,
        "tp3_est": round(best["tp3_est"], prec) if best.get("tp3_est") is not None else None,
        "tp4_est": round(best["tp4_est"], prec) if best.get("tp4_est") is not None else None,
        "runner_ok": bool(
            best.get("runner_clear") and float(best.get("rr_struct") or 0.0) >= 2.5 and float(dmi["adx"] or 0.0) >= 32.0
        ),
        "rr_struct": best["rr_struct"],
        "extension_atr": extension_atr,
        "is_extended": is_extended,
        "min_lot": lot_info["min_lot"],
        "contract_size": lot_info["contract_size"],
        "min_lot_risk_usd": lot_info["min_lot_risk_usd"],
        "suggested_lot_2usd": lot_info["suggested_lot_2usd"],
        "est_risk_at_suggested_lot": lot_info["est_risk_at_suggested_lot"],
        "risk_ok_2usd": lot_info["risk_ok_2usd"],
        "pre_stage_watch": pre_stage_watch,
        "candle_ok": best["candle_ok"],
        "trigger_kind": best["trigger_kind"],
        "precision": prec,
        "note": note,
    }
    ctx = {
        "closed_5m": closed_5m,
        "live_5m": live_5m,
        "ichi": ichi,
        "smc": smc,
    }
    return analysis, ctx


def analyze_symbol(
    meta: dict[str, Any],
    bars_5m: list[dict[str, float]],
    bars_60m: list[dict[str, float]],
) -> dict[str, Any]:
    """Run v2.3 closed-candle 5m + 1h evaluation for one symbol with strict N/D."""
    analysis, _ = _analyze_with_context(meta, bars_5m, bars_60m)
    return analysis


def prepare_chart_bundle(
    meta: dict[str, Any],
    bars_5m: list[dict[str, float]],
    bars_60m: list[dict[str, float]],
    bars_to_show: int = 72,
    future_bars: int = 16,
) -> dict[str, Any]:
    """Build bars, Ichimoku cloud series, and 50h SMC zones ready for PNG rendering."""
    analysis, ctx = _analyze_with_context(meta, bars_5m, bars_60m)
    if ctx is None:
        return {"analysis": analysis, "bars": [], "tenkan": [], "kijun": [], "span_a": [], "span_b": [], "zones": {}}

    closed_5m = ctx["closed_5m"]
    live_5m = ctx["live_5m"]
    n_closed = len(closed_5m)
    start_idx = max(0, n_closed - max(20, bars_to_show))

    series = compute_ichimoku_series(closed_5m, future_bars=future_bars)
    vis_closed = closed_5m[start_idx:]
    visible_bars = [dict(b, is_live=False) for b in vis_closed]
    visible_bars.append(dict(live_5m, is_live=True))

    # Map FVG & OB indices into visible chart column coordinates (0 = first visible bar)
    smc = ctx["smc"]
    def _clip_zones(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for z in items:
            out.append({
                "bottom": z["bottom"],
                "top": z["top"],
                "start_col": max(0, int(z["idx"]) - start_idx),
            })
        return out

    return {
        "analysis": analysis,
        "bars": visible_bars,
        "closed_count": len(vis_closed),
        "future_bars": future_bars,
        "tenkan": series["tenkan"][start_idx:],
        "kijun": series["kijun"][start_idx:],
        "span_a": series["span_a"][start_idx:],
        "span_b": series["span_b"][start_idx:],
        "zones": {
            "bull_fvgs": _clip_zones(smc["bull_fvgs"]),
            "bear_fvgs": _clip_zones(smc["bear_fvgs"]),
            "bull_obs": _clip_zones(smc["bull_obs"]),
            "bear_obs": _clip_zones(smc["bear_obs"]),
        },
    }


async def run_once_async(
    watchlist: list[dict[str, Any]],
    persist: bool = True,
    return_raw: bool = False,
) -> dict[str, Any]:
    """Execute one full 14-symbol scan asynchronously (safe inside FastAPI/Vercel)."""
    t0 = time.monotonic()
    raw_data = await fetch_all_market_data(watchlist)
    results = [
        analyze_symbol(item, raw_data.get((item["symbol"], "5"), []), raw_data.get((item["symbol"], "60"), []))
        for item in watchlist
    ]

    priority = {"A+_BUY": 5, "A+_SELL": 5, "B+_BUY": 4, "B+_SELL": 4, "PULLBACK": 3, "WATCH": 2, "NO-TRADE": 1}
    results.sort(
        key=lambda r: (
            priority.get(r["status"], 0),
            r["score"],
            r["adx"] if r.get("adx") is not None else -1.0,
        ),
        reverse=True,
    )

    elapsed = round(time.monotonic() - t0, 2)
    a_plus = [r for r in results if r["status"].startswith("A+")]
    b_plus = [r for r in results if r["status"].startswith("B+")]
    pullbacks = [r for r in results if r["status"] == "PULLBACK"]
    watches = [r for r in results if r["status"] == "WATCH"]

    payload: dict[str, Any] = {
        "scanner_version": "v3.1",
        "scan_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "elapsed_s": elapsed,
        "symbols_fetched": sum(1 for item in watchlist if (item["symbol"], "5") in raw_data),
        "total_symbols": len(watchlist),
        "a_plus_count": len(a_plus),
        "b_plus_count": len(b_plus),
        "pullback_count": len(pullbacks),
        "watch_count": len(watches),
        # Mode Sniper Strict v2.9: B+ remains visible in results/b_plus_count, only A+ triggers alerts.
        "actionable": a_plus,
        "results": results,
    }
    if persist:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    if return_raw:
        payload["_raw_data"] = raw_data
    return payload


def run_once(watchlist: list[dict[str, Any]], persist: bool = True) -> dict[str, Any]:
    """Execute one full watchlist scan synchronously (CLI wrapper)."""
    return asyncio.run(run_once_async(watchlist, persist=persist))


def print_summary(payload: dict[str, Any]) -> None:
    """Print concise scan table preserving strict N/D formatting."""
    total_sym = payload.get("total_symbols") or len(payload.get("results", [])) or len(FALLBACK_WATCHLIST)
    print(
        f"RADAR {payload.get('scanner_version', 'v2.8.2')} ({total_sym} DERIV) | {payload['scan_utc']} | {payload['symbols_fetched']}/{total_sym} en {payload['elapsed_s']}s | "
        f"A+: {payload['a_plus_count']} | B+: {payload['b_plus_count']} | PULLBACK: {payload['pullback_count']} | WATCH: {payload['watch_count']}"
    )
    print("-" * 108)
    print(f"{'Statut':<9} {'Sc':>3} {'Symbole':<20} {'Fermé':>10} {'Nuage':<10} {'ADX':>5} {'RSI1h':>5} {'R:R':>4}  Note")
    print("-" * 108)
    for r in payload["results"]:
        price_txt = str(r["closed_price"]) if r.get("closed_price") is not None else "N/D"
        adx_txt = f"{r['adx']:.1f}" if r.get("adx") is not None else "N/D"
        rsi_txt = f"{r['rsi_1h']:.0f}" if r.get("rsi_1h") is not None else "N/D"
        rr_txt = f"{r['rr_struct']:.1f}" if r.get("rr_struct") is not None else "N/D"
        print(
            f"{r['status']:<9} {r['score']:>3} {r['name']:<20.20} "
            f"{price_txt:>10} {r.get('kumo_state', 'N/D'):<10} "
            f"{adx_txt:>5} {rsi_txt:>5} {rr_txt:>4}  {r.get('note', '')}"
        )


def _append_watcher_log(line: str) -> None:
    WATCHER_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with WATCHER_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def notify_antigravity_telegram(
    symbol: str,
    verdict: str = "DETECTE",
    comment: str = "",
    base_url: str = "https://antigravity-deriv-sniper.vercel.app",
    cron_key: str | None = None,
    hit: dict[str, Any] | None = None,
) -> bool:
    """Send an Antigravity Chat Agent notification + PNG chart to Telegram via the Cloud bridge with locked MT5 levels."""
    secret_file = ROOT_DIR / "data" / ".cron_secret"
    file_key = secret_file.read_text(encoding="utf-8").strip() if secret_file.exists() else ""
    key = (cron_key or os.environ.get("CRON_SECRET") or file_key).strip()
    if not key:
        return False
    params: dict[str, Any] = {"symbol": symbol, "verdict": verdict, "comment": comment, "key": key}
    if hit:
        if hit.get("status"):
            params["tier"] = hit["status"]
        for p_key, h_key in (
            ("entry", "entry_est"),
            ("sl", "sl_est"),
            ("tp1", "tp1_est"),
            ("tp2", "tp2_est"),
            ("tp3", "tp3_est"),
            ("tp4", "tp4_est"),
        ):
            if hit.get(h_key) is not None:
                params[p_key] = hit[h_key]
        if hit.get("runner_ok") is not None:
            params["runner"] = 1 if hit["runner_ok"] else 0
    qs = urllib.parse.urlencode(params)
    url = f"{base_url.rstrip('/')}/api/antigravity-signal?{qs}"
    try:
        req = urllib.request.Request(url, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("ok"))
    except Exception:
        return False


def run_watch(watchlist: list[dict[str, Any]], max_cycles: int) -> int:
    """Silently scan every 5m close (`0%` LLM quota) and exit 0 on fresh, non-extended A+ hit (30m cooldown)."""
    sent_keys: list[str] = []
    if OUTPUT_PATH.exists():
        try:
            prev = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
            for h in prev.get("actionable", []):
                if h.get("symbol") and h.get("closed_bar_ts") is not None:
                    sent_keys.append(make_alert_key(str(h["symbol"]), float(h["closed_bar_ts"]), str(h.get("bias") or "BUY")))
        except Exception:
            pass

    for cycle in range(1, max_cycles + 1):
        try:
            payload = run_once(watchlist)
            hits = [h for h in payload["actionable"] if str(h.get("status", "")).startswith("A+")]
            fresh_hits = [
                h
                for h in hits
                if h.get("symbol")
                and h.get("closed_bar_ts") is not None
                and not is_signal_in_cooldown(
                    sent_keys, str(h["symbol"]), str(h.get("bias") or "BUY"), float(h["closed_bar_ts"]), ALERT_COOLDOWN_S
                )
                and not h.get("is_extended")
            ]
            for h in hits:
                if h.get("symbol") and h.get("closed_bar_ts") is not None:
                    sent_keys.append(make_alert_key(str(h["symbol"]), float(h["closed_bar_ts"]), str(h.get("bias") or "BUY")))
            sent_keys = sent_keys[-60:]

            top = payload["results"][0] if payload["results"] else {}
            total_sym = payload.get("total_symbols") or len(watchlist)
            log_line = (
                f"{payload['scan_utc']} | Cycle {cycle}/{max_cycles} | "
                f"{payload['symbols_fetched']}/{total_sym} ({payload['elapsed_s']}s) | "
                f"A+:{payload['a_plus_count']} B+:{payload['b_plus_count']} "
                f"PB:{payload['pullback_count']} W:{payload['watch_count']} | "
                f"Top:{top.get('deriv_code', 'N/D')}:{top.get('status', 'N/D')}({top.get('score', 0)})"
            )
            _append_watcher_log(log_line)

            if fresh_hits:
                print(f"ALERTE_SENTINELLE_DECLENCHEE (Cycle {cycle}/{max_cycles})")
                print_summary(payload)
                print("-" * 108)
                for h in fresh_hits:
                    ext_txt = f"{h['extension_atr']:+.2f}ATR" if h.get("extension_atr") is not None else "N/D"
                    warn_txt = " | ETIRE>0.4ATR(EXPIRÉ/REPLI)" if h.get("is_extended") else ""
                    if h.get("risk_ok_2usd") is not False:
                        tg_ok = notify_antigravity_telegram(
                            h["deriv_code"],
                            verdict="DETECTE",
                            comment="Ouverture de TradingView (5m/1h/4h) en cours — verdict final envoyé dans ~60s.",
                            hit=h,
                        )
                    else:
                        tg_ok = False
                    print(
                        f"SETUP_PRET | {h['symbol']} ({h['name']}) | {h['status']} | "
                        f"Entry={h['entry_est']} Live={h.get('live_price', 'N/D')} ({ext_txt}) "
                        f"SL={h['sl_est']} TP1={h['tp1_est']} TP2={h['tp2_est']} "
                        f"R:R={h['rr_struct']} | {h['trigger_kind']}{warn_txt} | TG_NOTIFIED={tg_ok}"
                    )
                sys.stdout.flush()
                return 0
        except Exception as exc:
            err_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            _append_watcher_log(f"{err_utc} | Cycle {cycle}/{max_cycles} | ERREUR: {type(exc).__name__}: {exc}")

        if cycle < max_cycles:
            sleep_s = (300.0 - (time.time() % 300.0)) + 4.0
            time.sleep(sleep_s)

    print(f"SENTINELLE_FIN_CYCLES ({max_cycles} cycles sans setup A+/B+)")
    sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Radar Zéro-Quota & Sentinelle Autonome 14 Indices Deriv")
    parser.add_argument("--watch", action="store_true", help="Surveille chaque clôture 5m et réveille l'agent dès A+ ou B+")
    parser.add_argument("--max-cycles", type=int, default=24, help="Nombre max de bougies 5m en mode --watch (défaut: 24)")
    args = parser.parse_args()

    watchlist = load_verified_deriv_watchlist()
    if args.watch:
        return run_watch(watchlist, max_cycles=max(1, args.max_cycles))

    payload = run_once(watchlist)
    print_summary(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
