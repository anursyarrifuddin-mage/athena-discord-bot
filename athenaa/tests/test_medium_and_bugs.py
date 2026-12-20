"""
TDD RED -> GREEN Test Suite untuk Temuan Medium & Bug Nyata (M1-M5):
- M1: database.py tidak mereset mode_247/autoplay saat restart & type hints valid
- M2: cmd_tugas_add tidak memanggil interaction.response.send_message setelah defer() & validasi full bytes
- M3: /games typing & /games memory memberikan +20 EXP ke msg.author (pemenang), bukan interaction.user
- M4: api.py menyertakan security headers & menolak URL SSRF pada PATCH /settings
- M5: Tidak ada file mentah Paste_October_* di direktori web publik static/
"""

from __future__ import annotations

import re
import tempfile
import typing
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.database import DatabaseManager
from app.web.routes.api import _issue_single_discord_session, create_fastapi_app


class TestMediumAndRealBugs(unittest.TestCase):
    def test_m1_database_preserves_mode247_autoplay_across_restart_and_resolves_hints(self) -> None:
        # 1. Type hints harus bisa di-resolve tanpa NameError (Dict, Any terimpor)
        hints = typing.get_type_hints(DatabaseManager.get_social_interaction_summary)
        self.assertIn("return", hints)

        # 2. Setting mode_247=1 & autoplay=1 tidak boleh ter-reset saat initialize_schema() dijalankan ulang
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "persist_test.db"
            db = DatabaseManager(db_path)
            with db.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO guild_settings (
                        guild_id, guild_name, mode_247, autoplay, updated_at
                    ) VALUES (?, ?, 1, 1, '2026-12-20T00:00:00Z')
                    """,
                    ("9001", "Server Persisten"),
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO music_sessions (
                        guild_id, mode_247, autoplay, updated_at
                    ) VALUES (?, 1, 1, '2026-12-20T00:00:00Z')
                    """,
                    ("9001",),
                )

            # Simulasikan restart bot
            db.initialize_schema()

            with db.transaction() as conn:
                gs = conn.execute(
                    "SELECT mode_247, autoplay FROM guild_settings WHERE guild_id = ?",
                    ("9001",),
                ).fetchone()
                ms = conn.execute(
                    "SELECT mode_247, autoplay FROM music_sessions WHERE guild_id = ?",
                    ("9001",),
                ).fetchone()

            self.assertEqual((gs["mode_247"], gs["autoplay"]), (1, 1), "guild_settings mode_247/autoplay ter-reset saat restart!")
            self.assertEqual((ms["mode_247"], ms["autoplay"]), (1, 1), "music_sessions mode_247/autoplay ter-reset saat restart!")

    def test_m2_cmd_tugas_add_uses_followup_after_defer_and_validates_full_bytes(self) -> None:
        client_py = Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py"
        src = client_py.read_text(encoding="utf-8")
        m = re.search(r"async def cmd_tugas_add\(.*?(?=\n    @bot\.tree\.command)", src, re.DOTALL)
        self.assertIsNotNone(m, "cmd_tugas_add tidak ditemukan")
        fn_src = m.group(0)
        self.assertIn("await interaction.response.defer()", fn_src)
        self.assertNotIn(
            "interaction.response.send_message(",
            fn_src,
            "cmd_tugas_add memanggil interaction.response.send_message setelah defer() -> crash InteractionResponded!",
        )
        self.assertNotIn(
            "raw_bytes[:64]",
            fn_src,
            "cmd_tugas_add harus memvalidasi raw_bytes utuh, bukan raw_bytes[:64]",
        )

    def test_m3_games_typing_and_memory_award_exp_to_winner_msg_author(self) -> None:
        aio_py = Path(__file__).resolve().parent.parent / "app" / "bot" / "allinone_commands.py"
        src = aio_py.read_text(encoding="utf-8")

        for fn_name in ("games_typing", "games_memory"):
            m = re.search(
                rf"async def {fn_name}\(.*?(?=\n    @games_group\.command|\n    # -+)",
                src,
                re.DOTALL,
            )
            self.assertIsNotNone(m, f"{fn_name} tidak ditemukan")
            fn_src = m.group(0)
            self.assertIn(
                "user_id=str(msg.author.id)",
                fn_src,
                f"{fn_name} harus memberi EXP ke msg.author (pemenang), bukan interaction.user!",
            )
            self.assertNotIn(
                "user_id=str(interaction.user.id)",
                fn_src,
                f"{fn_name} masih memberi EXP ke interaction.user!",
            )

    def test_m4_api_security_headers_and_settings_ical_ssrf_guard(self) -> None:
        app = create_fastapi_app()
        client = TestClient(app)

        # 1. Security headers wajib hadir di respons HTTP
        r_health = client.get("/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(r_health.headers.get("x-frame-options"), "SAMEORIGIN")
        self.assertIn("referrer-policy", r_health.headers)

        # 2. PATCH /settings menolak URL SSRF pada moodle_ics_url_encrypted
        u_adm = SimpleNamespace(
            id=8001,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
            voice=None,
        )
        g_m4 = SimpleNamespace(
            id=5001,
            name="Guild M4",
            owner_id=8001,
            voice_client=None,
            voice_channels=[],
            members=[u_adm],
            get_member=lambda uid: u_adm if uid == 8001 else None,
        )
        app.state.bot = SimpleNamespace(guilds=[g_m4])
        sess_adm = _issue_single_discord_session(
            user_id="8001",
            username="AdmM4",
            discord_tag="@admm4",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["5001"],
            user_admin_guild_ids=["5001"],
        )
        r_ssrf = client.patch(
            "/api/guilds/5001/settings",
            headers={"Authorization": f"Bearer {sess_adm['session_token']}"},
            json={"moodle_ics_url_encrypted": "http://127.0.0.1:8080/internal.ics"},
        )
        self.assertEqual(r_ssrf.status_code, 400, f"URL SSRF di PATCH /settings harus 400, dapat {r_ssrf.status_code}")

    def test_m5_no_raw_paste_files_exposed_in_static_assets(self) -> None:
        static_dir = Path(__file__).resolve().parent.parent / "app" / "web" / "static"
        leaked_pastes = list(static_dir.rglob("Paste_*"))
        self.assertEqual(
            leaked_pastes,
            [],
            f"File tempelan mentah masih terekspos di static/: {leaked_pastes}",
        )


if __name__ == "__main__":
    unittest.main()
