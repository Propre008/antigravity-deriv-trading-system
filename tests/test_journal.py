#!/usr/bin/env python3
"""Unit & integration tests for TradingJournal_Pro (isolated TemporaryDirectory)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import journal  # noqa: E402


class TestTradingJournalPro(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = journal.JournalStore(self.root)
        self.store.ensure_structure()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_empty_journal_nd_discipline_and_bullets(self) -> None:
        cfg = self.store.load_config()
        s = journal.compute_analytics(cfg, [])
        self.assertEqual(s["equity_usd"], 30.0)
        self.assertEqual(s["bullets_left"], 12)
        self.assertEqual(s["guardrail_status"], "GREEN")
        self.assertIsNone(s["win_rate"])
        self.assertIsNone(s["expectancy_r"])
        self.assertIsNone(s["profit_factor"])
        self.assertIsNone(s["compliance_pct"])

    def test_short_win_and_open_nd_preservation(self) -> None:
        shot = self.root / "dummy_before.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\n")

        rc = journal.main(
            [
                "--root",
                str(self.root),
                "open",
                "--symbol",
                "DERIV:JUMP_75_INDEX",
                "--direction",
                "SHORT",
                "--entry",
                "3775",
                "--sl",
                "3815",
                "--tp1",
                "3751.85",
                "--tp2",
                "3685",
                "--timeframe",
                "5m",
                "--session",
                "LONDRES",
                "--mode",
                "PA_PUR_TRACES",
                "--quantum-score",
                "75",
                "--adx",
                "51.2",
                "--mtf",
                "BEARISH",
                "--screenshot-before",
                str(shot),
                "--opened-at",
                "2026-11-22T07:40:00Z",
                "--notes",
                "Rejet trendline + BOS 3801.20",
            ]
        )
        self.assertEqual(rc, 0)
        trades = self.store.load_trades()
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t["trade_id"], "TRD-20261122-001")
        self.assertEqual(t["asset_family"], "JUMP")
        self.assertEqual(t["planned_rr"], "2.25")
        self.assertEqual(t["exit_price"], "")
        self.assertEqual(t["realized_r"], "")
        self.assertEqual(t["pnl_usd"], "")
        self.assertTrue((self.root / t["screenshot_before"]).exists())
        self.assertTrue((self.root / t["notes_file"]).exists())

        # Close at TP2 (3685) -> +2.25R -> +$5.62 -> Equity $35.62 -> 14 bullets (1R=$2.50)
        rc2 = journal.main(
            [
                "--root",
                str(self.root),
                "close",
                "--id",
                "TRD-20261122-001",
                "--exit",
                "3685",
                "--grade",
                "A+",
                "--rule-followed",
                "YES",
                "--mfe-r",
                "2.4",
                "--mae-r",
                "0.3",
                "--closed-at",
                "2026-11-22T09:00:00Z",
                "--notes",
                "TP2 atteint proprement",
            ]
        )
        self.assertEqual(rc2, 0)
        cfg = self.store.load_config()
        s = journal.compute_analytics(cfg, self.store.load_trades())
        self.assertEqual(s["equity_usd"], 35.62)
        self.assertEqual(s["cum_r"], 2.25)
        self.assertEqual(s["bullets_left"], 14)
        self.assertEqual(s["win_rate"], 100.0)
        self.assertEqual(s["profit_factor"], "INF")
        self.assertEqual(s["compliance_pct"], 100.0)
        self.assertTrue(self.store.dashboard_path.exists())
        html_text = self.store.dashboard_path.read_text(encoding="utf-8")
        self.assertIn("DERIV:JUMP_75_INDEX", html_text)
        self.assertIn("$35.62", html_text)

    def test_consecutive_losses_caution_and_stop_guardrail(self) -> None:
        today = journal.utc_now_iso()[:10]
        # 2 consecutive -1R losses ($2.50 each) today -> CAUTION (-2R daily + 2 consecutive)
        for idx in (1, 2):
            journal.main(
                [
                    "--root",
                    str(self.root),
                    "open",
                    "--symbol",
                    "DERIV:VOLATILITY_10_INDEX",
                    "--direction",
                    "LONG",
                    "--entry",
                    "4850",
                    "--sl",
                    "4840",
                    "--tp2",
                    "4875",
                    "--opened-at",
                    f"{today}T08:0{idx}:00Z",
                ]
            )
            journal.main(
                [
                    "--root",
                    str(self.root),
                    "close",
                    "--id",
                    f"TRD-{today.replace('-', '')}-00{idx}",
                    "--exit",
                    "4840",
                    "--rule-followed",
                    "NO",
                    "--mistake-tag",
                    "FOMO",
                    "--closed-at",
                    f"{today}T08:3{idx}:00Z",
                ]
            )
        cfg = self.store.load_config()
        s = journal.compute_analytics(cfg, self.store.load_trades())
        self.assertEqual(s["equity_usd"], 25.00)
        self.assertEqual(s["bullets_left"], 10)
        self.assertEqual(s["guardrail_status"], "CAUTION")
        self.assertEqual(s["current_loss_streak"], 2)
        self.assertEqual(s["compliance_pct"], 0.0)
        self.assertEqual(s["max_dd_usd"], 5.0)
        self.assertEqual(s["max_dd_pct"], 16.67)

        # 10 more losses -> Equity $0.00 -> STOP guardrail (12 * $2.50 = $30.00)
        for idx in range(3, 13):
            journal.main(
                [
                    "--root",
                    str(self.root),
                    "open",
                    "--symbol",
                    "DERIV:STEP_INDEX",
                    "--direction",
                    "LONG",
                    "--entry",
                    "7300",
                    "--sl",
                    "7290",
                    "--tp2",
                    "7325",
                    "--opened-at",
                    f"{today}T09:{idx:02d}:00Z",
                ]
            )
            journal.main(
                [
                    "--root",
                    str(self.root),
                    "close",
                    "--id",
                    f"TRD-{today.replace('-', '')}-{idx:03d}",
                    "--exit",
                    "7290",
                    "--closed-at",
                    f"{today}T09:{idx + 30:02d}:00Z",
                ]
            )
        s2 = journal.compute_analytics(cfg, self.store.load_trades())
        self.assertEqual(s2["equity_usd"], 0.0)
        self.assertEqual(s2["bullets_left"], 0)
        self.assertEqual(s2["guardrail_status"], "STOP")

    def test_invalid_sl_raises_error(self) -> None:
        with self.assertRaises(ValueError):
            journal.compute_planned_rr("SHORT", entry=3775.0, sl=3750.0, tp2=3685.0)
        with self.assertRaises(ValueError):
            journal.compute_planned_rr("LONG", entry=44.5, sl=45.0, tp2=46.0)

    def test_cancel_does_not_affect_pnl(self) -> None:
        journal.main(
            [
                "--root",
                str(self.root),
                "open",
                "--symbol",
                "DERIV:STEP_INDEX",
                "--direction",
                "SHORT",
                "--entry",
                "7300",
                "--sl",
                "7310",
                "--tp2",
                "7275",
                "--opened-at",
                "2026-11-22T10:00:00Z",
            ]
        )
        journal.main(
            [
                "--root",
                str(self.root),
                "cancel",
                "--id",
                "TRD-20261122-001",
                "--notes",
                "Prix parti sans toucher limite",
            ]
        )
        s = journal.compute_analytics(self.store.load_config(), self.store.load_trades())
        self.assertEqual(s["equity_usd"], 30.0)
        self.assertEqual(s["closed_count"], 0)
        self.assertEqual(s["cancelled_count"], 1)


if __name__ == "__main__":
    unittest.main()
