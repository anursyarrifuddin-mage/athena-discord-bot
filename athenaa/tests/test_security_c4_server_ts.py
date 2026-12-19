"""
TDD RED -> GREEN Test Suite untuk Klaster C4 (server.ts):
- Hapus auto_bootstrap=1 token leak
- Blokir body-trusted is_admin / is_owner / user_roles & wajibkan sesi pada mutasi
- Hapus privilege khusus Owner (ganti ke Admin Server)
- Tutup OAuth2 Login CSRF (state), Reflected XSS (escapeHtml), dan postMessage wildcard '*'
- Perkuat isSafeExternalUrl terhadap 172.16.0.0/12, IPv6 private, & metadata.google.internal
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SERVER_TS = Path(__file__).resolve().parent.parent.parent / "server.ts"


class TestSecurityC4ServerTs(unittest.TestCase):
    def setUp(self) -> None:
        self.src = SERVER_TS.read_text(encoding="utf-8")

    def test_1_no_auto_bootstrap_token_leak(self) -> None:
        self.assertNotIn(
            "auto_bootstrap",
            self.src,
            "server.ts tidak boleh memiliki jalur auto_bootstrap=1 yang membocorkan session_token",
        )

    def test_2_no_body_trusted_admin_or_owner_flags(self) -> None:
        # PATCH /settings tidak boleh membaca is_admin dari req.body
        settings_match = re.search(
            r"app\.patch\('/api/guilds/:guildId/settings'.*?res\.json\(\{ settings: updated \}\);\s*\}\);",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(settings_match)
        settings_block = settings_match.group(0)
        self.assertNotIn("is_admin = true", settings_block)
        self.assertIn("requireAuthSession", settings_block)

        # POST /music/play & /music/control tidak boleh membaca is_admin/is_owner/user_roles dari req.body
        for route in ("/api/guilds/:guildId/music/play", "/api/guilds/:guildId/music/control"):
            m = re.search(
                rf"app\.post\('{re.escape(route)}'.*?broadcastGuildState\(guildId\);",
                self.src,
                re.DOTALL,
            )
            self.assertIsNotNone(m, f"Route {route} tidak ditemukan")
            block = m.group(0)
            self.assertIn("requireAuthSession", block, f"Route {route} wajib memeriksa sesi")
            self.assertNotIn("user_roles = []", block, f"Route {route} tidak boleh membaca user_roles dari body")
            self.assertNotIn("is_admin = false", block, f"Route {route} tidak boleh membaca is_admin dari body")
            self.assertNotIn("is_owner = false,", block, f"Route {route} tidak boleh membaca is_owner dari body")

    def test_3_owner_privilege_removed_and_admin_endpoints_use_session_is_admin(self) -> None:
        self.assertNotIn("canAccessOwnerResources", self.src)
        self.assertNotIn("req.query.is_owner", self.src)
        self.assertNotIn("req.body?.is_owner", self.src)
        self.assertIn("function requireAdminSession", self.src)

    def test_4_oauth_csrf_state_xss_escape_and_no_wildcard_postmessage(self) -> None:
        self.assertIn("athenaa_oauth_state", self.src)
        self.assertIn("timingSafeEqual", self.src)
        self.assertIn("function escapeHtml", self.src)
        self.assertNotIn("postMessage(payload, '*')", self.src)
        self.assertIn("postMessage(payload, window.location.origin)", self.src)
        self.assertIn("HttpOnly", self.src)

    def test_5_ssrf_filter_blocks_172_private_and_metadata_host(self) -> None:
        m = re.search(r"function isSafeExternalUrl\(.*?\n\}", self.src, re.DOTALL)
        self.assertIsNotNone(m)
        fn_src = m.group(0)
        self.assertIn("metadata.google.internal", fn_src)
        self.assertIn(r"172\.", fn_src)


if __name__ == "__main__":
    unittest.main()
