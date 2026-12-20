"""
TDD RED -> GREEN Test Suite untuk Klaster C1:
- Penutupan Auth Bypass & Auto-Admin pada Web API
- Penutupan Role Spoofing via body JSON (is_admin, is_owner, user_roles)
- Penghapusan fungsi/privilege khusus Owner (diganti Admin Server per-Guild)
- Proteksi Cross-Guild & Cross-User IDOR (tasks, modules, favorites, playlists)
"""

from __future__ import annotations

import base64
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.config import settings
from app.services.queue_service import queue_service
from app.web.routes.api import _issue_single_discord_session, create_fastapi_app


def _build_two_guild_mock_bot():
    vc_g1 = SimpleNamespace(id=910001, name="VC Guild 1", members=[])
    vc_g2 = SimpleNamespace(id=920001, name="VC Guild 2", members=[])

    admin_g1 = SimpleNamespace(
        id=5001,
        bot=False,
        display_name="AdminG1",
        name="adming1",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
        voice=SimpleNamespace(channel=vc_g1),
    )
    member_g1 = SimpleNamespace(
        id=5002,
        bot=False,
        display_name="MemberG1",
        name="memberg1",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=False, manage_guild=False),
        voice=SimpleNamespace(channel=vc_g1),
    )
    owner_id_int = int(settings.owner_discord_id) if str(settings.owner_discord_id).isdigit() else 844174494099701780
    owner_non_admin_g1 = SimpleNamespace(
        id=owner_id_int,
        bot=False,
        display_name="FormerOwner",
        name="formerowner",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=False, manage_guild=False),
        voice=None,
    )
    vc_g1.members = [admin_g1, member_g1]

    member_g2 = SimpleNamespace(
        id=6001,
        bot=False,
        display_name="MemberG2",
        name="memberg2",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
        voice=SimpleNamespace(channel=vc_g2),
    )
    vc_g2.members = [member_g2]

    g1_members = {m.id: m for m in (admin_g1, member_g1, owner_non_admin_g1)}
    guild_1 = SimpleNamespace(
        id=3001,
        name="Guild Satu",
        owner_id=5001,
        voice_client=None,
        voice_channels=[vc_g1],
        members=list(g1_members.values()),
        get_member=lambda uid: g1_members.get(uid),
    )
    guild_2 = SimpleNamespace(
        id=3002,
        name="Guild Dua",
        owner_id=6001,
        voice_client=None,
        voice_channels=[vc_g2],
        members=[member_g2],
        get_member=lambda uid: member_g2 if uid == 6001 else None,
    )
    return SimpleNamespace(
        guilds=[guild_1, guild_2],
        _schedule_coro=lambda c: c.close() if hasattr(c, "close") else None,
        start_or_sync_voice_playback=lambda *a, **kw: None,
        apply_web_control=lambda *a, **kw: None,
    ), str(owner_id_int)


class TestSecurityC1AuthHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_fastapi_app()
        self.client = TestClient(self.app)
        self.mock_bot, self.former_owner_id = _build_two_guild_mock_bot()
        self.app.state.bot = self.mock_bot
        for gid in ("3001", "3002", "3099"):
            st = queue_service.get_state(gid)
            st.current_track = None
            st.queue.clear()
            st.host_user_id = ""
            st.host_username = ""
            st.is_playing = False
            st.is_paused = False

    def test_1_unauthenticated_requests_blocked_with_401(self) -> None:
        dummy_pdf_b64 = base64.b64encode(b"%PDF-1.4\n%%EOF").decode("ascii")
        checks = [
            ("GET", "/api/guilds", None),
            ("GET", "/api/guilds/3001/music/state", None),
            ("POST", "/api/guilds/3001/music/play", {"title": "Evaluasi", "artist": "Hindia"}),
            ("POST", "/api/guilds/3001/music/control", {"action": "clear"}),
            ("GET", "/api/guilds/3001/tasks", None),
            (
                "POST",
                "/api/guilds/3001/tasks",
                {"course_name": "IF101", "title": "Tugas Test", "deadline_iso": "2027-01-01T10:00:00+00:00"},
            ),
            (
                "POST",
                "/api/guilds/3001/modules/upload",
                {"filename": "test.pdf", "size_bytes": 16, "content_base64": dummy_pdf_b64, "task_id": ""},
            ),
            ("GET", "/api/guilds/3001/library", None),
            ("POST", "/api/guilds/3001/afk", {"reason": "AFK anonim"}),
            ("GET", "/api/guilds/3001/rpg", None),
        ]
        for method, url, payload in checks:
            resp = self.client.request(method, url, json=payload)
            self.assertEqual(
                resp.status_code,
                401,
                f"{method} {url} tanpa token harus 401, dapat {resp.status_code}",
            )

    def test_2_member_cannot_spoof_admin_owner_or_dj_roles_in_body(self) -> None:
        sess_host = _issue_single_discord_session(
            user_id="5001",
            username="AdminG1",
            discord_tag="@adming1",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["3001"],
            user_admin_guild_ids=["3001"],
        )
        sess_member = _issue_single_discord_session(
            user_id="5002",
            username="MemberG1",
            discord_tag="@memberg1",
            role_label="Member",
            is_admin=False,
            user_guild_ids=["3001"],
            user_admin_guild_ids=[],
        )

        # Host memulai lagu
        queue_service.add_track(
            guild_id="3001",
            title="Evaluasi",
            artist="Hindia",
            duration_sec=195,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=cWrSjCZ1AeE",
            requester_id="5001",
            requester_name="AdminG1",
            play_now=True,
        )

        # Member biasa mencoba memalsukan is_admin, is_owner, dan user_roles di body JSON
        resp_spoof = self.client.post(
            "/api/guilds/3001/music/control",
            headers={"Authorization": f"Bearer {sess_member['session_token']}"},
            json={
                "action": "stop",
                "actor_id": "5001",
                "is_admin": True,
                "is_owner": True,
                "user_roles": ["role-admin", "role-dj"],
            },
        )
        self.assertEqual(resp_spoof.status_code, 403, f"Role spoofing harus ditolak 403, dapat {resp_spoof.status_code}")
        self.assertIsNotNone(queue_service.get_state("3001").current_track)

        # Pastikan Host/Admin asli tetap bisa mengontrol (fitur tidak hilang)
        resp_host = self.client.post(
            "/api/guilds/3001/music/control",
            headers={"Authorization": f"Bearer {sess_host['session_token']}"},
            json={"action": "stop"},
        )
        self.assertEqual(resp_host.status_code, 200)

    def test_3_owner_privilege_removed_and_replaced_by_guild_admin(self) -> None:
        # User dengan ID yang dulunya OWNER_DISCORD_ID, tapi bukan admin di Guild 3001
        sess_former_owner = _issue_single_discord_session(
            user_id=self.former_owner_id,
            username="FormerOwner",
            discord_tag="@formerowner",
            role_label="Member",
            is_admin=False,
            user_guild_ids=["3001"],
            user_admin_guild_ids=[],
        )
        self.assertFalse(sess_former_owner["user"]["isOwner"])
        self.assertFalse(sess_former_owner["user"]["isAdmin"])

        # Ditolak akses admin metrics untuk Guild 3001 karena bukan Admin Server 3001
        r_denied = self.client.get(
            "/api/admin/metrics?guild_id=3001",
            headers={"Authorization": f"Bearer {sess_former_owner['session_token']}"},
        )
        self.assertEqual(r_denied.status_code, 403)

        # Query bypass ?is_owner=true tanpa token wajib 401
        r_query_bypass = self.client.get("/api/admin/metrics?is_owner=true")
        self.assertEqual(r_query_bypass.status_code, 401)

        # Admin Server asli di Guild 3001 berhak mengakses /api/admin/metrics?guild_id=3001 (Opsi A)
        sess_admin_g1 = _issue_single_discord_session(
            user_id="5001",
            username="AdminG1",
            discord_tag="@adming1",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["3001"],
            user_admin_guild_ids=["3001"],
        )
        r_admin_ok = self.client.get(
            "/api/admin/metrics?guild_id=3001",
            headers={"Authorization": f"Bearer {sess_admin_g1['session_token']}"},
        )
        self.assertEqual(r_admin_ok.status_code, 200)

    def test_4_cross_guild_and_cross_user_idor_blocked(self) -> None:
        sess_g1 = _issue_single_discord_session(
            user_id="5001",
            username="AdminG1",
            discord_tag="@adming1",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["3001"],
            user_admin_guild_ids=["3001"],
        )
        sess_g2 = _issue_single_discord_session(
            user_id="6001",
            username="MemberG2",
            discord_tag="@memberg2",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["3002"],
            user_admin_guild_ids=["3002"],
        )
        h1 = {"Authorization": f"Bearer {sess_g1['session_token']}"}
        h2 = {"Authorization": f"Bearer {sess_g2['session_token']}"}

        # Guild 1 buat task, upload modul, dan tambah favorit
        t_resp = self.client.post(
            "/api/guilds/3001/tasks",
            headers=h1,
            json={
                "course_name": "IF301",
                "title": "Tugas Rahasia G1",
                "deadline_iso": "2027-02-01T10:00:00+00:00",
            },
        )
        self.assertEqual(t_resp.status_code, 200)
        task_id = t_resp.json()["task"]["task_id"]

        pdf_b64 = base64.b64encode(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF").decode("ascii")
        m_resp = self.client.post(
            "/api/guilds/3001/modules/upload",
            headers=h1,
            json={"filename": "rahasia_g1.pdf", "size_bytes": 32, "content_base64": pdf_b64, "task_id": task_id},
        )
        self.assertEqual(m_resp.status_code, 200)
        att_info = m_resp.json()["attachment"]
        att_id = att_info["attachment_id"]
        stored_pdf = Path(settings.modules_dir) / str(att_info.get("stored_filename") or "")
        self.addCleanup(lambda p=stored_pdf: p.unlink(missing_ok=True))

        f_resp = self.client.post(
            "/api/favorites",
            headers=h1,
            json={"title": "Evaluasi", "artist": "Hindia", "source_url": "https://youtu.be/test-idor-1"},
        )
        self.assertEqual(f_resp.status_code, 200)
        fav_id = f_resp.json()["favorite_id"]

        # User dari Guild 2 TIDAK boleh baca/hapus task, download modul Guild 1, atau hapus favorit User 5001
        self.assertEqual(self.client.get("/api/guilds/3001/tasks", headers=h2).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/tasks/{task_id}", headers=h2).status_code, 403)
        self.assertEqual(self.client.post(f"/api/tasks/{task_id}/toggle", headers=h2).status_code, 403)
        self.assertEqual(self.client.get(f"/api/modules/{att_id}/download", headers=h2).status_code, 403)

        self.assertEqual(self.client.delete(f"/api/favorites/{fav_id}", headers=h2).status_code, 403)
        favs_after = self.client.get("/api/favorites", headers=h1).json()["favorites"]
        self.assertTrue(any(f["favorite_id"] == fav_id for f in favs_after), "Favorit User 5001 tidak boleh terhapus oleh User 6001")

        # Cleanup favorite & task
        self.assertEqual(self.client.delete(f"/api/favorites/{fav_id}", headers=h1).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/tasks/{task_id}", headers=h1).status_code, 200)

    def test_5_offline_mode_without_token_never_grants_auto_admin(self) -> None:
        self.app.state.bot = None
        queue_service.add_track(
            guild_id="3099",
            title="Monokrom",
            artist="Tulus",
            duration_sec=214,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=QqJ-Vp8mvbk",
            requester_id="host-99",
            requester_name="Host99",
            play_now=True,
        )
        resp = self.client.post(
            "/api/guilds/3099/music/control",
            json={
                "action": "stop",
                "actor_id": "intruder-99",
                "is_admin": True,
                "is_owner": True,
                "user_roles": ["role-admin"],
            },
        )
        self.assertEqual(resp.status_code, 403, "Mode offline tanpa token tidak boleh auto-admin atau bypass Host Lock")


if __name__ == "__main__":
    unittest.main()