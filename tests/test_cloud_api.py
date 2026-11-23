#!/usr/bin/env python3
"""Unit tests for the FastAPI cloud endpoints and CloudStateStore."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from fastapi.testclient import TestClient
    import app.main as cloud_main

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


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

        unauth_scan = self.client.get("/api/scan")
        self.assertEqual(unauth_scan.status_code, 401)

        unauth_tg = self.client.post("/api/telegram", json={"message": {"text": "/start"}})
        self.assertEqual(unauth_tg.status_code, 403)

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


if __name__ == "__main__":
    unittest.main()
