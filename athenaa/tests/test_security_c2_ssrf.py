"""
TDD RED -> GREEN Test Suite untuk Klaster C2:
- Kunci Open Audio Proxy (/music/stream) dengan Auth, Guild Membership & Rate Limit
- Blokir SSRF via HTTP 301/302 Redirect pada /music/stream & /util unshorten
- Blokir SSRF via query ?q=http://... sebelum menyentuh yt-dlp
- Blokir Arbitrary URL Injection pada action="ambience" & settings.get_ambience_url()
- Blokir Path Prefix Collision (audio_cache_evil vs audio_cache)
"""

from __future__ import annotations

import io
import socket
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.response import addinfourl

from fastapi.testclient import TestClient

from app.config import settings
from app.services.queue_service import queue_service
from app.web.routes.api import _issue_single_discord_session, create_fastapi_app


def _make_http_resp(url: str, code: int, body: bytes = b"", headers_dict: dict | None = None):
    hdrs = Message()
    for k, v in (headers_dict or {}).items():
        hdrs[k] = v
    resp = addinfourl(io.BytesIO(body), hdrs, url, code=code)
    resp.msg = "Found" if code in (301, 302, 303, 307, 308) else "OK"
    return resp


def _build_mock_bot():
    vc_g1 = SimpleNamespace(id=930001, name="VC C2", members=[])
    m1 = SimpleNamespace(
        id=7001,
        bot=False,
        display_name="UserC2",
        name="userc2",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
        voice=SimpleNamespace(channel=vc_g1),
    )
    vc_g1.members = [m1]
    m2 = SimpleNamespace(
        id=7002,
        bot=False,
        display_name="OtherGuildUser",
        name="otheruser",
        roles=[],
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
        voice=None,
    )
    g1 = SimpleNamespace(
        id=4001,
        name="Guild C2 Satu",
        owner_id=7001,
        voice_client=None,
        voice_channels=[vc_g1],
        members=[m1],
        get_member=lambda uid: m1 if uid == 7001 else None,
    )
    g2 = SimpleNamespace(
        id=4002,
        name="Guild C2 Dua",
        owner_id=7002,
        voice_client=None,
        voice_channels=[],
        members=[m2],
        get_member=lambda uid: m2 if uid == 7002 else None,
    )
    return SimpleNamespace(
        guilds=[g1, g2],
        _schedule_coro=lambda c: c.close() if hasattr(c, "close") else None,
        start_or_sync_voice_playback=lambda *a, **kw: None,
        apply_web_control=lambda *a, **kw: None,
    )


class TestSecurityC2SsrfAndProxy(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_fastapi_app()
        self.client = TestClient(self.app)
        self.app.state.bot = _build_mock_bot()
        st = queue_service.get_state("4001")
        st.current_track = None
        st.queue.clear()
        st.host_user_id = ""
        st.host_username = ""

        self.sess_g1 = _issue_single_discord_session(
            user_id="7001",
            username="UserC2",
            discord_tag="@userc2",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["4001"],
            user_admin_guild_ids=["4001"],
        )
        self.sess_g2 = _issue_single_discord_session(
            user_id="7002",
            username="OtherGuildUser",
            discord_tag="@otheruser",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["4002"],
            user_admin_guild_ids=["4002"],
        )
        self.h1 = {"Authorization": f"Bearer {self.sess_g1['session_token']}"}
        self.h2 = {"Authorization": f"Bearer {self.sess_g2['session_token']}"}

    def test_1_music_stream_requires_auth_and_guild_membership(self) -> None:
        # CORS preflight OPTIONS tetap diizinkan (204)
        self.assertEqual(self.client.options("/api/guilds/4001/music/stream").status_code, 204)

        # Tanpa login harus ditolak 401
        r_anon = self.client.get("/api/guilds/4001/music/stream")
        self.assertEqual(r_anon.status_code, 401, f"Anonim /music/stream harus 401, dapat {r_anon.status_code}")

        # Member guild lain harus ditolak 403
        r_cross = self.client.get("/api/guilds/4001/music/stream", headers=self.h2)
        self.assertEqual(r_cross.status_code, 403, f"Cross-guild /music/stream harus 403, dapat {r_cross.status_code}")

    def test_2_music_stream_blocks_ssrf_http_302_redirect(self) -> None:
        queue_service.add_track(
            guild_id="4001",
            title="Redirect Radio",
            artist="Tester",
            album="Live",
            duration_sec=0,
            source_type="radio",
            source_url="http://radio-public.example/live",
            stream_url="http://radio-public.example/live",
            requester_id="7001",
            requester_name="UserC2",
            play_now=True,
            is_admin=True,
        )

        contacted_urls: list[str] = []

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "radio-public.example":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 80)))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, int(port or 80)))]

        def fake_http_open(_self, req):
            contacted_urls.append(req.full_url)
            if "radio-public.example" in req.full_url:
                return _make_http_resp(
                    req.full_url,
                    302,
                    b"",
                    {"Location": "http://169.254.169.254/latest/meta-data/"},
                )
            return _make_http_resp(req.full_url, 200, b"AWS_SECRET_METADATA", {"Content-Type": "text/plain"})

        with patch("socket.getaddrinfo", side_effect=fake_getaddrinfo), patch(
            "urllib.request.HTTPHandler.http_open", new=fake_http_open
        ):
            resp = self.client.get("/api/guilds/4001/music/stream", headers=self.h1)

        self.assertEqual(resp.status_code, 403, f"Redirect SSRF ke metadata IP harus 403, dapat {resp.status_code}")
        self.assertFalse(
            any("169.254.169.254" in u for u in contacted_urls),
            f"Server tidak boleh menghubungi IP metadata setelah 302 redirect! URL dihubungi: {contacted_urls}",
        )

    def test_3_music_stream_blocks_ssrf_in_query_q(self) -> None:
        ytdlp_called = []

        def fake_extract(q):
            ytdlp_called.append(q)
            return None

        with patch("app.web.routes.api.extract_playable_stream_ytdlp", side_effect=fake_extract):
            resp = self.client.get(
                "/api/guilds/4001/music/stream?q=http://127.0.0.1:8080/internal",
                headers=self.h1,
            )

        self.assertEqual(resp.status_code, 403, f"Query ?q= internal URL harus 403, dapat {resp.status_code}")
        self.assertEqual(ytdlp_called, [], "yt-dlp tidak boleh dipanggil untuk URL internal SSRF")

    def test_4_ambience_blocks_arbitrary_url_injection(self) -> None:
        # 1. settings.get_ambience_url tidak boleh mem-passthrough URL internal mentah
        resolved = settings.get_ambience_url("http://127.0.0.1:8080/secret")
        self.assertNotIn("127.0.0.1", resolved, "get_ambience_url tidak boleh meneruskan URL mentah")

        # 2. action="ambience" di Web API hanya menerima 5 tema resmi
        resp = self.client.post(
            "/api/guilds/4001/music/control",
            headers=self.h1,
            json={"action": "ambience", "value": "http://169.254.169.254/latest/meta-data/"},
        )
        self.assertEqual(resp.status_code, 400, f"Ambience URL mentah harus ditolak 400, dapat {resp.status_code}")

    def test_5_unshorten_blocks_ssrf_http_302_redirect(self) -> None:
        import app.bot.allinone_commands as aio

        self.assertTrue(
            hasattr(aio, "safe_unshorten_url"),
            "allinone_commands.py harus menyediakan helper safe_unshorten_url berbasis build_safe_url_opener()",
        )

        contacted_urls: list[str] = []

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "short.example":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 80)))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, int(port or 80)))]

        def fake_http_open(_self, req):
            contacted_urls.append(req.full_url)
            if "short.example" in req.full_url:
                return _make_http_resp(
                    req.full_url,
                    302,
                    b"",
                    {"Location": "http://127.0.0.1:8080/admin"},
                )
            return _make_http_resp(req.full_url, 200, b"INTERNAL_ADMIN")

        with patch("socket.getaddrinfo", side_effect=fake_getaddrinfo), patch(
            "urllib.request.HTTPHandler.http_open", new=fake_http_open
        ):
            with self.assertRaises(ValueError):
                aio.safe_unshorten_url("http://short.example/go")

        self.assertFalse(
            any("127.0.0.1" in u for u in contacted_urls),
            f"/util unshorten tidak boleh mengikuti redirect ke 127.0.0.1! URL dihubungi: {contacted_urls}",
        )

    def test_6_local_stream_prefix_collision_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "audio_cache"
            evil_dir = Path(td) / "audio_cache_evil"
            cache_dir.mkdir(parents=True, exist_ok=True)
            evil_dir.mkdir(parents=True, exist_ok=True)
            evil_file = evil_dir / "secret.webm"
            evil_file.write_bytes(b"SECRET_LEAK_DATA")

            queue_service.add_track(
                guild_id="4001",
                title="Prefix Collision",
                artist="Tester",
                album="Test",
                duration_sec=60,
                source_type="radio",
                source_url="",
                stream_url=str(evil_file),
                requester_id="7001",
                requester_name="UserC2",
                play_now=True,
                is_admin=True,
            )

            with patch("app.services.music_service._LOCAL_AUDIO_CACHE_DIR", cache_dir):
                resp = self.client.get("/api/guilds/4001/music/stream", headers=self.h1)

        self.assertEqual(
            resp.status_code,
            403,
            f"Folder sibling audio_cache_evil harus diblokir 403 (prefix collision), dapat {resp.status_code}",
        )


if __name__ == "__main__":
    unittest.main()
