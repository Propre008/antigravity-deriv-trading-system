#!/usr/bin/env python3
"""Unit tests for the FastAPI cloud endpoints and CloudStateStore."""

from __future__ import annotations

import io
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from fastapi.testclient import TestClient
    from PIL import Image
    import app.main as cloud_main
    from app.chart_renderer import render_chart_png

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


def _sample_bars(count: int = 120, start_price: float = 78.5, step: float = 0.01) -> list[dict[str, float]]:
    base_ts = int(time.time()) - count * 300
    bars = []
    for i in range(count):
        p = start_price + i * step
        bars.append(
            {
                "ts": float(base_ts + i * 300),
                "open": p - 0.02,
                "high": p + 0.06,
                "low": p - 0.05,
                "close": p + 0.03,
                "volume": 100.0,
            }
        )
    return bars


@unittest.skipUnless(HAS_FASTAPI, "fastapi non installe localement (execute sur Vercel)")
class TestCloudApi(unittest.TestCase):
    def setUp(self) -> None:
        cloud_main.store = cloud_main.CloudStateStore()
        self.client = TestClient(cloud_main.app)
        self.env_patch = patch.dict(
            os.environ,
            {
                "CRON_SECRET": "test-cron-secret",
                "TELEGRAM_WEBHOOK_SECRET": "test-tg-secret",
                "TELEGRAM_CHAT_ID": "5230044969",
                "TELEGRAM_BOT_TOKEN": "123:ABC",
            },
        )
        self.env_patch.start()

    def tearDown(self) -> None:
        self.env_patch.stop()

    def test_health_and_auth_guards(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["ok"])

        dash = self.client.get("/")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("Live / Fermé", dash.text)

        unauth_scan = self.client.get("/api/scan")
        self.assertEqual(unauth_scan.status_code, 401)

        unauth_tg = self.client.post("/api/telegram", json={"message": {"text": "/start"}})
        self.assertEqual(unauth_tg.status_code, 403)

    def test_radar_summary_shows_live_and_closed_prices(self) -> None:
        sample = {
            "scan_utc": "2026-11-23 03:30:00 UTC",
            "symbols_fetched": 14,
            "elapsed_s": 0.42,
            "a_plus_count": 0,
            "b_plus_count": 0,
            "pullback_count": 1,
            "watch_count": 0,
            "results": [
                {
                    "deriv_code": "R_50",
                    "status": "PULLBACK",
                    "score": 84,
                    "closed_price": 79.0003,
                    "live_price": 79.0668,
                    "adx": 32.1,
                    "rsi_1h": 61.0,
                    "rr_struct": 1.2,
                    "pre_stage_watch": "Rebond FVG",
                }
            ],
        }
        txt = cloud_main._format_radar_summary(sample)
        self.assertIn("Live <code>79.0668</code>", txt)
        self.assertIn("(Fermé <code>79.0003</code>)", txt)

    def test_telegram_journal_commands_open_stats_close(self) -> None:
        with patch.object(cloud_main, "send_telegram_message", new=AsyncMock(return_value=True)) as mocked_send:
            r_help = self.client.post(
                "/api/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
                json={"message": {"chat": {"id": 5230044969}, "text": "/help"}},
            )
            self.assertEqual(r_help.status_code, 200)
            self.assertIn("Guide", mocked_send.await_args.args[1])

            r_open = self.client.post(
                "/api/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
                json={"message": {"chat": {"id": 5230044969}, "text": "/open R_50 LONG 79.07 78.30 80.61 81.00 0.01"}},
            )
            self.assertEqual(r_open.status_code, 200)
            self.assertIn("Trade enregistré", mocked_send.await_args.args[1])

            r_stats = self.client.post(
                "/api/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
                json={"message": {"chat": {"id": 5230044969}, "text": "/stats"}},
            )
            self.assertEqual(r_stats.status_code, 200)
            self.assertIn("1 ouvert(s)", mocked_send.await_args.args[1])

            r_close = self.client.post(
                "/api/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
                json={"message": {"chat": {"id": 5230044969}, "text": "/close LAST 80.61 A+ YES"}},
            )
            self.assertEqual(r_close.status_code, 200)
            self.assertIn("WIN", mocked_send.await_args.args[1])

    def test_tv_chart_url_defaults_to_public_5m_chart(self) -> None:
        url = cloud_main.tv_chart_url("DERIV:VOLATILITY_25_INDEX")
        self.assertEqual(url, "https://www.tradingview.com/chart/?symbol=DERIV%3AVOLATILITY_25_INDEX&interval=5")
        self.assertNotIn("mxReXvBq", url)

    def test_chart_renderer_png_dimensions_and_nd_fallback(self) -> None:
        empty_png = render_chart_png({"analysis": {"name": "Test", "deriv_code": "TST", "status": "NO-TRADE", "score": 0}, "bars": []})
        self.assertTrue(empty_png.startswith(b"\x89PNG\r\n\x1a\n"))

        bars = _sample_bars(80)
        bundle = {
            "analysis": {
                "name": "Volatility 50 Index",
                "deriv_code": "R_50",
                "status": "A+_BUY",
                "bias": "BUY",
                "score": 100,
                "closed_bar_utc": "03:45 UTC",
                "closed_price": 79.32,
                "live_price": 79.35,
                "kumo_state": "ABOVE_KUMO",
                "tenkan": 79.1,
                "kijun": 78.9,
                "adx": 35.4,
                "rsi_1h": 58.2,
                "rr_struct": 2.5,
                "entry_est": 79.32,
                "sl_est": 78.82,
                "tp1_est": 80.32,
                "tp2_est": 80.57,
                "extension_atr": 0.15,
                "trigger_kind": "BOS_20",
                "precision": 4,
            },
            "bars": [dict(b, is_live=(i == len(bars) - 1)) for i, b in enumerate(bars)],
            "future_bars": 12,
            "tenkan": [b["close"] - 0.1 for b in bars[:-1]],
            "kijun": [b["close"] - 0.25 for b in bars[:-1]],
            "span_a": [b["close"] - 0.2 for b in bars],
            "span_b": [b["close"] - 0.35 for b in bars],
            "zones": {
                "bull_fvgs": [{"bottom": 78.95, "top": 79.10, "start_col": 40}],
                "bear_fvgs": [{"bottom": 80.10, "top": 80.25, "start_col": 10}],
                "bull_obs": [],
                "bear_obs": [],
            },
        }
        png_bytes = render_chart_png(bundle)
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(io.BytesIO(png_bytes)) as im:
            self.assertEqual(im.size, (1200, 675))

    def test_telegram_chart_command_and_api_chart_png(self) -> None:
        bars_5m = _sample_bars(120)
        bars_60m = _sample_bars(40)
        fake_raw = {
            ("DERIV:VOLATILITY_50_INDEX", "5"): bars_5m,
            ("DERIV:VOLATILITY_50_INDEX", "60"): bars_60m,
        }
        with (
            patch.object(cloud_main, "fetch_all_market_data", new=AsyncMock(return_value=fake_raw)),
            patch.object(cloud_main, "send_telegram_photo", new=AsyncMock(return_value=True)) as mocked_photo,
        ):
            r_png = self.client.get("/api/chart.png?symbol=R_50")
            self.assertEqual(r_png.status_code, 200)
            self.assertEqual(r_png.headers["content-type"], "image/png")
            self.assertTrue(r_png.content.startswith(b"\x89PNG\r\n\x1a\n"))

            r_cmd = self.client.post(
                "/api/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
                json={"message": {"chat": {"id": 5230044969}, "text": "/chart R_50"}},
            )
            self.assertEqual(r_cmd.status_code, 200)
            self.assertTrue(r_cmd.json()["photo"])
            sent_bytes = mocked_photo.await_args.args[1]
            self.assertTrue(sent_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertIn("Volatility 50 Index", mocked_photo.await_args.kwargs["caption"])

            r_ag = self.client.post(
                "/api/antigravity-signal?symbol=R_50&verdict=VALIDE_VISUEL&comment=Validation+visuelle+OK&key=test-cron-secret"
            )
            self.assertEqual(r_ag.status_code, 200)
            self.assertTrue(r_ag.json()["ok"])
            self.assertTrue(r_ag.json()["sent_photo"])
            self.assertIn("NOTIFICATION DIRECTE D'ANTIGRAVITY (DU CHAT)", mocked_photo.await_args.kwargs["caption"])
            self.assertIn("Validation visuelle OK", mocked_photo.await_args.kwargs["caption"])

    def test_v24_strict_adx_bos_body_and_min_lot_risk_filter(self) -> None:
        from scripts.scan_14_deriv import _evaluate_direction, compute_lot_risk

        step_risk = compute_lot_risk({"deriv_code": "STEP_INDEX"}, 7331.6, 7325.72)
        self.assertEqual(step_risk["min_lot_risk_usd"], 5.88)
        self.assertTrue(step_risk["risk_ok_2usd"])

        step_too_high = compute_lot_risk({"deriv_code": "STEP_INDEX"}, 7331.6, 7325.10)
        self.assertEqual(step_too_high["min_lot_risk_usd"], 6.5)
        self.assertFalse(step_too_high["risk_ok_2usd"])

        jd75_risk = compute_lot_risk({"deriv_code": "JD75"}, 3950.0, 3920.0)
        self.assertEqual(jd75_risk["min_lot_risk_usd"], 0.3)
        self.assertTrue(jd75_risk["risk_ok_2usd"])
        self.assertEqual(jd75_risk["suggested_lot_2usd"], 0.08)
        self.assertEqual(jd75_risk["est_risk_at_suggested_lot"], 2.4)

        ichi = {"state": "ABOVE_KUMO", "tenkan": 104.5, "kijun": 103.0, "tk_bull": True, "tk_bear": False}
        smc = {
            "bull_fvgs": [],
            "bear_fvgs": [],
            "bull_obs": [],
            "bear_obs": [],
            "nearest_bull_fvg": None,
            "nearest_bear_fvg": None,
            "prior_high_20": 105.0,
            "prior_low_20": 95.0,
            "int_high_5": 104.0,
            "int_low_5": 98.0,
            "swing_high_20": 106.0,
            "swing_low_20": 95.0,
            "session_high_180": 106.0,
            "session_low_180": 95.0,
        }
        strong_bar = {"open": 104.2, "high": 106.2, "low": 104.0, "close": 106.0}
        weak_bos_bar = {"open": 105.0, "high": 106.2, "low": 103.0, "close": 106.0}  # body=1.0 / range=3.2 = 31% < 40%

        low_adx = _evaluate_direction(
            "BUY", strong_bar, ichi, {"adx": 24.5, "atr15": 1.0, "plus_di": 30.0, "minus_di": 12.0}, 60.0, smc
        )
        self.assertEqual(low_adx["cycle_status"], "WATCH")

        weak_bos = _evaluate_direction(
            "BUY", weak_bos_bar, ichi, {"adx": 28.0, "atr15": 1.0, "plus_di": 30.0, "minus_di": 12.0}, 60.0, smc
        )
        self.assertNotIn(weak_bos["trigger_kind"], ("BOS_20", "BOS_5"))

        good_b_plus = _evaluate_direction(
            "BUY", strong_bar, ichi, {"adx": 28.69, "atr15": 1.0, "plus_di": 30.0, "minus_di": 12.0}, 70.0, smc
        )
        self.assertEqual(good_b_plus["cycle_status"], "B+_BUY")
        self.assertTrue(good_b_plus["runner_clear"])
        self.assertGreater(good_b_plus["tp3_est"], good_b_plus["tp2_est"])
        self.assertGreater(good_b_plus["tp4_est"], good_b_plus["tp3_est"])

        blocked_smc = dict(smc)
        blocked_smc["bear_fvgs"] = [{"bottom": 111.0, "top": 112.0}]  # risk=2.0 -> room=5.0 -> 2.5R (<3.5R)
        blocked_runner = _evaluate_direction(
            "BUY", strong_bar, ichi, {"adx": 35.0, "atr15": 1.0, "plus_di": 30.0, "minus_di": 12.0}, 60.0, blocked_smc
        )
        self.assertFalse(blocked_runner["runner_clear"])

        base_ticket = {
            "status": "A+_BUY",
            "score": 100,
            "name": "Jump 75 Index",
            "symbol": "DERIV:JUMP_75_INDEX",
            "deriv_code": "JD75",
            "closed_bar_utc": "04:30 UTC",
            "entry_est": 3950.0,
            "live_price": 3951.0,
            "sl_est": 3920.0,
            "tp1_est": 4010.0,
            "tp2_est": 4025.0,
            "tp3_est": 4055.0,
            "tp4_est": 4100.0,
            "runner_ok": True,
            "kumo_state": "ABOVE_KUMO",
            "adx": 34.5,
            "rsi_1h": 58.0,
            "rr_struct": 2.5,
            "trigger_kind": "BOS_20",
            "extension_atr": 0.06,
            "suggested_lot_2usd": 0.06,
            "est_risk_at_suggested_lot": 1.8,
            "min_lot_risk_usd": 0.3,
        }
        msg, _ = cloud_main._format_signal_ticket(base_ticket)
        self.assertIn("Lot conseillé ($2.50)", msg)
        self.assertIn("0.06", msg)
        self.assertIn("Zone Runner", msg)
        self.assertIn("4055.0", msg)
        self.assertIn("4100.0", msg)

        no_runner_ticket = dict(base_ticket, runner_ok=False)
        msg_no_runner, _ = cloud_main._format_signal_ticket(no_runner_ticket)
        self.assertNotIn("Zone Runner", msg_no_runner)

    def test_stats_paliers_recompenses(self) -> None:
        stats_msg = cloud_main._format_stats_message(
            {
                "account_name": "Prop-Firm $10",
                "equity_usd": 25.0,
                "net_pnl_usd": 15.0,
                "cum_r": 7.5,
                "bullets_left": 12,
                "guardrail_status": "OK",
                "closed_count": 4,
                "wins": 3,
                "losses": 1,
                "be": 0,
                "win_rate": 75.0,
                "profit_factor": 6.0,
                "expectancy_r": 1.88,
                "open_trades_count": 0,
                "warnings": [],
            }
        )
        self.assertIn("Paliers", stats_msg)
        self.assertIn("✅$20 · 🔒$40 · 🔒$60 · 🔒$100", stats_msg)
        self.assertIn("Prochain objectif ($40)", stats_msg)
        self.assertIn("25%", stats_msg)
        self.assertIn("$15.00", stats_msg)
        self.assertIn("7.5R", stats_msg)

    def test_analyze_symbol_runner_ok_uses_dmi_adx(self) -> None:
        from scripts.scan_14_deriv import analyze_symbol

        meta = {
            "rank": 1,
            "name": "Jump 75 Index",
            "symbol": "DERIV:JUMP_75_INDEX",
            "deriv_code": "JD75",
        }
        bars_5m = _sample_bars(count=150, start_price=100.0, step=0.25)
        bars_60m = _sample_bars(count=60, start_price=90.0, step=0.20)
        res = analyze_symbol(meta, bars_5m, bars_60m)
        self.assertIn("runner_ok", res)
        self.assertIsNotNone(res["adx"])
        self.assertGreaterEqual(res["adx"], 32.0)
        self.assertTrue(res["runner_ok"])

    def test_v27_htf_1h_fvg_blocks_blind_5m_breakout_and_ignores_micro_gaps(self) -> None:
        from scripts.scan_14_deriv import _evaluate_direction, detect_htf_obstacles_1h

        base_ts = int(time.time()) - 40 * 3600
        # Build 30 1h bars with an unmitigated institutional BEAR FVG [52.67, 54.16] and a micro gap [55.00, 55.02]
        bars_60m: list[dict[str, float]] = []
        for i in range(18):
            p = 55.5 - i * 0.02
            bars_60m.append({"ts": float(base_ts + i * 3600), "open": p + 0.3, "high": p + 0.6, "low": p - 0.5, "close": p - 0.2, "volume": 100.0})
        # Genuine 1h BEAR FVG: b0.low=54.16, b1 bearish displacement, b2.high=52.67 (gap=1.49 >> 0.25*ATR1h)
        bars_60m.append({"ts": float(base_ts + 18 * 3600), "open": 54.8, "high": 55.0, "low": 54.16, "close": 54.3, "volume": 100.0})
        bars_60m.append({"ts": float(base_ts + 19 * 3600), "open": 54.3, "high": 54.35, "low": 52.5, "close": 52.6, "volume": 100.0})
        bars_60m.append({"ts": float(base_ts + 20 * 3600), "open": 52.6, "high": 52.67, "low": 51.4, "close": 51.6, "volume": 100.0})
        # Subsequent bars stay below 52.67 (unmitigated)
        for j in range(1, 10):
            p = 51.2 + j * 0.14
            bars_60m.append({"ts": float(base_ts + (20 + j) * 3600), "open": p - 0.1, "high": p + 0.12, "low": p - 0.2, "close": p, "volume": 100.0})

        htf = detect_htf_obstacles_1h(bars_60m, lookback=240, min_fvg_atr=0.25)
        self.assertTrue(any(abs(z["bottom"] - 52.67) < 1e-6 and abs(z["top"] - 54.16) < 1e-6 for z in htf["bear_fvgs"]))

        # Verify a 5m BOS_20 BUY at 52.64 is blocked by this 1h BEAR FVG
        ichi = {"state": "ABOVE_KUMO", "tenkan": 52.125, "kijun": 52.095, "tk_bull": True, "tk_bear": False}
        smc_5m = {
            "bull_fvgs": [],
            "bear_fvgs": [],
            "bull_obs": [],
            "bear_obs": [],
            "nearest_bull_fvg": None,
            "nearest_bear_fvg": None,
            "prior_high_20": 52.55,
            "prior_low_20": 51.56,
            "int_high_5": 52.50,
            "int_low_5": 52.20,
            "swing_high_20": 52.67,
            "swing_low_20": 51.56,
            "session_high_180": 52.67,
            "session_low_180": 51.56,
        }
        breakout_bar = {"open": 52.33, "high": 52.67, "low": 52.33, "close": 52.64}
        dmi = {"adx": 26.4, "atr15": 0.2726, "plus_di": 28.0, "minus_di": 12.0}

        # Without 1h filter -> blind A+_BUY (R:R 2.5)
        blind = _evaluate_direction("BUY", breakout_bar, ichi, dmi, 67.0, smc_5m, smc_1h=None)
        self.assertEqual(blind["cycle_status"], "A+_BUY")
        self.assertEqual(blind["rr_struct"], 2.5)

        # With v2.7 1h HTF filter -> blocked (WATCH, R:R ~0.05 < 2.0, runner_clear=False)
        guarded = _evaluate_direction("BUY", breakout_bar, ichi, dmi, 67.0, smc_5m, smc_1h=htf)
        self.assertEqual(guarded["cycle_status"], "WATCH")
        self.assertLess(guarded["rr_struct"], 0.2)
        self.assertFalse(guarded["runner_clear"])
        self.assertIsNotNone(guarded["htf_obstacle"])
        self.assertEqual(guarded["htf_obstacle"]["kind"], "1h FVG")

        # Once a subsequent 1h bar fully mitigates top=54.16, the 1h BEAR FVG disappears
        mitigated_60m = list(bars_60m) + [
            {"ts": float(base_ts + 30 * 3600), "open": 52.6, "high": 54.30, "low": 52.5, "close": 54.25, "volume": 100.0}
        ]
        htf_after = detect_htf_obstacles_1h(mitigated_60m, lookback=240, min_fvg_atr=0.25)
        self.assertFalse(any(abs(z["bottom"] - 52.67) < 1e-6 and abs(z["top"] - 54.16) < 1e-6 for z in htf_after["bear_fvgs"]))

        # Micro-dust gap (< 0.25 * ATR1h) must be ignored
        micro_60m = list(bars_60m[:18]) + [
            {"ts": float(base_ts + 18 * 3600), "open": 55.2, "high": 55.6, "low": 55.02, "close": 55.05, "volume": 100.0},
            {"ts": float(base_ts + 19 * 3600), "open": 55.05, "high": 55.1, "low": 54.9, "close": 54.95, "volume": 100.0},
            {"ts": float(base_ts + 20 * 3600), "open": 54.95, "high": 55.00, "low": 54.5, "close": 54.6, "volume": 100.0},
        ]
        htf_micro = detect_htf_obstacles_1h(micro_60m, lookback=240, min_fvg_atr=0.25)
        self.assertFalse(any(abs(z["bottom"] - 55.00) < 1e-6 and abs(z["top"] - 55.02) < 1e-6 for z in htf_micro["bear_fvgs"]))

    def test_antigravity_signal_long_comment_keeps_valid_html(self) -> None:
        bars_5m = _sample_bars(120)
        bars_60m = _sample_bars(40)
        fake_raw = {
            ("DERIV:VOLATILITY_50_INDEX", "5"): bars_5m,
            ("DERIV:VOLATILITY_50_INDEX", "60"): bars_60m,
        }
        long_comment = ("Entrée -> TP1 <53.81> & Mur 1h FVG 52.67-54.16. " * 25).strip()
        with (
            patch.object(cloud_main, "fetch_all_market_data", new=AsyncMock(return_value=fake_raw)),
            patch.object(cloud_main, "send_telegram_photo", new=AsyncMock(return_value=True)) as mocked_photo,
        ):
            r_ag = self.client.post(
                "/api/antigravity-signal",
                params={
                    "symbol": "R_50",
                    "verdict": "REJETE_VISUEL",
                    "comment": long_comment,
                    "key": "test-cron-secret",
                },
            )
            self.assertEqual(r_ag.status_code, 200)
            self.assertTrue(r_ag.json()["ok"])
            caption = mocked_photo.await_args.kwargs["caption"]
            self.assertLessEqual(len(caption), 1024)
            self.assertEqual(caption.count("<i>"), caption.count("</i>"))
            self.assertEqual(caption.count("<b>"), caption.count("</b>"))
            self.assertIn("SIGNAL ANNULÉ — NE PAS PRENDRE SUR MT5", caption)
            self.assertNotIn("ORDRES MT5", caption)

            r_lock = self.client.post(
                "/api/antigravity-signal",
                params={
                    "symbol": "R_50",
                    "verdict": "VALIDE_VISUEL",
                    "tier": "A+_BUY",
                    "entry": 79.32,
                    "sl": 78.82,
                    "tp1": 80.32,
                    "tp2": 80.57,
                    "tp3": 81.07,
                    "tp4": 81.82,
                    "runner": 1,
                    "comment": "Triple ciel libre 5m/1h/4h.",
                    "key": "test-cron-secret",
                },
            )
            self.assertEqual(r_lock.status_code, 200)
            self.assertEqual(r_lock.json()["status"], "A+_BUY")
            lock_caption = mocked_photo.await_args.kwargs["caption"]
            self.assertIn("2/2 — FEU VERT VISUEL ANTIGRAVITY", lock_caption)
            self.assertIn("ORDRES MT5", lock_caption)
            self.assertIn("Prix limite max", lock_caption)
            self.assertIn("<code>79.32</code>", lock_caption)
            self.assertIn("<code>78.82</code>", lock_caption)
            self.assertIn("<code>80.32</code>", lock_caption)
            self.assertIn("Zone Runner", lock_caption)
            self.assertIn("[2s]", lock_caption)
            self.assertIn("2s STANDARD", lock_caption)

    def test_v281_mt5_2s_vs_1s_badges_and_ascii_png(self) -> None:
        from app.chart_renderer import _ascii_safe
        from scripts.scan_14_deriv import get_mt5_asset_meta, load_verified_deriv_watchlist

        wl = load_verified_deriv_watchlist()
        v75_2s = cloud_main._resolve_watchlist_item("V75_2S", wl)
        v75_1s = cloud_main._resolve_watchlist_item("V75_1S", wl)
        self.assertIsNotNone(v75_2s)
        self.assertIsNotNone(v75_1s)
        self.assertEqual(v75_2s["deriv_code"], "R_75")
        self.assertEqual(v75_1s["deriv_code"], "1HZ75V")

        meta_2s = get_mt5_asset_meta(v75_2s)
        meta_1s = get_mt5_asset_meta(v75_1s)
        self.assertEqual(meta_2s["tick_badge"], "2s")
        self.assertIn("PAS le (1s)", meta_2s["twin_warning"])
        self.assertEqual(meta_1s["tick_badge"], "1s")
        self.assertIn("PAS le 2s", meta_1s["twin_warning"])

        row_2s = {
            "name": "Volatility 75 Index",
            "deriv_code": "R_75",
            "symbol": "DERIV:VOLATILITY_75_INDEX",
            "status": "A+_BUY",
            "bias": "BUY",
            "score": 92,
            "entry_est": 45483.81,
            "sl_est": 45234.82,
            "tp1_est": 45981.78,
            "tp2_est": 46106.27,
            "atr15": 110.0,
            "precision": 2,
        }
        row_1s = {
            "name": "Volatility 75 (1s) Index",
            "deriv_code": "1HZ75V",
            "symbol": "DERIV:VOLATILITY_75_1S_INDEX",
            "status": "A+_SELL",
            "bias": "SELL",
            "score": 90,
            "entry_est": 3520.33,
            "sl_est": 3542.00,
            "tp1_est": 3476.99,
            "tp2_est": 3466.15,
            "atr15": 12.0,
            "precision": 2,
        }
        msg_2s, _ = cloud_main._format_signal_ticket(row_2s)
        msg_1s, _ = cloud_main._format_signal_ticket(row_1s)
        self.assertIn("Volatility 75 Index [2s]", msg_2s)
        self.assertIn("<code>Volatility 75 Index</code>", msg_2s)
        self.assertIn("2s STANDARD — PAS le (1s) !", msg_2s)
        self.assertIn("Volatility 75 (1s) Index [1s]", msg_1s)
        self.assertIn("<code>Volatility 75 (1s) Index</code>", msg_1s)
        self.assertIn("1s — PAS le 2s !", msg_1s)

        clean = _ascii_safe("Fermé • Mémoire 50h — ≥ 2.0 ≈ 100%")
        self.assertTrue(clean.isascii())
        self.assertEqual(clean, "Ferme | Memoire 50h - >= 2.0 ~ 100%")

        bars = _sample_bars(80)
        png_1s = render_chart_png(
            {
                "analysis": dict(row_1s, tick_badge="1s", closed_bar_utc="12:00 UTC", closed_price=3520.33, live_price=3519.50, note="Fermé • test ≥ 2"),
                "bars": [dict(b, is_live=(i == len(bars) - 1)) for i, b in enumerate(bars)],
                "tenkan": [],
                "kijun": [],
                "span_a": [],
                "span_b": [],
                "zones": {},
            }
        )
        self.assertTrue(png_1s.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_v282_17_indices_new_1s_and_max_lot_cap(self) -> None:
        from scripts.scan_14_deriv import _precision_for, compute_lot_risk, get_mt5_asset_meta, load_verified_deriv_watchlist

        wl = load_verified_deriv_watchlist()
        self.assertEqual(len(wl), 17)
        codes = {i["deriv_code"] for i in wl}
        self.assertTrue({"1HZ5V", "1HZ150V", "1HZ250V"}.issubset(codes))

        v5 = cloud_main._resolve_watchlist_item("V5_1S", wl)
        v150 = cloud_main._resolve_watchlist_item("V150", wl)
        v250 = cloud_main._resolve_watchlist_item("V250_1S", wl)
        self.assertEqual(v5["deriv_code"], "1HZ5V")
        self.assertEqual(v150["deriv_code"], "1HZ150V")
        self.assertEqual(v250["deriv_code"], "1HZ250V")

        self.assertEqual(get_mt5_asset_meta(v5)["tick_badge"], "1s")
        self.assertIn("PAS le 2s", get_mt5_asset_meta(v5)["twin_warning"])
        self.assertEqual(get_mt5_asset_meta(v150)["tick_badge"], "1s")
        self.assertEqual(get_mt5_asset_meta(v250)["tick_badge"], "1s")

        # 1HZ250V has MT5 vol-limit 50 lots even though $2 / 0.005 = 400 lots
        risk_250 = compute_lot_risk(v250, 0.26900, 0.26400)
        self.assertTrue(risk_250["risk_ok_2usd"])
        self.assertEqual(risk_250["suggested_lot_2usd"], 50.0)
        self.assertEqual(risk_250["est_risk_at_suggested_lot"], 0.25)
        self.assertEqual(_precision_for(0.269), 5)

        msg_250, _ = cloud_main._format_signal_ticket(
            {
                "name": "Volatility 250 (1s) Index",
                "deriv_code": "1HZ250V",
                "symbol": "DERIV:VOLATILITY_250_1S_INDEX",
                "status": "A+_BUY",
                "bias": "BUY",
                "score": 90,
                "entry_est": 0.26900,
                "sl_est": 0.26400,
                "tp1_est": 0.27900,
                "tp2_est": 0.28150,
                "atr15": 0.0032,
                "precision": 5,
            }
        )
        self.assertIn("Volatility 250 (1s) Index [1s]", msg_250)
        self.assertIn("0.84%", msg_250)

        radar_txt = cloud_main._format_radar_summary(
            {
                "scan_utc": "2026-11-24 12:45:00 UTC",
                "symbols_fetched": 17,
                "total_symbols": 17,
                "elapsed_s": 1.2,
                "a_plus_count": 0,
                "b_plus_count": 0,
                "pullback_count": 0,
                "watch_count": 0,
                "results": [],
            }
        )
        self.assertIn("17/17", radar_txt)

    def test_v29_sniper_strict_30usd_adx25_aplus_cooldown_extension(self) -> None:
        import asyncio
        from scripts.scan_14_deriv import (
            ADX_STRICT_MIN,
            ALERT_COOLDOWN_S,
            EXTENSION_MAX_ATR,
            MAX_MIN_LOT_RISK_USD,
            TARGET_RISK_USD,
            is_signal_in_cooldown,
            make_alert_key,
        )

        self.assertEqual(TARGET_RISK_USD, 2.50)
        self.assertEqual(MAX_MIN_LOT_RISK_USD, 6.00)
        self.assertEqual(ADX_STRICT_MIN, 25.0)
        self.assertEqual(EXTENSION_MAX_ATR, 0.40)
        self.assertEqual(ALERT_COOLDOWN_S, 1800)

        # $30 stats + milestones ($50 -> $75 -> $100 -> $150) + >$3.50 warning
        stats_30 = asyncio.run(cloud_main.store.get_stats())
        self.assertEqual(stats_30["equity_usd"], 30.0)
        self.assertEqual(stats_30["bullets_left"], 12)
        msg_30 = cloud_main._format_stats_message(stats_30)
        self.assertIn("🔒$50 · 🔒$75 · 🔒$100 · 🔒$150", msg_30)
        self.assertIn("Balles $2.50 (1R)", msg_30)

        # Untouched legacy 10$/2$ blob config auto-migrates only when trades == []
        async def _check_migration() -> tuple[dict, dict]:
            cloud_main.store._mem["state/journal.json"] = {
                "config": {
                    "account_name": "Deriv CFD Micro-Challenge 10$ (2$/trade)",
                    "initial_capital_usd": 10.0,
                    "risk_per_trade_usd": 2.0,
                    "hard_equity_floor_usd": 0.0,
                    "total_risk_pct": 100.0,
                    "soft_daily_loss_warning_r": -2.0,
                    "soft_consecutive_loss_warning": 2,
                },
                "trades": [],
            }
            migrated = await cloud_main.store.get_stats()
            await cloud_main.store.open_trade("JD75", "LONG", 3950.0, 3920.0)
            cloud_main.store._mem["state/journal.json"]["config"]["initial_capital_usd"] = 10.0
            cloud_main.store._mem["state/journal.json"]["config"]["risk_per_trade_usd"] = 2.0
            preserved = await cloud_main.store.get_stats()
            return migrated, preserved

        migrated, preserved = asyncio.run(_check_migration())
        self.assertEqual(migrated["initial_capital_usd"], 30.0)
        self.assertEqual(preserved["initial_capital_usd"], 10.0)

        # Cooldown helper: 30m same symbol+direction blocked; opposite dir or >= 30m allowed
        base_ts = 1795530000.0
        keys = [make_alert_key("DERIV:VOLATILITY_75_INDEX", base_ts, "BUY")]
        self.assertTrue(is_signal_in_cooldown(keys, "DERIV:VOLATILITY_75_INDEX", "BUY", base_ts + 900))
        self.assertFalse(is_signal_in_cooldown(keys, "DERIV:VOLATILITY_75_INDEX", "SELL", base_ts + 900))
        self.assertFalse(is_signal_in_cooldown(keys, "DERIV:VOLATILITY_75_INDEX", "BUY", base_ts + 1800))

        # Min lot > $3.50 shows warning on ticket
        step_ticket, _ = cloud_main._format_signal_ticket(
            {
                "name": "Step Index",
                "deriv_code": "STEP_INDEX",
                "symbol": "DERIV:STEP_INDEX",
                "status": "A+_BUY",
                "bias": "BUY",
                "score": 95,
                "entry_est": 7331.6,
                "live_price": 7331.9,
                "sl_est": 7325.72,
                "tp1_est": 7343.36,
                "tp2_est": 7346.3,
                "atr15": 2.0,
                "precision": 1,
                "suggested_lot_2usd": 0.1,
                "est_risk_at_suggested_lot": 5.88,
                "min_lot_risk_usd": 5.88,
            }
        )
        self.assertIn("5.88", step_ticket)
        self.assertIn("plafond $6.00", step_ticket)

        # /api/scan blocks B+, blocks extension > 0.40 ATR, alerts A+, and respects 30m cooldown
        now_bar = int(time.time()) - 120
        fake_payload = {
            "scanner_version": "v2.9",
            "scan_utc": "2026-11-24 15:35:00 UTC",
            "elapsed_s": 0.5,
            "symbols_fetched": 17,
            "total_symbols": 17,
            "a_plus_count": 2,
            "b_plus_count": 1,
            "pullback_count": 0,
            "watch_count": 0,
            "actionable": [
                {
                    "name": "Volatility 75 Index",
                    "deriv_code": "R_75",
                    "symbol": "DERIV:VOLATILITY_75_INDEX",
                    "status": "A+_BUY",
                    "bias": "BUY",
                    "score": 95,
                    "closed_bar_ts": now_bar,
                    "closed_bar_utc": "15:30 UTC",
                    "entry_est": 46500.0,
                    "live_price": 46510.0,
                    "sl_est": 46200.0,
                    "tp1_est": 47100.0,
                    "tp2_est": 47250.0,
                    "atr15": 100.0,
                    "extension_atr": 0.55,  # > 0.40 -> blocked in v2.9 (used to pass <= 1.20)
                    "risk_ok_2usd": True,
                    "precision": 2,
                },
                {
                    "name": "Jump 75 Index",
                    "deriv_code": "JD75",
                    "symbol": "DERIV:JUMP_75_INDEX",
                    "status": "A+_SELL",
                    "bias": "SELL",
                    "score": 96,
                    "closed_bar_ts": now_bar,
                    "closed_bar_utc": "15:30 UTC",
                    "entry_est": 3950.0,
                    "live_price": 3948.0,
                    "sl_est": 3980.0,
                    "tp1_est": 3890.0,
                    "tp2_est": 3875.0,
                    "atr15": 15.0,
                    "extension_atr": 0.20,
                    "risk_ok_2usd": True,
                    "precision": 2,
                },
                {
                    "name": "Jump 100 Index",
                    "deriv_code": "JD100",
                    "symbol": "DERIV:JUMP_100_INDEX",
                    "status": "B+_BUY",  # B+ must never push even if inside actionable
                    "bias": "BUY",
                    "score": 84,
                    "closed_bar_ts": now_bar,
                    "closed_bar_utc": "15:30 UTC",
                    "entry_est": 50.0,
                    "live_price": 50.05,
                    "sl_est": 49.5,
                    "tp1_est": 51.0,
                    "tp2_est": 51.25,
                    "atr15": 0.3,
                    "extension_atr": 0.15,
                    "risk_ok_2usd": True,
                    "precision": 4,
                },
            ],
            "results": [
                {"deriv_code": "JD75", "symbol": "DERIV:JUMP_75_INDEX", "status": "A+_SELL", "score": 96},
                {"deriv_code": "R_75", "symbol": "DERIV:VOLATILITY_75_INDEX", "status": "A+_BUY", "score": 95},
                {"deriv_code": "JD100", "symbol": "DERIV:JUMP_100_INDEX", "status": "B+_BUY", "score": 84},
            ],
            "_raw_data": {},
        }
        with (
            patch.object(cloud_main, "run_once_async", new=AsyncMock(return_value=fake_payload)),
            patch.object(cloud_main, "send_telegram_message", new=AsyncMock(return_value=True)),
        ):
            scan1 = self.client.get("/api/scan", headers={"Authorization": "Bearer test-cron-secret"})
            self.assertEqual(scan1.status_code, 200)
            sent1 = scan1.json()["alerts_sent"]
            self.assertEqual(len(sent1), 1)
            self.assertEqual(sent1[0]["symbol"], "DERIV:JUMP_75_INDEX")

            # Same symbol+direction 10m later -> blocked by 30m cooldown
            fake_payload_next = dict(fake_payload)
            fake_payload_next["actionable"] = [dict(fake_payload["actionable"][1], closed_bar_ts=now_bar + 600)]
            scan2 = None
            with patch.object(cloud_main, "run_once_async", new=AsyncMock(return_value=fake_payload_next)):
                scan2 = self.client.get("/api/scan", headers={"Authorization": "Bearer test-cron-secret"})
            self.assertEqual(scan2.status_code, 200)
            self.assertEqual(scan2.json()["alerts_sent"], [])

    def test_v30_anti_fomo_blocks_1hz30v_climax_and_enforces_1h_mtf_and_structural_sl(self) -> None:
        from scripts.scan_14_deriv import _evaluate_direction

        # Exact 1HZ30V 06:30 UTC FOMO climax bar (opened +1.94 ATR above Tenkan, closed +2.35 ATR, RSI 5m=73.5, 6/7 green bars, ADX 1h=17.9)
        ichi_v30 = {"state": "ABOVE_KUMO", "tenkan": 6750.14, "kijun": 6738.28, "tk_bull": True, "tk_bear": False}
        dmi_v30 = {"adx": 27.5, "atr15": 9.91, "plus_di": 40.3, "minus_di": 12.1}
        climax_bar = {"open": 6769.30, "high": 6773.95, "low": 6769.30, "close": 6773.43}
        smc_v30 = {
            "bull_fvgs": [],
            "bear_fvgs": [],
            "bull_obs": [],
            "bear_obs": [],
            "nearest_bull_fvg": None,
            "nearest_bear_fvg": None,
            "prior_high_20": 6768.93,
            "prior_low_20": 6726.32,
            "int_high_5": 6768.93,
            "int_low_5": 6755.14,
            "recent_low_2": 6765.22,
            "recent_high_2": 6773.95,
            "prev_already_bos_buy": True,
            "prev_already_bos_sell": False,
            "same_dir_bull_7": 6,
            "same_dir_bear_7": 1,
            "swing_high_20": 6773.95,
            "swing_low_20": 6726.32,
            "session_high_180": 6773.95,
            "session_low_180": 6650.0,
        }
        htf_weak = {"state": "ABOVE_KUMO", "adx": 17.85, "plus_di": 20.1, "minus_di": 15.2}
        res_climax = _evaluate_direction(
            "BUY", climax_bar, ichi_v30, dmi_v30, 66.0, smc_v30, smc_1h=None, rsi_5m=73.5, htf_trend=htf_weak
        )
        self.assertNotIn(res_climax["cycle_status"], ("A+_BUY", "B+_BUY"))
        self.assertTrue(res_climax["fomo_blocked"])
        self.assertFalse(res_climax["htf_1h_ok"])
        self.assertFalse(res_climax["rsi_5m_ok"])
        # Structural SL must sit below Tenkan (6750.14 - 9.91 = 6740.23), NEVER floating at 6757.97 above Tenkan!
        self.assertLess(res_climax["sl_est"], ichi_v30["tenkan"])

        # Even if 1h were strong (ADX 28), an overextended climax bar becomes PULLBACK (never A+)
        htf_strong_bull = {"state": "ABOVE_KUMO", "adx": 28.0, "plus_di": 26.0, "minus_di": 12.0}
        res_pullback = _evaluate_direction(
            "BUY", climax_bar, ichi_v30, dmi_v30, 62.0, smc_v30, smc_1h=None, rsi_5m=73.5, htf_trend=htf_strong_bull
        )
        self.assertEqual(res_pullback["cycle_status"], "PULLBACK")

        # JD100 1h IN_KUMO trap is blocked even when 5m trigger looks clean
        ichi_sell = {"state": "BELOW_KUMO", "tenkan": 48.60, "kijun": 48.90, "tk_bull": False, "tk_bear": True}
        dmi_sell = {"adx": 29.0, "atr15": 0.30, "plus_di": 12.0, "minus_di": 31.0}
        clean_sell_bar = {"open": 48.55, "high": 48.58, "low": 48.32, "close": 48.35}
        smc_sell = dict(
            smc_v30,
            prior_low_20=48.42,
            int_low_5=48.42,
            recent_high_2=48.62,
            prev_already_bos_sell=False,
            same_dir_bear_7=3,
        )
        htf_in_kumo = {"state": "IN_KUMO", "adx": 14.7, "plus_di": 18.0, "minus_di": 19.0}
        res_jd100 = _evaluate_direction(
            "SELL", clean_sell_bar, ichi_sell, dmi_sell, 45.0, smc_sell, smc_1h=None, rsi_5m=42.0, htf_trend=htf_in_kumo
        )
        self.assertEqual(res_jd100["cycle_status"], "WATCH")
        self.assertFalse(res_jd100["htf_1h_ok"])

        # Genuine R_100 19:20 UTC style first-bar breakdown near Tenkan with 1h BELOW_KUMO + ADX 36 -> passes A+_SELL!
        htf_strong_bear = {"state": "BELOW_KUMO", "adx": 36.2, "plus_di": 11.0, "minus_di": 32.0}
        res_r100 = _evaluate_direction(
            "SELL", clean_sell_bar, ichi_sell, dmi_sell, 40.0, smc_sell, smc_1h=None, rsi_5m=36.2, htf_trend=htf_strong_bear
        )
        self.assertEqual(res_r100["cycle_status"], "A+_SELL")
        self.assertGreater(res_r100["sl_est"], ichi_sell["tenkan"])


if __name__ == "__main__":
    unittest.main()
