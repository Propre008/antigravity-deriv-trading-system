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


if __name__ == "__main__":
    unittest.main()
