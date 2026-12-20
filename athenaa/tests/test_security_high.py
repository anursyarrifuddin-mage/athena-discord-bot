"""
TDD RED -> GREEN Test Suite untuk Temuan High:
- H1: OAuth2 callback di api.py wajib menolak state kosong / mismatch (anti Login CSRF)
- H2: Host Lock tidak di-bypass oleh tombol/mention/slash command di client.py
- H3: /dev regex punya guard panjang & nested quantifier (anti ReDoS)
- H4: /api/crypto/execute & /api/crypto/generate-key punya rate limit & batas input
"""

from __future__ import annotations

import re
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import settings
from app.web.routes.api import create_fastapi_app


class TestSecurityHighFindings(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_fastapi_app()
        self.client = TestClient(self.app)

    def test_1_oauth_callback_rejects_missing_or_mismatched_state(self) -> None:
        fake_settings = replace(
            settings,
            discord_client_id="1234567890",
            discord_client_secret="secret_test_value",
        )
        token_exchange_called = []

        def fake_urlopen(req, *args, **kwargs):
            token_exchange_called.append(getattr(req, "full_url", str(req)))
            raise RuntimeError("Should not reach Discord token endpoint when state is invalid")

        with patch("app.web.routes.api.settings", fake_settings), patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ):
            # Tanpa cookie state -> wajib ditolak 400 (tidak boleh lanjut ke Discord API)
            r_no_cookie = self.client.get("/auth/callback?code=abc&state=state123")
            self.assertEqual(r_no_cookie.status_code, 400, f"Tanpa cookie state harus 400, dapat {r_no_cookie.status_code}")
            self.assertEqual(token_exchange_called, [], "Tidak boleh menukar token OAuth saat cookie state kosong")

            # Cookie ada tapi state query beda -> wajib 400
            self.client.cookies.set("athenaa_oauth_state", "expected_state_xyz")
            r_mismatch = self.client.get("/auth/callback?code=abc&state=wrong_state")
            self.assertEqual(r_mismatch.status_code, 400)

    def test_2_discord_client_enforces_host_lock_on_controls(self) -> None:
        client_py = Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py"
        src = client_py.read_text(encoding="utf-8")

        # 1. MusicPlayerControlView tidak boleh hardcode is_admin=True
        view_match = re.search(
            r"class MusicPlayerControlView\(.*?(?=# Music & Voice Slash Commands)",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(view_match)
        self.assertNotIn("is_admin=True", view_match.group(0), "MusicPlayerControlView tidak boleh hardcode is_admin=True")

        # 2. Seluruh blok kontrol mention di on_message tidak boleh hardcode is_admin=True
        m_mention_loop = re.search(
            r'for _act_idx, \(intent_type, extracted_query\) in enumerate\(mention_actions\):.*?(?=# 7\. Perintah Putar Musik Natural)',
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(m_mention_loop)
        self.assertNotIn("is_admin=True", m_mention_loop.group(0))

        # 3. Slash commands kontrol musik harus memakai _ensure_slash_host_lock
        for fn_name in ("cmd_autoplay", "cmd_247", "cmd_filter", "cmd_seek", "cmd_replay", "cmd_skipto", "cmd_move", "cmd_clear", "cmd_sleeptimer"):
            m_fn = re.search(rf"async def {fn_name}\(.*?(?=\n    @bot\.tree\.command|\n    # =)", src, re.DOTALL)
            self.assertIsNotNone(m_fn, f"Handler {fn_name} tidak ditemukan")
            self.assertIn("_ensure_slash_host_lock", m_fn.group(0), f"{fn_name} wajib memeriksa Host Lock")

    def test_3_dev_regex_has_redos_guard_helper(self) -> None:
        import app.bot.allinone_commands as aio

        self.assertTrue(hasattr(aio, "safe_regex_findall"))
        # Pola normal tetap berjalan
        self.assertEqual(aio.safe_regex_findall(r"\d+", "a12 b345"), ["12", "345"])
        # Pola nested quantifier (ReDoS) & teks terlalu panjang wajib ditolak ValueError
        with self.assertRaises(ValueError):
            aio.safe_regex_findall(r"(a+)+$", "a" * 30 + "!")
        with self.assertRaises(ValueError):
            aio.safe_regex_findall(r"\w+", "a" * 5000)

    def test_4_crypto_endpoints_enforce_rate_limit_and_size_bounds(self) -> None:
        # Payload teks terlalu besar harus ditolak
        r_huge = self.client.post(
            "/api/crypto/execute",
            json={"text": "A" * 200_000, "mode": "encrypt", "stages": []},
        )
        self.assertIn(r_huge.status_code, (400, 413, 422, 429))

        # Terlalu banyak tahap (> 10) harus ditolak
        many_stages = [{"algorithm": "caesar", "key": "3", "options": {}}] * 15
        r_stages = self.client.post(
            "/api/crypto/execute",
            json={"text": "halo", "mode": "encrypt", "stages": many_stages},
        )
        self.assertIn(r_stages.status_code, (400, 422, 429))

        # Request normal tetap berjalan 200 (0 fitur hilang)
        r_ok = self.client.post(
            "/api/crypto/execute",
            json={"text": "halo", "mode": "encrypt", "stages": [{"algorithm": "caesar", "key": "3", "options": {}}]},
        )
        self.assertEqual(r_ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
