#!/usr/bin/env python3
"""Prop-Firm Trading Journal Pro CLI & HTML Dashboard Generator.

Zero external dependencies (Python stdlib only).
Strict N/D discipline: missing numerical values remain None / 'N/D' (never coerced to 0).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import math
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

CSV_FIELDS = [
    "trade_id",
    "opened_at_utc",
    "closed_at_utc",
    "symbol",
    "asset_family",
    "direction",
    "status",
    "session",
    "mode",
    "timeframe",
    "quantum_score",
    "adx",
    "mtf_alignment",
    "entry_price",
    "sl_price",
    "tp1_price",
    "tp2_price",
    "exit_price",
    "risk_usd",
    "lot_size",
    "planned_rr",
    "realized_r",
    "pnl_usd",
    "mfe_r",
    "mae_r",
    "grade",
    "rule_followed",
    "mistake_tag",
    "screenshot_before",
    "screenshot_after",
    "notes_file",
    "notes_short",
]

VALID_DIRECTIONS = {"LONG", "SHORT"}
VALID_STATUSES = {"OPEN", "WIN", "LOSS", "BE", "CANCELLED"}
CLOSED_STATUSES = {"WIN", "LOSS", "BE"}
VALID_SESSIONS = {"TOKYO", "LONDRES", "NEW_YORK", "HORS_SESSION", "N/D"}
VALID_MODES = {"INDICATEURS_PA", "PA_PUR_TRACES", "N/D"}
VALID_GRADES = {"A+", "A", "B", "C", "F", "N/D"}
VALID_RULES = {"YES", "NO", "N/D"}
VALID_MISTAKES = {
    "PLAN_RESPECTE",
    "FOMO",
    "CONTRE_TENDANCE",
    "SORTIE_PRECOCE",
    "JUMP_SLIPPAGE",
    "SL_DEPLACE",
    "SURTRADING",
    "AUTRE",
    "N/D",
}


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def infer_asset_family(symbol: str) -> str:
    s = symbol.upper()
    if "JUMP" in s or "JD" in s:
        return "JUMP"
    if "STEP" in s:
        return "STEP"
    if "VOLATILITY" in s or "1HZ" in s or ":R_" in s:
        return "VOLATILITY"
    if any(k in s for k in ("XAU", "EUR", "GBP", "USD", "JPY")):
        return "FOREX_GOLD"
    if any(k in s for k in ("BTC", "ETH", "SOL", "USDT")):
        return "CRYPTO"
    if any(k in s for k in ("US100", "NDQ", "SPX", "NQ", "US30")):
        return "INDICES"
    return "OTHER"


def parse_opt_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.upper() == "N/D":
        return None
    return float(s)


def parse_opt_int(val: Any) -> int | None:
    f = parse_opt_float(val)
    return None if f is None else int(round(f))


def fmt_num(val: float | None, decimals: int = 2, prefix: str = "", suffix: str = "") -> str:
    if val is None:
        return "N/D"
    return f"{prefix}{val:.{decimals}f}{suffix}"


def fmt_signed(val: float | None, decimals: int = 2, prefix: str = "", suffix: str = "") -> str:
    if val is None:
        return "N/D"
    sign = "+" if val > 0 else ("-" if val < 0 else "")
    return f"{sign}{prefix}{abs(val):.{decimals}f}{suffix}"


def safe_symbol_slug(symbol: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in symbol)


class JournalStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.config_path = root / "config.json"
        self.data_dir = root / "data"
        self.csv_path = self.data_dir / "trades.csv"
        self.entries_dir = root / "entries"
        self.screenshots_dir = root / "screenshots"
        self.dashboard_path = root / "dashboard.html"

    def ensure_structure(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.entries_dir.mkdir(parents=True, exist_ok=True)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            default_cfg = {
                "account_name": "Deriv CFD Prop-Firm 30$ (2.50$/trade · max 6$)",
                "currency": "USD",
                "initial_capital_usd": 30.0,
                "total_risk_pct": 100.0,
                "hard_equity_floor_usd": 0.0,
                "risk_per_trade_usd": 2.5,
                "max_trades_per_day": None,
                "max_trades_rule": "Dynamique — uniquement sur SETUP A+ VALIDE",
                "min_planned_rr": 2.0,
                "soft_daily_loss_warning_r": -2.0,
                "soft_consecutive_loss_warning": 2,
            }
            self.config_path.write_text(json.dumps(default_cfg, indent=2), encoding="utf-8")
        if not self.csv_path.exists():
            with self.csv_path.open("w", encoding="utf-8", newline="") as f:
                csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()

    def load_config(self) -> dict[str, Any]:
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def load_trades(self) -> list[dict[str, str]]:
        if not self.csv_path.exists():
            return []
        with self.csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = []
            for r in reader:
                if not r.get("trade_id"):
                    continue
                rows.append({k: (r.get(k) or "").strip() for k in CSV_FIELDS})
            return rows

    def save_trades(self, trades: list[dict[str, str]]) -> None:
        tmp_path = self.csv_path.with_suffix(".csv.tmp")
        with tmp_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for row in trades:
                writer.writerow({k: row.get(k, "") for k in CSV_FIELDS})
        tmp_path.replace(self.csv_path)

    def next_trade_id(self, trades: list[dict[str, str]], opened_at_utc: str) -> str:
        date_part = opened_at_utc[:10].replace("-", "")
        prefix = f"TRD-{date_part}-"
        max_seq = 0
        for t in trades:
            tid = t.get("trade_id", "")
            if tid.startswith(prefix):
                try:
                    max_seq = max(max_seq, int(tid.split("-")[-1]))
                except ValueError:
                    pass
        return f"{prefix}{max_seq + 1:03d}"

    def copy_screenshot(self, src: str | None, trade_id: str, stage: str) -> str:
        if not src:
            return ""
        src_path = Path(src)
        if not src_path.exists():
            raise FileNotFoundError(f"Screenshot introuvable : {src}")
        ext = src_path.suffix or ".png"
        dest_name = f"{trade_id}_{stage}{ext}"
        dest_path = self.screenshots_dir / dest_name
        shutil.copy2(src_path, dest_path)
        return f"screenshots/{dest_name}"

    def write_markdown_entry(self, row: dict[str, str]) -> str:
        slug = safe_symbol_slug(row["symbol"])
        rel_path = f"entries/{row['trade_id']}_{slug}.md"
        full_path = self.root / rel_path

        entry = parse_opt_float(row["entry_price"])
        sl = parse_opt_float(row["sl_price"])
        tp1 = parse_opt_float(row["tp1_price"])
        tp2 = parse_opt_float(row["tp2_price"])
        exit_p = parse_opt_float(row["exit_price"])
        risk = parse_opt_float(row["risk_usd"])
        planned_rr = parse_opt_float(row["planned_rr"])
        realized_r = parse_opt_float(row["realized_r"])
        pnl = parse_opt_float(row["pnl_usd"])
        mfe_r = parse_opt_float(row["mfe_r"])
        mae_r = parse_opt_float(row["mae_r"])

        img_before = (
            f"![Avant {row['trade_id']}](../{row['screenshot_before']})"
            if row.get("screenshot_before")
            else "_Aucune capture enregistrée_"
        )
        img_after = (
            f"![Après {row['trade_id']}](../{row['screenshot_after']})"
            if row.get("screenshot_after")
            else "_En attente de clôture_"
        )

        content = f"""# Fiche Trade Prop-Firm — `{row['trade_id']}`

- **Symbole :** `{row['symbol']}` (`{row['asset_family']}`)
- **Direction :** `{row['direction']}` | **Statut :** `{row['status']}`
- **Ouvert (UTC) :** `{row['opened_at_utc']}`
- **Clôturé (UTC) :** `{row['closed_at_utc'] or 'N/D'}`
- **Session :** `{row['session']}` | **Mode :** `{row['mode']}` | **UT :** `{row['timeframe']}`
- **Indicateurs à l'entrée :** Quantum Score = `{row['quantum_score'] or 'N/D'}%` | ADX = `{row['adx'] or 'N/D'}` | MTF = `{row['mtf_alignment'] or 'N/D'}`

---

## Plan de Trade & Gestion du Risque

| Paramètre | Valeur |
|---|---|
| Prix d'entrée | `{entry if entry is not None else 'N/D'}` |
| Stop-Loss (SL) | `{sl if sl is not None else 'N/D'}` |
| TP1 (Break-Even) | `{tp1 if tp1 is not None else 'N/D'}` |
| TP2 (Cible) | `{tp2 if tp2 is not None else 'N/D'}` |
| Risque engagé (`1R`) | `{fmt_num(risk, 2, '$')}` |
| Lot | `{row['lot_size'] or 'N/D'}` |
| R:R Planifié (TP2) | `{fmt_num(planned_rr, 2, '', 'R')}` |

---

## Résultat & Audit Prop-Firm

| Métrique | Valeur |
|---|---|
| Prix de sortie | `{exit_p if exit_p is not None else 'N/D'}` |
| Résultat (`R`) | `{fmt_signed(realized_r, 2, '', 'R')}` |
| PnL (`USD`) | `{fmt_signed(pnl, 2, '$')}` |
| MFE / MAE (`R`) | `{fmt_num(mfe_r, 2, '', 'R')}` / `{fmt_num(mae_r, 2, '', 'R')}` |
| Note d'exécution | `{row['grade'] or 'N/D'}` |
| Plan respecté | `{row['rule_followed'] or 'N/D'}` |
| Tag comportement | `{row['mistake_tag'] or 'N/D'}` |

### Notes / Post-Mortem
{row['notes_short'] or '_Aucune note ajoutée._'}

---

## Preuves Visuelles

### Capture Avant (Setup)
{img_before}

### Capture Après (Clôture)
{img_after}
"""
        full_path.write_text(content, encoding="utf-8")
        return rel_path


def compute_planned_rr(direction: str, entry: float, sl: float, tp2: float | None) -> float | None:
    if tp2 is None:
        return None
    if direction == "LONG":
        risk_dist = entry - sl
        reward_dist = tp2 - entry
    else:
        risk_dist = sl - entry
        reward_dist = entry - tp2
    if risk_dist <= 0:
        raise ValueError(f"Stop-Loss incohérent pour {direction} : entry={entry}, sl={sl}")
    return round(reward_dist / risk_dist, 2)


def compute_realized_r(direction: str, entry: float, sl: float, exit_price: float) -> float:
    if direction == "LONG":
        risk_dist = entry - sl
        move = exit_price - entry
    else:
        risk_dist = sl - entry
        move = entry - exit_price
    if risk_dist <= 0:
        raise ValueError(f"Distance SL invalide : entry={entry}, sl={sl}")
    return round(move / risk_dist, 2)


def compute_analytics(config: dict[str, Any], trades: list[dict[str, str]]) -> dict[str, Any]:
    initial_cap = float(config["initial_capital_usd"])
    unit_risk = float(config["risk_per_trade_usd"])
    hard_floor = float(config.get("hard_equity_floor_usd", 0.0))
    soft_daily_r = float(config.get("soft_daily_loss_warning_r", -2.0))
    soft_consec = int(config.get("soft_consecutive_loss_warning", 2))

    closed = [t for t in trades if t["status"] in CLOSED_STATUSES]
    open_trades = [t for t in trades if t["status"] == "OPEN"]
    cancelled = [t for t in trades if t["status"] == "CANCELLED"]

    # Sort closed trades chronologically for equity curve & streaks
    closed_sorted = sorted(
        closed, key=lambda t: (t.get("closed_at_utc") or t.get("opened_at_utc") or "", t["trade_id"])
    )

    equity = initial_cap
    peak_equity = initial_cap
    max_dd_usd = 0.0
    max_dd_pct = 0.0
    equity_curve = [
        {"label": "Start", "equity": round(initial_cap, 2), "cum_r": 0.0, "trade_id": "INIT"}
    ]

    cum_r = 0.0
    wins: list[float] = []
    losses: list[float] = []
    bes = 0
    gross_profit = 0.0
    gross_loss = 0.0
    all_r: list[float] = []
    rules_checked = 0
    rules_yes = 0

    current_loss_streak = 0
    max_loss_streak = 0
    current_win_streak = 0
    max_win_streak = 0

    daily_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"trades": 0, "pnl_usd": 0.0, "r": 0.0, "wins": 0, "losses": 0, "be": 0}
    )

    def make_bucket() -> dict[str, Any]:
        return {"trades": 0, "wins": 0, "losses": 0, "be": 0, "pnl_usd": 0.0, "r_sum": 0.0}

    by_symbol: dict[str, dict[str, Any]] = defaultdict(make_bucket)
    by_family: dict[str, dict[str, Any]] = defaultdict(make_bucket)
    by_session: dict[str, dict[str, Any]] = defaultdict(make_bucket)
    by_mode: dict[str, dict[str, Any]] = defaultdict(make_bucket)
    by_mistake: dict[str, dict[str, Any]] = defaultdict(make_bucket)

    for t in closed_sorted:
        r_val = parse_opt_float(t["realized_r"])
        pnl_val = parse_opt_float(t["pnl_usd"])
        risk_val = parse_opt_float(t["risk_usd"]) or unit_risk

        if pnl_val is None and r_val is not None:
            pnl_val = round(r_val * risk_val, 2)
        if r_val is None and pnl_val is not None and risk_val > 0:
            r_val = round(pnl_val / risk_val, 2)

        if pnl_val is not None:
            equity = round(equity + pnl_val, 2)
            if pnl_val > 0:
                gross_profit += pnl_val
            elif pnl_val < 0:
                gross_loss += abs(pnl_val)
        if r_val is not None:
            cum_r = round(cum_r + r_val, 2)
            all_r.append(r_val)

        if equity > peak_equity:
            peak_equity = equity
        dd_usd = round(peak_equity - equity, 2)
        dd_pct = round((dd_usd / peak_equity) * 100.0, 2) if peak_equity > 0 else 0.0
        if dd_usd > max_dd_usd:
            max_dd_usd = dd_usd
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct

        equity_curve.append(
            {
                "label": t["trade_id"].split("-")[-1],
                "equity": equity,
                "cum_r": cum_r,
                "trade_id": t["trade_id"],
                "symbol": t["symbol"],
            }
        )

        st = t["status"]
        if st == "WIN":
            if r_val is not None:
                wins.append(r_val)
            current_win_streak += 1
            current_loss_streak = 0
            max_win_streak = max(max_win_streak, current_win_streak)
        elif st == "LOSS":
            if r_val is not None:
                losses.append(r_val)
            current_loss_streak += 1
            current_win_streak = 0
            max_loss_streak = max(max_loss_streak, current_loss_streak)
        elif st == "BE":
            bes += 1
            current_loss_streak = 0
            current_win_streak = 0

        rf = (t.get("rule_followed") or "").upper()
        if rf in ("YES", "NO"):
            rules_checked += 1
            if rf == "YES":
                rules_yes += 1

        day_key = (t.get("closed_at_utc") or t.get("opened_at_utc") or "UNKNOWN")[:10]
        ds = daily_stats[day_key]
        ds["trades"] += 1
        ds["pnl_usd"] = round(ds["pnl_usd"] + (pnl_val or 0.0), 2)
        ds["r"] = round(ds["r"] + (r_val or 0.0), 2)
        if st == "WIN":
            ds["wins"] += 1
        elif st == "LOSS":
            ds["losses"] += 1
        elif st == "BE":
            ds["be"] += 1

        for bucket_map, key in (
            (by_symbol, t["symbol"]),
            (by_family, t["asset_family"] or "OTHER"),
            (by_session, t["session"] or "N/D"),
            (by_mode, t["mode"] or "N/D"),
            (by_mistake, t["mistake_tag"] or "N/D"),
        ):
            b = bucket_map[key]
            b["trades"] += 1
            b["pnl_usd"] = round(b["pnl_usd"] + (pnl_val or 0.0), 2)
            b["r_sum"] = round(b["r_sum"] + (r_val or 0.0), 2)
            if st == "WIN":
                b["wins"] += 1
            elif st == "LOSS":
                b["losses"] += 1
            elif st == "BE":
                b["be"] += 1

    n_closed = len(closed_sorted)
    n_wins = sum(1 for t in closed_sorted if t["status"] == "WIN")
    n_losses = sum(1 for t in closed_sorted if t["status"] == "LOSS")
    win_rate = round((n_wins / n_closed) * 100.0, 1) if n_closed > 0 else None
    avg_win_r = round(sum(wins) / len(wins), 2) if wins else None
    avg_loss_r = round(sum(losses) / len(losses), 2) if losses else None
    expectancy_r = round(sum(all_r) / len(all_r), 2) if all_r else None
    expectancy_usd = (
        round((equity - initial_cap) / n_closed, 2) if n_closed > 0 else None
    )
    if gross_loss > 0:
        profit_factor: float | str | None = round(gross_profit / gross_loss, 2)
    elif gross_profit > 0:
        profit_factor = "INF"
    else:
        profit_factor = None

    compliance_pct = (
        round((rules_yes / rules_checked) * 100.0, 1) if rules_checked > 0 else None
    )

    net_pnl_usd = round(equity - initial_cap, 2)
    net_pnl_pct = round((net_pnl_usd / initial_cap) * 100.0, 2) if initial_cap > 0 else None
    current_dd_usd = round(peak_equity - equity, 2)
    current_dd_pct = round((current_dd_usd / peak_equity) * 100.0, 2) if peak_equity > 0 else 0.0
    bullets_left = max(0, math.floor((equity - hard_floor) / unit_risk)) if unit_risk > 0 else 0

    open_risk_usd = round(
        sum((parse_opt_float(t["risk_usd"]) or unit_risk) for t in open_trades), 2
    )
    today_key = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    today_stats = daily_stats.get(
        today_key, {"trades": 0, "pnl_usd": 0.0, "r": 0.0, "wins": 0, "losses": 0, "be": 0}
    )

    # Guardrail assessment
    warnings: list[str] = []
    guardrail_status = "GREEN"
    if equity < unit_risk or equity <= hard_floor:
        guardrail_status = "STOP"
        warnings.append(
            f"STOP CAPITAL : Equity (${equity:.2f}) insuffisante pour un risque de ${unit_risk:.2f}/trade."
        )
    else:
        if today_stats["r"] <= soft_daily_r:
            guardrail_status = "CAUTION"
            warnings.append(
                f"ALERTE TILT JOURNÉE : {today_stats['r']:+.2f}R aujourd'hui (seuil d'alerte {soft_daily_r:.1f}R)."
            )
        if current_loss_streak >= soft_consec:
            guardrail_status = "CAUTION"
            warnings.append(
                f"ALERTE SÉRIE : {current_loss_streak} pertes consécutives — pause audit recommandée."
            )
        if open_risk_usd >= equity and open_trades:
            guardrail_status = "CAUTION"
            warnings.append(
                f"EXPOSITION MAX : risque ouvert (${open_risk_usd:.2f}) >= equity (${equity:.2f})."
            )

    def finalize_buckets(bmap: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for k, v in bmap.items():
            wr = round((v["wins"] / v["trades"]) * 100.0, 1) if v["trades"] > 0 else None
            exp = round(v["r_sum"] / v["trades"], 2) if v["trades"] > 0 else None
            out.append({"key": k, **v, "win_rate": wr, "expectancy_r": exp})
        out.sort(key=lambda x: (-x["r_sum"], -x["trades"], x["key"]))
        return out

    return {
        "account_name": config.get("account_name", "Trading Journal Pro"),
        "generated_at_utc": utc_now_iso(),
        "initial_capital_usd": initial_cap,
        "risk_per_trade_usd": unit_risk,
        "equity_usd": equity,
        "peak_equity_usd": round(peak_equity, 2),
        "net_pnl_usd": net_pnl_usd,
        "net_pnl_pct": net_pnl_pct,
        "cum_r": cum_r,
        "current_dd_usd": current_dd_usd,
        "current_dd_pct": current_dd_pct,
        "max_dd_usd": max_dd_usd,
        "max_dd_pct": max_dd_pct,
        "bullets_left": bullets_left,
        "open_trades_count": len(open_trades),
        "open_risk_usd": open_risk_usd,
        "cancelled_count": len(cancelled),
        "closed_count": n_closed,
        "wins": n_wins,
        "losses": n_losses,
        "be": bes,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "expectancy_r": expectancy_r,
        "expectancy_usd": expectancy_usd,
        "avg_win_r": avg_win_r,
        "avg_loss_r": avg_loss_r,
        "compliance_pct": compliance_pct,
        "current_loss_streak": current_loss_streak,
        "max_loss_streak": max_loss_streak,
        "max_win_streak": max_win_streak,
        "today_key": today_key,
        "today_stats": today_stats,
        "guardrail_status": guardrail_status,
        "warnings": warnings,
        "equity_curve": equity_curve,
        "daily_stats": sorted(
            [{"day": d, **v} for d, v in daily_stats.items()], key=lambda x: x["day"], reverse=True
        ),
        "by_symbol": finalize_buckets(by_symbol),
        "by_family": finalize_buckets(by_family),
        "by_session": finalize_buckets(by_session),
        "by_mode": finalize_buckets(by_mode),
        "by_mistake": finalize_buckets(by_mistake),
    }


def build_svg_equity_curve(curve: list[dict[str, Any]], initial_cap: float) -> str:
    w, h = 760, 210
    pad_l, pad_r, pad_t, pad_b = 54, 18, 18, 28
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    ys = [p["equity"] for p in curve]
    min_y = min(min(ys), initial_cap)
    max_y = max(max(ys), initial_cap)
    if math.isclose(min_y, max_y):
        min_y = max(0.0, initial_cap - 2.0)
        max_y = initial_cap + 4.0
    else:
        span = max_y - min_y
        min_y = max(0.0, min_y - span * 0.12)
        max_y = max_y + span * 0.12

    def x_pos(i: int) -> float:
        if len(curve) <= 1:
            return pad_l + plot_w * 0.15
        return pad_l + (i / (len(curve) - 1)) * plot_w

    def y_pos(val: float) -> float:
        return pad_t + plot_h - ((val - min_y) / (max_y - min_y)) * plot_h

    base_y = y_pos(initial_cap)
    pts = [(x_pos(i), y_pos(p["equity"])) for i, p in enumerate(curve)]
    poly_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area_str = (
        f"{pts[0][0]:.1f},{pad_t + plot_h:.1f} "
        + poly_str
        + f" {pts[-1][0]:.1f},{pad_t + plot_h:.1f}"
    )

    last_eq = curve[-1]["equity"]
    stroke_col = "#22c55e" if last_eq >= initial_cap else "#ef4444"
    fill_col = "rgba(34,197,94,0.16)" if last_eq >= initial_cap else "rgba(239,68,68,0.16)"

    grid_lines = []
    for k in range(5):
        v = min_y + (max_y - min_y) * (k / 4)
        gy = y_pos(v)
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="#1f2937" stroke-width="1"/>'
            f'<text x="{pad_l - 8}" y="{gy + 4:.1f}" text-anchor="end" fill="#9ca3af" font-size="11">${v:.2f}</text>'
        )

    dots = []
    for i, (p, (x, y)) in enumerate(zip(curve, pts)):
        tip = html.escape(f"{p['trade_id']} | Equity: ${p['equity']:.2f} ({p['cum_r']:+.2f}R)")
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{stroke_col}" stroke="#0b1120" stroke-width="1.5">'
            f"<title>{tip}</title></circle>"
        )

    return f"""<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg">
  {"".join(grid_lines)}
  <line x1="{pad_l}" y1="{base_y:.1f}" x2="{w - pad_r}" y2="{base_y:.1f}" stroke="#64748b" stroke-dasharray="4,4" stroke-width="1.2"/>
  <polygon points="{area_str}" fill="{fill_col}" />
  <polyline fill="none" stroke="{stroke_col}" stroke-width="2.5" points="{poly_str}" />
  {"".join(dots)}
</svg>"""


def render_bucket_table(title: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return f"""<div class="card"><h3>{html.escape(title)}</h3><p class="muted">Aucun trade clôturé.</p></div>"""
    trs = []
    for r in rows:
        cls = "pos" if r["r_sum"] > 0 else ("neg" if r["r_sum"] < 0 else "muted")
        wr = f"{r['win_rate']:.1f}%" if r["win_rate"] is not None else "N/D"
        exp = fmt_signed(r["expectancy_r"], 2, "", "R")
        trs.append(
            f"<tr><td><code>{html.escape(str(r['key']))}</code></td>"
            f"<td>{r['trades']} ({r['wins']}W/{r['losses']}L/{r['be']}BE)</td>"
            f"<td>{wr}</td>"
            f"<td class='{cls}'>{fmt_signed(r['r_sum'], 2, '', 'R')}</td>"
            f"<td class='{cls}'>{exp}</td>"
            f"<td class='{cls}'>{fmt_signed(r['pnl_usd'], 2, '$')}</td></tr>"
        )
    return f"""<div class="card">
  <h3>{html.escape(title)}</h3>
  <table>
    <thead><tr><th>Segment</th><th>Trades</th><th>Win%</th><th>Total R</th><th>Exp.</th><th>PnL</th></tr></thead>
    <tbody>{"".join(trs)}</tbody>
  </table>
</div>"""


def build_dashboard_html(store: JournalStore, config: dict[str, Any], trades: list[dict[str, str]]) -> Path:
    s = compute_analytics(config, trades)
    svg = build_svg_equity_curve(s["equity_curve"], s["initial_capital_usd"])

    status_badge_cls = {
        "GREEN": "badge-green",
        "CAUTION": "badge-amber",
        "STOP": "badge-red",
    }[s["guardrail_status"]]

    warn_html = ""
    if s["warnings"]:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in s["warnings"])
        warn_html = f'<div class="alert"><strong>Garde-fous Prop-Firm :</strong><ul>{items}</ul></div>'

    # Bullets visual bar (out of 5 base bullets or current)
    bullet_total = max(5, s["bullets_left"])
    bullets_dots = "".join(
        f'<span class="bullet {"on" if i < s["bullets_left"] else "off"}"></span>'
        for i in range(bullet_total)
    )

    trade_rows_html = []
    for t in reversed(trades):
        r_val = parse_opt_float(t["realized_r"])
        pnl_val = parse_opt_float(t["pnl_usd"])
        rr_plan = parse_opt_float(t["planned_rr"])
        st = t["status"]
        st_cls = {
            "WIN": "badge-green",
            "LOSS": "badge-red",
            "BE": "badge-slate",
            "OPEN": "badge-blue",
            "CANCELLED": "badge-slate",
        }.get(st, "badge-slate")
        pnl_cls = "pos" if (pnl_val or 0) > 0 else ("neg" if (pnl_val or 0) < 0 else "muted")

        links = []
        if t.get("screenshot_before"):
            links.append(
                f'<a href="#" class="shot-link" data-src="{html.escape(t["screenshot_before"])}">Avant</a>'
            )
        if t.get("screenshot_after"):
            links.append(
                f'<a href="#" class="shot-link" data-src="{html.escape(t["screenshot_after"])}">Après</a>'
            )
        if t.get("notes_file"):
            links.append(f'<a href="{html.escape(t["notes_file"])}" target="_blank">Fiche</a>')
        links_str = " · ".join(links) if links else '<span class="muted">N/D</span>'

        trade_rows_html.append(
            f'<tr data-status="{html.escape(st)}" data-symbol="{html.escape(t["symbol"])}" data-mode="{html.escape(t["mode"])}">'
            f'<td><code>{html.escape(t["trade_id"])}</code><div class="sub">{html.escape(t["opened_at_utc"][:16])}</div></td>'
            f'<td><strong>{html.escape(t["symbol"])}</strong><div class="sub">{html.escape(t["asset_family"])} · {html.escape(t["timeframe"])}</div></td>'
            f'<td><span class="dir-{t["direction"].lower()}">{html.escape(t["direction"])}</span></td>'
            f'<td><span class="badge {st_cls}">{html.escape(st)}</span></td>'
            f'<td>{html.escape(t["mode"])}<div class="sub">{html.escape(t["session"])} · ADX {html.escape(t["adx"] or "N/D")}</div></td>'
            f'<td>{html.escape(t["entry_price"] or "N/D")} / {html.escape(t["sl_price"] or "N/D")} / {html.escape(t["tp2_price"] or "N/D")}'
            f'<div class="sub">Plan: {fmt_num(rr_plan, 2, "", "R")} · Risk: ${html.escape(t["risk_usd"] or "N/D")}</div></td>'
            f'<td class="{pnl_cls}"><strong>{fmt_signed(r_val, 2, "", "R")}</strong><div class="sub">{fmt_signed(pnl_val, 2, "$")}</div></td>'
            f'<td>{html.escape(t["grade"] or "N/D")}<div class="sub">{html.escape(t["mistake_tag"] or "N/D")}</div></td>'
            f"<td>{links_str}</td>"
            f"</tr>"
        )

    if not trade_rows_html:
        trade_rows_html.append(
            '<tr><td colspan="9" class="muted" style="text-align:center;padding:24px;">'
            f"Aucun trade enregistré — journal vierge prêt (${s['initial_capital_usd']:.2f} capital · {s['bullets_left']} balles de ${s['risk_per_trade_usd']:.2f}).</td></tr>"
        )

    daily_rows = []
    for d in s["daily_stats"]:
        cls = "pos" if d["pnl_usd"] > 0 else ("neg" if d["pnl_usd"] < 0 else "muted")
        daily_rows.append(
            f"<tr><td><code>{html.escape(d['day'])}</code></td>"
            f"<td>{d['trades']} ({d['wins']}W/{d['losses']}L/{d['be']}BE)</td>"
            f"<td class='{cls}'>{fmt_signed(d['r'], 2, '', 'R')}</td>"
            f"<td class='{cls}'>{fmt_signed(d['pnl_usd'], 2, '$')}</td></tr>"
        )
    daily_html = (
        f"<table><thead><tr><th>Date UTC</th><th>Trades</th><th>R</th><th>PnL</th></tr></thead>"
        f"<tbody>{''.join(daily_rows)}</tbody></table>"
        if daily_rows
        else '<p class="muted">Aucune journée clôturée.</p>'
    )

    pf_str = (
        s["profit_factor"]
        if isinstance(s["profit_factor"], str)
        else fmt_num(s["profit_factor"], 2)
    )
    pnl_cls_main = "pos" if s["net_pnl_usd"] > 0 else ("neg" if s["net_pnl_usd"] < 0 else "")

    page = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{html.escape(s['account_name'])} — Prop-Firm Journal</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#111827; --border:#1f2937; --text:#e5e7eb; --muted:#9ca3af;
    --green:#22c55e; --red:#ef4444; --amber:#f59e0b; --blue:#38bdf8;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:Inter,Segoe UI,system-ui,sans-serif; background:var(--bg); color:var(--text); padding:20px; }}
  .wrap {{ max-width:1360px; margin:0 auto; }}
  header {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:18px; border-bottom:1px solid var(--border); padding-bottom:14px; }}
  h1 {{ margin:0; font-size:20px; letter-spacing:-0.02em; }}
  h3 {{ margin:0 0 10px 0; font-size:14px; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); }}
  .sub {{ font-size:11px; color:var(--muted); margin-top:2px; }}
  .muted {{ color:var(--muted); }}
  .pos {{ color:var(--green); }}
  .neg {{ color:var(--red); }}
  .badge {{ display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; letter-spacing:0.04em; }}
  .badge-green {{ background:rgba(34,197,94,0.15); color:var(--green); border:1px solid rgba(34,197,94,0.4); }}
  .badge-amber {{ background:rgba(245,158,11,0.15); color:var(--amber); border:1px solid rgba(245,158,11,0.4); }}
  .badge-red {{ background:rgba(239,68,68,0.15); color:var(--red); border:1px solid rgba(239,68,68,0.4); }}
  .badge-blue {{ background:rgba(56,189,248,0.15); color:var(--blue); border:1px solid rgba(56,189,248,0.4); }}
  .badge-slate {{ background:#1f2937; color:#cbd5e1; border:1px solid #334155; }}
  .alert {{ background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.45); border-radius:10px; padding:12px 16px; margin-bottom:16px; font-size:13px; }}
  .alert ul {{ margin:6px 0 0 18px; padding:0; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:12px; margin-bottom:16px; }}
  .kpi {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:14px; }}
  .kpi .lbl {{ font-size:11px; text-transform:uppercase; letter-spacing:0.05em; color:var(--muted); }}
  .kpi .val {{ font-size:22px; font-weight:700; margin-top:4px; }}
  .bullets {{ display:flex; gap:5px; margin-top:6px; flex-wrap:wrap; }}
  .bullet {{ width:14px; height:8px; border-radius:3px; }}
  .bullet.on {{ background:var(--green); }}
  .bullet.off {{ background:#374151; }}
  .grid-2 {{ display:grid; grid-template-columns:2fr 1fr; gap:14px; margin-bottom:14px; }}
  .grid-3 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(310px,1fr)); gap:14px; margin-bottom:14px; }}
  @media (max-width:920px) {{ .grid-2 {{ grid-template-columns:1fr; }} }}
  .card {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:14px; overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
  th, td {{ text-align:left; padding:8px 8px; border-bottom:1px solid var(--border); vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; }}
  .dir-long {{ color:var(--green); font-weight:700; }}
  .dir-short {{ color:var(--red); font-weight:700; }}
  .filters {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px; }}
  .filters select, .filters input {{ background:#0b1120; color:var(--text); border:1px solid var(--border); border-radius:6px; padding:6px 10px; font-size:12px; }}
  a {{ color:var(--blue); text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  #lightbox {{ display:none; position:fixed; inset:0; background:rgba(0,0,0,0.85); z-index:50; align-items:center; justify-content:center; padding:24px; }}
  #lightbox img {{ max-width:95vw; max-height:90vh; border-radius:8px; border:1px solid #334155; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>{html.escape(s['account_name'])}</h1>
      <div class="sub">Risque fixe : <strong>${s['risk_per_trade_usd']:.2f} / trade (1R)</strong> · Trades/jour : <strong>Dynamique (SETUP VALIDÉ)</strong> · MAJ UTC : {html.escape(s['generated_at_utc'])}</div>
    </div>
    <span class="badge {status_badge_cls}">GARDE-FOU : {html.escape(s['guardrail_status'])}</span>
  </header>

  {warn_html}

  <div class="kpis">
    <div class="kpi">
      <div class="lbl">Equity / Capital</div>
      <div class="val">${s['equity_usd']:.2f}</div>
      <div class="sub {pnl_cls_main}">{fmt_signed(s['net_pnl_usd'], 2, '$')} ({fmt_signed(s['net_pnl_pct'], 1, '', '%')}) · {fmt_signed(s['cum_r'], 2, '', 'R')}</div>
    </div>
    <div class="kpi">
      <div class="lbl">Balles de ${s['risk_per_trade_usd']:.2f} restantes</div>
      <div class="val">{s['bullets_left']}</div>
      <div class="bullets">{bullets_dots}</div>
    </div>
    <div class="kpi">
      <div class="lbl">Win Rate / Profit Factor</div>
      <div class="val">{fmt_num(s['win_rate'], 1, '', '%')}</div>
      <div class="sub">PF: {pf_str} · {s['wins']}W / {s['losses']}L / {s['be']}BE ({s['closed_count']} clos)</div>
    </div>
    <div class="kpi">
      <div class="lbl">Expectancy (Espérance)</div>
      <div class="val">{fmt_signed(s['expectancy_r'], 2, '', 'R')}</div>
      <div class="sub">{fmt_signed(s['expectancy_usd'], 2, '$')} / trade · Avg W/L: {fmt_num(s['avg_win_r'], 2, '', 'R')} / {fmt_num(s['avg_loss_r'], 2, '', 'R')}</div>
    </div>
    <div class="kpi">
      <div class="lbl">Drawdown (Actuel / Max)</div>
      <div class="val">{s['current_dd_pct']:.1f}%</div>
      <div class="sub">Actuel: -${s['current_dd_usd']:.2f} · Max: -${s['max_dd_usd']:.2f} ({s['max_dd_pct']:.1f}%)</div>
    </div>
    <div class="kpi">
      <div class="lbl">Discipline & Ouverts</div>
      <div class="val">{fmt_num(s['compliance_pct'], 1, '', '%')}</div>
      <div class="sub">Ouverts: {s['open_trades_count']} (${s['open_risk_usd']:.2f} à risque) · Max L-streak: {s['max_loss_streak']}</div>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h3>Courbe d'Équité (USD)</h3>
      {svg}
    </div>
    <div class="card">
      <h3>Journal Quotidien (UTC)</h3>
      {daily_html}
    </div>
  </div>

  <div class="grid-3">
    {render_bucket_table("Edge par Indice", s["by_symbol"])}
    {render_bucket_table("Edge par Famille (Jump vs Smooth)", s["by_family"])}
    {render_bucket_table("Edge par Session & Mode", s["by_mode"] + s["by_session"])}
  </div>

  <div class="grid-3">
    {render_bucket_table("Coût des Erreurs / Discipline", s["by_mistake"])}
  </div>

  <div class="card">
    <h3>Historique Complet des Trades ({len(trades)})</h3>
    <div class="filters">
      <input id="fSym" placeholder="Filtrer symbole (ex. JUMP_75)..." />
      <select id="fStatus">
        <option value="">Tous statuts</option>
        <option value="OPEN">OPEN</option>
        <option value="WIN">WIN</option>
        <option value="LOSS">LOSS</option>
        <option value="BE">BE</option>
        <option value="CANCELLED">CANCELLED</option>
      </select>
      <select id="fMode">
        <option value="">Tous modes</option>
        <option value="INDICATEURS_PA">INDICATEURS_PA</option>
        <option value="PA_PUR_TRACES">PA_PUR_TRACES</option>
      </select>
    </div>
    <table id="tradesTable">
      <thead>
        <tr>
          <th>ID / Date</th><th>Symbole</th><th>Dir</th><th>Statut</th><th>Mode / Session</th>
          <th>Entry / SL / TP2</th><th>Résultat</th><th>Note / Tag</th><th>Preuves</th>
        </tr>
      </thead>
      <tbody>{"".join(trade_rows_html)}</tbody>
    </table>
  </div>
</div>

<div id="lightbox" onclick="this.style.display='none'"><img id="lbImg" src="" alt="Capture trade" /></div>
<script>
  const fSym = document.getElementById('fSym');
  const fStatus = document.getElementById('fStatus');
  const fMode = document.getElementById('fMode');
  function applyFilters() {{
    const s = fSym.value.trim().toUpperCase();
    const st = fStatus.value;
    const m = fMode.value;
    document.querySelectorAll('#tradesTable tbody tr[data-status]').forEach(tr => {{
      const okS = !s || tr.dataset.symbol.toUpperCase().includes(s);
      const okSt = !st || tr.dataset.status === st;
      const okM = !m || tr.dataset.mode === m;
      tr.style.display = (okS && okSt && okM) ? '' : 'none';
    }});
  }}
  [fSym, fStatus, fMode].forEach(el => el.addEventListener('input', applyFilters));
  document.querySelectorAll('.shot-link').forEach(a => {{
    a.addEventListener('click', e => {{
      e.preventDefault();
      document.getElementById('lbImg').src = a.dataset.src;
      document.getElementById('lightbox').style.display = 'flex';
    }});
  }});
</script>
</body>
</html>
"""
    store.dashboard_path.write_text(page, encoding="utf-8")
    return store.dashboard_path


def cmd_init(store: JournalStore, _args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()
    dash = build_dashboard_html(store, cfg, trades)
    print(f"OK: journal prêt dans {store.root} | dashboard={dash}")
    return 0


def cmd_open(store: JournalStore, args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()
    analytics = compute_analytics(cfg, trades)

    direction = args.direction.upper()
    if direction not in VALID_DIRECTIONS:
        raise ValueError(f"Direction invalide : {direction}")
    session = (args.session or "N/D").upper()
    if session not in VALID_SESSIONS:
        raise ValueError(f"Session invalide : {session}")
    mode = (args.mode or "INDICATEURS_PA").upper()
    if mode not in VALID_MODES:
        raise ValueError(f"Mode invalide : {mode}")

    risk_usd = float(args.risk_usd if args.risk_usd is not None else cfg["risk_per_trade_usd"])
    if risk_usd <= 0:
        raise ValueError("risk_usd doit être > 0")

    planned_rr = compute_planned_rr(direction, args.entry, args.sl, args.tp2)
    opened_at = args.opened_at or utc_now_iso()
    trade_id = store.next_trade_id(trades, opened_at)

    warnings: list[str] = list(analytics["warnings"])
    if planned_rr is not None and planned_rr < float(cfg.get("min_planned_rr", 2.0)):
        warnings.append(
            f"ATTENTION R:R : R:R planifié ({planned_rr:.2f}) < minimum prop-firm ({cfg['min_planned_rr']:.2f})."
        )
    if analytics["equity_usd"] < risk_usd:
        warnings.append(
            f"ATTENTION CAPITAL : Equity (${analytics['equity_usd']:.2f}) < risque demandé (${risk_usd:.2f})."
        )

    shot_before = store.copy_screenshot(args.screenshot_before, trade_id, "before")
    row: dict[str, str] = {k: "" for k in CSV_FIELDS}
    row.update(
        {
            "trade_id": trade_id,
            "opened_at_utc": opened_at,
            "closed_at_utc": "",
            "symbol": args.symbol.upper(),
            "asset_family": (args.family or infer_asset_family(args.symbol)).upper(),
            "direction": direction,
            "status": "OPEN",
            "session": session,
            "mode": mode,
            "timeframe": args.timeframe,
            "quantum_score": "" if args.quantum_score is None else str(args.quantum_score),
            "adx": "" if args.adx is None else str(args.adx),
            "mtf_alignment": (args.mtf or "N/D").upper(),
            "entry_price": str(args.entry),
            "sl_price": str(args.sl),
            "tp1_price": "" if args.tp1 is None else str(args.tp1),
            "tp2_price": "" if args.tp2 is None else str(args.tp2),
            "exit_price": "",
            "risk_usd": f"{risk_usd:.2f}",
            "lot_size": "" if args.lot is None else str(args.lot),
            "planned_rr": "" if planned_rr is None else f"{planned_rr:.2f}",
            "realized_r": "",
            "pnl_usd": "",
            "mfe_r": "",
            "mae_r": "",
            "grade": "N/D",
            "rule_followed": "N/D",
            "mistake_tag": "N/D",
            "screenshot_before": shot_before,
            "screenshot_after": "",
            "notes_short": args.notes or "",
        }
    )
    row["notes_file"] = store.write_markdown_entry(row)
    trades.append(row)
    store.save_trades(trades)
    build_dashboard_html(store, cfg, trades)

    print(
        f"OPENED {trade_id} | {row['symbol']} {direction} @ {args.entry} "
        f"(SL {args.sl}, TP2 {args.tp2 or 'N/D'}, R:R {planned_rr or 'N/D'}, Risk ${risk_usd:.2f})"
    )
    for w in warnings:
        print(f"WARNING: {w}")
    return 0


def cmd_close(store: JournalStore, args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()

    target = next((t for t in trades if t["trade_id"] == args.id), None)
    if target is None:
        raise KeyError(f"Trade introuvable : {args.id}")

    entry = float(target["entry_price"])
    sl = float(target["sl_price"])
    risk_usd = parse_opt_float(target["risk_usd"]) or float(cfg["risk_per_trade_usd"])

    if args.realized_r is not None:
        realized_r = round(float(args.realized_r), 2)
    elif args.pnl_usd is not None:
        realized_r = round(float(args.pnl_usd) / risk_usd, 2)
    elif args.exit is not None:
        realized_r = compute_realized_r(target["direction"], entry, sl, float(args.exit))
    else:
        raise ValueError("Fournir au moins --exit, --realized-r ou --pnl-usd.")

    pnl_usd = round(
        float(args.pnl_usd) if args.pnl_usd is not None else realized_r * risk_usd, 2
    )

    if args.status:
        status = args.status.upper()
    elif pnl_usd > 0.01:
        status = "WIN"
    elif pnl_usd < -0.01:
        status = "LOSS"
    else:
        status = "BE"

    if status not in CLOSED_STATUSES:
        raise ValueError(f"Statut de clôture invalide : {status}")

    grade = (args.grade or "N/D").upper()
    if grade not in VALID_GRADES:
        raise ValueError(f"Note invalide : {grade}")
    rule_followed = (args.rule_followed or "N/D").upper()
    if rule_followed not in VALID_RULES:
        raise ValueError(f"rule_followed invalide : {rule_followed}")
    mistake = (args.mistake_tag or ("PLAN_RESPECTE" if rule_followed == "YES" else "N/D")).upper()
    if mistake not in VALID_MISTAKES:
        raise ValueError(f"mistake_tag invalide : {mistake}")

    shot_after = store.copy_screenshot(args.screenshot_after, target["trade_id"], "after")
    target["closed_at_utc"] = args.closed_at or utc_now_iso()
    target["status"] = status
    if args.exit is not None:
        target["exit_price"] = str(args.exit)
    target["realized_r"] = f"{realized_r:.2f}"
    target["pnl_usd"] = f"{pnl_usd:.2f}"
    if args.mfe_r is not None:
        target["mfe_r"] = f"{args.mfe_r:.2f}"
    if args.mae_r is not None:
        target["mae_r"] = f"{args.mae_r:.2f}"
    target["grade"] = grade
    target["rule_followed"] = rule_followed
    target["mistake_tag"] = mistake
    if shot_after:
        target["screenshot_after"] = shot_after
    if args.notes:
        target["notes_short"] = (
            f"{target['notes_short']} | Clôture: {args.notes}".strip(" |")
            if target["notes_short"]
            else args.notes
        )

    target["notes_file"] = store.write_markdown_entry(target)
    store.save_trades(trades)
    build_dashboard_html(store, cfg, trades)
    s = compute_analytics(cfg, trades)

    print(
        f"CLOSED {target['trade_id']} | {status} {realized_r:+.2f}R ({pnl_usd:+.2f}$) "
        f"| Equity: ${s['equity_usd']:.2f} | Balles ${s['risk_per_trade_usd']:.2f}: {s['bullets_left']} | Garde-fou: {s['guardrail_status']}"
    )
    for w in s["warnings"]:
        print(f"WARNING: {w}")
    return 0


def cmd_cancel(store: JournalStore, args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()
    target = next((t for t in trades if t["trade_id"] == args.id), None)
    if target is None:
        raise KeyError(f"Trade introuvable : {args.id}")
    target["status"] = "CANCELLED"
    target["closed_at_utc"] = utc_now_iso()
    if args.notes:
        target["notes_short"] = args.notes
    target["notes_file"] = store.write_markdown_entry(target)
    store.save_trades(trades)
    build_dashboard_html(store, cfg, trades)
    print(f"CANCELLED {target['trade_id']} | {target['symbol']}")
    return 0


def cmd_stats(store: JournalStore, args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()
    s = compute_analytics(cfg, trades)
    if args.json:
        print(json.dumps(s, indent=2, ensure_ascii=False))
        return 0
    pf = s["profit_factor"] if isinstance(s["profit_factor"], str) else fmt_num(s["profit_factor"], 2)
    print(f"=== {s['account_name']} ===")
    print(
        f"Equity: ${s['equity_usd']:.2f} ({fmt_signed(s['net_pnl_usd'], 2, '$')} / "
        f"{fmt_signed(s['net_pnl_pct'], 1, '', '%')} / {fmt_signed(s['cum_r'], 2, '', 'R')}) "
        f"| Balles ${s['risk_per_trade_usd']:.2f}: {s['bullets_left']} | Statut: {s['guardrail_status']}"
    )
    print(
        f"Trades: {s['closed_count']} clos ({s['wins']}W/{s['losses']}L/{s['be']}BE) "
        f"| {s['open_trades_count']} ouvert(s) (${s['open_risk_usd']:.2f} à risque)"
    )
    print(
        f"WinRate: {fmt_num(s['win_rate'], 1, '', '%')} | PF: {pf} "
        f"| Exp: {fmt_signed(s['expectancy_r'], 2, '', 'R')} ({fmt_signed(s['expectancy_usd'], 2, '$')}) "
        f"| MaxDD: -${s['max_dd_usd']:.2f} ({s['max_dd_pct']:.1f}%) | Discipline: {fmt_num(s['compliance_pct'], 1, '', '%')}"
    )
    for w in s["warnings"]:
        print(f"WARNING: {w}")
    return 0


def cmd_build_dashboard(store: JournalStore, _args: argparse.Namespace) -> int:
    store.ensure_structure()
    cfg = store.load_config()
    trades = store.load_trades()
    dash = build_dashboard_html(store, cfg, trades)
    print(f"OK: dashboard généré -> {dash}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Prop-Firm Trading Journal Pro CLI")
    p.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="Dossier racine du journal",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Initialiser le journal et le dashboard")

    po = sub.add_parser("open", help="Enregistrer un nouveau trade OPEN")
    po.add_argument("--symbol", required=True)
    po.add_argument("--direction", required=True, choices=["LONG", "SHORT", "long", "short"])
    po.add_argument("--entry", required=True, type=float)
    po.add_argument("--sl", required=True, type=float)
    po.add_argument("--tp1", type=float, default=None)
    po.add_argument("--tp2", type=float, default=None)
    po.add_argument("--risk-usd", type=float, default=None)
    po.add_argument("--lot", type=float, default=None)
    po.add_argument("--timeframe", default="5m")
    po.add_argument("--session", default="N/D")
    po.add_argument("--mode", default="INDICATEURS_PA")
    po.add_argument("--family", default=None)
    po.add_argument("--quantum-score", type=int, default=None)
    po.add_argument("--adx", type=float, default=None)
    po.add_argument("--mtf", default="N/D")
    po.add_argument("--screenshot-before", default=None)
    po.add_argument("--opened-at", default=None)
    po.add_argument("--notes", default="")

    pc = sub.add_parser("close", help="Clôturer un trade existant")
    pc.add_argument("--id", required=True)
    pc.add_argument("--exit", type=float, default=None)
    pc.add_argument("--status", default=None)
    pc.add_argument("--realized-r", type=float, default=None)
    pc.add_argument("--pnl-usd", type=float, default=None)
    pc.add_argument("--mfe-r", type=float, default=None)
    pc.add_argument("--mae-r", type=float, default=None)
    pc.add_argument("--grade", default="N/D")
    pc.add_argument("--rule-followed", default="N/D")
    pc.add_argument("--mistake-tag", default=None)
    pc.add_argument("--screenshot-after", default=None)
    pc.add_argument("--closed-at", default=None)
    pc.add_argument("--notes", default="")

    px = sub.add_parser("cancel", help="Annuler un ordre non exécuté")
    px.add_argument("--id", required=True)
    px.add_argument("--notes", default="")

    ps = sub.add_parser("stats", help="Afficher les statistiques Prop-Firm")
    ps.add_argument("--json", action="store_true")

    sub.add_parser("build-dashboard", help="Regénérer dashboard.html")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = JournalStore(Path(args.root))
    handlers = {
        "init": cmd_init,
        "open": cmd_open,
        "close": cmd_close,
        "cancel": cmd_cancel,
        "stats": cmd_stats,
        "build-dashboard": cmd_build_dashboard,
    }
    return handlers[args.cmd](store, args)


if __name__ == "__main__":
    sys.exit(main())
