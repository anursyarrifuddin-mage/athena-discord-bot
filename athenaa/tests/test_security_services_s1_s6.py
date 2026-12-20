"""
TDD RED -> GREEN Test Suite untuk Klaster Services S1-S6:
- S1: crypto_service.py anti-DoS (rail_fence, polyalphabetic, transposition) & PEM non-RSA
- S2: academy_service.py proteksi SSRF redirect di login Moodle/Waskita
- S3: music_service.py fix flag --extractor-args, pemisah --, & safe opener SSRF
- S4: ai_assistant_service.py fix crash tuple-unpack & pindah API key ke header x-goog-api-key
- S5: social_commands.py, leveling_service.py, client.py fix kolom current_exp & method crash
- S6: music_cache.py RLock, lyrics_service.py bounded cache, helpers.py regex mata kuliah
"""

from __future__ import annotations

import io
import socket
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.bot.helpers import _format_clean_course_display
from app.database import DatabaseManager
from app.services.academy_service import AcademyService
from app.services.ai_assistant_service import GeminiKeyRotator, classify_mention_intent
from app.services.crypto_service import (
    block_transposition_encrypt,
    polyalphabetic_encrypt,
    rail_fence_encrypt,
    rsa_oaep_encrypt,
)
from app.services.leveling_service import LevelingService
from app.services.lyrics_service import LyricsService
from app.services.music_cache import LRUCache


def _make_http_resp(url: str, code: int, body: bytes = b"", headers_dict: dict | None = None):
    hdrs = Message()
    for k, v in (headers_dict or {}).items():
        hdrs[k] = v
    resp = addinfourl(io.BytesIO(body), hdrs, url, code=code)
    resp.msg = "Found" if code in (301, 302, 303, 307, 308) else "OK"
    return resp


class TestSecurityAndBugsServicesS1ToS6(unittest.TestCase):
    def test_s1_crypto_service_blocks_dos_and_handles_non_rsa_pem(self) -> None:
        # 1. Rail Fence dengan jumlah rel berlebihan + offset harus ditolak ValueError
        with self.assertRaises(ValueError):
            rail_fence_encrypt("hello world", 5000, offset=1)

        # 2. Polyalphabetic dengan terlalu banyak tabel harus ditolak ValueError
        with self.assertRaises(ValueError):
            polyalphabetic_encrypt("hello", "\n".join(["abc"] * 50))

        # 3. Transposisi dengan jumlah blok/kolom berlebihan harus ditolak ValueError
        with self.assertRaises(ValueError):
            block_transposition_encrypt("hello", "A" * 200)

        # 4. Kunci PEM non-RSA (EC) harus melempar ValueError, bukan TypeError/AttributeError
        ec_priv = ec.generate_private_key(ec.SECP256R1())
        ec_pub_pem = ec_priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        with self.assertRaises(ValueError):
            rsa_oaep_encrypt(b"halo", ec_pub_pem)

    def test_s2_academy_moodle_login_blocks_ssrf_redirect(self) -> None:
        contacted_urls: list[str] = []

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "lms.example":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 80)))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, int(port or 80)))]

        def fake_http_open(_self, req):
            contacted_urls.append(req.full_url)
            if "lms.example" in req.full_url:
                return _make_http_resp(
                    req.full_url,
                    302,
                    b"",
                    {"Location": "http://169.254.169.254/latest/meta-data/"},
                )
            return _make_http_resp(req.full_url, 200, b'{"token":"leaked"}')

        svc = AcademyService()
        with patch("socket.getaddrinfo", side_effect=fake_getaddrinfo), patch(
            "urllib.request.HTTPHandler.http_open", new=fake_http_open
        ):
            with self.assertRaises(ValueError):
                svc.fetch_moodle_ics_or_login(
                    base_url="http://lms.example",
                    username="mhs",
                    password="secret",
                    allow_sample_fallback=False,
                )

        self.assertFalse(
            any("169.254.169.254" in u for u in contacted_urls),
            f"Moodle login tidak boleh mengikuti redirect ke IP metadata! Dihubungi: {contacted_urls}",
        )

    def test_s3_music_service_ytdlp_fallback_flag_separator_and_ssrf_guard(self) -> None:
        music_py = Path(__file__).resolve().parent.parent / "app" / "services" / "music_service.py"
        src = music_py.read_text(encoding="utf-8")

        # 1. Bug hilang flag --extractor-args sebelum youtube:skip=hls,translated_subs di fallback download
        self.assertNotIn(
            '"3",\n                "youtube:skip=hls,translated_subs"',
            src.replace("\r\n", "\n"),
            "Flag --extractor-args hilang di fallback dl_cmd yt-dlp!",
        )
        # 2. Pemisah argumen "--" sebelum target yt-dlp
        self.assertIn('"--",\n            target,', src.replace("\r\n", "\n"))
        # 3. Opener SSRF-safe di _try_cache_youtube_audio_file
        self.assertIn("build_safe_url_opener", src)

    def test_s4_ai_assistant_tuple_unpack_and_header_api_key(self) -> None:
        # 1. Tidak boleh return "" (string) yang memicu ValueError unpack
        res_sync = classify_mention_intent("<@12345> sync waskita", "12345")
        self.assertIsInstance(res_sync, tuple)
        self.assertEqual(len(res_sync), 2)
        self.assertEqual(res_sync[0], "cmd_sync_waskita")

        res_ram = classify_mention_intent("<@12345> bersihkan ram", "12345")
        self.assertIsInstance(res_ram, tuple)
        self.assertEqual(len(res_ram), 2)
        self.assertEqual(res_ram[0], "cmd_ram_clean")

        # 2. API key Gemini harus dikirim lewat header x-goog-api-key, bukan query ?key=
        captured_reqs = []

        def fake_urlopen(req, timeout=6.0):
            captured_reqs.append(req)
            body = b'{"candidates":[{"content":{"parts":[{"text":"Halo!"}]}}]}'
            return _make_http_resp(req.full_url, 200, body)

        rot = GeminiKeyRotator(keys=["TEST_SECRET_KEY_999"], models=["gemini-2.5-flash"])
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            text, idx = rot.generate_response("halo")

        self.assertEqual(text, "Halo!")
        self.assertEqual(idx, 0)
        self.assertEqual(len(captured_reqs), 1)
        req_sent = captured_reqs[0]
        self.assertNotIn("TEST_SECRET_KEY_999", req_sent.full_url, "API key tidak boleh berada di URL query string")
        hdrs_lower = {k.lower(): v for k, v in req_sent.header_items()}
        self.assertEqual(hdrs_lower.get("x-goog-api-key"), "TEST_SECRET_KEY_999")

    def test_s5_social_profile_leveling_and_mention_commands_no_crash(self) -> None:
        # 1. social_commands.py harus membaca kolom current_exp (bukan exp)
        social_py = Path(__file__).resolve().parent.parent / "app" / "bot" / "social_commands.py"
        social_src = social_py.read_text(encoding="utf-8")
        self.assertNotIn("SELECT level, exp FROM level_profiles", social_src)
        self.assertIn("SELECT level, current_exp FROM level_profiles", social_src)

        # 2. LevelingService harus punya award_activity_exp() untuk /flashcard
        with tempfile.TemporaryDirectory() as td:
            db = DatabaseManager(Path(td) / "lvl_s5.db")
            lvl = LevelingService(db)
            self.assertTrue(hasattr(lvl, "award_activity_exp"), "LevelingService tidak punya award_activity_exp()")
            lvl.award_activity_exp(
                guild_id="777",
                user_id="888",
                username="Tester",
                activity_type="quiz_win",
                custom_exp=25,
            )
            prof = lvl.get_profile("777", "888", "Tester", "Tester")
            self.assertEqual(prof["current_exp"], 25)

        # 3. client.py mention cmd_level & cmd_leaderboard tidak boleh akses atribut yang salah
        client_py = Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py"
        client_src = client_py.read_text(encoding="utf-8")
        self.assertNotIn("get_or_create_profile(", client_src)
        self.assertNotIn("p.display_name} (Lv.{p.level})", client_src)

    def test_s6_lru_lock_lyrics_bounded_and_course_regex(self) -> None:
        # 1. LRUCache wajib memakai threading lock
        cache = LRUCache(max_size=10, ttl_seconds=60)
        self.assertTrue(hasattr(cache, "_lock"), "LRUCache belum memiliki threading.RLock")

        # 2. LyricsService._cache wajib bounded (LRUCache)
        lyr = LyricsService()
        self.assertIsInstance(lyr._cache, LRUCache, "LyricsService._cache belum dibatasi memakai LRUCache")

        # 3. _format_clean_course_display harus mem-parse kode mata kuliah (TK091) dengan benar
        formatted = _format_clean_course_display("20261-[25S1TK01-Pemrogr(TK091)]-P")
        self.assertIn("Pemrograman (TK091)", formatted)
        self.assertIn("Kelas 25S1TK01", formatted)


if __name__ == "__main__":
    unittest.main()
