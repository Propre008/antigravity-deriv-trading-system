"""Stateless cloud persistence backed by Vercel Private Blob with local memory fallback."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from scripts import journal

try:
    from vercel import blob as vercel_blob
except ImportError:  # Local desktop/test without vercel-blob installed
    vercel_blob = None

ALERTS_BLOB_PATH = "state/alerts.json"
JOURNAL_BLOB_PATH = "state/journal.json"
MAX_SENT_KEYS = 60

ROOT_DIR = Path(__file__).resolve().parent.parent
LOCAL_CONFIG_PATH = ROOT_DIR / "config.json"


def _default_config() -> dict[str, Any]:
    if LOCAL_CONFIG_PATH.exists():
        return json.loads(LOCAL_CONFIG_PATH.read_text(encoding="utf-8"))
    return {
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


class CloudStateStore:
    """Persist alert deduplication keys and Prop-Firm journal state safely."""

    def __init__(self) -> None:
        self._mem: dict[str, dict[str, Any]] = {}

    @property
    def has_blob(self) -> bool:
        return bool(vercel_blob is not None and os.environ.get("BLOB_READ_WRITE_TOKEN"))

    async def _read_json(self, pathname: str, default: dict[str, Any]) -> dict[str, Any]:
        if not self.has_blob:
            if pathname not in self._mem:
                self._mem[pathname] = copy.deepcopy(default)
            return copy.deepcopy(self._mem[pathname])

        try:
            res = await vercel_blob.get_blob(pathname, access="private")
            return json.loads(res.body.decode("utf-8"))
        except Exception as exc:
            if type(exc).__name__ == "BlobNotFoundError" or "not found" in str(exc).lower():
                return copy.deepcopy(default)
            raise

    async def _write_json(self, pathname: str, payload: dict[str, Any]) -> None:
        if not self.has_blob:
            self._mem[pathname] = copy.deepcopy(payload)
            return

        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        await vercel_blob.put_blob(
            pathname,
            raw,
            access="private",
            content_type="application/json",
            add_random_suffix=False,
            allow_overwrite=True,
        )

    async def load_alerts(self) -> list[str]:
        data = await self._read_json(ALERTS_BLOB_PATH, {"sent": []})
        sent = data.get("sent", [])
        return [str(x) for x in sent][-MAX_SENT_KEYS:]

    async def save_alerts(self, sent_keys: list[str]) -> None:
        trimmed = [str(x) for x in sent_keys][-MAX_SENT_KEYS:]
        await self._write_json(ALERTS_BLOB_PATH, {"sent": trimmed})

    async def load_journal(self) -> dict[str, Any]:
        default_state = {"config": _default_config(), "trades": []}
        data = await self._read_json(JOURNAL_BLOB_PATH, default_state)
        if "config" not in data:
            data["config"] = _default_config()
        if "trades" not in data:
            data["trades"] = []
        # Auto-upgrade untouched legacy $10 / 1R=$2.00 cloud config to v2.9 ($30 / 1R=$2.50)
        cfg = data["config"]
        if (
            not data["trades"]
            and cfg.get("initial_capital_usd") == 10.0
            and cfg.get("risk_per_trade_usd") == 2.0
            and "10$" in str(cfg.get("account_name", ""))
        ):
            data["config"] = _default_config()
            if self.has_blob:
                await self.save_journal(data)
        return data

    async def save_journal(self, state: dict[str, Any]) -> None:
        await self._write_json(JOURNAL_BLOB_PATH, state)

    async def get_stats(self) -> dict[str, Any]:
        state = await self.load_journal()
        analytics = journal.compute_analytics(state["config"], state["trades"])
        open_trades = [t for t in state["trades"] if t.get("status") == "OPEN"]
        analytics["open_trades"] = open_trades
        return analytics

    async def open_trade(
        self,
        symbol: str,
        direction: str,
        entry: float,
        sl: float,
        tp1: float | None = None,
        tp2: float | None = None,
        lot: float | None = None,
        notes: str = "Via Telegram Cloud",
    ) -> tuple[dict[str, str], dict[str, Any]]:
        state = await self.load_journal()
        cfg = state["config"]
        trades: list[dict[str, str]] = state["trades"]
        dir_norm = direction.upper()
        if dir_norm == "BUY":
            dir_norm = "LONG"
        elif dir_norm == "SELL":
            dir_norm = "SHORT"
        if dir_norm not in journal.VALID_DIRECTIONS:
            raise ValueError(f"Direction invalide: {direction} (attendu LONG/SHORT/BUY/SELL)")

        risk_usd = float(cfg["risk_per_trade_usd"])
        planned_rr = journal.compute_planned_rr(dir_norm, entry, sl, tp2)
        if tp2 is None:
            risk_dist = (entry - sl) if dir_norm == "LONG" else (sl - entry)
            if risk_dist <= 0:
                raise ValueError(f"SL incoherent pour {dir_norm}: entry={entry}, sl={sl}")
            if tp1 is None:
                tp1 = round(entry + (2.0 * risk_dist if dir_norm == "LONG" else -2.0 * risk_dist), 4)
            tp2 = round(entry + (2.5 * risk_dist if dir_norm == "LONG" else -2.5 * risk_dist), 4)
            planned_rr = journal.compute_planned_rr(dir_norm, entry, sl, tp2)

        opened_at = journal.utc_now_iso()
        date_part = opened_at[:10].replace("-", "")
        prefix = f"TRD-{date_part}-"
        max_seq = 0
        for t in trades:
            tid = t.get("trade_id", "")
            if tid.startswith(prefix):
                try:
                    max_seq = max(max_seq, int(tid.split("-")[-1]))
                except ValueError:
                    pass
        trade_id = f"{prefix}{max_seq + 1:03d}"

        row: dict[str, str] = {k: "" for k in journal.CSV_FIELDS}
        row.update(
            {
                "trade_id": trade_id,
                "opened_at_utc": opened_at,
                "closed_at_utc": "",
                "symbol": symbol.upper(),
                "asset_family": journal.infer_asset_family(symbol).upper(),
                "direction": dir_norm,
                "status": "OPEN",
                "session": "CLOUD_BOT",
                "mode": "INDICATEURS_PA",
                "timeframe": "5m",
                "quantum_score": "",
                "adx": "",
                "mtf_alignment": "N/D",
                "entry_price": str(entry),
                "sl_price": str(sl),
                "tp1_price": "" if tp1 is None else str(tp1),
                "tp2_price": "" if tp2 is None else str(tp2),
                "exit_price": "",
                "risk_usd": f"{risk_usd:.2f}",
                "lot_size": "" if lot is None else str(lot),
                "planned_rr": "" if planned_rr is None else f"{planned_rr:.2f}",
                "realized_r": "",
                "pnl_usd": "",
                "mfe_r": "",
                "mae_r": "",
                "grade": "N/D",
                "rule_followed": "N/D",
                "mistake_tag": "N/D",
                "screenshot_before": "",
                "screenshot_after": "",
                "notes_file": "",
                "notes_short": notes,
            }
        )
        trades.append(row)
        await self.save_journal(state)
        analytics = journal.compute_analytics(cfg, trades)
        return row, analytics

    async def close_trade(
        self,
        trade_ref: str,
        exit_price: float,
        grade: str = "N/D",
        rule_followed: str = "N/D",
    ) -> tuple[dict[str, str], dict[str, Any]]:
        state = await self.load_journal()
        cfg = state["config"]
        trades: list[dict[str, str]] = state["trades"]

        if trade_ref.upper() == "LAST":
            open_list = [t for t in trades if t.get("status") == "OPEN"]
            if not open_list:
                raise KeyError("Aucun trade OPEN a cloturer.")
            target = open_list[-1]
        else:
            target = next((t for t in trades if t.get("trade_id", "").upper() == trade_ref.upper()), None)
            if target is None:
                raise KeyError(f"Trade introuvable: {trade_ref}")

        entry = float(target["entry_price"])
        sl = float(target["sl_price"])
        risk_usd = journal.parse_opt_float(target.get("risk_usd")) or float(cfg["risk_per_trade_usd"])
        realized_r = journal.compute_realized_r(target["direction"], entry, sl, exit_price)
        pnl_usd = round(realized_r * risk_usd, 2)
        status = "WIN" if pnl_usd > 0.01 else ("LOSS" if pnl_usd < -0.01 else "BE")

        grade_norm = (grade or "N/D").upper()
        if grade_norm not in journal.VALID_GRADES:
            grade_norm = "N/D"
        rule_norm = (rule_followed or "N/D").upper()
        if rule_norm not in journal.VALID_RULES:
            rule_norm = "N/D"

        target["closed_at_utc"] = journal.utc_now_iso()
        target["status"] = status
        target["exit_price"] = str(exit_price)
        target["realized_r"] = f"{realized_r:.2f}"
        target["pnl_usd"] = f"{pnl_usd:.2f}"
        target["grade"] = grade_norm
        target["rule_followed"] = rule_norm
        target["mistake_tag"] = "PLAN_RESPECTE" if rule_norm == "YES" else "N/D"

        await self.save_journal(state)
        analytics = journal.compute_analytics(cfg, trades)
        return target, analytics
