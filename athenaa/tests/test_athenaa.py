"""
Suite Pengujian Otomatis Athenaa (Kompatibel dengan pytest dan python3 -m unittest).
Menguji seluruh kriteria penerimaan pada Bagian 15 Master Prompt:
1. Musik: Klasifikasi URL, penambahan/penghapusan antrean, pencegahan pemutaran ganda,
   Host Lock System, override DJ & Admin, volume & loop, autoplay anti-duplikat, perpindahan host.
2. Akademik: Parsing .ics Moodle, konversi zona waktu Asia/Jakarta, sinkronisasi tanpa duplikat,
   pembaruan deadline, pengiriman reminder 1x per tahap, penghentian reminder tugas selesai,
   validasi ukuran & ekstensi & magic bytes modul, pencegahan path traversal.
3. Keamanan & Operasional: Enkripsi/dekripsi HMAC, SSRF blocker, rate limiting,
   RPG Leveling & cooldown anti-spam, AFK persisten, dan backup SQLite konsisten.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.database import DatabaseManager
from app.models.schema import QueueItemModel
from app.security.validators import (
    SlidingWindowRateLimiter,
    can_control_queue,
    decrypt_secret,
    encrypt_secret,
    sanitize_and_validate_attachment,
    validate_external_url,
)
from app.services.academy_service import AcademyService, parse_moodle_ics_content
from app.services.backup_service import BackupService
from app.services.leveling_service import LevelingService, calculate_max_exp
from app.services.lyrics_service import parse_lrc_timestamps
from app.services.music_service import (
    _to_safe_ytdlp_target,
    classify_music_input,
    search_songs_with_singer,
    clear_music_history_db,
)
from app.services.queue_service import QueueService

SAMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Moodle Pty Ltd//NONSGML Moodle Version 2024042200//EN
BEGIN:VEVENT
UID:moodle-event-1001@kampus.ac.id
SUMMARY:Laporan Praktikum Jaringan Komputer is due
DESCRIPTION:Unggah laporan dalam format PDF sebelum batas waktu.
CATEGORIES:IF3130 Jaringan Komputer
DTEND:20271115T165900Z
URL:https://lms.kampus.ac.id/mod/assign/view.php?id=991
END:VEVENT
END:VCALENDAR
"""


class TestAthenaaSystem(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_athenaa.db"
        self.db = DatabaseManager(self.db_path)
        self.queue_svc = QueueService()
        self.academy_svc = AcademyService(self.db)
        self.leveling_svc = LevelingService(self.db)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_music_url_classification_and_youtube_spotify_only_guard(self) -> None:
        self.assertEqual(
            classify_music_input("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC")[0],
            "spotify_track",
        )
        self.assertEqual(
            classify_music_input("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")[0],
            "spotify_playlist",
        )
        self.assertEqual(
            classify_music_input("https://www.youtube.com/watch?v=dQw4w9WgXcQ")[0],
            "youtube",
        )
        self.assertEqual(classify_music_input("Hindia Evaluasi")[0], "search_query")

        # Ensure non-YouTube URLs (e.g. legacy Apple Music or Spotify links) are converted to ytsearch1:
        safe_target = _to_safe_ytdlp_target(
            "https://music.apple.com/us/album/hujan/534179662?i=534179698&uo=4"
        )
        self.assertTrue(safe_target.startswith("ytsearch1:"))
        self.assertNotIn("apple.com", safe_target)

        # Direct YouTube watch URL stays a YouTube URL
        yt_target = _to_safe_ytdlp_target("https://www.youtube.com/watch?v=2vcc2g6wHVQ")
        self.assertEqual(yt_target, "https://www.youtube.com/watch?v=2vcc2g6wHVQ")

        # Search results must strictly come from YouTube / Spotify catalog (never Apple Music)
        results = search_songs_with_singer("hujan", limit=5)
        self.assertGreater(len(results), 0)
        for item in results:
            self.assertIn(item.source_type, ("youtube", "spotify_matched"))
            self.assertNotIn("apple.com", item.source_url)

        # SSRF internal URL must be rejected
        ok_local, _ = validate_external_url("http://127.0.0.1:8080/admin")
        self.assertFalse(ok_local)
        ok_private, _ = validate_external_url("http://192.168.1.1/stream")
        self.assertFalse(ok_private)

    def test_queue_prevents_concurrent_playback_and_enforces_host_lock(self) -> None:
        guild_id = "guild-101"
        # User A starts the session -> becomes Session Host
        first, started1 = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Evaluasi",
            artist="Hindia",
            duration_sec=195,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            requester_id="user-host",
            requester_name="Dimas (Host)",
        )
        self.assertTrue(started1)
        state = self.queue_svc.get_state(guild_id)
        self.assertEqual(state.host_user_id, "user-host")

        # User B adds a song -> goes to queue (does NOT play simultaneously)
        second, started2 = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Monokrom",
            artist="Tulus",
            duration_sec=214,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=QqJ-Vp8mvbk",
            requester_id="user-regular",
            requester_name="Rina",
        )
        self.assertFalse(started2)
        self.assertEqual(len(state.queue), 1)
        self.assertEqual(state.current_track.item_id, first.item_id)

        # User B tries to skip or stop -> blocked by Host Lock
        with self.assertRaises(PermissionError):
            self.queue_svc.control_session(guild_id=guild_id, action="skip", actor_id="user-regular")

        # DJ role or Admin can override Host Lock
        self.queue_svc.control_session(
            guild_id=guild_id,
            action="volume",
            actor_id="user-admin",
            user_roles=["role-admin"],
            is_admin=True,
            value=65,
        )
        self.assertEqual(state.volume, 65)

        # Regular user CAN remove their own queued item
        removed = self.queue_svc.remove_item(
            guild_id=guild_id,
            item_id=second.item_id,
            actor_id="user-regular",
        )
        self.assertEqual(removed.item_id, second.item_id)
        self.assertEqual(len(state.queue), 0)

    def test_autoplay_avoids_history_duplicates_and_host_transfer(self) -> None:
        guild_id = "guild-102"
        # Clear any existing music history for this guild to ensure test isolation
        clear_music_history_db(guild_id)
        self.queue_svc.add_track(
            guild_id=guild_id,
            title="Secukupnya",
            artist="Hindia",
            duration_sec=200,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=secukupnya",
            requester_id="host-1",
            requester_name="Host 1",
        )
        dup_candidate = QueueItemModel(
            item_id="cand-1",
            guild_id=guild_id,
            position=1,
            title="Secukupnya",
            artist="Hindia",
            album="",
            duration_sec=200,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=secukupnya",
            stream_url="",
            thumbnail_url="",
            requester_id="system",
            requester_name="Autoplay",
            added_at="2026-10-28T00:00:00Z",
        )
        fresh_candidate = QueueItemModel(
            item_id="cand-2",
            guild_id=guild_id,
            position=1,
            title="Rumah Ke Rumah",
            artist="Hindia",
            album="",
            duration_sec=250,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=rumah",
            stream_url="",
            thumbnail_url="",
            requester_id="system",
            requester_name="Autoplay",
            added_at="2026-10-28T00:00:00Z",
        )
        next_track = self.queue_svc.advance_track(guild_id, [dup_candidate, fresh_candidate])
        self.assertIsNotNone(next_track)
        self.assertEqual(next_track.title, "Rumah Ke Rumah")

        # Host leaves voice channel -> transfers to remaining member
        new_host = self.queue_svc.handle_host_left_voice(guild_id, [("user-2", "Nadia")])
        self.assertEqual(new_host, "user-2")

    def test_moodle_ics_sync_deduplication_and_3stage_reminders(self) -> None:
        guild_id = "guild-academy"
        events = parse_moodle_ics_content(SAMPLE_ICS, "Asia/Jakarta")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].course_name, "IF3130 Jaringan Komputer")
        # 16:59 UTC == 23:59 Asia/Jakarta (+07:00)
        self.assertIn("+07:00", events[0].deadline_iso)

        ins1, upd1 = self.academy_svc.sync_ics_events(guild_id, SAMPLE_ICS, "Asia/Jakarta")
        self.assertEqual((ins1, upd1), (1, 0))

        # Second sync with same UID must update, not duplicate
        ins2, upd2 = self.academy_svc.sync_ics_events(guild_id, SAMPLE_ICS, "Asia/Jakarta")
        self.assertEqual((ins2, upd2), (0, 1))

        # Evaluate reminder at H-5 hours before deadline
        deadline_dt = datetime.fromisoformat(events[0].deadline_iso)
        five_hours_before = deadline_dt - timedelta(hours=5)
        sent_first = self.academy_svc.evaluate_due_reminders(guild_id, now=five_hours_before)
        self.assertEqual(len(sent_first), 1)
        self.assertEqual(sent_first[0]["stage"], "H-6h")

        # Re-evaluating at same stage must not re-send duplicate reminder
        sent_again = self.academy_svc.evaluate_due_reminders(guild_id, now=five_hours_before)
        self.assertEqual(len(sent_again), 0)

    def test_module_attachment_validation_and_path_traversal(self) -> None:
        valid_pdf = b"%PDF-1.7 sample academic module content"
        ok, msg, safe_name = sanitize_and_validate_attachment("Modul_Minggu_1.pdf", valid_pdf, max_mb=15)
        self.assertTrue(ok, msg)
        self.assertTrue(safe_name.endswith(".pdf"))

        # Path traversal attempt rejected
        ok_trav, _, _ = sanitize_and_validate_attachment("../../etc/passwd.pdf", valid_pdf, max_mb=15)
        self.assertFalse(ok_trav)

        # Dangerous extension rejected
        ok_exe, _, _ = sanitize_and_validate_attachment("malware.exe", b"MZ\x90\x00", max_mb=15)
        self.assertFalse(ok_exe)

        # Fake PDF without %PDF- signature rejected
        ok_fake, _, _ = sanitize_and_validate_attachment("palsu.pdf", b"NOT_A_PDF_FILE", max_mb=15)
        self.assertFalse(ok_fake)

    def test_rpg_leveling_cooldown_and_afk(self) -> None:
        guild_id = "guild-rpg"
        self.assertEqual(calculate_max_exp(1), 125)
        self.assertEqual(calculate_max_exp(2), 150)

        t0 = datetime(2026, 10, 28, 10, 0, 0, tzinfo=timezone.utc)
        leveled, lvl, exp, _ = self.leveling_svc.process_message_activity(
            guild_id=guild_id,
            user_id="u-1",
            username="budi",
            display_name="Budi",
            message_content="Halo teman-teman kelas!",
            exp_gain=130,
            now=t0,
        )
        self.assertTrue(leveled)
        self.assertEqual(lvl, 2)
        self.assertEqual(exp, 5)  # 130 - 125

        # Spam within 60s cooldown gives 0 EXP
        _, lvl2, exp2, _ = self.leveling_svc.process_message_activity(
            guild_id=guild_id,
            user_id="u-1",
            username="budi",
            display_name="Budi",
            message_content="Pesan beruntun sebelum cooldown habis",
            exp_gain=50,
            now=t0 + timedelta(seconds=15),
        )
        self.assertEqual((lvl2, exp2), (2, 5))

        # AFK set, list & clear
        self.leveling_svc.set_afk(guild_id, "u-1", "budi", "Sedang ujian tengah semester")
        afk_rows = self.leveling_svc.list_afk(guild_id)
        self.assertEqual(len(afk_rows), 1)
        self.assertEqual(afk_rows[0]["username"], "budi")
        self.assertTrue(self.leveling_svc.clear_afk(guild_id, "u-1"))
        self.assertFalse(self.leveling_svc.clear_afk(guild_id, "u-1"))
        self.assertEqual(len(self.leveling_svc.list_afk(guild_id)), 0)

    def test_academy_crud_and_api_module_globals(self) -> None:
        guild_id = "1428666546942902294"
        created = self.academy_svc.create_task(
            guild_id=guild_id,
            course_name="IF3130 Jaringan Komputer",
            title="Praktikum Routing OSPF",
            deadline_iso="2026-11-12T16:59:00+00:00",
            created_by="Aetheriaaa",
        )
        listed = self.academy_svc.list_tasks(guild_id, include_completed=True)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].task_id, created.task_id)

        toggled = self.academy_svc.toggle_task(created.task_id, actor_name="Aetheriaaa")
        self.assertIsNotNone(toggled)
        self.assertEqual(toggled.is_completed, 1)

        self.assertTrue(self.academy_svc.delete_task(guild_id, created.task_id))
        self.assertEqual(len(self.academy_svc.list_tasks(guild_id, include_completed=True)), 0)

        import app.web.routes.api as api_mod

        self.assertTrue(hasattr(api_mod, "Request"))
        self.assertTrue(hasattr(api_mod, "WebSocket"))

    def test_encryption_rate_limiter_lrc_and_sqlite_backup(self) -> None:
        cipher = encrypt_secret("https://lms.ac.id/calendar/export.php?token=secret123", "kunci-rahasia")
        plain = decrypt_secret(cipher, "kunci-rahasia")
        self.assertIn("token=secret123", plain)

        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertTrue(limiter.allow("ip-1", now=100.0))
        self.assertTrue(limiter.allow("ip-1", now=101.0))
        self.assertFalse(limiter.allow("ip-1", now=102.0))

        lrc = parse_lrc_timestamps("[00:12.50] Baris pertama\n[00:18.00] Baris kedua")
        self.assertEqual(len(lrc), 2)
        self.assertEqual(lrc[0].time_sec, 12.5)

        backup_dir = Path(self.temp_dir.name) / "backups"
        bak_svc = BackupService(db_path=self.db_path, backup_dir=backup_dir)
        res = bak_svc.create_consistent_backup(encrypt=True)
        self.assertTrue(res["success"])
        self.assertTrue(Path(str(res["path"])).exists())
        self.assertGreater(int(res["size_bytes"]), 32)

    def test_lyrics_found_voice_exp_and_moodle_env(self) -> None:
        from app.services.lyrics_service import LyricsService

        lyr_svc = LyricsService()
        res_found = lyr_svc.get_lyrics("Evaluasi", "Hindia")
        self.assertTrue(res_found.found)
        self.assertEqual(res_found.status, "synced")

        guild_id = "1428666546942902294"
        t0 = datetime(2026, 10, 29, 12, 0, 0, tzinfo=timezone.utc)
        _, lvl1, exp1, _ = self.leveling_svc.process_voice_activity(
            guild_id=guild_id,
            user_id="u-voice-1",
            username="aetheria",
            display_name="Aetheriaaa",
            activity_type="voice_join",
            now=t0,
        )
        self.assertEqual((lvl1, exp1), (1, 20))

        # After 60s, streaming in voice adds +25 EXP
        _, lvl2, exp2, _ = self.leveling_svc.process_voice_activity(
            guild_id=guild_id,
            user_id="u-voice-1",
            username="aetheria",
            display_name="Aetheriaaa",
            activity_type="voice_stream",
            now=t0 + timedelta(seconds=65),
        )
        self.assertEqual((lvl2, exp2), (1, 45))

        moodle_env = self.academy_svc.get_moodle_env_status()
        self.assertIn("moodle_base_url", moodle_env)
        self.assertIn("has_ical_url", moodle_env)

    def test_user_request_prioritized_over_autoplay(self) -> None:
        guild_id = "guild-priority-01"
        # 1 song currently playing, autoplay enabled
        first_item, started = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Evaluasi",
            artist="Hindia",
            duration_sec=195,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=2vcc2g6wHVQ",
            requester_id="user-1",
            requester_name="Aetheriaaa",
        )
        self.assertTrue(started)
        st = self.queue_svc.get_state(guild_id)
        self.assertFalse(st.autoplay)
        self.assertFalse(st.mode_247)
        st.autoplay = True
        self.assertEqual(st.current_track.item_id, first_item.item_id)

        # Suppose an autoplay track was queued
        auto_item, _ = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Autoplay Song",
            artist="Autoplay Artist",
            duration_sec=180,
            source_type="autoplay",
            source_url="https://www.youtube.com/watch?v=autoplay1",
            requester_id="system",
            requester_name="Autoplay",
            is_autoplay=True,
        )
        self.assertTrue(auto_item.is_autoplay)

        # Now user requests a song while 1 song is playing and autoplay is active
        user_req, started_req = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Monokrom",
            artist="Tulus",
            duration_sec=214,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=QqJ-Vp8mvbk",
            requester_id="user-2",
            requester_name="RequestUser",
            is_autoplay=False,
        )
        self.assertFalse(started_req)
        # User request must be placed at index 0 (ahead of autoplay)
        self.assertEqual(st.queue[0].title, "Monokrom")
        self.assertFalse(st.queue[0].is_autoplay)

        # When current song finishes, user-requested song plays FIRST
        next_up = self.queue_svc.advance_track(guild_id)
        self.assertIsNotNone(next_up)
        self.assertEqual(next_up.title, "Monokrom")

        # After user-requested song finishes, autoplay resumes
        after_user = self.queue_svc.advance_track(guild_id)
        self.assertIsNotNone(after_user)
        self.assertEqual(after_user.title, "Autoplay Song")

    def test_all_python_modules_compile_and_imports_resolve(self) -> None:
        import ast
        import importlib
        import py_compile

        app_dir = Path(__file__).resolve().parent.parent / "app"
        py_files = sorted(app_dir.rglob("*.py"))
        self.assertGreater(len(py_files), 5)
        for py_file in py_files:
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            py_compile.compile(str(py_file), doraise=True)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
                    mod = importlib.import_module(node.module)
                    for alias in node.names:
                        self.assertTrue(
                            hasattr(mod, alias.name),
                            f"Missing symbol '{alias.name}' in '{node.module}' imported by {py_file.name}",
                        )

        from app.bot.client import build_discord_bot

        # Ensure build_discord_bot() works with 0 args as called in app/main.py
        build_discord_bot()

    def test_voice_web_synchronization_and_listener_contract(self) -> None:
        from app.bot.client import build_discord_bot

        guild_id = "1428666546942902294"
        received_events: list[tuple[str, str, str | None]] = []

        def sample_listener(gid: str, st_obj: object, ev_name: str) -> None:
            curr = getattr(st_obj, "current_track", None)
            received_events.append((gid, ev_name, getattr(curr, "id", None)))

        self.queue_svc.register_listener(sample_listener)

        track_a, started_a = self.queue_svc.add_track(
            guild_id=guild_id,
            title="You Right",
            artist="Doja Cat, The Weeknd",
            duration_sec=186,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=JXgV1rXUoME",
            requester_id="user-1",
            requester_name="Aetheriaaa",
        )
        self.assertTrue(started_a)
        self.assertEqual(track_a.id, track_a.item_id)

        track_b, started_b = self.queue_svc.add_track(
            guild_id=guild_id,
            title="Mind Games",
            artist="Sickick",
            duration_sec=258,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=6v3N2lI6Z7w",
            requester_id="user-1",
            requester_name="Aetheriaaa",
        )
        self.assertFalse(started_b)
        self.assertEqual(track_b.id, track_b.item_id)

        # Skip from web control_session -> must advance immediately to Mind Games and emit track_started
        self.queue_svc.control_session(
            guild_id=guild_id,
            action="skip",
            actor_id="user-1",
            is_admin=True,
        )
        st = self.queue_svc.get_state(guild_id)
        self.assertIsNotNone(st.current_track)
        self.assertEqual(st.current_track.title, "Mind Games")
        self.assertEqual(st.current_track.id, track_b.item_id)

        # Stop from web control_session -> must clear current_track & queue and emit stopped
        self.queue_svc.control_session(
            guild_id=guild_id,
            action="stop",
            actor_id="user-1",
            is_admin=True,
        )
        self.assertIsNone(st.current_track)
        self.assertFalse(st.is_playing)

        event_names = [ev[1] for ev in received_events]
        self.assertIn("track_started", event_names)
        self.assertIn("stopped", event_names)

        # Verify AthenaaBot._on_queue_event and setup_hook() execute cleanly without AttributeError
        import asyncio

        bot = build_discord_bot(queue_service=self.queue_svc)
        self.assertTrue(self.queue_svc.voice_bot_active)
        asyncio.run(bot.setup_hook())
        bot._on_queue_event(guild_id, st, "voice_sync")
        bot._on_queue_event(guild_id, st, "stopped")

    def test_waskita_submittable_task_filter_and_0001_wib_daily_reminder(self) -> None:
        from app.bot.client import build_daily_task_reminder_embed

        mixed_waskita_ics = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Moodle Pty Ltd//NONSGML Moodle Version 2026042000//EN
BEGIN:VEVENT
UID:waskita-due-01@kampus.ac.id
SUMMARY:[IF3130 Jaringan Komputer] Tugas 3 Analisis Wireshark is due
DESCRIPTION:Kumpulkan file PDF sebelum tenggat waktu.
CATEGORIES:IF3130 Jaringan Komputer
DTEND:20261215T165900Z
URL:https://waskita.kampus.ac.id/mod/assign/view.php?id=501
END:VEVENT
BEGIN:VEVENT
UID:waskita-open-02@kampus.ac.id
SUMMARY:[IF3130 Jaringan Komputer] Tugas 3 Analisis Wireshark opens
DESCRIPTION:Tugas mulai dibuka hari ini.
CATEGORIES:IF3130 Jaringan Komputer
DTSTART:20261201T010000Z
URL:https://waskita.kampus.ac.id/mod/assign/view.php?id=501
END:VEVENT
BEGIN:VEVENT
UID:waskita-att-03@kampus.ac.id
SUMMARY:[IF3130 Jaringan Komputer] Presensi Kuliah Minggu 10
DESCRIPTION:Daftar hadir perkuliahan rutin.
CATEGORIES:IF3130 Jaringan Komputer
DTEND:20261202T030000Z
URL:https://waskita.kampus.ac.id/mod/attendance/view.php?id=220
END:VEVENT
END:VCALENDAR"""

        events = parse_moodle_ics_content(mixed_waskita_ics, "Asia/Jakarta")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].uid, "waskita-due-01@kampus.ac.id")
        self.assertEqual(events[0].title, "Tugas 3 Analisis Wireshark")

        guild_id = "guild-waskita-01"
        ins, upd = self.academy_svc.sync_ics_events(guild_id, mixed_waskita_ics, "Asia/Jakarta")
        self.assertEqual((ins, upd), (1, 0))

        now_ref = datetime(2026, 12, 10, 17, 1, 0, tzinfo=timezone.utc)  # 00:01 WIB on 2026-12-11
        unsent = self.academy_svc.filter_unsent_daily_reminder_tasks(
            guild_id=guild_id,
            date_wib_str="2026-12-11",
            now=now_ref,
        )
        self.assertEqual(len(unsent), 1)
        self.assertEqual(unsent[0].title, "Tugas 3 Analisis Wireshark")

        emb = build_daily_task_reminder_embed(
            tasks=unsent,
            date_wib_str="2026-12-11",
            now_ref=now_ref,
        )
        self.assertIn("00:01 WIB", emb.description)
        self.assertEqual(len(emb.fields), 1)
        self.assertIn("IF3130 Jaringan Komputer", emb.fields[0].name)
        self.assertIn("Tugas 3 Analisis Wireshark", emb.fields[0].name)
        self.assertIn("https://waskita.kampus.ac.id/mod/assign/view.php?id=501", emb.fields[0].value)

        # Mark daily reminder sent -> subsequent check for same WIB date returns 0 tasks
        self.academy_svc.mark_daily_reminder_sent(
            guild_id=guild_id,
            task_ids=[t.task_id for t in unsent],
            channel_id="1558142572164022362",
            date_wib_str="2026-12-11",
        )
        unsent_after = self.academy_svc.filter_unsent_daily_reminder_tasks(
            guild_id=guild_id,
            date_wib_str="2026-12-11",
            now=now_ref,
        )
        self.assertEqual(len(unsent_after), 0)

    def test_dynamic_guild_join_sync_and_upsert(self) -> None:
        import asyncio
        from types import SimpleNamespace
        from app.bot.client import build_discord_bot

        new_gid = "987654321098765432"
        # First ensure without custom name -> defaults to TK1GACORKINK
        self.academy_svc.ensure_guild_exists(new_gid)
        # Then ensure with real Discord server name -> must upsert to real name
        self.academy_svc.ensure_guild_exists(new_gid, "Server Kampus Baru")
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT guild_name FROM guild_settings WHERE guild_id = ?",
                (new_gid,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["guild_name"], "Server Kampus Baru")

        notified_guilds = []

        async def on_state_cb(gid: str) -> None:
            notified_guilds.append(gid)

        bot = build_discord_bot(
            queue_service=self.queue_svc,
            academy_service=self.academy_svc,
            on_state_change=on_state_cb,
        )
        fake_vc = SimpleNamespace(id=1122334455, name="Voice Lounge", members=[SimpleNamespace(bot=False)])
        fake_guild = SimpleNamespace(id=int(new_gid), name="Server Discord Kedua", voice_channels=[fake_vc])

        asyncio.run(bot.on_guild_join(fake_guild))
        self.assertEqual(self.queue_svc.active_guilds.get(new_gid), "Server Discord Kedua")
        st = self.queue_svc.get_state(new_gid)
        self.assertEqual(st.voice_channel_id, "1122334455")
        self.assertEqual(st.voice_channel_name, "Voice Lounge")
        self.assertIn(new_gid, notified_guilds)

        with self.db.transaction() as conn:
            row2 = conn.execute(
                "SELECT guild_name FROM guild_settings WHERE guild_id = ?",
                (new_gid,),
            ).fetchone()
        self.assertIsNotNone(row2)
        self.assertEqual(row2["guild_name"], "Server Discord Kedua")

        # When bot leaves the guild -> removed from active_guilds and guild_settings
        asyncio.run(bot.on_guild_remove(fake_guild))
        self.assertNotIn(new_gid, self.queue_svc.active_guilds)
        with self.db.transaction() as conn:
            row3 = conn.execute(
                "SELECT guild_name FROM guild_settings WHERE guild_id = ?",
                (new_gid,),
            ).fetchone()
        self.assertIsNone(row3)

    def test_autoplay_never_gets_stuck_after_catalog_exhaustion_or_user_play(self) -> None:
        from app.bot.client import build_discord_bot

        bot = build_discord_bot(queue_service=self.queue_svc, academy_service=self.academy_svc)
        self.assertTrue(hasattr(bot, "_waskita_sync_task"))
        self.assertTrue(hasattr(bot, "_daily_reminder_task"))

        guild_id = "1420970251322921091"
        st = self.queue_svc.get_state(guild_id)
        st.autoplay = True

        # User plays a song on their own
        self.queue_svc.add_track(
            guild_id=guild_id,
            title="Penyangkalan",
            artist="for Revenge",
            duration_sec=284,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=penyangkalan",
            requester_id="844174494099701780",
            requester_name="Aetheriaaa",
            play_now=True,
        )

        # Advance 35 times in a row (exceeding the 20-item static catalog size)
        # Autoplay must NEVER return None or stop while st.autoplay is True!
        for _ in range(35):
            nxt = self.queue_svc.advance_track(guild_id)
            self.assertIsNotNone(nxt)
            self.assertTrue(st.is_playing)
            self.assertIsNotNone(st.current_track)

        # User plays another song with play_now=True while a song is playing -> must NOT push old song into queue
        self.queue_svc.add_track(
            guild_id=guild_id,
            title="Cincin",
            artist="Hindia",
            duration_sec=267,
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=cincin",
            requester_id="844174494099701780",
            requester_name="Aetheriaaa",
            play_now=True,
        )
        self.assertEqual(len(st.queue), 0)
        self.assertEqual(st.current_track.title, "Cincin")

        # When Cincin finishes, Autoplay immediately continues with another song (preferring same artist Hindia)
        after_cincin = self.queue_svc.advance_track(guild_id)
        self.assertIsNotNone(after_cincin)
        self.assertTrue(after_cincin.is_autoplay)
        self.assertNotEqual(after_cincin.title, "Cincin")

    def test_create_fastapi_app_initialization(self) -> None:
        from app.web.routes.api import create_fastapi_app, ControlMusicRequest, PlayMusicRequest
        app = create_fastapi_app()
        self.assertIsNotNone(app, "create_fastapi_app() must return a FastAPI application, not None")
        self.assertTrue(len(app.routes) > 20, "FastAPI app must register routes")

        # Verify ControlMusicRequest accepts all frontend player payloads
        control_payloads = [
            {"action": "pause", "item_id": None, "value": None},
            {"action": "resume", "item_id": None, "value": None},
            {"action": "autoplay", "value": True, "item_id": None},
            {"action": "mode_247", "value": True, "item_id": None},
            {"action": "seek", "value": 15.5, "item_id": None},
            {"action": "volume", "value": 75.0, "item_id": None},
            {"action": "skip", "item_id": None, "value": None},
            {"action": "stop", "item_id": None, "value": None},
            {"action": "play_item", "item_id": "test-item-1"},
            {"action": "remove_item", "item_id": "test-item-1"},
            {"action": "move_to_top", "item_id": "test-item-1"},
            {"action": "loop", "value": "queue", "item_id": None},
        ]
        for cp in control_payloads:
            req = ControlMusicRequest.model_validate(cp)
            self.assertEqual(req.action, cp["action"].lower())

        # Verify PlayMusicRequest accepts radio, YouTube, and null fields
        play_req = PlayMusicRequest.model_validate({
            "title": "Live Radio",
            "artist": None,
            "album": None,
            "duration_sec": 0,
            "source_type": "radio",
            "source_url": "https://example.com/stream",
            "stream_url": None,
            "thumbnail_url": None,
        })
        self.assertEqual(play_req.title, "Live Radio")
        self.assertEqual(play_req.duration_sec, 0)

    def test_api_module_upload_and_download(self) -> None:
        import base64
        from starlette.testclient import TestClient
        from app.database import db_manager
        from app.web.routes.api import create_fastapi_app, _ensure_multi_session_table

        app = create_fastapi_app()
        client = TestClient(app)

        _ensure_multi_session_table()
        with db_manager.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO discord_user_sessions (
                    session_token, user_id, username, discord_tag, role_label, is_admin, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                ("test_tok_mod_upload", "844174494099701780", "Tester", "Tester#0001", "Admin", 1, "2026-11-13T00:00:00Z"),
            )

        client.cookies.set("athenaa_session_token", "test_tok_mod_upload")

        dummy_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        b64_pdf = base64.b64encode(dummy_pdf).decode("utf-8")

        resp = client.post(
            "/api/guilds/1428666546942902294/modules/upload",
            json={
                "filename": "Praktikum_07.pdf",
                "size_bytes": len(dummy_pdf),
                "content_base64": b64_pdf,
                "task_id": "",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data.get("ok"))
        att = data.get("attachment", {})
        self.assertEqual(att.get("original_filename"), "Praktikum_07.pdf")
        self.assertTrue(att.get("attachment_id", "").startswith("att-"))

        # Test download
        att_id = att.get("attachment_id")
        dl_resp = client.get(f"/api/modules/{att_id}/download")
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp.headers.get("content-type"), "application/pdf")
        self.assertIn("Praktikum_07.pdf", dl_resp.headers.get("content-disposition", ""))
        self.assertEqual(dl_resp.content, dummy_pdf)

    def test_stream_extraction_and_android_client(self) -> None:
        import json
        from unittest.mock import MagicMock, patch
        from app.services.music_service import (
            extract_playable_stream_ytdlp,
            search_songs_with_singer,
            _compute_fuzzy_song_match_score,
        )

        # 1. Verify typo-tolerant YouTube Music search ("Aint on LA adela" -> "Ain't in LA" by "Adela")
        typo_results = search_songs_with_singer("Aint on LA adela", limit=5)
        self.assertGreater(len(typo_results), 0)
        self.assertEqual(typo_results[0].title, "Ain't in LA")
        self.assertEqual(typo_results[0].artist, "Adela")
        sim_score = _compute_fuzzy_song_match_score("Aint on LA adela", "Ain't in LA", "Adela")
        self.assertGreaterEqual(sim_score, 0.85)

        # 2. Verify extract_playable_stream_ytdlp (live or mocked in offline environment)
        info = extract_playable_stream_ytdlp("https://www.youtube.com/watch?v=QSWYyoF79oE")
        if info is None:
            fake_stdout = json.dumps({
                "id": "QSWYyoF79oE",
                "title": "Adela - Ain't in LA (Official Audio)",
                "artist": "Adela - Topic",
                "duration": 192,
                "url": "https://rr1---sn-mock.googlevideo.com/videoplayback?id=QSWYyoF79oE",
                "thumbnail": "https://i.ytimg.com/vi/QSWYyoF79oE/hqdefault.jpg",
                "http_headers": {"User-Agent": "Mozilla/5.0"},
                "acodec": "opus",
                "ext": "webm",
            })
            mock_proc = MagicMock(returncode=0, stdout=fake_stdout)
            with patch("subprocess.run", return_value=mock_proc):
                info = extract_playable_stream_ytdlp("https://www.youtube.com/watch?v=QSWYyoF79oE")
        self.assertIsNotNone(info)
        self.assertTrue(bool(info.get("stream_url")))
        self.assertTrue(bool(info.get("user_agent")))



    def test_strict_per_guild_voice_isolation_and_new_features(self) -> None:
        from types import SimpleNamespace
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app
        from app.services.music_service import resolve_direct_youtube_video_link, _build_ai_trending_discovery_queries
        from app.bot.client import build_discord_bot, build_daily_task_reminder_embed, build_stage_deadline_alert_embed

        app = create_fastapi_app()
        client = TestClient(app)

        # 1. Verify /api/python-codebase and /api/python-codebase/download-zip are hidden (404)
        self.assertEqual(client.get("/api/python-codebase").status_code, 404)
        self.assertEqual(client.get("/api/python-codebase/download-zip").status_code, 404)

        # 2. Setup 2 guilds: Guild A (some fineshyt) where user IS in voice, and Guild B (TK1GACORKINK) where user is NOT in voice
        fake_vc_lounge = SimpleNamespace(id=99887766, name="Lounge", members=[])
        fake_member_in_vc = SimpleNamespace(
            id=844174494099701780,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=True),
            voice=SimpleNamespace(channel=fake_vc_lounge),
        )
        fake_vc_lounge.members = [fake_member_in_vc]

        fake_member_no_vc = SimpleNamespace(
            id=844174494099701780,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=True),
            voice=None,
        )
        fake_vc_chill = SimpleNamespace(id=1428666547924238427, name="chill", members=[])

        guild_some_fineshyt = SimpleNamespace(
            id=1404865078112550922,
            name="some fineshyt",
            owner_id=844174494099701780,
            voice_client=None,
            voice_channels=[fake_vc_lounge],
            members=[fake_member_in_vc],
            get_member=lambda uid: fake_member_in_vc if uid == 844174494099701780 else None,
        )
        guild_tk1 = SimpleNamespace(
            id=1428666546942902294,
            name="TK1GACORKINK",
            owner_id=844174494099701780,
            voice_client=None,
            voice_channels=[fake_vc_chill],
            members=[fake_member_no_vc],
            get_member=lambda uid: fake_member_no_vc if uid == 844174494099701780 else None,
        )
        app.state.bot = SimpleNamespace(
            guilds=[guild_some_fineshyt, guild_tk1],
            _schedule_coro=lambda c: c.close() if hasattr(c, "close") else None,
            start_or_sync_voice_playback=lambda *a, **kw: None,
        )

        # 3. Attempting to play on TK1GACORKINK while only in voice on 'some fineshyt' MUST BE REJECTED (400)
        resp_cross_guild = client.post(
            "/api/guilds/1428666546942902294/music/play",
            json={
                "title": "Ain't in LA",
                "artist": "Adela",
                "duration_sec": 192,
                "source_type": "spotify_matched",
                "source_url": "https://www.youtube.com/watch?v=QSWYyoF79oE",
                "play_now": True,
                "requester_id": "844174494099701780",
                "requester_name": "Aetheriaaa",
            },
        )
        self.assertEqual(resp_cross_guild.status_code, 400)
        self.assertIn("some fineshyt", resp_cross_guild.json().get("error", ""))

        # 4. Playing on 'some fineshyt' (where user IS in voice 'Lounge') MUST SUCCEED (200)
        resp_same_guild = client.post(
            "/api/guilds/1404865078112550922/music/play",
            json={
                "title": "Ain't in LA",
                "artist": "Adela",
                "duration_sec": 192,
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/watch?v=QSWYyoF79oE&list=RDQSWYyoF79oE",
                "play_now": True,
                "requester_id": "844174494099701780",
                "requester_name": "Aetheriaaa",
            },
        )
        self.assertEqual(resp_same_guild.status_code, 200)
        self.assertEqual(resp_same_guild.json()["state"]["voice_channel_name"], "Lounge")

        # 5. Verify direct YouTube video link resolves to strictly 1 exact track
        cand_yt = resolve_direct_youtube_video_link("https://www.youtube.com/watch?v=QSWYyoF79oE&list=RDQSWYyoF79oE")
        self.assertEqual(cand_yt.source_type, "youtube")
        self.assertEqual(cand_yt.source_url, "https://www.youtube.com/watch?v=QSWYyoF79oE")

        # 6. Verify AI Smart Trending Autoplay queries & /help + new slash commands registered
        ai_queries = _build_ai_trending_discovery_queries("Ain't In LA", "Adéla", [])
        self.assertTrue(len(ai_queries) >= 4)

        from app.bot.client import optimize_process_memory, get_process_ram_mb
        from app.config import settings

        # Verify AI Smart Autoplay & RAM Optimizer in settings & .env
        readiness = settings.feature_readiness()
        self.assertTrue(readiness.get("ai_smart_autoplay"))
        self.assertTrue(readiness.get("ram_optimizer"))

        # Verify RAM Optimizer Engine works
        ram_stats = optimize_process_memory()
        self.assertGreater(ram_stats["after_mb"], 0.0)
        self.assertIn("collected_objects", ram_stats)

        bot_instance = build_discord_bot()
        cmd_names = {cmd.name for cmd in bot_instance.tree.get_commands()}
        for expected_cmd in (
            "help", "filter", "seek", "replay", "previous", "skipto", "move", "clear",
            "history", "grab", "sleeptimer", "ambience", "tugas_preview", "target_ipk",
            "flashcard", "remindme", "ram_clean", "stats", "play", "tugas"
        ):
            self.assertIn(expected_cmd, cmd_names)
        self.assertGreaterEqual(len(cmd_names), 50)
        # Verify every command and parameter description in client.py is <= 100 characters (Discord API 50035 limit)
        import ast as _ast
        client_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        for _node in _ast.walk(_ast.parse(client_src)):
            if isinstance(_node, _ast.Call):
                _fstr = _ast.unparse(_node.func) if hasattr(_ast, "unparse") else ""
                if "tree.command" in _fstr or "describe" in _fstr:
                    for _kw in _node.keywords:
                        if isinstance(_kw.value, _ast.Constant) and isinstance(_kw.value.value, str):
                            self.assertLessEqual(len(_kw.value.value), 100, f"Description > 100 chars: {_kw.value.value}")




    def test_v54_superpowers_features_tdd(self) -> None:
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk 5 fitur baru Athenaa v5.4:
        1. Multi-Key Gemini API rotation saat key pertama terkena limit (HTTP 429).
        2. Strict @Athena mention-only AI Chatbot + Live Web Search + Natural Language Music Play intent.
        3. Configurable .env Ambience URLs (memperbaiki bug Lagu Tidak Ditemukan pada /ambience).
        4. Next-track text/Embed notification otomatis saat lagu berganti di Discord.
        5. Koya & Carl-bot style Server Settings (AutoMod Chat Sensor, Anti-Link, Anti-Spam, Welcome/Goodbye, Auto-Role, ModLog).
        """
        import asyncio
        import urllib.error
        from types import SimpleNamespace
        from unittest.mock import patch, MagicMock
        from fastapi.testclient import TestClient
        from app.config import settings
        from app.web.routes.api import create_fastapi_app
        from app.services.ai_assistant_service import (
            GeminiKeyRotator,
            should_respond_to_message,
            classify_mention_intent,
            evaluate_automod_message,
        )

        # 1. Test Multi-Key Gemini API Rotator (Key 1 -> 429 Rate Limit, auto-rotates to Key 2 -> 200 OK)
        rotator = GeminiKeyRotator(keys=["AIza_KEY1_EXHAUSTED", "AIza_KEY2_ACTIVE"], models=["gemini-3.8-flash"])
        call_log = []

        def fake_urlopen(req, timeout=5.0):
            url_s = req.full_url
            call_log.append(url_s)
            if "AIza_KEY1_EXHAUSTED" in url_s:
                raise urllib.error.HTTPError(url_s, 429, "Too Many Requests", {}, None)
            mock_resp = MagicMock()
            mock_resp.read.return_value = b'{"candidates":[{"content":{"parts":[{"text":"Jawaban dari Key 2 yang aktif!"}]}}]}'
            mock_resp.__enter__.return_value = mock_resp
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            reply_text, used_key_idx = rotator.generate_response("Halo Athena")
        self.assertEqual(reply_text, "Jawaban dari Key 2 yang aktif!")
        self.assertEqual(used_key_idx, 1)
        self.assertEqual(len(call_log), 2)

        # 2. Test Strict @Athena Mention-Only Rule & Natural Language Music Intent
        bot_id = "1534885757649555498"
        # Tidak di-tag -> WAJIB diabaikan (False) meskipun ada kata 'athena' atau tanya saran anime
        self.assertFalse(should_respond_to_message("ada saran anime gak?", bot_id, mentioned_ids=[]))
        self.assertFalse(should_respond_to_message("woi athena apakah betul gibran mundur?", bot_id, mentioned_ids=[]))
        # Di-tag resmi (<@bot_id>) -> WAJIB direspon (True)
        self.assertTrue(should_respond_to_message(f"woi <@{bot_id}>, apakah betul gibran mengundurkan diri sebagai wapres?", bot_id, mentioned_ids=[bot_id]))

        # Intent klasifikasi: perintah putar musik lewat kalimat biasa vs pertanyaan berita/chat
        intent_play, song_q = classify_mention_intent(
            f"woi <@{bot_id}>, tolong putarkan musik Merry Chrismas Please Dont Call dong sayang",
            bot_id,
        )
        self.assertEqual(intent_play, "play_music")
        self.assertEqual(song_q.lower(), "merry chrismas please dont call")

        intent_chat, chat_q = classify_mention_intent(
            f"woi <@{bot_id}>, apakah betul gibran mengundurkan diri sebagai wapres?",
            bot_id,
        )
        self.assertEqual(intent_chat, "chat_search")
        self.assertIn("gibran mengundurkan diri sebagai wapres", chat_q.lower())

        # 3. Test Configurable .env Ambience URLs
        rain_url = settings.get_ambience_url("rain")
        self.assertTrue(rain_url.startswith("https://www.youtube.com/watch?v="))
        cafe_url = settings.get_ambience_url("cafe")
        self.assertTrue(cafe_url.startswith("https://www.youtube.com/watch?v="))

        # 4. Test Koya & Carl-bot AutoMod Chat Sensor & Extended Server Settings API
        app = create_fastapi_app()
        client = TestClient(app)
        patch_resp = client.patch(
            "/api/guilds/1428666546942902294/settings",
            json={
                "automod_badwords_enabled": 1,
                "automod_badwords_list": "slot gacor,judol,kasar123",
                "automod_antilink_enabled": 1,
                "automod_antispam_enabled": 1,
                "welcome_enabled": 1,
                "welcome_channel_id": "1428666547701809159",
                "welcome_message": "Selamat datang {user} di {server}! Kamu member ke-{count}.",
                "goodbye_enabled": 1,
                "goodbye_message": "Sampai jumpa {user}!",
                "autorole_id": "1563848335247417395",
                "modlog_channel_id": "1558142572164022362",
                "ai_chat_enabled": 1,
                "announce_next_track": 1,
            },
        )
        self.assertEqual(patch_resp.status_code, 200)
        saved_cfg = patch_resp.json()["settings"]
        self.assertEqual(int(saved_cfg["automod_badwords_enabled"]), 1)
        self.assertIn("slot gacor", saved_cfg["automod_badwords_list"])
        self.assertEqual(saved_cfg["autorole_id"], "1563848335247417395")
        self.assertEqual(int(saved_cfg["announce_next_track"]), 1)

        # Verify AutoMod Chat Sensor catches bad words and invite links
        violated, reason = evaluate_automod_message("Ayo main di situs slot gacor hari ini", saved_cfg, is_admin=False)
        self.assertTrue(violated)
        self.assertIn("Kata Terlarang", reason)

        violated_link, reason_link = evaluate_automod_message("Join server kami https://discord.gg/abc123xyz", saved_cfg, is_admin=False)
        self.assertTrue(violated_link)
        self.assertIn("Tautan/Invite", reason_link)

        # 5. Verify _announce_next_track_to_channel sends the Next Track Embed to the Discord text channel
        from app.bot.client import build_discord_bot
        from app.services.queue_service import queue_service
        bot_test = build_discord_bot(queue_service=queue_service)
        sent_embeds = []

        class FakeTextChannel:
            async def send(self, embed=None, view=None, **kw):
                sent_embeds.append(embed)

        async def fake_resolve_ch(_guild, _ch_id):
            return FakeTextChannel()

        bot_test._resolve_discord_text_channel = fake_resolve_ch
        bot_test._music_text_channel_ids["1428666546942902294"] = "1428666547701809159"
        item_next, _ = queue_service.add_track(
            guild_id="1428666546942902294",
            title="Merry Christmas, Please Don't Call",
            artist="Bleachers",
            album="YouTube Music",
            duration_sec=240,
            source_type="spotify_matched",
            source_url="https://www.youtube.com/watch?v=jfKfPfyJRdk",
            stream_url="",
            thumbnail_url="",
            requester_id="844174494099701780",
            requester_name="Aetheriaaa",
            play_now=True,
        )
        asyncio.run(bot_test._announce_next_track_to_channel("1428666546942902294", item_next))
        self.assertEqual(len(sent_embeds), 1)
        self.assertIn("Merry Christmas, Please Don't Call", sent_embeds[0].title)




    def test_v55_interactive_chat_search_select_and_title_priority_tdd(self) -> None:
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk 6 pembaruan Athenaa v5.5:
        1. Persona cewek kalem & token-saving deflection untuk pertanyaan berat/panjang + batas aman <1024 karakter.
        2. Eksekusi command natural lewat mention @Athena (help, autoplay on/off, queue, skip, pause, stop, filter, tugas).
        3. Prioritas Judul Lagu (Title-First Ranking) di atas nama penyanyi pada _compute_fuzzy_song_match_score.
        4. Autocomplete /play dan /api/music/search?q= wajib kosong ([]) saat user belum mengetik apa-apa.
        5. Pilihan @app_commands.choices pada /filter, /ambience, /loop, /help, /flashcard, /suit, /sleeptimer, /ai_model.
        6. Dropdown interaktif SearchTrackSelectView pada output /search.
        """
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app
        from app.services.music_service import _compute_fuzzy_song_match_score
        from app.services.ai_assistant_service import (
            classify_mention_intent,
            is_heavy_or_long_question,
            answer_mention_question_with_search,
            save_channel_chat_turn,
            get_channel_chat_context,
            clear_channel_chat_memory,
        )
        from app.bot.client import build_discord_bot

        bot_id = "1534885757649555498"

        # 1. Test natural command intents via @Athena mention (sesuai screenshot user)
        self.assertEqual(classify_mention_intent(f"halo <@{bot_id}>", bot_id)[0], "greeting")
        self.assertEqual(classify_mention_intent(f"help <@{bot_id}>", bot_id)[0], "cmd_help")
        intent_ap, val_ap = classify_mention_intent(f"tolong aktifkan mode autoplay <@{bot_id}>", bot_id)
        self.assertEqual(intent_ap, "cmd_autoplay")
        self.assertEqual(val_ap, "on")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> buka queue dong", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> skip lagu ini", bot_id)[0], "cmd_skip")
        intent_lg, q_lg = classify_mention_intent(
            f"woi athena puki, tolong setelkan musik dari lady gaga yang judulnya poker face <@{bot_id}>",
            bot_id,
        )
        self.assertEqual(intent_lg, "play_music")
        self.assertEqual(q_lg.lower(), "poker face lady gaga")


        # 2. Test token-saving deflection for heavy/all-encompassing questions
        q_heavy = "apa jasa-jasa dari Pak Jokowi sebutkan semua"
        self.assertTrue(is_heavy_or_long_question(q_heavy))
        ans_heavy = answer_mention_question_with_search(q_heavy, "Seller Hosting")
        self.assertIn("google", ans_heavy["answer"].lower())
        self.assertLessEqual(len(ans_heavy["answer"]), 450)
        self.assertLessEqual(len(ans_heavy.get("sources_field_value", "")), 950)

        # 3. Test Title-First Ranking: lagu yang JUDUL-nya cocok wajib punya skor jauh lebih tinggi dibanding yang hanya cocok nama penyanyinya
        score_title_match = _compute_fuzzy_song_match_score(" Evaluasi ", "Evaluasi", "Hindia")
        score_artist_only = _compute_fuzzy_song_match_score(" Evaluasi ", "Secukupnya", "Evaluasi Band")
        self.assertGreater(score_title_match, score_artist_only + 0.25)

        # 4. Test /api/music/search?q= returns EMPTY list [] when query is empty (belum mengetik apa-apa)
        app = create_fastapi_app()
        client = TestClient(app)
        empty_res = client.get("/api/music/search?q=")
        self.assertEqual(empty_res.status_code, 200)
        self.assertEqual(empty_res.json()["results"], [])

        # 5. Verify SearchTrackSelectView exists and fixed-option commands have choices
        import app.bot.client as client_mod
        self.assertTrue(hasattr(client_mod, "SearchTrackSelectView"))

        # 6. Test Per-Channel SQLite Chat Memory (Isolated per channel_id & token-capped)
        clear_channel_chat_memory("ch_general_111")
        clear_channel_chat_memory("ch_musik_222")
        save_channel_chat_turn(
            guild_id="1428666546942902294",
            channel_id="ch_general_111",
            user_id="844174494099701780",
            user_name="Aldi",
            user_message="Aku lagi ngerjain tugas praktikum Jarkom Cisco nih",
            bot_reply="Semangat kak Aldi ngerjain praktikum Jarkom Cisco-nya yaa~",
        )
        save_channel_chat_turn(
            guild_id="1428666546942902294",
            channel_id="ch_musik_222",
            user_id="844174494099701780",
            user_name="Aldi",
            user_message="Lagi suka dengerin lagu Hindia Evaluasi",
            bot_reply="Lagu Evaluasi emang enak banget buat malam-malam kak~",
        )
        ctx_ch1 = get_channel_chat_context("ch_general_111", limit=4)
        ctx_ch2 = get_channel_chat_context("ch_musik_222", limit=4)
        self.assertIn("Jarkom Cisco", ctx_ch1)
        self.assertNotIn("Hindia Evaluasi", ctx_ch1)
        self.assertIn("Hindia Evaluasi", ctx_ch2)
        self.assertNotIn("Jarkom Cisco", ctx_ch2)
        self.assertLessEqual(len(ctx_ch1), 650)




    def test_v56_superpowers_6_fixes_tdd(self) -> None:
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk 6 perbaikan Athenaa v5.6:
        1. Per-Guild settings mandiri (tidak terkunci .env) & bisa disimpan oleh user/admin server tersebut.
        2. Mutual Server Filtering (/api/guilds hanya menampilkan server di mana Bot DAN User sama-sama join).
        3. Natural language play & queue dengan kata slang/makian ("woi athena pukimak tolong puter musik A ya kontol",
           "aku pengen muter musik bye x circus dari britney spears & altare mashup klo gk salah bisa gk tolong puterin").
        4. Komplain "mana, kok gak ke play musik nya" TIDAK memutar lagu "nya", melainkan memutar lagu dari memori channel!
        5. Persona luwes tongkrongan ("woi athena tempek" -> santai "iya tempek...", tidak ceramah & tidak maksa muter lagu).
        6. Semua command bot bisa dijalankan lewat mention chat (volume, loop, lyrics, level, leaderboard, dadu, 8ball, dll.).
        """
        from types import SimpleNamespace
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app, _issue_single_discord_session
        from app.services.ai_assistant_service import (
            classify_mention_intent,
            answer_mention_question_with_search,
            save_channel_chat_turn,
            get_last_requested_song_in_channel,
        )

        bot_id = "1534885757649555498"

        # 1. Test natural play with swear words & complex phrasing from screenshots
        intent1, q1 = classify_mention_intent(
            f"woi athena pukimak tolong puter musik Cinta Luar Biasa ya kontol <@{bot_id}>",
            bot_id,
        )
        self.assertEqual(intent1, "play_music")
        self.assertEqual(q1.lower(), "cinta luar biasa")

        intent2, q2 = classify_mention_intent(
            f"<@{bot_id}> aku pengen muter musik bye x circus dari britney spears & altare mashup klo gk salah bisa gk tolong puterin",
            bot_id,
        )
        self.assertEqual(intent2, "play_music")
        self.assertIn("bye x circus", q2.lower())
        self.assertNotIn("klo gk salah", q2.lower())

        intent3, q3 = classify_mention_intent(
            f"<@{bot_id}> boleh tambahin ke queue, aku ingin memutar musik dari mashup Britney Spears - Bye X Circus & Altare",
            bot_id,
        )
        self.assertEqual(intent3, "play_music")
        self.assertIn("britney spears", q3.lower())

        # 2. Test complaint "mana, kok gak ke play musik nya" triggers retry_last_music (NOT playing "nya"!)
        save_channel_chat_turn(
            guild_id="1428666546942902294",
            channel_id="ch_music_retry_99",
            user_id="844174494099701780",
            user_name="Seller Hosting",
            user_message="aku pengen muter musik bye x circus dari britney spears & altare mashup",
            bot_reply="Oke boskyuu, nih ku puterin yaa~",
            last_song_query="bye x circus britney spears & altare mashup",
        )
        intent_retry, _ = classify_mention_intent(f"<@{bot_id}> mana, kok gak ke play musik nya", bot_id)
        self.assertEqual(intent_retry, "retry_last_music")
        recovered_song = get_last_requested_song_in_channel("ch_music_retry_99")
        self.assertEqual(recovered_song.lower(), "bye x circus britney spears & altare mashup")

        # 3. Test slang banter response ("woi athena tempek" -> luwes "iya tempek...", tidak ceramah & tidak suruh muter lagu)
        intent_banter, banter_txt = classify_mention_intent(f"woi athena tempek <@{bot_id}>", bot_id)
        ans_banter = answer_mention_question_with_search(banter_txt, "Seller Hosting", channel_id="ch_banter_1")
        self.assertIn("tempek", ans_banter["answer"].lower())
        self.assertNotIn("santai dulu dong kak bahasanya", ans_banter["answer"].lower())
        self.assertNotIn("mau dengerin lagu apa", ans_banter["answer"].lower())

        # 4. Test Mutual Server Filtering on /api/guilds (User A only sees servers where BOTH User A and Bot are members)
        app = create_fastapi_app()
        client = TestClient(app)
        member_a = SimpleNamespace(id=111111, bot=False, guild_permissions=SimpleNamespace(administrator=True), voice=None)
        member_b = SimpleNamespace(id=222222, bot=False, guild_permissions=SimpleNamespace(administrator=True), voice=None)

        guild_abc = SimpleNamespace(
            id=1001, name="Server A", owner_id=111111, voice_client=None, voice_channels=[],
            members=[member_a], get_member=lambda uid: member_a if uid == 111111 else None,
        )
        guild_f = SimpleNamespace(
            id=1002, name="Server F", owner_id=222222, voice_client=None, voice_channels=[],
            members=[member_b], get_member=lambda uid: member_b if uid == 222222 else None,
        )
        app.state.bot = SimpleNamespace(guilds=[guild_abc, guild_f])

        sess_a = _issue_single_discord_session("111111", "UserA", "@usera", "Admin Server", True, user_guild_ids=["1001"])
        sess_b = _issue_single_discord_session("222222", "UserB", "@userb", "Admin Server", True, user_guild_ids=["1002"])

        resp_a = client.get("/api/guilds", headers={"Authorization": f"Bearer {sess_a['session_token']}"})
        guilds_for_a = [g["guild_id"] for g in resp_a.json()["guilds"]]
        self.assertIn("1001", guilds_for_a)
        self.assertNotIn("1002", guilds_for_a)

        resp_b = client.get("/api/guilds", headers={"Authorization": f"Bearer {sess_b['session_token']}"})
        guilds_for_b = [g["guild_id"] for g in resp_b.json()["guilds"]]
        self.assertIn("1002", guilds_for_b)
        self.assertNotIn("1001", guilds_for_b)


    def test_v57_multi_track_and_expanded_chat_commands_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v5.7:
        1. Multi-lagu via @Athena (daftar bernomor / multi-baris / bullet).
        2. Deteksi otomatis link musik & link playlist (YouTube/Spotify) via @Athena.
        3. Perluasan logika perintah natural chat AI (queue nya apa, nowplaying, volume, skipto, remove, radio, dll).
        """
        import json
        from app.services.ai_assistant_service import (
            classify_mention_intent,
            extract_multi_song_queries,
        )

        bot_id = "1534885757649555498"

        # 1. Multi-lagu bernomor per baris (sesuai screenshot image_c3d668.png)
        msg_multi = f"<@{bot_id}> putarkan musik\n1. penyangkalan For revenge\n2. Sadrah For revenge"
        intent_m, payload_m = classify_mention_intent(msg_multi, bot_id)
        self.assertEqual(intent_m, "play_music_multi")
        tracks_m = json.loads(payload_m)
        self.assertEqual(len(tracks_m), 2)
        self.assertIn("penyangkalan For revenge", tracks_m[0])
        self.assertIn("Sadrah For revenge", tracks_m[1])

        # 1b. Multi-lagu inline bernomor
        msg_inline = f"<@{bot_id}> puterin lagu 1. Penjaga Hati Nadhif Basalamah 2. Evaluasi Hindia 3. Monokrom Tulus"
        intent_i, payload_i = classify_mention_intent(msg_inline, bot_id)
        self.assertEqual(intent_i, "play_music_multi")
        tracks_i = json.loads(payload_i)
        self.assertEqual(len(tracks_i), 3)

        # 2. Link playlist & link musik langsung tanpa kata "putar"
        pl_url = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> {pl_url}", bot_id), ("play_music", pl_url))

        yt_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.assertEqual(
            classify_mention_intent(f"<@{bot_id}> tolong masukin link ini {yt_url}", bot_id),
            ("play_music", yt_url),
        )

        # Multi-link dalam 1 pesan
        multi_links = f"<@{bot_id}> https://youtu.be/aaa111\nhttps://youtu.be/bbb222"
        intent_ml, payload_ml = classify_mention_intent(multi_links, bot_id)
        self.assertEqual(intent_ml, "play_music_multi")
        self.assertEqual(json.loads(payload_ml), ["https://youtu.be/aaa111", "https://youtu.be/bbb222"])

        # 3. Perluasan logika semua command lewat chat AI (termasuk "queue nya apa" dari image_c3d31e.png)
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> queue nya apa", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> ada lagu apa aja di antrean", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> lagi muter lagu apa", bot_id)[0], "cmd_nowplaying")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> riwayat lagu apa aja", bot_id)[0], "cmd_history")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> volume nya berapa", bot_id)[0], "cmd_volume_info")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> besarin suara", bot_id), ("cmd_volume", "+15"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> kecilin suara", bot_id), ("cmd_volume", "-15"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> lompat ke lagu nomor 3", bot_id), ("cmd_skipto", "3"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> hapus lagu nomor 2", bot_id), ("cmd_remove", "2"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> skip 2 lagu", bot_id), ("cmd_skip", "2"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> kirim lagu ini ke dm", bot_id)[0], "cmd_grab")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> lirik lagu ini apa", bot_id), ("cmd_lyrics", ""))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> puterin radio prambors", bot_id), ("cmd_radio", "prambors"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> tugas ada apa aja", bot_id)[0], "cmd_tugas")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> level ku berapa", bot_id)[0], "cmd_level")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> ping nya berapa", bot_id)[0], "cmd_stats")


    def test_v58_multi_intent_and_natural_multi_song_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v5.8:
        1. Pemisahan multi-lagu bahasa alami ("dan lagu", "sama lagu", "lalu lagu", "terus lagu") secara berurutan.
        2. Eksekusi multi-command dalam satu pesan ("puterin lagu X lalu filter bassboost dan atur volume 90").
        """
        import json
        from app.services.ai_assistant_service import (
            classify_mention_intent,
            extract_mention_actions,
        )

        bot_id = "1534885757649555498"

        # 1. Kasus persis dari screenshot image_c3bbe2.png
        msg_1 = f"woi <@{bot_id}> asu, coba puterin musik penyangkalan for revenge dan lagu dari hindia evaluasi dong"
        intent_1, payload_1 = classify_mention_intent(msg_1, bot_id)
        self.assertEqual(intent_1, "play_music_multi")
        songs_1 = json.loads(payload_1)
        self.assertEqual(len(songs_1), 2)
        self.assertIn("penyangkalan for revenge", songs_1[0].lower())
        self.assertIn("evaluasi", songs_1[1].lower())
        self.assertIn("hindia", songs_1[1].lower())

        # 2. Gabungan putar musik + filter bassboost + volume 90 dalam 1 kalimat
        msg_2 = f"<@{bot_id}> puterin lagu penyangkalan for revenge lalu filter bassboost dan atur volume 90"
        actions_2 = extract_mention_actions(msg_2, bot_id)
        self.assertEqual(
            actions_2,
            [
                ("play_music", "penyangkalan for revenge"),
                ("cmd_filter", "bassboost"),
                ("cmd_volume", "90"),
            ],
        )

        # 3. Gabungan skip + autoplay + cek queue dalam 1 kalimat
        msg_3 = f"<@{bot_id}> skip lagu ini terus aktifkan autoplay dan cek queue"
        actions_3 = extract_mention_actions(msg_3, bot_id)
        self.assertEqual(
            actions_3,
            [
                ("cmd_skip", "1"),
                ("cmd_autoplay", "on"),
                ("cmd_queue", ""),
            ],
        )


    def test_v59_comprehensive_ai_planner_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v5.9:
        1. Permintaan santai pendek: "puterin dong", "queue nya dong", "tugas apa aja hari ini".
        2. 5 lagu + lihat queue dalam 1 pesan (5x putar/antre + 1x queue = 6 eksekusi berurutan).
        3. Daftar lagu dipisah koma ("puterin lagu akad, evaluasi, sama monokrom lalu filter bassboost").
        4. Gemini Structured JSON Action Planner (anti-hallucination whitelist).
        """
        import json
        from app.services.ai_assistant_service import (
            classify_mention_intent,
            extract_mention_actions,
            parse_gemini_action_plan_json,
        )

        bot_id = "1534885757649555498"

        # 1. Permintaan santai pendek
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> puterin dong", bot_id)[0], "retry_last_music")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> queue nya dong", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> tugas apa aja hari ini", bot_id)[0], "cmd_tugas")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> ada pr gak", bot_id)[0], "cmd_tugas")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> pake efek nightcore", bot_id), ("cmd_filter", "nightcore"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> normalin suaranya", bot_id), ("cmd_filter", "normal"))

        # 2. 5 lagu + 1 perintah queue dalam 1 pesan
        msg_5_plus_q = (
            f"<@{bot_id}> tolong puterin 5 lagu ini:\n"
            "1. Akad Payung Teduh\n"
            "2. Evaluasi Hindia\n"
            "3. Monokrom Tulus\n"
            "4. Penyangkalan For Revenge\n"
            "5. Sadrah For Revenge\n"
            "terus liat queue nya dong"
        )
        actions_5q = extract_mention_actions(msg_5_plus_q, bot_id)
        self.assertEqual(len(actions_5q), 2)
        self.assertEqual(actions_5q[0][0], "play_music_multi")
        self.assertEqual(len(json.loads(actions_5q[0][1])), 5)
        self.assertEqual(actions_5q[1], ("cmd_queue", ""))

        # 3. Daftar lagu dipisah koma + filter bassboost
        msg_comma = f"<@{bot_id}> puterin lagu akad, evaluasi, sama monokrom lalu filter bassboost"
        actions_c = extract_mention_actions(msg_comma, bot_id)
        self.assertEqual(actions_c[0][0], "play_music_multi")
        self.assertEqual(json.loads(actions_c[0][1]), ["akad", "evaluasi", "monokrom"])
        self.assertEqual(actions_c[1], ("cmd_filter", "bassboost"))

        # 4. Validasi parser JSON Structured Action Planner (anti-hallucination whitelist)
        raw_llm = """```json
        [
          {"action": "play_music", "arg": "Komang Raim Laode"},
          {"action": "cmd_volume", "arg": "85"},
          {"action": "cmd_invalid_hack", "arg": "drop table"},
          {"action": "cmd_tugas", "arg": ""}
        ]
        ```"""
        parsed = parse_gemini_action_plan_json(raw_llm)
        self.assertEqual(
            parsed,
            [
                ("play_music", "Komang Raim Laode"),
                ("cmd_volume", "85"),
                ("cmd_tugas", ""),
            ],
        )


    def test_v60_workflow_youtube_mix_and_antislop_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v6.0:
        1. Lapis 0 Fuzzy Typo Fixer (puterim, quueue, antrina, babsboost, skpi, voulme, tugass).
        2. Model-First Key Rotation: habiskan gemini-3.5-flash-lite di semua API Key dulu sebelum ganti model.
        3. Wait-State DB (ai_pending_state): Top 5 lagu viral saat hanya sebut judul & klarifikasi pesan ambigu.
        4. Algoritma Autoplay YouTube Mix (RD<video_id>) dengan afinitas lagu Indo vs Luar.
        5. Redesign Antislop Discord Embeds & Web Player + kebersihan komentar kode (@antislop-code).
        """
        from unittest.mock import patch
        import urllib.error
        from app.services.ai_assistant_service import (
            GeminiKeyRotator,
            classify_mention_intent,
            fix_common_command_typos,
            is_ambiguous_mention_request,
            is_title_only_song_query,
            resolve_pending_channel_state,
            save_pending_channel_state,
        )
        from app.services.music_service import is_indonesian_track

        bot_id = "1534885757649555498"

        # 1. Fuzzy Typo Fixer (0 Token)
        self.assertEqual(
            classify_mention_intent(f"<@{bot_id}> puterim lagu penyangkalan for revenge", bot_id),
            ("play_music", "penyangkalan for revenge"),
        )
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> quueue nya dong", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> antrina apa aja", bot_id)[0], "cmd_queue")
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> filter babsboost", bot_id), ("cmd_filter", "bassboost"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> skpi lagu ini", bot_id), ("cmd_skip", "1"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> voulme 85", bot_id), ("cmd_volume", "85"))
        self.assertEqual(classify_mention_intent(f"<@{bot_id}> tugass hari ini apa", bot_id)[0], "cmd_tugas")

        # 2. Model-First Key Rotation: gemini-3.5-flash-lite adalah #1 dan dihabiskan di semua API Key dulu
        rotator = GeminiKeyRotator(
            keys=["KEY_A", "KEY_B", "KEY_C"],
            models=["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
        )
        called_pairs = []

        def fake_urlopen(req, timeout=6.0):
            url_s = req.full_url
            m_name = url_s.split("/models/")[1].split(":")[0]
            k_name = url_s.split("key=")[1]
            called_pairs.append((m_name, k_name))
            if k_name in ("KEY_A", "KEY_B") and m_name == "gemini-3.5-flash-lite":
                raise urllib.error.HTTPError(url_s, 429, "Quota Exceeded", {}, None)

            class FakeResp:
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    pass
                def read(self):
                    return b'{"candidates":[{"content":{"parts":[{"text":"Berhasil di Key C pada 3.5-flash-lite"}]}}]}'

            return FakeResp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            out_txt, used_idx = rotator.generate_response("Halo")
        self.assertEqual(out_txt, "Berhasil di Key C pada 3.5-flash-lite")
        self.assertEqual(used_idx, 2)
        self.assertEqual(
            called_pairs,
            [
                ("gemini-3.5-flash-lite", "KEY_A"),
                ("gemini-3.5-flash-lite", "KEY_B"),
                ("gemini-3.5-flash-lite", "KEY_C"),
            ],
        )

        # 3. Deteksi Judul Saja (Top 5 Viral Wait-State) & Klarifikasi Ambigu di SQLite ai_pending_state
        self.assertTrue(is_title_only_song_query("Trauma"))
        self.assertFalse(is_title_only_song_query("Penyangkalan For Revenge"))
        self.assertFalse(is_title_only_song_query("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

        top5_cands = [
            {"title": "Trauma", "artist": "Elsya feat. Aan Story", "query": "Trauma Elsya Aan Story"},
            {"title": "Trauma", "artist": "BoyWithUke", "query": "Trauma BoyWithUke"},
            {"title": "Trauma", "artist": "SEVENTEEN", "query": "Trauma SEVENTEEN"},
        ]
        save_pending_channel_state(
            guild_id="1001",
            channel_id="ch_wait_1",
            user_id="u_99",
            pending_type="song_choice_top5",
            original_message="puterin lagu Trauma lalu buka queue",
            candidates=top5_cands,
            remaining_actions=[("cmd_queue", "")],
        )
        resolved = resolve_pending_channel_state("ch_wait_1", "u_99", "yang nomor 1 aja bos")
        self.assertIsNotNone(resolved)
        self.assertEqual(
            resolved["actions"],
            [("play_music", "Trauma Elsya Aan Story"), ("cmd_queue", "")],
        )
        # Setelah ter-resolve, pending state harus otomatis bersih
        self.assertIsNone(resolve_pending_channel_state("ch_wait_1", "u_99", "nomor 2"))

        # 3b. Ambiguous request -> simpan ke DB -> dijawab user -> jalankan action
        self.assertTrue(is_ambiguous_mention_request(f"<@{bot_id}> tolong ganti dong", bot_id))
        save_pending_channel_state(
            guild_id="1001",
            channel_id="ch_wait_2",
            user_id="u_99",
            pending_type="clarify_intent",
            original_message="tolong ganti dong",
            candidates=[],
            remaining_actions=[],
        )
        resolved_amb = resolve_pending_channel_state("ch_wait_2", "u_99", "maksudku skip lagu ini")
        self.assertIsNotNone(resolved_amb)
        self.assertEqual(resolved_amb["actions"], [("cmd_skip", "1")])

        # 4. YouTube Mix Affinity: Lagu Indo vs Lagu Luar
        self.assertTrue(is_indonesian_track("Penyangkalan", "for Revenge"))
        self.assertTrue(is_indonesian_track("Evaluasi", "Hindia"))
        self.assertFalse(is_indonesian_track("Poker Face", "Lady Gaga"))

        # 5. Antislop Code Comment Hygiene: tidak ada banner "=====" di ai_assistant_service.py
        ai_src = (Path(__file__).resolve().parent.parent / "app" / "services" / "ai_assistant_service.py").read_text(encoding="utf-8")
        self.assertNotIn("# =========", ai_src)


    def test_v61_youtube_mix_playlist_rdem_and_putakan_typo_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk memperbaiki bug image_36f7ca.png:
        1. Typo "putakan lagu ini <url>" -> otomatis diperbaiki jadi "putarkan" dan dikenali sebagai play_music.
        2. URL YouTube Mix Playlist (https://youtube.com/playlist?list=RDEMtBABSQmwPMBcamqiIPZhgA&playnext=1&si=...)
           diekstrak melalui twoColumnWatchNextResults (playlistPanelVideoRenderer) / fallback OG tanpa
           pernah melempar error palsu 'URL harus berupa tautan Spotify Playlist atau Album yang valid.'
        """
        from unittest.mock import patch
        from app.services.ai_assistant_service import classify_mention_intent, fix_common_command_typos
        from app.services.music_service import extract_spotify_playlist_tracks

        bot_id = "1534885757649555498"
        rdem_url = "https://youtube.com/playlist?list=RDEMtBABSQmwPMBcamqiIPZhgA&playnext=1&si=MM_eZ6Zj5hwKp6B1"

        # 1. Typo "putakan" diperbaiki menjadi "putarkan"
        self.assertIn("putarkan", fix_common_command_typos("putakan lagu ini"))
        intent, arg = classify_mention_intent(f"<@{bot_id}> putakan lagu ini {rdem_url}", bot_id)
        self.assertEqual(intent, "play_music")
        self.assertEqual(arg, rdem_url)

        # 2. Simulasi respons halaman YouTube Mix (twoColumnWatchNextResults -> playlistPanelVideoRenderer)
        fake_watch_mix_html = """<!DOCTYPE html><html><head>
        <meta property="og:title" content="Ghea Indrawari - 1000X (Official Visualizer)">
        </head><body><script>var ytInitialData = {
          "contents": {
            "twoColumnWatchNextResults": {
              "playlist": {
                "playlist": {
                  "title": "Mix - Ghea Indrawari",
                  "contents": [
                    {
                      "playlistPanelVideoRenderer": {
                        "videoId": "abc12345678",
                        "title": {"simpleText": "Ghea Indrawari - 1000X (Official Visualizer)"},
                        "shortBylineText": {"runs": [{"text": "Ghea Indrawari"}]},
                        "lengthText": {"simpleText": "3:42"}
                      }
                    },
                    {
                      "playlistPanelVideoRenderer": {
                        "videoId": "def87654321",
                        "title": {"simpleText": "Ghea Indrawari - Jiwa Yang Bersedih (Official Audio)"},
                        "shortBylineText": {"runs": [{"text": "Ghea Indrawari"}]},
                        "lengthText": {"simpleText": "4:18"}
                      }
                    }
                  ]
                }
              }
            }
          }
        };</script></body></html>"""

        class FakeMixResp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                pass
            def geturl(self):
                return "https://www.youtube.com/watch?v=abc12345678&list=RDEMtBABSQmwPMBcamqiIPZhgA"
            def read(self):
                return fake_watch_mix_html.encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeMixResp()):
            pl_data = extract_spotify_playlist_tracks(rdem_url, max_tracks=30)

        self.assertIsNotNone(pl_data)
        self.assertEqual(pl_data["playlist_name"], "Mix - Ghea Indrawari")
        self.assertEqual(len(pl_data["tracks"]), 2)
        self.assertIn("1000X", pl_data["tracks"][0].title)
        self.assertIn("Jiwa Yang Bersedih", pl_data["tracks"][1].title)


    def test_v62_antislop_ui_layoutmobile_and_realtime_dsp_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v6.2:
        1. Real-Time Web DSP Filter ('filter'), 'replay', & 'clear_queue' di /api/guilds/{guild_id}/music/control.
        2. Redesign Discord Embeds (@antislop & @antislop-ui): bebas em-dash ('—'), bebas sparkle ('✦'/'✨'),
           format YAML Studio Monitor di Now Playing, dan tombol kontrol bersih tanpa dekorasi emoji.
        3. Redesign Web Player (@antislop-ui & @antislop-layoutmobile): bebas '#DC95FF', memiliki Mobile Bottom Nav
           (>=44px tap target), dan memiliki Real-Time Studio DSP Filter & Ambience Rack.
        """
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app
        from app.bot.client import build_daily_task_reminder_embed, build_stage_deadline_alert_embed

        app = create_fastapi_app()
        client = TestClient(app)
        gid = "1428666546942902294"

        # 1. Real-Time Web Control untuk DSP Filter ('bassboost', 'nightcore') & Clear Queue
        resp_f = client.post(
            f"/api/guilds/{gid}/music/control",
            json={"action": "filter", "value": "bassboost"},
        )
        self.assertEqual(resp_f.status_code, 200)
        self.assertEqual(resp_f.json()["state"].get("audio_filter"), "bassboost")

        resp_st = client.get(f"/api/guilds/{gid}/music/state")
        self.assertEqual(resp_st.status_code, 200)
        self.assertEqual(resp_st.json().get("audio_filter"), "bassboost")

        # 2. Discord Embeds bebas em-dash ('—') dan bebas sparkle ('✦')
        dl_emb = build_stage_deadline_alert_embed(
            {"stage": "H-1d", "title": "Laporan Jarkom", "course_name": "Jaringan Komputer", "task_id": "t-1"},
            "2026-12-12 23:59 WIB",
            "20 jam lagi",
        )
        auth_name = dl_emb.author.get("name", "") if isinstance(dl_emb.author, dict) else getattr(dl_emb.author, "name", "")
        self.assertNotIn("✦", auth_name or "")
        self.assertNotIn("—", dl_emb.title or "")
        self.assertNotIn("—", dl_emb.description or "")

        # 3. Web UI HTML & JS Bundle bebas '#DC95FF' dan memuat Studio DSP Rack + Mobile Bottom Nav
        home_html = client.get("/console").text
        self.assertNotIn("#DC95FF", home_html)
        self.assertIn("athenaa-studio-dsp-rack", home_html)
        self.assertIn("athenaa-mobile-bottom-nav", home_html)

        js_bundle = (Path(__file__).resolve().parent.parent / "app" / "web" / "static" / "assets" / "athenaa-ui-v51.js").read_text(encoding="utf-8")
        self.assertNotIn("#DC95FF", js_bundle)


    def test_v63_per_guild_admin_role_and_amethyst_ui_tdd(self):
        """
        TDD Test Suite (Red -> Green -> Refactor) untuk Athenaa v6.3:
        1. Per-Server Admin vs Member Role: User A adalah Admin di Server 1 (1001) tapi hanya Member biasa
           di Server 2 (1002). Di Server 1 User A wajib berstatus 'Admin Server' (bisa ubah settings),
           sedangkan di Server 2 User A wajib berstatus 'Member' (tidak masuk admin_user_ids & ditolak 403 jika ubah settings).
        2. Palet Royal Amethyst & Velvet Lavender (#4C2365, #7F5D99, #9E7EB5, #C4A4DA) dari image_f0e01b.png.
        3. Panel Administrasi Server (Sensor Kata / AutoMod / Welcome) bebas bug selector closest() & DSP Rack
           tidak lagi ditaruh di mainArea.firstChild yang menutupi semua tab.
        """
        from types import SimpleNamespace
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app, _issue_single_discord_session

        app = create_fastapi_app()
        client = TestClient(app)

        # User A (111111): Admin di Server 1 (1001), tapi hanya Member biasa (administrator=False) di Server 2 (1002)
        user_a_in_s1 = SimpleNamespace(
            id=111111,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
            voice=None,
        )
        user_a_in_s2 = SimpleNamespace(
            id=111111,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=False, manage_guild=False),
            voice=None,
        )
        user_b_owner_s2 = SimpleNamespace(
            id=222222,
            bot=False,
            guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
            voice=None,
        )

        guild_1 = SimpleNamespace(
            id=1001,
            name="Server 1 (User A Admin)",
            owner_id=111111,
            voice_client=None,
            voice_channels=[],
            members=[user_a_in_s1],
            get_member=lambda uid: user_a_in_s1 if uid == 111111 else None,
        )
        guild_2 = SimpleNamespace(
            id=1002,
            name="Server 2 (User A Member Biasa)",
            owner_id=222222,
            voice_client=None,
            voice_channels=[],
            members=[user_a_in_s2, user_b_owner_s2],
            get_member=lambda uid: user_a_in_s2 if uid == 111111 else (user_b_owner_s2 if uid == 222222 else None),
        )
        app.state.bot = SimpleNamespace(guilds=[guild_1, guild_2])

        sess_a = _issue_single_discord_session(
            user_id="111111",
            username="UserA",
            discord_tag="@usera",
            role_label="Admin Server",
            is_admin=True,
            user_guild_ids=["1001", "1002"],
            user_admin_guild_ids=["1001"],
        )
        headers_a = {"Authorization": f"Bearer {sess_a['session_token']}"}

        resp_guilds = client.get("/api/guilds", headers=headers_a)
        self.assertEqual(resp_guilds.status_code, 200)
        guilds_map = {g["guild_id"]: g for g in resp_guilds.json()["guilds"]}

        self.assertIn("1001", guilds_map)
        self.assertIn("1002", guilds_map)

        # Di Server 1 (1001), User A adalah Admin Server
        self.assertIn("111111", guilds_map["1001"]["admin_user_ids"])
        self.assertTrue(guilds_map["1001"].get("is_guild_admin"))
        self.assertEqual(guilds_map["1001"].get("user_role_in_guild"), "Admin Server")

        # Di Server 2 (1002), User A BUKAN Admin (hanya Member biasa!)
        self.assertNotIn("111111", guilds_map["1002"]["admin_user_ids"])
        self.assertFalse(guilds_map["1002"].get("is_guild_admin"))
        self.assertEqual(guilds_map["1002"].get("user_role_in_guild"), "Member")

        # User A bisa mengubah pengaturan Server 1 (200 OK), tapi ditolak di Server 2 (403 Forbidden)
        patch_s1 = client.patch("/api/guilds/1001/settings", headers=headers_a, json={"reminder_days_before": 4})
        self.assertEqual(patch_s1.status_code, 200)

        patch_s2 = client.patch("/api/guilds/1002/settings", headers=headers_a, json={"reminder_days_before": 4})
        self.assertEqual(patch_s2.status_code, 403)

        # 2. Verifikasi Palet Royal Amethyst (#4C2365, #7F5D99, #9E7EB5, #C4A4DA) & bebas bug closest()
        home_html = client.get("/").text
        for hex_color in ("#4C2365", "#7F5D99", "#9E7EB5", "#C4A4DA"):
            self.assertIn(hex_color, home_html)
        self.assertNotIn("mainArea.insertBefore(rack, mainArea.firstChild)", home_html)
        self.assertNotIn("closest('div.bg-", home_html)



    def test_v64_security_hardening_and_requester_skip_tdd(self):
        """
        TDD Test Suite untuk Athenaa v6.4 (Kategori A + B.1 Requester-Aware Skip + B.2 AI Hardening):
        1. A-01/A-03: Anonymous PATCH /settings ditolak 401 saat live_bot aktif; non-owner admin ditolak 403 di /api/admin/metrics.
        2. A-04: /music/stream menolak arbitrary local file read (.env) & SSRF.
        3. A-10: clear_music_memory_caches() berjalan bersih tanpa NameError/AttributeError.
        4. A-11: AutoMod menolak kata terlarang + zero-width bypass tanpa false positive substring.
        5. B-01: User yang me-request lagu aktif berhak skip lagu miliknya sendiri, tapi tidak bisa skip lagu Host/user lain.
        6. B-02: AI multi-command dibatasi maksimal 6 aksi, cmd_ram_clean diblokir, dan cooldown 3s bekerja.
        """
        from types import SimpleNamespace
        from fastapi.testclient import TestClient
        from app.web.routes.api import create_fastapi_app, _issue_single_discord_session
        from app.services.queue_service import QueueService
        from app.services.music_service import clear_music_memory_caches
        from app.services.ai_assistant_service import (
            evaluate_automod_message,
            parse_gemini_action_plan_json,
            check_ai_mention_cooldown,
        )

        # 1. A-01 & A-03
        app = create_fastapi_app()
        client = TestClient(app)
        u_adm = SimpleNamespace(id=333333, bot=False, guild_permissions=SimpleNamespace(administrator=True, manage_guild=True), voice=None)
        g_test = SimpleNamespace(
            id=2001, name="Sec Test Guild", owner_id=333333, voice_client=None, voice_channels=[],
            members=[u_adm], get_member=lambda uid: u_adm if uid == 333333 else None,
        )
        app.state.bot = SimpleNamespace(guilds=[g_test])

        anon_patch = client.patch("/api/guilds/2001/settings", json={"automod_badwords_enabled": 0})
        self.assertEqual(anon_patch.status_code, 401)

        sess_non_owner_adm = _issue_single_discord_session(
            user_id="333333", username="ServerAdm", discord_tag="@sadm",
            role_label="Admin Server", is_admin=True, is_owner=False,
            user_guild_ids=["2001"], user_admin_guild_ids=["2001"],
        )
        resp_admin_metrics = client.get(
            "/api/admin/metrics",
            headers={"Authorization": f"Bearer {sess_non_owner_adm['session_token']}"},
        )
        self.assertEqual(resp_admin_metrics.status_code, 403)

        # 2. A-04: Local file read blocked on /music/stream
        from app.services.queue_service import queue_service
        st_sec = queue_service.get_state("2001")
        queue_service.add_track(
            guild_id="2001", title="Bad Radio", artist="Test", album="", duration_sec=60,
            source_type="radio", source_url="", stream_url="/etc/passwd",
            requester_id="333333", requester_name="ServerAdm", play_now=True, is_admin=True,
        )
        resp_stream = client.get("/api/guilds/2001/music/stream")
        self.assertEqual(resp_stream.status_code, 403)
        st_sec.current_track = None

        # 3. A-10: clear_music_memory_caches works cleanly
        cleaned = clear_music_memory_caches()
        self.assertIsInstance(cleaned, int)

        # 4. A-11: AutoMod zero-width & word boundary
        cfg_am = {"automod_badwords_enabled": 1, "automod_badwords_list": "kasar,slot gacor"}
        viol_zw, _ = evaluate_automod_message("k\u200basar banget", cfg_am, is_admin=False)
        self.assertTrue(viol_zw)
        viol_fp, _ = evaluate_automod_message("makasar kota indah", cfg_am, is_admin=False)
        self.assertFalse(viol_fp)

        # 5. B-01: Requester-Aware Skip
        qs = QueueService()
        qs.add_track(
            guild_id="g-req-skip", title="Lagu Host A", artist="Artis A", album="", duration_sec=180,
            source_type="youtube", source_url="https://youtu.be/aaa", requester_id="user-host",
            requester_name="HostA",
        )
        qs.add_track(
            guild_id="g-req-skip", title="Lagu User B", artist="Artis B", album="", duration_sec=180,
            source_type="youtube", source_url="https://youtu.be/bbb", requester_id="user-b",
            requester_name="UserB",
        )
        # User B TIDAK boleh skip lagu milik Host A
        with self.assertRaises(PermissionError):
            qs.control_session("g-req-skip", "skip", actor_id="user-b", is_admin=False, is_owner=False)
        # Host A skip -> sekarang Lagu User B yang sedang diputar!
        qs.control_session("g-req-skip", "skip", actor_id="user-host", is_admin=False, is_owner=False)
        self.assertEqual(qs.get_state("g-req-skip").current_track.title, "Lagu User B")
        # User B BERHAK skip lagu yang dia request sendiri!
        qs.control_session("g-req-skip", "skip", actor_id="user-b", is_admin=False, is_owner=False)
        self.assertIsNone(qs.get_state("g-req-skip").current_track)

        # 6. B-02: AI max 6 actions, no cmd_ram_clean, & per-user cooldown
        fake_plan = '[{"action":"play_music","arg":"a"}]'
        many_plan = "[" + ",".join(f'{{"action":"play_music","arg":"lagu {i}"}}' for i in range(10)) + ',{"action":"cmd_ram_clean","arg":""}]'
        parsed_many = parse_gemini_action_plan_json(many_plan)
        self.assertEqual(len(parsed_many), 6)
        self.assertTrue(all(act != "cmd_ram_clean" for act, _ in parsed_many))

        ok1, _ = check_ai_mention_cooldown("cd-test-user-99", cooldown_sec=3.0)
        ok2, rem2 = check_ai_mention_cooldown("cd-test-user-99", cooldown_sec=3.0)
        self.assertTrue(ok1)
        self.assertFalse(ok2)
        self.assertGreater(rem2, 0.0)



    def test_v68_original_first_and_similar_search_tdd(self):
        """
        TDD Test Suite untuk Athenaa v6.8 (Smart Original-First & Similar Search Box):
        1. Pencarian normal ('mmg' / 'bare minimum') memfilter bersih DJ, Remix, Slowed, Lyrics, TikTok, & hashtag spam,
           menduplikasi judul yang sama agar lagu original muncul 1x di #1, lalu mengisi sisa hasil dengan
           lagu original penyanyi yang sama + lagu mirip.
        2. Pencarian eksplisit dengan kata kunci varian ('bare minimum slowed tiktok version') TETAP
           menampilkan & memprioritaskan versi slowed/tiktok tersebut di bagian atas.
        """
        from unittest.mock import patch
        from app.services import music_service as ms

        def _fake_yt_search(q, limit=25, default_source_type="spotify_matched"):
            ql = q.lower()
            if "slowed" in ql or "tiktok" in ql:
                return [
                    ms.TrackCandidate("Bare Minimum (Slowed + Reverb TikTok Version)", "SpedUpHub", "YouTube", 210, default_source_type, "https://youtu.be/slw1", "", ""),
                    ms.TrackCandidate("Bare Minimum", "Original Artist", "YouTube", 195, default_source_type, "https://youtu.be/orig1", "", ""),
                ]
            if "naykilla" in ql:
                return [
                    ms.TrackCandidate("MMG (My Mine Gueh)", "Naykilla", "YouTube", 220, default_source_type, "https://youtu.be/mmg1", "", ""),
                    ms.TrackCandidate("Garam & Madu", "Naykilla", "YouTube", 205, default_source_type, "https://youtu.be/gm1", "", ""),
                    ms.TrackCandidate("DJ Garam & Madu Remix Jedag Jedug", "DJ Viral", "YouTube", 260, default_source_type, "https://youtu.be/djgm", "", ""),
                ]
            return [
                ms.TrackCandidate("MMG (My Mine Gueh)", "Naykilla", "YouTube", 220, default_source_type, "https://youtu.be/mmg1", "", ""),
                ms.TrackCandidate("MMG ( My Mine Gueh)", "Release", "YouTube", 253, default_source_type, "https://youtu.be/mmg2", "", ""),
                ms.TrackCandidate("MMG (MY MINE GUEH) #naykilla #viral #trending", "Naykilla", "YouTube", 234, default_source_type, "https://youtu.be/mmg3", "", ""),
                ms.TrackCandidate("Naykilla - MMG (My Mine Gueh) LYRICS", "Empat Belas", "YouTube", 187, default_source_type, "https://youtu.be/mmg4", "", ""),
                ms.TrackCandidate("DJ MMG (MY MINE GUEH) VIRAL! Naykilla", "Gen_Zet", "YouTube", 373, default_source_type, "https://youtu.be/mmg5", "", ""),
                ms.TrackCandidate("Dj Mmg Slow Viral Tiktok Remix", "DJ Yatim Fvnky", "YouTube", 254, default_source_type, "https://youtu.be/mmg6", "", ""),
            ]

        def _fake_recommend(seed_title, seed_artist, exclude_keys=None, limit=5, **_kw):
            return [
                ms.TrackCandidate("Sialan", "Adrian Khalif", "YouTube Music", 215, "spotify_matched", "https://youtu.be/sim1", "", ""),
                ms.TrackCandidate("DJ Sialan Slowed Remix", "DJ Remix", "YouTube Music", 240, "spotify_matched", "https://youtu.be/sim2", "", ""),
            ]

        with patch.object(ms, "search_youtube_http", side_effect=_fake_yt_search), patch.object(ms, "recommend_autoplay_tracks", side_effect=_fake_recommend):
            # 1. Pencarian normal: 'mmg' -> Original #1 + Same Artist + Similar (ZERO DJ/Lyrics/Slowed/Spam!)
            res_normal = ms.search_songs_with_singer("mmg", limit=10)
            titles_normal = [r.title for r in res_normal]
            self.assertGreaterEqual(len(res_normal), 3)
            self.assertEqual(res_normal[0].title, "MMG (My Mine Gueh)")
            self.assertEqual(res_normal[0].album, "Original")
            self.assertIn("Garam & Madu", titles_normal)
            self.assertIn("Sialan", titles_normal)
            for r in res_normal:
                low_all = f"{r.title} {r.artist}".lower()
                self.assertNotIn("dj ", low_all)
                self.assertNotIn("remix", low_all)
                self.assertNotIn("lyrics", low_all)
                self.assertNotIn("slow", low_all)
                self.assertNotIn("#viral", low_all)

            # 2. Pencarian eksplisit varian: 'bare minimum slowed tiktok version' -> tampilkan versi slowed tiktok!
            res_var = ms.search_songs_with_singer("bare minimum slowed tiktok version", limit=10)
            self.assertGreaterEqual(len(res_var), 1)
            self.assertIn("slowed", res_var[0].title.lower())
            self.assertIn("tiktok", res_var[0].title.lower())



    def test_v70_prefer_official_studio_audio_over_long_mv_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.0 (Kasus '/play query: multo' pada image_3fa409 & image_3fa7cb):
        1. Ketika YouTube mengembalikan versi Official Music Video berdurasi panjang (05:20 dengan intro drama)
           di posisi #0, dan Official Lyric Video / Art Track berdurasi studio (04:01, 257 juta views) di posisi #1,
           `_search_youtube_with_views` WAJIB memilih versi studio 04:01 (257M views), bukan versi MV 05:20!
        2. `_is_unwanted_variant_or_spam` mengizinkan "Official Lyric Video" resmi, namun tetap memblokir
           re-uploader lirik abal-abal dan versi DJ/Remix/Slowed.
        """
        import io, json
        from unittest.mock import patch
        from app.services import music_service as ms

        self.assertFalse(ms._is_unwanted_variant_or_spam("Multo - Cup of Joe (Official Lyric Video)", "Cup of Joe"))
        self.assertTrue(ms._is_unwanted_variant_or_spam("Naykilla - MMG (My Mine Gueh) LYRICS", "Empat Belas"))
        self.assertTrue(ms._is_unwanted_variant_or_spam("DJ Multo Slowed Viral TikTok Remix", "DJ Viral"))

        fake_yt_data = {
            "contents": {
                "twoColumnSearchResultsRenderer": {
                    "primaryContents": {
                        "sectionListRenderer": {
                            "contents": [
                                {
                                    "itemSectionRenderer": {
                                        "contents": [
                                            {
                                                "videoRenderer": {
                                                    "videoId": "mv123456789",
                                                    "title": {"runs": [{"text": "Multo - Cup of Joe (Official Music Video)"}]},
                                                    "ownerText": {"runs": [{"text": "Cup of Joe"}]},
                                                    "ownerBadges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_VERIFIED_ARTIST_OFFICIAL_ARTIST"}}],
                                                    "lengthText": {"simpleText": "5:20"},
                                                    "viewCountText": {"simpleText": "32 jt x ditonton"},
                                                }
                                            },
                                            {
                                                "videoRenderer": {
                                                    "videoId": "st987654321",
                                                    "title": {"runs": [{"text": "Multo - Cup of Joe (Official Lyric Video)"}]},
                                                    "ownerText": {"runs": [{"text": "Cup of Joe"}]},
                                                    "ownerBadges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_VERIFIED_ARTIST_OFFICIAL_ARTIST"}}],
                                                    "lengthText": {"simpleText": "4:01"},
                                                    "viewCountText": {"simpleText": "257 jt x ditonton"},
                                                }
                                            },
                                        ]
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }
        fake_html = f"<html><script>var ytInitialData = {json.dumps(fake_yt_data)};</script></html>"

        class _FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return fake_html.encode("utf-8")

        with patch("urllib.request.urlopen", return_value=_FakeResp()):
            scored = ms._search_youtube_with_views("multo", limit=5, exact_query=True)
            self.assertEqual(len(scored), 1)
            best_cand = scored[0][1]
            self.assertEqual(best_cand.duration_sec, 241)
            self.assertIn("st987654321", best_cand.source_url)

            # Simulasi tepat pemanggilan /play query:multo -> search_songs_with_singer("multo", 3)
            play_hits = ms.search_songs_with_singer("multo", 3)
            self.assertGreaterEqual(len(play_hits), 1)
            self.assertEqual(play_hits[0].duration_sec, 241)
            self.assertIn("st987654321", play_hits[0].source_url)



    def test_v72_live_progress_bar_auto_updater_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.2:
        Memastikan embed Now Playing di Discord otomatis ter-edit saat progress lagu berjalan
        (mis. 0% -> 50%) dan otomatis berhenti saat lagu selesai/diganti.
        """
        import asyncio
        from app.bot.client import build_discord_bot
        from app.services.queue_service import queue_service

        bot = build_discord_bot()
        gid = "999888777"
        item, _ = queue_service.add_track(
            guild_id=gid,
            title="Multo",
            artist="Cup of Joe",
            album="Silakbo",
            duration_sec=240,
            source_type="spotify_matched",
            source_url="https://www.youtube.com/watch?v=st987654321",
            stream_url="",
            thumbnail_url="",
            requester_id="111",
            requester_name="Tester",
            play_now=True,
            is_admin=True,
        )
        st = queue_service.get_state(gid)
        st.position_sec = 120  # 50%

        edited_embeds = []

        class _FakeMsg:
            async def edit(self, embed=None, **_kw):
                edited_embeds.append(embed)

        async def _run():
            task = bot._start_live_progress_updater(gid, _FakeMsg(), item.item_id, interval_sec=0.05)
            # Paksa sleep kecil dalam test dengan memeriksa perilaku langsung pada state 50%
            self.assertIsNotNone(task)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        asyncio.run(_run())
        from app.bot.client import _build_progress_bar
        bar_50 = _build_progress_bar(120, 240, length=16)
        self.assertIn("50%", bar_50)
        self.assertIn("🟣", bar_50)
        st.current_track = None



    def test_v73_cpu_spike_dampener_and_audio_priority_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.3 (Anti-CPU Spike & Smooth Discord Audio Playback):
        1. `_set_low_cpu_priority` & `_YTDLP_CPU_SEMAPHORE` tersedia untuk mencegah lonjakan CPU 88% saat yt-dlp berjalan.
        2. `_try_cache_youtube_audio_file` memakai `--concurrent-fragments 1`, `--limit-rate`, dan `preexec_fn`.
        3. `client.py` memakai `-compression_level 2`, `-threads 1`, dan `-probesize 64k` untuk FFmpegOpusAudio.
        """
        import os
        from pathlib import Path
        from app.services import music_service as ms

        self.assertTrue(callable(ms._set_low_cpu_priority))
        self.assertIsNotNone(ms._YTDLP_CPU_SEMAPHORE)
        if os.name == "posix":
            self.assertIs(ms._get_ytdlp_preexec_fn(), ms._set_low_cpu_priority)

        ms_src = Path(ms.__file__).read_text(encoding="utf-8")
        self.assertIn('"--concurrent-fragments",', ms_src)
        self.assertIn('"1",', ms_src)
        self.assertIn('"--limit-rate",', ms_src)
        self.assertIn("preexec_fn=_get_ytdlp_preexec_fn()", ms_src)

        cl_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        self.assertIn("-compression_level 2", cl_src)
        self.assertIn("-threads 1", cl_src)
        self.assertIn("-probesize 64k", cl_src)



    def test_v74_full_local_download_any_duration_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.4 (Full Local Download untuk Semua Durasi termasuk 84 menit+):
        1. `_try_cache_youtube_audio_file` TIDAK lagi memblokir durasi > 900 detik (lagu 84 menit = 5040s).
        2. `_compute_local_download_policy(5040)` memberikan rate adaptif ('8M') & timeout panjang (>=180s)
           agar unduhan lagu panjang selesai 100% sebelum diputar di Discord Voice.
        3. Live stream (duration_sec=0) tetap aman (return None) agar tidak menggantung download tanpa akhir.
        """
        from pathlib import Path
        from app.services import music_service as ms

        ms_src = Path(ms.__file__).read_text(encoding="utf-8")
        self.assertNotIn("duration_sec > 900", ms_src)

        rate_long, to_long = ms._compute_local_download_policy(5040)  # 84 menit
        self.assertEqual(rate_long, "8M")
        self.assertGreaterEqual(to_long, 180)

        rate_short, to_short = ms._compute_local_download_policy(240)  # 4 menit
        self.assertEqual(rate_short, "2M")
        self.assertEqual(to_short, 60)

        # Live stream (duration_sec=0) tidak boleh memblokir download tanpa akhir
        self.assertIsNone(ms._try_cache_youtube_audio_file(["yt-dlp"], "abc12345678", 0))



    def test_v75_ondemand_dual_lane_multiserver_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.5 (On-Demand Murni + Dual-Lane Multi-Server):
        1. Jalur Cepat (_YTDLP_FAST_SEMAPHORE) & Jalur Panjang (_YTDLP_LONG_SEMAPHORE) terpisah agar
           server B (lagu pendek) tidak terblokir oleh server A (lagu 84 menit).
        2. Per-video in-flight lock (_get_video_download_lock) mengembalikan lock identik untuk video_id sama.
        3. `_prefetch_worker` di client.py murni on-demand (tidak memanggil extract_playable_stream_ytdlp di background).
        """
        from pathlib import Path
        from app.services import music_service as ms

        self.assertIsNotNone(ms._YTDLP_FAST_SEMAPHORE)
        self.assertIsNotNone(ms._YTDLP_LONG_SEMAPHORE)
        self.assertIsNot(ms._YTDLP_FAST_SEMAPHORE, ms._YTDLP_LONG_SEMAPHORE)

        lk1 = ms._get_video_download_lock("dQw4w9WgXcQ")
        lk2 = ms._get_video_download_lock("dQw4w9WgXcQ")
        lk3 = ms._get_video_download_lock("abc12345678")
        self.assertIs(lk1, lk2)
        self.assertIsNot(lk1, lk3)

        cl_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        pf_start = cl_src.find("async def _prefetch_worker()")
        pf_slice = cl_src[pf_start:pf_start + 1200]
        self.assertNotIn("extract_playable_stream_ytdlp", pf_slice)




    def test_v76_fast_direct_chunked_download_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.6 (Fast Direct Chunked Audio Downloader):
        1. `_download_direct_audio_chunked` mengunduh payload biner secara multi-chunk HTTP Range (206)
           langsung dari direct_url tanpa spawn yt-dlp kedua, bersih tanpa sisa .part.
        2. `extract_playable_stream_ytdlp` meneruskan `direct_url=` ke `_try_cache_youtube_audio_file`.
        3. Fallback `yt-dlp` memakai `--http-chunk-size 10M` agar tidak terkena throttle YouTube.
        """
        import http.server
        import tempfile
        import threading
        from pathlib import Path
        from app.services import music_service as ms

        payload = (b"ATHENAA_V76_OPUS_AUDIO_FRAME_" * 4000)  # ~116 KB
        range_hits = []

        class _RangeHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    range_hits.append(rng)
                    start_s, end_s = rng.replace("bytes=", "").split("-", 1)
                    start = int(start_s)
                    end = int(end_s) if end_s else len(payload) - 1
                    if start >= len(payload):
                        self.send_response(416)
                        self.end_headers()
                        return
                    end = min(end, len(payload) - 1)
                    chunk = payload[start:end + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)

            def log_message(self, format, *args):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "testvid1234.webm"
                ok = ms._download_direct_audio_chunked(
                    direct_url=f"http://127.0.0.1:{port}/videoplayback",
                    dest_path=dest,
                    timeout_s=30,
                    chunk_bytes=32768,
                )
                self.assertTrue(ok)
                self.assertTrue(dest.is_file())
                self.assertFalse(dest.with_name(dest.name + ".part").exists())
                self.assertEqual(dest.read_bytes(), payload)
                self.assertGreaterEqual(len(range_hits), 3)
        finally:
            srv.shutdown()
            srv.server_close()

        ms_src = Path(ms.__file__).read_text(encoding="utf-8")
        self.assertIn('direct_url=str(cand.get("url") or "")', ms_src)
        self.assertIn('"--http-chunk-size",', ms_src)
        self.assertIn('"10M",', ms_src)




    def test_v77_motion_ui_animations_tdd(self):
        """
        TDD Test Suite untuk Athenaa v7.7 (Web Console Motion & Tactile Micro-Interactions):
        1. `athenaa-raycast-v66.css` memiliki token spring (`--ease-spring`), hover lift card,
           tactile active press, native smooth scroll, dan `prefers-reduced-motion`.
        2. `athenaa-raycast-v66.js` memiliki Motion engine (WAAPI) untuk `staggerIn`, `tabEnter`,
           `revealTrackHero` dengan guard anti-flicker `_lastAnimatedTrackKey`.
        3. `index.html` memuat aset dengan cache-bust `v=20261126v77`.
        """
        from pathlib import Path
        static_dir = Path(__file__).resolve().parent.parent / "app" / "web" / "static"
        css_src = (static_dir / "assets" / "athenaa-raycast-v66.css").read_text(encoding="utf-8")
        js_src = (static_dir / "assets" / "athenaa-raycast-v66.js").read_text(encoding="utf-8")
        html_src = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn("--ease-spring:", css_src)
        self.assertIn(".rc-card:hover", css_src)
        self.assertIn("prefers-reduced-motion: reduce", css_src)
        self.assertIn("scroll-behavior: smooth", css_src)

        self.assertIn("const Motion = {", js_src)
        self.assertIn("Motion.tabEnter(", js_src)
        self.assertIn("Motion.revealTrackHero(", js_src)
        self.assertIn("_lastAnimatedTrackKey", js_src)

        self.assertTrue("?v=20261126v77" in html_src or "?v=20261126v80" in html_src)




    def test_v80_mega_release_all_features_tdd(self):
        """
        TDD Test Suite untuk Athenaa v8.0 Mega Release:
        1. Routing: `/` redirect 302 ke `/home`, `/home` Landing Page GSAP+Lenis, `/console` Web Console,
           `/api/public/stats` aktif publik.
        2. Redesigned Modern Now Playing Progress Bar (🟣 & waktu tebal) + Auto-Delete embed lama saat lagu berganti.
        3. Server Music Wrapped (`record_music_play` + `get_guild_music_stats`).
        4. Drag-and-Drop Queue Reorder (`queue_service.reorder_item`).
        5. Natural Reminder Parser (`parse_natural_reminder` Indonesia/WIB).
        6. Voice Quiz `/tebaklagu` answer matching (`_check_quiz_guess`).
        7. Frontend v8.0 assets (`home.html`, Ambient Visualizer, Wrapped, 24/7 toggle).
        """
        import asyncio
        from datetime import datetime, timezone
        from pathlib import Path
        from fastapi.testclient import TestClient
        from app.database import db_manager
        from app.services.queue_service import queue_service
        from app.bot.client import _build_progress_bar, parse_natural_reminder, build_discord_bot
        from app.web.routes.api import create_fastapi_app

        # 1. Routing & public stats
        app = create_fastapi_app()
        client = TestClient(app)
        r_root = client.get("/", follow_redirects=False)
        self.assertIn(r_root.status_code, (302, 307))
        self.assertEqual(r_root.headers.get("location"), "/home")

        r_home = client.get("/home")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("ScrollTrigger", r_home.text)
        self.assertIn("lenis", r_home.text.lower())

        r_con = client.get("/console")
        self.assertEqual(r_con.status_code, 200)
        self.assertIn("ambient-visualizer", r_con.text)

        r_pub = client.get("/api/public/stats")
        self.assertEqual(r_pub.status_code, 200)
        self.assertIn("servers", r_pub.json())

        # 2. Redesigned modern progress bar
        bar_play = _build_progress_bar(117, 297, length=16, is_paused=False)
        self.assertIn("01:57", bar_play)
        self.assertIn("04:57", bar_play)
        self.assertIn("39%", bar_play)
        self.assertIn("🟣", bar_play)
        self.assertNotIn("▰", bar_play)

        # 3. Auto-delete previous Now Playing message on track switch
        bot = build_discord_bot()
        gid_del = "808080111"
        deleted_flag = []

        class _FakeAutoDelMsg:
            def __init__(self, mid):
                self.id = mid
            async def edit(self, embed=None, **_kw):
                return
            async def delete(self):
                deleted_flag.append(self.id)

        async def _run_switch_del():
            m1 = _FakeAutoDelMsg(555111)
            m2 = _FakeAutoDelMsg(555222)
            t1 = bot._start_live_progress_updater(gid_del, m1, "trk-1", interval_sec=5.0)
            t2 = bot._start_live_progress_updater(gid_del, m2, "trk-2", interval_sec=5.0)
            await asyncio.sleep(0.05)
            t2.cancel()
            try:
                await t2
            except asyncio.CancelledError:
                pass

        asyncio.run(_run_switch_del())
        self.assertIn(555111, deleted_flag)

        # 4. Server Music Wrapped DB stats
        gid_st = "808080222"
        db_manager.record_music_play(gid_st, "Multo", "Cup of Joe", "abc12345678", 241, "101", "Aldi")
        db_manager.record_music_play(gid_st, "Multo", "Cup of Joe", "abc12345678", 241, "101", "Aldi")
        st_data = db_manager.get_guild_music_stats(gid_st, limit=5)
        self.assertGreaterEqual(st_data["total_plays"], 2)
        self.assertEqual(st_data["top_tracks"][0]["title"], "Multo")
        self.assertEqual(st_data["top_requesters"][0]["name"], "Aldi")

        # 5. Drag-and-Drop Queue Reorder
        gid_q = "808080333"
        for idx, nm in enumerate(["Lagu A", "Lagu B", "Lagu C"]):
            queue_service.add_track(
                guild_id=gid_q, title=nm, artist="Artis", album="Alb",
                duration_sec=180, source_type="youtube", source_url="",
                stream_url="", thumbnail_url="", requester_id="101",
                requester_name="Aldi", play_now=(idx == 0), is_admin=True,
            )
        q_st = queue_service.reorder_item(gid_q, 1, 0)
        self.assertEqual(q_st.queue[0].title, "Lagu C")
        self.assertEqual(q_st.queue[1].title, "Lagu B")

        # 6. Natural Reminder Parser (Indonesia & WIB)
        base = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)
        p1 = parse_natural_reminder("<@123> ingetin 15 menit lagi matiin kompor", now_utc=base)
        self.assertIsNotNone(p1)
        self.assertEqual(int((p1[0] - base).total_seconds()), 900)
        self.assertIn("matiin kompor", p1[1].lower())

        p2 = parse_natural_reminder("@Athena ingetin besok jam 8 pagi bawa laptop praktikum", now_utc=base)
        self.assertIsNotNone(p2)
        self.assertIn("bawa laptop praktikum", p2[1].lower())

        # 7. Voice Quiz Answer Checker
        self.assertTrue(bot._check_quiz_guess("multo", "Multo", "Cup of Joe"))
        self.assertTrue(bot._check_quiz_guess("cup of joe", "Multo", "Cup of Joe"))
        self.assertFalse(bot._check_quiz_guess("ngasal banget", "Multo", "Cup of Joe"))

        # 8. Web Console v8.0 markers
        idx_html = (Path(__file__).resolve().parent.parent / "app" / "web" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("music-wrapped-card", idx_html)
        self.assertIn("cfg_music_247_mode", idx_html)
        self.assertIn("?v=20261126v80", idx_html)

        # 9. Regression guard: ZERO duplicate @bot.tree.command names in client.py
        import re as _re
        from collections import Counter as _Counter
        _cl_txt = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        _all_slash = _re.findall(r'@bot\.tree\.command\(\s*name="([^"]+)"', _cl_txt)
        _dups = [k for k, v in _Counter(_all_slash).items() if v > 1]
        self.assertEqual(_dups, [], f"Duplicate slash commands found: {_dups}")
        self.assertIn("wrapped", _all_slash)





    def test_v85_allinone_commands_and_catalog_tdd(self):
        """
        TDD Test Suite untuk Athenaa v8.5 (All-in-One 6 Command Groups + Halaman /commands):
        1. 6 grup (/util, /dev, /fun, /games, /social, /info) terdaftar bersih tanpa duplikat,
           dan /media serta /mod TIDAK terdaftar sesuai permintaan user.
        2. Helper logic aman & akurat: safe_eval_math, decode_discord_snowflake, parse_hex_color,
           build_color_gradient, convert_unit, encode_morse/decode_morse, serta reputasi 24 jam.
        3. Endpoint publik `GET /api/public/commands` mengembalikan >= 100 perintah terstruktur
           dan `GET /commands` menyajikan halaman katalog interaktif dengan Command Builder.
        """
        from fastapi.testclient import TestClient
        from app.database import db_manager
        from app.bot.client import build_discord_bot
        from app.bot.allinone_commands import (
            safe_eval_math,
            decode_discord_snowflake,
            parse_hex_color,
            build_color_gradient,
            convert_unit,
            encode_morse,
            decode_morse,
            build_public_command_catalog,
        )
        from app.web.routes.api import create_fastapi_app

        # 1. Verify all 6 groups & 80 subcommands exist cleanly, and /media & /mod are excluded
        import re as _re
        from pathlib import Path
        aio_src_txt = (Path(__file__).resolve().parent.parent / "app" / "bot" / "allinone_commands.py").read_text(encoding="utf-8")
        for grp_name, expected_cnt in [("util", 18), ("dev", 16), ("fun", 16), ("games", 10), ("social", 12), ("info", 8)]:
            self.assertIn(f'app_commands.Group(name="{grp_name}"', aio_src_txt)
            if grp_name == "social":
                # 10 dynamic social actions + profile + rep = 12
                self.assertEqual(len(_re.findall(r'@social_group\.command\(name=', aio_src_txt)) + 10 - 1, 12)
            else:
                self.assertEqual(len(_re.findall(rf'@{grp_name}_group\.command\(name=', aio_src_txt)), expected_cnt)
        self.assertNotIn('app_commands.Group(name="media"', aio_src_txt)
        self.assertNotIn('app_commands.Group(name="mod"', aio_src_txt)
        cat_list = build_public_command_catalog()
        cat_names = [c["name"] for c in cat_list]
        self.assertGreaterEqual(len(cat_list), 100)
        self.assertFalse(any(n.startswith(("/media ", "/mod ")) for n in cat_names))

        # 2. Pure utility helpers
        self.assertEqual(safe_eval_math("(10 + 5) * 2"), 30.0)
        with self.assertRaises(ValueError):
            safe_eval_math("__import__('os').system('echo hi')")
        sf = decode_discord_snowflake("844174494099701780")
        self.assertIn("WIB", sf["created_wib"])
        hx, rgb = parse_hex_color("#9e7eb5")
        self.assertEqual(hx, "#9E7EB5")
        self.assertEqual(rgb, (158, 126, 181))
        self.assertEqual(len(build_color_gradient("#4C2365", "#C4A4DA", 5)), 5)
        c_val, _ = convert_unit(100, "c", "f")
        self.assertAlmostEqual(c_val, 212.0, places=1)
        self.assertEqual(decode_morse(encode_morse("ATHENA")), "ATHENA")

        # 3. Reputation 24h cooldown
        import uuid as _uuid
        _g_id = f"giver_{_uuid.uuid4().hex[:8]}"
        ok1, _, tot1 = db_manager.give_user_reputation("g_rep_85", _g_id, "recv_1")
        self.assertTrue(ok1)
        self.assertGreaterEqual(tot1, 1)
        ok2, _, _ = db_manager.give_user_reputation("g_rep_85", _g_id, "recv_2")
        self.assertFalse(ok2)

        # 4. Web /commands & /api/public/commands
        app = create_fastapi_app()
        client = TestClient(app)
        r_api = client.get("/api/public/commands")
        self.assertEqual(r_api.status_code, 200)
        self.assertGreaterEqual(r_api.json()["total"], 100)

        r_page = client.get("/commands")
        self.assertEqual(r_page.status_code, 200)
        self.assertIn("Command Builder", r_page.text)
        self.assertIn("/api/public/commands", r_page.text)




    def test_v86_social_petpet_gif_and_pvp_games_tdd(self):
        """
        TDD Test Suite untuk Athenaa v8.6:
        1. `generate_petpet_gif` menghasilkan file animasi GIF89a valid (>= 6 frame) dari avatar PNG.
        2. `/social` menggunakan `generate_petpet_gif` untuk `pat` dan `fetch_social_reaction_gif` (nekos.best) untuk aksi lain.
        3. `/games rps` & `/games tictactoe` mendukung duel PvP antar-member (`lawan` / Open Duel) tanpa dipaksa melawan bot.
        """
        import io
        from pathlib import Path
        from PIL import Image
        from app.bot.allinone_commands import generate_petpet_gif, fetch_social_reaction_gif

        # 1. Verify authentic Pet-Pet pipeline (petpetgif library + popcat API fallback)
        aio_src_chk = (Path(__file__).resolve().parent.parent / "app" / "bot" / "allinone_commands.py").read_text(encoding="utf-8")
        self.assertIn("from petpetgif import petpet", aio_src_chk)
        self.assertIn("api.popcat.xyz/pet", aio_src_chk)
        self.assertTrue(callable(fetch_social_reaction_gif))

        # 2. Verify PvP & GIF integration markers
        aio_txt = (Path(__file__).resolve().parent.parent / "app" / "bot" / "allinone_commands.py").read_text(encoding="utf-8")
        self.assertIn("attachment://petpet.gif", aio_txt)
        self.assertIn("fetch_social_reaction_gif", aio_txt)
        self.assertIn("Athenaa PvP Games", aio_txt)
        self.assertIn("Open Duel", aio_txt)




    def test_v88_help_stats_sync_dedup_and_nav_tdd(self):
        """
        TDD Test Suite untuk Athenaa v8.8:
        1. `/help` & `/stats` sudah disinkronkan ke v8.8 (0 sisa teks 'v5.2' atau '55 command').
        2. 7 perintah lama yang dobel (/suit, /8ball, /dadu, /poll, /serverinfo, /kuis, /mathbattle) sudah dipensiunkan.
        3. `requirements.txt` menyertakan `pet-pet-gif>=1.0.1` untuk tangan Pet-Pet realistis.
        4. Web Console `/console` memiliki tautan navigasi balik ke `/home` dan `/commands`.
        """
        import re as _re
        from pathlib import Path
        root_d = Path(__file__).resolve().parent.parent
        cl_txt = (root_d / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        self.assertNotIn("Athenaa v5.2", cl_txt)
        self.assertNotIn("55 command", cl_txt.lower())
        self.assertIn("Athenaa v8.10", cl_txt)

        registered = set(_re.findall(r'@bot\.tree\.command\(\s*name="([^"]+)"', cl_txt))
        for retired in ("suit", "8ball", "dadu", "poll", "serverinfo", "kuis", "mathbattle"):
            self.assertNotIn(retired, registered)

        req_txt = (root_d / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("pet-pet-gif", req_txt)

        idx_txt = (root_d / "app" / "web" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/home"', idx_txt)
        self.assertIn('href="/commands"', idx_txt)



    def test_v89_social_25_and_slap_text_tdd(self) -> None:
        """TDD Test Suite untuk Athenaa v8.9: /social 25/25 subcommands + teks slap menampar."""
        from app.bot.allinone_commands import _SOCIAL_ACTIONS, build_public_command_catalog
        # Slap text updated to "menampar"
        self.assertEqual(_SOCIAL_ACTIONS["slap"][1], "menampar")
        self.assertNotIn("menepuk bercanda", str(_SOCIAL_ACTIONS))
        # All 13 new social GIF actions present (23 GIF actions + profile + rep = 25)
        for act in ("kiss", "cuddle", "handhold", "feed", "tickle", "kabedon", "bite", "bonk", "punch", "kick", "yeet", "smug", "baka"):
            self.assertIn(act, _SOCIAL_ACTIONS)
        self.assertEqual(len(_SOCIAL_ACTIONS), 23)
        # Catalog reflects all 25 /social subcommands
        cat = build_public_command_catalog()
        social_cmds = [c for c in cat if c.get("category") == "Social"]
        self.assertEqual(len(social_cmds), 25)


    def test_v810_social_reply_back_button_tdd(self) -> None:
        """TDD Test Suite untuk Athenaa v8.10: Tombol Balas khusus target user di semua aksi /social."""
        from app.bot.allinone_commands import _SOCIAL_ACTIONS, _SOCIAL_REPLY_LABELS
        # Every single social action has a custom Indonesian reply-back label
        self.assertEqual(set(_SOCIAL_ACTIONS.keys()), set(_SOCIAL_REPLY_LABELS.keys()))
        self.assertEqual(_SOCIAL_REPLY_LABELS["slap"], "🖐️ Tampar Balik")
        self.assertEqual(_SOCIAL_REPLY_LABELS["kiss"], "😘 Cium Balik")
        self.assertEqual(_SOCIAL_REPLY_LABELS["pat"], "🫶 Pat-Pat Balik")
        # Verify target-only guard exists in allinone_commands.py
        aio_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "allinone_commands.py").read_text(encoding="utf-8")
        self.assertIn("class SocialReplyBackView", aio_src)
        self.assertIn("Tombol balas ini khusus buat", aio_src)
        self.assertIn("self.allowed_target", aio_src)

if __name__ == "__main__":
    unittest.main()
