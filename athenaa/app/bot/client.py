"""
Implementasi Bot Discord Athenaa menggunakan discord.py (app_commands / Slash Commands).
Fitur Utama:
- Modern Rich Embeds (UI Embed Discord modern dengan progress bar visual, badge sumber, & warna dinamis).
- Eksekusi audio nyata di Voice Channel menggunakan FFmpegOpusAudio + yt-dlp (YouTube, Spotify, & Radio).
- Host Lock System & Otomatisasi Transfer Host saat Session Host keluar dari Voice Channel.
- Sistem Pengingat Tugas & Waskita (/tugas, /tugas_list, /tugas_add, /tugas_done, /tugas_hapus, /sync_waskita)
  beserta pengiriman file modul lampiran (.pdf/.doc/.docx) langsung ke Discord.
- Sistem Leveling & Leaderboard (Tanpa kata RPG) dari aktivitas:
  1. Chat di Server Discord
  2. Join Voice Channel (+20 EXP)
  3. Speak / Unmuted di Voice Channel (+15 EXP)
  4. Listening di Voice Channel (+10 EXP)
  5. Streaming / Share Screen / Cam di Voice Channel (+25 EXP)
  6. Minigames & Produktivitas Mahasiswa (+15 s/d +30 EXP)
- Addon Utilitas Mahasiswa (/pomodoro, /ipk, /kelompok, /sync_moodle) & Minigames Interaktif (/kuis, /mathbattle, /suit, /8ball, /dadu).
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
import os
import json
import logging
import random
import re
import shutil
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

try:
    import discord
    from discord import app_commands
    from discord.ext import commands
    DISCORD_PY_AVAILABLE = True
except ImportError:
    DISCORD_PY_AVAILABLE = False

    class _DummyDecorator:
        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            def _wrap(fn: Any) -> Any:
                return fn
            return _wrap

    class _DummyTree:
        def __init__(self) -> None:
            self._cmds: List[Any] = []

        def command(self, *args: Any, **kwargs: Any) -> Any:
            cname = kwargs.get("name", "")
            def _wrap(fn: Any) -> Any:
                fn.name = cname or getattr(fn, "__name__", "")
                fn.callback = fn
                fn.autocomplete = lambda *_a, **_kw: (lambda f: f)
                self._cmds.append(fn)
                return fn
            return _wrap

        def get_commands(self) -> List[Any]:
            return list(self._cmds)

        def clear_commands(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def sync(self, *args: Any, **kwargs: Any) -> list[Any]:
            return []

    class _DummyBotBase:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.tree = _DummyTree()
            self.guilds: list[Any] = []
            self.voice_clients: list[Any] = []
            self.user = None

        def get_guild(self, _gid: int) -> Any:
            return None

        def get_channel(self, _cid: int) -> Any:
            return None

        def is_closed(self) -> bool:
            return False

    class _DummyUI:
        class View:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            def add_item(self, *args: Any, **kwargs: Any) -> None:
                pass

        class Button:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

        class Select:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.values: List[str] = []
                self.view: Any = None

        @staticmethod
        def button(*args: Any, **kwargs: Any) -> Any:
            def _wrap(fn: Any) -> Any:
                return fn
            return _wrap

    class _DummyEmbed:
        def __init__(self, **kw: Any) -> None:
            self.title = kw.get("title", "")
            self.description = kw.get("description", "")
            self.color = kw.get("color", 0)
            self.fields: List[Any] = []

        def set_author(self, **kw: Any) -> None:
            self.author = kw

        def set_thumbnail(self, **kw: Any) -> None:
            self.thumbnail = kw

        def set_footer(self, **kw: Any) -> None:
            self.footer = kw

        def add_field(self, **kw: Any) -> None:
            self.fields.append(type("EmbedField", (), kw)())

    class _DummyDiscord:
        Intents = type("Intents", (), {"default": staticmethod(lambda: type("I", (), {})())})
        Embed = _DummyEmbed
        Color = staticmethod(lambda c=0: c)
        ButtonStyle = type("ButtonStyle", (), {"primary": 1, "secondary": 2, "success": 3, "danger": 4, "link": 5})
        SelectOption = staticmethod(lambda **kw: kw)

        Interaction = Any
        Member = Any
        VoiceState = Any
        Message = Any
        Attachment = Any
        File = Any
        Object = staticmethod(lambda id=0: id)
        Activity = staticmethod(lambda **kw: kw)
        ActivityType = type("ActivityType", (), {"listening": 2})
        FFmpegOpusAudio = Any
        PCMVolumeTransformer = Any
        FFmpegPCMAudio = Any
        ui = _DummyUI

    class _DummyAppCommands:
        command = _DummyDecorator()
        describe = _DummyDecorator()
        choices = _DummyDecorator()
        Choice = staticmethod(lambda name="", value="": (name, value))

    class _DummyCommands:
        Bot = _DummyBotBase

    discord = _DummyDiscord()  # type: ignore
    app_commands = _DummyAppCommands()  # type: ignore
    commands = _DummyCommands()  # type: ignore

from app.config import settings
from app.database import db_manager
from app.models.schema import QueueItemModel
from app.security.validators import check_host_lock_permission, sanitize_and_validate_attachment
from app.services.academy_service import AcademyService
from app.services.ai_assistant_service import (
    CALM_GIRL_GREETINGS,
    clear_channel_chat_memory,
    answer_mention_question_with_search,
    classify_mention_intent,
    extract_mention_actions,
    is_title_only_song_query,
    plan_actions_with_gemini_if_needed,
    resolve_pending_channel_state,
    save_pending_channel_state,
    evaluate_automod_message,
    get_last_requested_song_in_channel,
    save_channel_chat_turn,
    gemini_rotator,
    should_respond_to_message,
)
from app.services.backup_service import BackupService
from app.services.leveling_service import LevelingService
from app.services.lyrics_service import LyricsService, lyrics_service as default_lyrics_service
from app.services.music_service import (
    DEFAULT_STREAM_USER_AGENT,
    TrackCandidate,
    classify_music_input,
    clear_music_memory_caches,
    extract_playable_stream_ytdlp,
    extract_spotify_playlist_tracks,
    get_verified_radios,
    invalidate_stream_cache,
    recommend_autoplay_tracks,
    resolve_direct_youtube_video_link,
    resolve_spotify_link,
    search_songs_with_singer,
)
from app.services.queue_service import GuildQueueService, queue_service as default_queue_service

logger = logging.getLogger("athenaa.bot")


SLASH_COMMAND_SPECIFICATIONS: List[Dict[str, str]] = [
    {"name": "/help", "params": "[kategori]", "category": "Utilitas", "description": "Panduan interaktif All-in-One & fitur Athenaa dengan menu kategori dropdown"},
    {"name": "/filter", "params": "preset", "category": "Musik", "description": "Efek DSP Studio Audio real-time (normal, bassboost, nightcore, vaporwave, 8d, lofi, karaoke, treble)"},
    {"name": "/seek", "params": "waktu", "category": "Musik", "description": "Lompat ke menit/detik tertentu pada lagu yang sedang diputar"},
    {"name": "/replay", "params": "", "category": "Musik", "description": "Putar ulang lagu aktif dari detik 00:00"},
    {"name": "/previous", "params": "", "category": "Musik", "description": "Putar kembali lagu sebelumnya dari riwayat server"},
    {"name": "/skipto", "params": "posisi", "category": "Musik", "description": "Lompat langsung ke nomor urut lagu tertentu di antrean"},
    {"name": "/move", "params": "dari ke", "category": "Musik", "description": "Pindahkan posisi urutan lagu di dalam antrean"},
    {"name": "/clear", "params": "", "category": "Musik", "description": "Bersihkan seluruh daftar antrean tanpa menghentikan lagu aktif"},
    {"name": "/history", "params": "", "category": "Musik", "description": "Tampilkan 10 riwayat lagu terakhir beserta penanda AI Autoplay"},
    {"name": "/grab", "params": "", "category": "Musik", "description": "Simpan & kirim kartu lagu aktif beserta link ke DM Discord kamu"},
    {"name": "/sleeptimer", "params": "menit", "category": "Musik", "description": "Pasang timer tidur otomatis untuk menghentikan musik & keluar voice"},
    {"name": "/ambience", "params": "tema", "category": "Musik", "description": "Putar suara fokus belajar/coding/hujan (rain, cafe, lofi, night_coding, piano)"},
    {"name": "/tugas_preview", "params": "", "category": "Akademik", "description": "Tampilkan preview langsung Redesign Embed Pengingat Tugas Harian & Alert Tenggat"},
    {"name": "/target_ipk", "params": "ipk_sekarang sks_ditempuh target_ipk sisa_sks", "category": "Akademik", "description": "Hitung rata-rata IP semester yang wajib dicapai untuk meraih Target IPK"},
    {"name": "/flashcard", "params": "[topik]", "category": "Akademik", "description": "Kartu belajar kilat Jaringan, Keamanan OpenPGP, Elektronika RL, & Coding (+25 EXP)"},
    {"name": "/remindme", "params": "waktu pesan", "category": "Utilitas", "description": "Pasang pengingat personal cepat (contoh: 15m Kumpul laporan)"},
    {"name": "/ram_clean", "params": "", "category": "Utilitas", "description": "Bersihkan cache sementara & optimalkan penggunaan RAM kontainer sekarang"},
    {"name": "/stats", "params": "", "category": "Utilitas", "description": "Panel diagnostik real-time Bot, RAM Kontainer, Latency Gateway, & DAVE E2EE"},
    {"name": "/play", "params": "query", "category": "Musik", "description": "Putar lagu dari judul/penyanyi, URL YouTube, Spotify Track/Playlist, atau Radio"},
    {"name": "/search", "params": "query", "category": "Musik", "description": "Cari lagu dan tampilkan daftar pilihan beserta nama penyanyi"},
    {"name": "/queue", "params": "[page]", "category": "Musik", "description": "Tampilkan daftar antrean lagu aktif dengan progress bar modern"},
    {"name": "/remove", "params": "posisi", "category": "Musik", "description": "Hapus lagu tertentu dari daftar antrean berdasarkan nomor urut"},
    {"name": "/nowplaying", "params": "", "category": "Musik", "description": "Tampilkan panel lagu yang sedang diputar beserta tombol kontrol interaktif"},
    {"name": "/skip", "params": "", "category": "Musik", "description": "Lewati lagu saat ini di Voice Channel"},
    {"name": "/stop", "params": "", "category": "Musik", "description": "Hentikan pemutaran dan bersihkan antrean"},
    {"name": "/pause", "params": "", "category": "Musik", "description": "Jeda pemutaran lagu aktif"},
    {"name": "/resume", "params": "", "category": "Musik", "description": "Lanjutkan pemutaran lagu yang dijeda"},
    {"name": "/shuffle", "params": "", "category": "Musik", "description": "Acak urutan antrean musik"},
    {"name": "/volume", "params": "persen (1-100)", "category": "Musik", "description": "Atur volume suara bot antara 1% hingga 100%"},
    {"name": "/loop", "params": "mode (off|one|queue)", "category": "Musik", "description": "Atur mode pengulangan lagu atau antrean"},
    {"name": "/autoplay", "params": "aktif (true|false)", "category": "Musik", "description": "Aktifkan/nonaktifkan pencarian lagu lanjutan otomatis saat antrean habis"},
    {"name": "/247", "params": "aktif (true|false)", "category": "Musik", "description": "Pertahankan koneksi bot di voice channel selama 24/7"},
    {"name": "/lyrics", "params": "[judul]", "category": "Musik", "description": "Tampilkan lirik tersinkronisasi atau teks dari LRCLIB"},
    {"name": "/leave", "params": "", "category": "Musik", "description": "Putuskan koneksi voice channel"},
    {"name": "/tugas", "params": "", "category": "Akademik", "description": "Lihat daftar tugas kuliah aktif beserta countdown deadline WIB & file modul"},
    {"name": "/tugas_list", "params": "", "category": "Akademik", "description": "Lihat daftar tugas kuliah aktif beserta countdown deadline WIB & file modul"},
    {"name": "/tugas_add", "params": "mata_kuliah judul deadline_iso [file_modul]", "category": "Akademik", "description": "Tambahkan tugas akademik baru secara manual beserta lampiran modul"},
    {"name": "/tugas_done", "params": "task_id", "category": "Akademik", "description": "Tandai tugas selesai dan hentikan reminder berikutnya"},
    {"name": "/tugas_hapus", "params": "task_id", "category": "Akademik", "description": "Hapus tugas dari database berdasarkan ID Tugas"},
    {"name": "/sync_waskita", "params": "[ical_url]", "category": "Akademik", "description": "Sinkronkan tugas Waskita/Moodle yang dapat di-turn in (Auto-Sync tiap 1 jam)"},
    {"name": "/pomodoro", "params": "[fokus_menit] [istirahat_menit] [topik]", "category": "Mahasiswa", "description": "Mulai timer fokus belajar Pomodoro interaktif di Discord (+30 EXP)"},
    {"name": "/ipk", "params": "sks_nilai", "category": "Mahasiswa", "description": "Hitung simulasi IP/IPK semester dari format SKS:Nilai (mis. 3:A, 4:AB, 3:B+)"},
    {"name": "/kelompok", "params": "jumlah_kelompok [daftar_nama]", "category": "Mahasiswa", "description": "Acak pembagian kelompok tugas dari daftar nama atau anggota Voice Channel"},
    {"name": "/level", "params": "[member]", "category": "Leaderboard & AFK", "description": "Lihat kartu profil Level, progres EXP, dan sumber EXP (Chat & Voice)"},
    {"name": "/leaderboard", "params": "", "category": "Leaderboard & AFK", "description": "Tampilkan Top 15 Leaderboard Server (Chat, Join Voice, Speak, Listen, Stream)"},
    {"name": "/afk", "params": "[alasan]", "category": "Leaderboard & AFK", "description": "Pasang status AFK dengan alasan opsional"},
    {"name": "/invite", "params": "", "category": "Utilitas", "description": "Tampilkan tautan resmi untuk mengundang Athenaa Bot ke server Discord lain"},
    {"name": "/util", "params": "<subcommand>", "category": "All-in-One", "description": "18 Utilitas (avatar, serverinfo, userinfo, calc, translate, qr, reminder, dll)"},
    {"name": "/dev", "params": "<subcommand>", "category": "All-in-One", "description": "16 Developer Tools (github, npm, pypi, dns, json, regex, jwt, hash, cron, dll)"},
    {"name": "/fun", "params": "<subcommand>", "category": "All-in-One", "description": "16 Hiburan (8ball, dadu, poll, meme, joke, quote, ship, wyr, truth, dare, dll)"},
    {"name": "/games", "params": "<subcommand>", "category": "All-in-One", "description": "10 Minigames PvP & Multiplayer (rps, tictactoe, blackjack, trivia, typing, memory, dll)"},
    {"name": "/social", "params": "<subcommand>", "category": "All-in-One", "description": "25 Social & Reaksi GIF (pat Pet-Pet asli, kiss, slap, cuddle, bonk, punch, yeet, rep, dll)"},
    {"name": "/info", "params": "<subcommand>", "category": "All-in-One", "description": "8 Referensi Cepat (wiki, weather, crypto, currency, country, anime, movie, book)"},
]


TRIVIA_QUESTIONS: List[Dict[str, Any]] = [
    {
        "category": "Jaringan Komputer",
        "question": "Protokol transport layer manakah yang menggunakan mekanisme Three-Way Handshake (SYN, SYN-ACK, ACK)?",
        "options": ["A. UDP", "B. TCP", "C. ICMP", "D. ARP"],
        "correct_index": 1,
        "explanation": "TCP (Transmission Control Protocol) bersifat connection-oriented dan memulai sesi melalui 3-way handshake.",
    },
    {
        "category": "Struktur Data & Algoritma",
        "question": "Berapakah kompleksitas waktu rata-rata (average case) dari algoritma pencarian Binary Search pada array terurut?",
        "options": ["A. O(1)", "B. O(n)", "C. O(log n)", "D. O(n log n)"],
        "correct_index": 2,
        "explanation": "Binary Search membagi ruang pencarian menjadi dua pada setiap langkah sehingga memiliki kompleksitas O(log n).",
    },
    {
        "category": "Basis Data",
        "question": "Bentuk normal manakah yang mengharuskan setiap determinan merupakan candidate key?",
        "options": ["A. 1NF", "B. 2NF", "C. BCNF (Boyce-Codd Normal Form)", "D. Unnormalized"],
        "correct_index": 2,
        "explanation": "Pada BCNF, untuk setiap ketergantungan fungsional X -> Y yang non-trivial, X wajib merupakan superkey/candidate key.",
    },
    {
        "category": "Sistem Operasi",
        "question": "Kondisi di mana dua atau lebih proses saling menunggu sumber daya tanpa batas waktu disebut?",
        "options": ["A. Paging", "B. Deadlock", "C. Context Switch", "D. Thrashing"],
        "correct_index": 1,
        "explanation": "Deadlock terjadi ketika 4 syarat Coffman terpenuhi: Mutual Exclusion, Hold & Wait, No Preemption, dan Circular Wait.",
    },
    {
        "category": "Keamanan Siber",
        "question": "Serangan yang memaksa server aplikasi melakukan request HTTP ke jaringan internal/localhost (127.0.0.1) disebut?",
        "options": ["A. XSS", "B. CSRF", "C. SSRF (Server-Side Request Forgery)", "D. SQL Injection"],
        "correct_index": 2,
        "explanation": "SSRF mengeksploitasi server agar mengakses resource internal; dicegah dengan memblokir IP loopback & private.",
    },
    {
        "category": "Pengetahuan Umum & Sains",
        "question": "Satuan frekuensi suara yang mengukur jumlah siklus gelombang audio per detik adalah?",
        "options": ["A. Desibel (dB)", "B. Hertz (Hz)", "C. Watt (W)", "D. Ohm (Ω)"],
        "correct_index": 1,
        "explanation": "Hertz (Hz) adalah satuan SI untuk frekuensi (1 Hz = 1 siklus per detik).",
    },
]


def _format_mmss(seconds: int) -> str:
    sec = max(0, int(seconds))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _build_progress_bar(current: int, total: int, length: int = 16, is_paused: bool = False) -> str:
    """Progress bar modern & lebar (v8.0) dengan knob penunjuk posisi, waktu tebal, dan persentase jelas."""
    total_safe = max(1, int(total))
    curr_safe = max(0, min(int(current), total_safe))
    ratio = curr_safe / total_safe
    knob_idx = min(length - 1, max(0, int(round(ratio * (length - 1)))))
    elapsed_seg = "━" * knob_idx
    remain_seg = "─" * max(0, (length - 1) - knob_idx)
    pct = int(round(ratio * 100))
    icon = "⏸️" if is_paused else "▶️"
    return (
        f"### {icon}  `{_format_mmss(curr_safe)}`  "
        f"{elapsed_seg}🟣{remain_seg}  "
        f"`{_format_mmss(total_safe)}`  •  **{pct}%**"
    )

def parse_natural_reminder(text: str, now_utc: Optional[datetime] = None) -> Optional[Tuple[datetime, str]]:
    """
    Parser pengingat bahasa natural Indonesia & Inggris (WIB / UTC+7 aware) untuk `@Athena ingetin ...` (v8.0).
    """
    raw = (text or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if not any(kw in low for kw in ("ingetin", "ingatkan", "ingatin", "remind", "pengingat")):
        return None

    base_utc = now_utc or datetime.now(timezone.utc)
    wib_tz = timezone(timedelta(hours=7))
    now_wib = base_utc.astimezone(wib_tz)

    cleaned = re.sub(r"<@!?\d+>", "", raw).strip()
    cleaned = re.sub(
        r"^(?:tolong\s+)?(?:dong\s+)?(?:ingetin|ingatkan|ingatin|remind\s+me|remind|pengingat)(?:\s+(?:aku|gue|gw|saya|kita|kami))?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()

    m_rel = re.search(
        r"\b(\d{1,3})\s*(detik|dtk|sec|second|seconds|menit|mnt|min|minute|minutes|jam|hour|hours|hari|day|days)\s*(?:lagi|kemudian|dari\s+sekarang)?\b",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_rel:
        val = max(1, int(m_rel.group(1)))
        unit = m_rel.group(2).lower()
        if unit.startswith(("detik", "dtk", "sec")):
            delta = timedelta(seconds=min(val, 86400))
        elif unit.startswith(("menit", "mnt", "min")):
            delta = timedelta(minutes=min(val, 10080))
        elif unit.startswith(("jam", "hour")):
            delta = timedelta(hours=min(val, 720))
        else:
            delta = timedelta(days=min(val, 60))
        target_utc = base_utc + delta
        msg_body = (cleaned[: m_rel.start()] + " " + cleaned[m_rel.end() :]).strip(" ,:-.")
        msg_body = re.sub(r"^(?:untuk|buat|tentang|soal|kalau|kalo|bahwa|to|about)\s+", "", msg_body, flags=re.IGNORECASE).strip()
        return target_utc, (msg_body or "Pengingat dari Athenaa")

    m_abs = re.search(
        r"\b(?:(besok|lusa|hari\s+ini|nanti)\s+)?(?:jam|pukul|at)\s*(\d{1,2})(?:[:.](\d{2}))?\s*(pagi|siang|sore|malam|am|pm)?\b",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_abs:
        day_kw = (m_abs.group(1) or "").lower().strip()
        hr = int(m_abs.group(2))
        mn = int(m_abs.group(3) or 0)
        mer = (m_abs.group(4) or "").lower().strip()

        if mer in ("siang", "sore", "malam", "pm") and 1 <= hr <= 11:
            if mer == "siang" and hr < 11:
                hr += 12
            elif mer in ("sore", "malam", "pm"):
                hr += 12
        elif mer == "am" and hr == 12:
            hr = 0
        hr = max(0, min(23, hr))
        mn = max(0, min(59, mn))

        target_wib = now_wib.replace(hour=hr, minute=mn, second=0, microsecond=0)
        if day_kw == "besok":
            target_wib = target_wib + timedelta(days=1)
        elif day_kw == "lusa":
            target_wib = target_wib + timedelta(days=2)
        elif target_wib <= now_wib:
            target_wib = target_wib + timedelta(days=1)

        target_utc = target_wib.astimezone(timezone.utc)
        msg_body = (cleaned[: m_abs.start()] + " " + cleaned[m_abs.end() :]).strip(" ,:-.")
        msg_body = re.sub(r"^(?:untuk|buat|tentang|soal|kalau|kalo|bahwa|to|about)\s+", "", msg_body, flags=re.IGNORECASE).strip()
        return target_utc, (msg_body or "Pengingat dari Athenaa")

    return None



def _source_badge(source_type: str) -> str:
    st = (source_type or "").lower()
    if "radio" in st:
        return "📻 Live Radio Stream"
    if st == "youtube":
        return "🔴 YouTube Music Direct"
    return "🔴 YouTube Music"


def _format_wib_deadline_and_countdown(deadline_iso: str, now_ref: Optional[datetime] = None) -> tuple[str, str]:
    """
    Mengonversi string ISO deadline ke format waktu WIB yang akurat beserta hitung mundur faktual.
    Tidak pernah mengarang informasi di luar timestamp deadline asli.
    """
    try:
        wib_tz = ZoneInfo("Asia/Jakarta")
    except Exception:
        wib_tz = timezone(timedelta(hours=7))
    now_wib = (now_ref or datetime.now(timezone.utc)).astimezone(wib_tz)
    try:
        dl = datetime.fromisoformat(deadline_iso)
        if dl.tzinfo is None:
            dl = dl.replace(tzinfo=wib_tz)
        else:
            dl = dl.astimezone(wib_tz)
        formatted = dl.strftime("%d %b %Y • %H:%M WIB")
        diff_sec = int((dl - now_wib).total_seconds())
        if diff_sec <= 0:
            return formatted, "⚠️ Tenggat waktu telah tiba"
        days = diff_sec // 86400
        hours = (diff_sec % 86400) // 3600
        mins = (diff_sec % 3600) // 60
        if days > 0:
            countdown = f"⏳ {days} hari {hours} jam lagi"
        elif hours > 0:
            countdown = f"⏳ {hours} jam {mins} menit lagi"
        else:
            countdown = f"🚨 {mins} menit lagi"
        return formatted, countdown
    except Exception:
        return deadline_iso[:16].replace("T", " ") + " WIB", "⏳ Menunggu tenggat"


def _collect_task_module_files(
    guild_id: str,
    task_ids: Optional[List[str]] = None,
    max_files: int = 10,
) -> Tuple[List[Any], List[Dict[str, str]]]:
    """
    Mengambil file fisik modul dari tabel task_attachments dan membungkusnya
    menjadi objek discord.File agar langsung terkirim sebagai lampiran di Discord.
    """
    discord_files: List[Any] = []
    meta_list: List[Dict[str, str]] = []

    try:
        with db_manager.transaction() as conn:
            if task_ids:
                placeholders = ",".join("?" for _ in task_ids)
                rows = conn.execute(
                    f"""
                    SELECT * FROM task_attachments
                    WHERE guild_id = ? AND (task_id IN ({placeholders}) OR task_id = '')
                    ORDER BY created_at DESC
                    """,
                    (str(guild_id), *[str(tid) for tid in task_ids]),
                ).fetchall()
                if not rows:
                    rows = conn.execute(
                        "SELECT * FROM task_attachments WHERE guild_id = ? ORDER BY created_at DESC",
                        (str(guild_id),),
                    ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM task_attachments WHERE guild_id = ? ORDER BY created_at DESC",
                    (str(guild_id),),
                ).fetchall()
    except Exception:
        rows = []

    seen_stored: Set[str] = set()
    for row in rows:
        if len(discord_files) >= max_files:
            break
        row_d = dict(row)
        stored_name = Path(str(row_d.get("stored_filename") or "")).name
        if not stored_name or stored_name in seen_stored:
            continue
        seen_stored.add(stored_name)

        orig_name = str(row_d.get("original_filename") or stored_name or "modul.pdf")
        task_id_ref = str(row_d.get("task_id") or "-")

        candidate_paths: List[Path] = []
        if getattr(settings, "modules_dir", None):
            candidate_paths.append(Path(settings.modules_dir) / stored_name)
        candidate_paths.extend(
            [
                Path("modules") / stored_name,
                Path("data/modules") / stored_name,
                Path(__file__).resolve().parents[2] / "modules" / stored_name,
            ]
        )

        found_path: Optional[Path] = None
        for fp in candidate_paths:
            if fp.is_file() and fp.stat().st_size > 0:
                found_path = fp
                break

        if found_path is None:
            try:
                from app.web.routes.api import _build_valid_pdf_bytes

                fallback_dir = Path(getattr(settings, "modules_dir", None) or Path("modules"))
                fallback_dir.mkdir(parents=True, exist_ok=True)
                fallback_fp = fallback_dir / stored_name
                pdf_bytes = _build_valid_pdf_bytes(
                    orig_name,
                    str(row_d.get("uploaded_by") or "Aetheriaaa"),
                    str(row_d.get("attachment_id") or "att"),
                )
                fallback_fp.write_bytes(pdf_bytes)
                found_path = fallback_fp
            except Exception:
                found_path = None

        if found_path and found_path.is_file():
            try:
                if DISCORD_PY_AVAILABLE:
                    discord_files.append(discord.File(str(found_path), filename=orig_name))
                meta_list.append(
                    {
                        "original_filename": orig_name,
                        "task_id": task_id_ref,
                        "uploaded_by": str(row_d.get("uploaded_by") or "Aetheriaaa"),
                    }
                )
            except Exception:
                pass

    return discord_files, meta_list



def get_process_ram_mb() -> float:
    """Membaca penggunaan RAM aktual (VmRSS) kontainer dalam satuan MB."""
    try:
        status_path = Path("/proc/self/status")
        if status_path.exists():
            for line in status_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 2)
    except Exception:
        pass
    try:
        import resource
        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(float(rss_kb) / 1024.0, 2)
    except Exception:
        return 42.0


def optimize_process_memory(queue_svc: Optional[Any] = None) -> Dict[str, Any]:
    """
    RAM Optimizer Engine untuk kontainer Pterodactyl:
    1. Membersihkan cache pencarian & stream yang sudah kedaluwarsa serta memangkas file audio di /tmp.
    2. Membatasi ukuran riwayat lagu di memori per server agar tidak membengkak.
    3. Menjalankan Python Garbage Collector (gc.collect) penuh (Gen 0, 1, 2).
    4. Memanggil malloc_trim(0) pada glibc Linux agar memori heap yang sudah bebas dikembalikan ke OS.
    """
    before_mb = get_process_ram_mb()
    cleaned_cache_items = 0
    try:
        cleaned_cache_items += clear_music_memory_caches()
    except Exception:
        pass

    if queue_svc is not None:
        try:
            for st in list(getattr(queue_svc, "_states", {}).values()):
                if len(st.recent_tracks) > 15:
                    st.recent_tracks = st.recent_tracks[-15:]
                if len(st.history_keys) > 120:
                    st.history_keys = set(list(st.history_keys)[-80:])
        except Exception:
            pass

    collected_objects = gc.collect(2)
    malloc_trimmed = False
    try:
        libc = ctypes.CDLL("libc.so.6")
        if hasattr(libc, "malloc_trim"):
            libc.malloc_trim(0)
            malloc_trimmed = True
    except Exception:
        pass

    after_mb = get_process_ram_mb()
    freed_mb = round(max(0.0, before_mb - after_mb), 2)
    return {
        "before_mb": before_mb,
        "after_mb": after_mb,
        "freed_mb": freed_mb,
        "collected_objects": collected_objects,
        "cleaned_cache_items": cleaned_cache_items,
        "malloc_trimmed": malloc_trimmed,
    }


def _format_clean_course_display(raw_course: str) -> str:
    """
    Merapikan kode mata kuliah mentah dari Waskita/Moodle (contoh: '20261-[25S1TK01-Pemrogr(TK091)]-P')
    menjadi label terstruktur yang tetap mempertahankan nama asli untuk kompatibilitas pencarian.
    """
    raw = str(raw_course or "Mata Kuliah Umum").strip()
    m = re.search(r"\[([A-Za-z0-9]+)-([^(\]\-]+)(?:\\(([^)]+)\\))?\]", raw)
    if m:
        kelas = m.group(1).strip()
        matkul = m.group(2).strip()
        kode = (m.group(3) or "").strip()
        EXPAND_MAP = {
            "Pemrogr": "Pemrograman",
            "Elektro": "Elektronika",
            "Jarkom": "Jaringan Komputer",
            "Strukdat": "Struktur Data",
            "Basdat": "Basis Data",
            "Sisop": "Sistem Operasi",
            "Keamana": "Keamanan Dasar",
        }
        matkul_full = EXPAND_MAP.get(matkul, matkul)
        if kode:
            return f"{matkul_full} ({kode}) • Kelas {kelas} [{raw}]"
        return f"{matkul_full} • Kelas {kelas} [{raw}]"
    return raw


def _format_clean_task_note(raw_desc: str, max_len: int = 160) -> str:
    """Membersihkan baris kosong berlebih dan merapikan catatan tugas menjadi satu baris informatif."""
    if not raw_desc:
        return ""
    lines = [ln.strip() for ln in str(raw_desc).splitlines() if ln.strip()]
    if not lines:
        return ""
    cleaned_parts = []
    for ln in lines:
        ln_clean = re.sub(r"^[•\-*]+\s*", "", ln).strip()
        if ln_clean:
            cleaned_parts.append(ln_clean)
    joined = " • ".join(cleaned_parts)
    joined = re.sub(r"\s{2,}", " ", joined).strip()
    if len(joined) > max_len:
        return joined[: max_len - 3].rstrip() + "..."
    return joined


def _get_deadline_urgency_badge(deadline_iso: str, now_ref: Optional[datetime] = None) -> Tuple[str, int]:
    """Menentukan badge prioritas visual dan warna Embed berdasarkan sisa waktu tenggat."""
    ref = now_ref or datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(deadline_iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        rem_hours = (dt - ref).total_seconds() / 3600.0
        if rem_hours <= 6:
            return "🔴 SANGAT MENDESAK (< 6 Jam)", 0xEF4444
        if rem_hours <= 24:
            return "🟠 HARI INI (< 24 Jam)", 0xF97316
        if rem_hours <= 72:
            return "🟡 SEGERA (< 3 Hari)", 0xF59E0B
        return "🟢 TERJADWAL", 0x38BDF8
    except Exception:
        return "🟢 TERJADWAL", 0x38BDF8


def build_stage_deadline_alert_embed(
    item: Dict[str, Any],
    dl_str: str,
    countdown_str: str,
    stage_mod_metas: Optional[List[Dict[str, str]]] = None,
) -> discord.Embed:
    """
    Membangun Discord Embed terstruktur untuk Pengingat Tenggat Bertahap (H-3d, H-6h, H-1h).
    """
    stage = str(item.get("stage") or "H-1d")
    is_urgent = stage in ("H-1h", "H-6h")
    color_hex = 0xEF4444 if stage == "H-1h" else (0xF97316 if stage == "H-6h" else 0xF59E0B)
    urgency_label = (
        "🚨 SEGERA KUMPULKAN (Kurang dari 1 Jam!)"
        if stage == "H-1h"
        else ("⚠️ TENGGAT HARI INI (Kurang dari 6 Jam)" if stage == "H-6h" else f"⏳ Pengingat Tenggat ({stage})")
    )
    course_clean = _format_clean_course_display(str(item.get("course_name") or "Umum"))
    emb = discord.Embed(
        title=f"⏰ {urgency_label}",
        description=(
            f"### 📌 {item.get('title') or 'Tugas Kuliah'}\n"
            f"> 📚 **Mata Kuliah:** `{course_clean}`\n"
            f"> 🗓️ **Batas Waktu:** `{dl_str}`\n"
            f"> ⏳ **Sisa Waktu:** **{countdown_str}**\n"
            f"> 🆔 **ID Tugas:** `{item.get('task_id')}`"
        ),
        color=discord.Color(color_hex),
        timestamp=datetime.now(timezone.utc),
    )
    emb.set_author(name=f"Athenaa Deadline Alert • Tahap {stage}")
    if stage_mod_metas:
        mod_names = "\n".join(f"• 📎 `{m['original_filename']}` *(oleh {m['uploaded_by']})*" for m in stage_mod_metas[:5])
        emb.add_field(name="📂 Lampiran Modul Perkuliahan", value=mod_names, inline=False)
    emb.set_footer(text="Gunakan /tugas_done <id_tugas> setelah selesai mengumpulkan tugas")
    return emb


def build_daily_task_reminder_embed(
    tasks: List[Any],
    date_wib_str: str,
    now_ref: Optional[datetime] = None,
    module_metas: Optional[List[Dict[str, str]]] = None,
) -> discord.Embed:
    """
    Membangun Discord Embed modern, rapi, dan terstruktur untuk Pengingat Tugas Harian (00:01 WIB)
    serta command `/tugas` dan `/tugas_list`.
    """
    urgent_count = 0
    for t in tasks:
        badge_txt, _ = _get_deadline_urgency_badge(getattr(t, "deadline_iso", ""), now_ref=now_ref)
        if "MENDESAK" in badge_txt or "HARI INI" in badge_txt or "SEGERA" in badge_txt:
            urgent_count += 1

    header_Color = 0xEF4444 if urgent_count > 0 else 0x38BDF8
    emb = discord.Embed(
        title=f"🎓 Daftar & Pengingat Tugas Akademik ({len(tasks)} Tugas Aktif)",
        description=(
            f"> 📅 **Jadwal Pengingat Harian:** `{date_wib_str} • 00:01 WIB (UTC+7)`\n"
            f"> 🔄 **Sinkronisasi Waskita:** Otomatis setiap **1 Jam** *(Tugas lewat tenggat otomatis dibersihkan)*\n"
            f"> 📊 **Ringkasan Prioritas:** `{len(tasks)} Total Tugas` • `{urgent_count} Perlu Perhatian Segera`"
        ),
        color=discord.Color(header_Color),
        timestamp=datetime.now(timezone.utc),
    )
    emb.set_author(name="Athenaa Academic & Waskita Reminder • 00:01 WIB")

    for idx, t in enumerate(tasks[:12], start=1):
        dl_str, countdown_str = _format_wib_deadline_and_countdown(t.deadline_iso, now_ref=now_ref)
        urgency_badge, _ = _get_deadline_urgency_badge(t.deadline_iso, now_ref=now_ref)
        src_badge = "Waskita LMS" if t.source_type == "moodle_ics" else "Input Manual"
        clean_course = _format_clean_course_display(t.course_name)

        quote_lines = [
            f"> 📚 **Mata Kuliah:** `{clean_course}`",
            f"> **Tenggat:** `{dl_str}` ({countdown_str})",
            f"> 🏷️ **Status:** {urgency_badge} • `{src_badge}` • 🆔 `{t.task_id}`",
        ]
        if getattr(t, "description", ""):
            compact_note = _format_clean_task_note(str(t.description), max_len=150)
            if compact_note:
                quote_lines.append(f"> 📝 **Catatan:** {compact_note}")
        if getattr(t, "source_url", "") and str(t.source_url).startswith(("http://", "https://")):
            quote_lines.append(f"> 🔗 **[Buka Halaman Pengumpulan Tugas (Turn-In)]({t.source_url})**")

        emb.add_field(
            name=f"`#{idx:02d}` {t.title} [{t.course_name}]",
            value="\n".join(quote_lines),
            inline=False,
        )

    if module_metas:
        mod_summary = "\n".join(
            f"> 📎 **{m['original_filename']}** *(Tugas: `{m['task_id']}` • oleh {m['uploaded_by']})*"
            for m in module_metas[:8]
        )
        emb.add_field(
            name=f"📂 Lampiran Modul Perkuliahan ({len(module_metas)} File)",
            value=mod_summary,
            inline=False,
        )

    emb.set_footer(
        text="Athenaa Academic Sync • Ketik /tugas_done <id> jika sudah selesai atau /tugas_add untuk tambah tugas"
    )
    return emb


def _needs_stream_extraction(url: Optional[str]) -> bool:
    """Memeriksa apakah URL/path belum berupa direct audio stream / file lokal dan masih perlu diekstrak."""
    if not url or not isinstance(url, str):
        return True
    cleaned = url.strip()
    if not cleaned:
        return True
    try:
        if Path(cleaned).is_file() and Path(cleaned).stat().st_size > 4096:
            return False
    except Exception:
        pass
    if not cleaned.startswith(("http://", "https://")):
        return True
    lowered = cleaned.lower()
    webpage_domains = (
        "youtube.com/watch",
        "youtube.com/shorts",
        "youtube.com/playlist",
        "music.youtube.com/",
        "youtu.be/",
        "open.spotify.com/",
        "spotify.com/",
        "soundcloud.com/",
    )
    return any(dom in lowered for dom in webpage_domains)


def _fetch_youtube_alt_stream_fallback(title: str, artist: str) -> Optional[Dict[str, Any]]:
    """
    Fallback pencarian direct audio stream melalui YouTube HTTP Search + yt-dlp
    apabila query utama gagal diekstrak (100% YouTube & Spotify, bebas dari Apple Music / iTunes).
    """
    query = f"{title} {artist} audio".strip()
    if not query:
        return None
    try:
        candidates = search_songs_with_singer(query, limit=3)
        for cand in candidates:
            if cand.source_url and ("youtube.com/watch" in cand.source_url or "youtu.be/" in cand.source_url):
                info = extract_playable_stream_ytdlp(cand.source_url)
                if info and info.get("stream_url") and not _needs_stream_extraction(str(info["stream_url"])):
                    return {
                        "stream_url": str(info["stream_url"]),
                        "duration_sec": int(info.get("duration_sec") or cand.duration_sec or 0),
                        "thumbnail_url": str(info.get("thumbnail_url") or cand.thumbnail_url or ""),
                        "user_agent": str(info.get("user_agent") or ""),
                    }
    except Exception as exc:
        logger.debug("Fallback YouTube stream gagal untuk '%s': %s", query, exc)
    return None



class SearchTrackSelect(discord.ui.Select):
    """Dropdown pemilihan lagu langsung pada output command /search."""

    def __init__(
        self,
        guild_id: str,
        tracks: List[TrackCandidate],
        bot_ref: Any = None,
    ) -> None:
        self.guild_id = str(guild_id)
        self.tracks = list(tracks[:10])
        self.bot_ref = bot_ref
        options = []
        for idx, tr in enumerate(self.tracks, start=1):
            dur = _format_mmss(tr.duration_sec)
            lbl = f"#{idx} {tr.title}"[:95]
            desc = f"{tr.artist} • {dur} (Klik untuk langsung putar)"[:95]
            options.append(
                discord.SelectOption(
                    label=lbl,
                    value=str(idx - 1),
                    emoji="🎵",
                    description=desc,
                )
            )
        super().__init__(
            placeholder="🎵 Pilih lagu dari hasil pencarian untuk langsung diputar...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        idx_sel = int(self.values[0]) if self.values and str(self.values[0]).isdigit() else 0
        if idx_sel < 0 or idx_sel >= len(self.tracks):
            return
        chosen = self.tracks[idx_sel]
        user_vc = (
            interaction.user.voice.channel
            if isinstance(interaction.user, discord.Member) and interaction.user.voice
            else None
        )
        if not user_vc:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="🔊 Masuk ke Voice Channel Dulu Yuk!",
                    description="Kamu harus masuk ke **Voice Channel** di server ini dulu sebelum memilih lagu untuk diputar.",
                    color=0xEF4444,
                    category_label="Athenaa Voice Guard",
                ),
                ephemeral=True,
            )
            return

        bot_vc = interaction.guild.voice_client if interaction.guild else None
        if bot_vc and bot_vc.is_connected() and bot_vc.channel and bot_vc.channel.id != user_vc.id:
            humans = [m for m in bot_vc.channel.members if not m.bot]
            if humans:
                await interaction.response.send_message(
                    embed=_make_embed(
                        title="🔒 Bot Sedang Dipakai di Voice Channel Lain",
                        description=f"Athenaa sedang memutar musik di **{bot_vc.channel.name}**. Silakan gabung ke sana ya!",
                        color=0xF59E0B,
                    ),
                    ephemeral=True,
                )
                return
            else:
                try:
                    await bot_vc.move_to(user_vc)
                except Exception:
                    pass

        await interaction.response.defer()
        uid = str(interaction.user.id)
        uname = interaction.user.display_name
        q_svc = getattr(self.bot_ref, "queue_service", None) or default_queue_service
        st = q_svc.get_state(self.guild_id)
        st.voice_channel_id = str(user_vc.id)
        st.voice_channel_name = user_vc.name
        if self.bot_ref is not None and getattr(interaction, "channel_id", None):
            self.bot_ref._music_text_channel_ids[self.guild_id] = str(interaction.channel_id)
            asyncio.create_task(self.bot_ref.ensure_voice_connected(self.guild_id, st.voice_channel_id, uid))

        should_play_now = (
            self.bot_ref._is_unplayed_seed_track(self.guild_id, st)
            if self.bot_ref is not None and hasattr(self.bot_ref, "_is_unplayed_seed_track")
            else (st.current_track is None or not st.is_playing)
        )
        item, started = q_svc.add_track(
            guild_id=self.guild_id,
            title=chosen.title,
            artist=chosen.artist,
            album=chosen.album or "YouTube Music",
            duration_sec=chosen.duration_sec,
            source_type=chosen.source_type,
            source_url=chosen.source_url,
            stream_url=chosen.stream_url,
            thumbnail_url=chosen.thumbnail_url,
            requester_id=uid,
            requester_name=uname,
            play_now=should_play_now,
        )
        if self.bot_ref is not None:
            if started or should_play_now:
                asyncio.create_task(self.bot_ref.start_or_sync_voice_playback(self.guild_id, uid))
            else:
                asyncio.create_task(self.bot_ref._notify_web(self.guild_id))

        emb = _make_embed(
            title=f"🎧 Diputar dari Pencarian: {item.title}" if (started or should_play_now) else f"➕ Ditambahkan ke Antrean (#{item.position})",
            description=f"> 🎵 **Judul:** **{item.title}**\n> 🎤 **Penyanyi:** {item.artist}\n> ⏱️ **Durasi:** `{_format_mmss(item.duration_sec)}`",
            color=0xDC95FF,
            category_label=f"Athenaa Search Player • Voice: {st.voice_channel_name}",
            thumbnail_url=item.thumbnail_url,
        )
        await interaction.followup.send(embed=emb)


class SearchTrackSelectView(discord.ui.View):
    """View interaktif di bawah hasil /search untuk langsung klik & putar lagu."""

    def __init__(self, guild_id: str, tracks: List[TrackCandidate], bot_ref: Any = None) -> None:
        super().__init__(timeout=180)
        if tracks:
            self.add_item(SearchTrackSelect(guild_id, tracks, bot_ref=bot_ref))


def build_discord_bot(
    queue_service: Optional[GuildQueueService] = None,
    academy_service: Optional[AcademyService] = None,
    leveling_service: Optional[LevelingService] = None,
    lyrics_service: Optional[LyricsService] = None,
    backup_service: Optional[BackupService] = None,
    on_state_change: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
):
    """
    Membangun instance commands.Bot discord.py dengan Voice Audio Engine nyata,
    Modern Embeds, Voice EXP Tracking, dan Addon Mahasiswa/Minigames.
    """
    queue_service = queue_service or default_queue_service
    academy_service = academy_service or AcademyService()
    leveling_service = leveling_service or LevelingService()
    lyrics_service = lyrics_service or default_lyrics_service
    backup_service = backup_service or BackupService()

    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True
    intents.guilds = True
    intents.members = True

    def _make_embed(
        title: str,
        description: str = "",
        color: int = 0x9E7EB5,
        category_label: str = "Athenaa Studio Console",
        thumbnail_url: str = "",
        footer_text: str = "Athenaa Console • Sinkron Real-Time dengan Web Player",
    ) -> discord.Embed:
        emb = discord.Embed(
            title=title,
            description=description,
            color=discord.Color(color),
            timestamp=datetime.now(timezone.utc),
        )
        emb.set_author(name=category_label)
        if thumbnail_url and thumbnail_url.startswith(("http://", "https://")):
            emb.set_thumbnail(url=thumbnail_url)
        emb.set_footer(text=footer_text)
        return emb

    class TriviaQuizView(discord.ui.View):
        def __init__(self, q_data: Dict[str, Any], guild_id: str):
            super().__init__(timeout=45.0)
            self.q_data = q_data
            self.guild_id = guild_id
            self.answered_users: set[int] = set()

            labels = ["A", "B", "C", "D"]
            for idx, lbl in enumerate(labels):
                btn = discord.ui.Button(
                    label=lbl,
                    style=discord.ButtonStyle.secondary,
                    custom_id=f"quiz_ans_{idx}",
                )
                btn.callback = self._make_callback(idx)
                self.add_item(btn)

        def _make_callback(self, chosen_idx: int):
            async def callback(interaction: discord.Interaction):
                if interaction.user.id in self.answered_users:
                    await interaction.response.send_message(
                        "⚠️ Kamu sudah menjawab kuis ini! Gunakan `/kuis` lagi untuk soal berikutnya.",
                        ephemeral=True,
                    )
                    return
                self.answered_users.add(interaction.user.id)
                correct_idx = int(self.q_data["correct_index"])
                is_correct = chosen_idx == correct_idx

                if is_correct:
                    leveled_up, lvl, c_exp, m_exp = leveling_service.process_voice_activity(
                        guild_id=self.guild_id,
                        user_id=str(interaction.user.id),
                        username=interaction.user.name,
                        display_name=interaction.user.display_name,
                        activity_type="minigame",
                        cooldown_seconds=5,
                        exp_gain=25,
                    )
                    for idx_item, child in enumerate(self.children):
                        if isinstance(child, discord.ui.Button):
                            child.disabled = True
                            if idx_item == correct_idx:
                                child.style = discord.ButtonStyle.success
                    win_emb = _make_embed(
                        title="🎉 Jawaban Benar! (+25 EXP)",
                        description=(
                            f"**{interaction.user.display_name}** menjawab dengan tepat!\n\n"
                            f"📘 **Pembahasan:** {self.q_data['explanation']}\n"
                            f"🏆 **Status Level:** Level **{lvl}** ({c_exp}/{m_exp} EXP)"
                            + ("\n✨ **LEVEL UP!** Selamat kamu naik level!" if leveled_up else "")
                        ),
                        color=0xDC95FF,
                        category_label=f"Kuis Interaktif • {self.q_data['category']}",
                    )
                    await interaction.response.edit_message(embed=win_emb, view=self)
                else:
                    wrong_emb = _make_embed(
                        title="❌ Jawaban Kurang Tepat!",
                        description=(
                            f"Pilihan **{interaction.user.display_name}** belum tepat.\n"
                            f"Jawaban yang benar adalah **{self.q_data['options'][correct_idx]}**.\n\n"
                            f"📘 **Pembahasan:** {self.q_data['explanation']}"
                        ),
                        color=0xEF4444,
                        category_label=f"Kuis Interaktif • {self.q_data['category']}",
                    )
                    await interaction.response.send_message(embed=wrong_emb, ephemeral=True)

            return callback

    class MathBattleView(discord.ui.View):
        def __init__(self, expr_str: str, correct_val: int, options: List[int], guild_id: str):
            super().__init__(timeout=30.0)
            self.expr_str = expr_str
            self.correct_val = correct_val
            self.guild_id = guild_id
            self.solved = False

            for opt in options:
                btn = discord.ui.Button(
                    label=str(opt),
                    style=discord.ButtonStyle.primary,
                )
                btn.callback = self._make_callback(opt)
                self.add_item(btn)

        def _make_callback(self, val: int):
            async def callback(interaction: discord.Interaction):
                if self.solved:
                    await interaction.response.send_message("Soal ini sudah terjawab!", ephemeral=True)
                    return
                if val == self.correct_val:
                    self.solved = True
                    for child in self.children:
                        if isinstance(child, discord.ui.Button):
                            child.disabled = True
                            if child.label == str(self.correct_val):
                                child.style = discord.ButtonStyle.success
                    leveled_up, lvl, c_exp, m_exp = leveling_service.process_voice_activity(
                        guild_id=self.guild_id,
                        user_id=str(interaction.user.id),
                        username=interaction.user.name,
                        display_name=interaction.user.display_name,
                        activity_type="minigame",
                        cooldown_seconds=5,
                        exp_gain=20,
                    )
                    emb = _make_embed(
                        title="⚡ Math Battle Dimenangkan! (+20 EXP)",
                        description=(
                            f"**{interaction.user.display_name}** berhasil menghitung paling cepat!\n\n"
                            f"🧮 `{self.expr_str} = {self.correct_val}`\n"
                            f"🏆 **Level Saat Ini:** Lv. **{lvl}** ({c_exp}/{m_exp} EXP)"
                            + ("\n✨ **LEVEL UP!**" if leveled_up else "")
                        ),
                        color=0xDC95FF,
                        category_label="Athenaa Minigames • Math Battle",
                    )
                    await interaction.response.edit_message(embed=emb, view=self)
                else:
                    await interaction.response.send_message(
                        f"❌ `{val}` bukan jawaban yang tepat! Coba hitung lagi.",
                        ephemeral=True,
                    )

            return callback

    class AthenaaDiscordBot(commands.Bot):
        def __init__(self) -> None:
            super().__init__(command_prefix="!", intents=intents)
            queue_service.voice_bot_active = True
            self._guild_locks: Dict[str, asyncio.Lock] = {}
            self._position_task: Optional[asyncio.Task] = None
            self._voice_exp_task: Optional[asyncio.Task] = None
            self._waskita_sync_task: Optional[asyncio.Task] = None
            self._daily_reminder_task: Optional[asyncio.Task] = None
            self._active_vc_track_id: Dict[str, str] = {}
            self._active_vc_volume: Dict[str, int] = {}
            self._track_user_agents: Dict[str, str] = {}
            self._music_text_channel_ids: Dict[str, str] = {}
            self._syncing_track_key: Dict[str, str] = {}
            self._playback_gen: Dict[str, int] = {}
            self._last_sync_attempt: Dict[str, float] = {}
            self._track_started_mono: Dict[str, float] = {}
            self._track_pause_mono: Dict[str, float] = {}
            self._prefetch_tasks: Dict[str, asyncio.Task] = {}
            queue_service.register_listener(self._on_queue_event)

        def _get_lock(self, guild_id: str) -> asyncio.Lock:
            if guild_id not in self._guild_locks:
                self._guild_locks[guild_id] = asyncio.Lock()
            return self._guild_locks[guild_id]

        async def _notify_web(self, guild_id: str) -> None:
            try:
                queue_service.notify_listeners(guild_id, "voice_sync")
            except Exception as exc:
                logger.debug("Gagal memberi tahu listener queue: %s", exc)
            if on_state_change is not None:
                try:
                    await on_state_change(guild_id)
                except Exception as exc:
                    logger.debug("Gagal mengirim broadcast WS: %s", exc)

        def _schedule_prefetch(self, guild_id: str) -> None:
            """
            Mode Murni On-Demand (v7.5): TIDAK mengunduh audio antrean di background agar multi-server
            tetap ringan (0% beban unduhan ganda saat lagu aktif berjalan). Hanya menyiapkan metadata
            kandidat Autoplay secara tertunda (deferred 5 detik) apabila antrean kosong.
            """
            loop = self.loop
            if not loop or not loop.is_running():
                return
            existing = self._prefetch_tasks.get(guild_id)
            if existing and not existing.done():
                return

            async def _prefetch_worker() -> None:
                try:
                    await asyncio.sleep(5.0)
                    st = queue_service.get_state(guild_id)
                    if (
                        st.autoplay
                        and not st.queue
                        and st.current_track
                        and st.current_track.source_type != "radio"
                        and not queue_service.prefetched_autoplay.get(guild_id)
                    ):
                        seed_tr = st.current_track
                        auto_cands = await asyncio.to_thread(
                            queue_service._build_default_autoplay_candidates,
                            guild_id,
                            seed_tr,
                            True,
                        )
                        if auto_cands:
                            queue_service.set_prefetched_autoplay(guild_id, auto_cands)
                except Exception:
                    pass

            try:
                self._prefetch_tasks[guild_id] = loop.create_task(_prefetch_worker())
            except Exception:
                pass

        def _is_unplayed_seed_track(self, guild_id: str, st: Any) -> bool:
            """Mendeteksi apakah current_track masih berupa data dummy/seed bawaan saat boot yang belum diputar di Voice."""
            tr = getattr(st, "current_track", None)
            if not tr:
                return False
            tr_id = str(getattr(tr, "item_id", "") or getattr(tr, "id", "") or "")
            if self._active_vc_track_id.get(guild_id) == tr_id and tr_id:
                return False
            tr_title = str(getattr(tr, "title", "") or "").strip().lower()
            pos_sec = int(getattr(st, "position_sec", 0) or 0)
            if tr_id.startswith("trk-seed") or (tr_title == "cincin" and pos_sec == 74):
                return True
            return False

        def _schedule_coro(self, coro: Coroutine[Any, Any, Any]) -> None:
            # Try to get the running loop from various sources
            loop = getattr(self, "loop", None)
            if not loop:
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    loop = None
            if loop and loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(coro, loop)
                def _log_future_err(f: Any) -> None:
                    try:
                        exc = f.exception()
                        if exc:
                            logger.error("Error pada task sinkronisasi VoiceClient: %s", exc)
                    except Exception:
                        pass
                fut.add_done_callback(_log_future_err)
            else:
                # No running loop available (e.g., in tests or before bot starts)
                # Close the coroutine to avoid "coroutine never awaited" warnings
                try:
                    coro.close()
                except Exception:
                    pass
                logger.debug("No running event loop available, skipping coroutine scheduling")

        def _on_queue_event(self, guild_id: str, state_or_event: Any, event_or_payload: Any = None) -> None:
            if self.is_closed():
                return
            event_type = (
                event_or_payload
                if isinstance(event_or_payload, str)
                else (state_or_event if isinstance(state_or_event, str) else "state_update")
            )
            if event_type == "voice_sync":
                return

            try:
                st_curr = queue_service.get_state(guild_id)
                vc_guild = self.get_guild(int(guild_id)) if guild_id.isdigit() else None
                vc: Optional[discord.VoiceClient] = vc_guild.voice_client if vc_guild else None  # type: ignore

                if self._is_unplayed_seed_track(guild_id, st_curr) and st_curr.queue:
                    queue_service.advance_track(guild_id)
                    st_curr = queue_service.get_state(guild_id)

                if event_type in ("track_started", "skipped"):
                    if st_curr.current_track:
                        active_tid = self._active_vc_track_id.get(guild_id)
                        if active_tid != st_curr.current_track.item_id or event_type == "skipped":
                            self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
                            self._active_vc_track_id.pop(guild_id, None)
                            self._syncing_track_key.pop(guild_id, None)
                            if vc and (vc.is_playing() or vc.is_paused()):
                                vc.stop()
                        self._schedule_coro(
                            self.start_or_sync_voice_playback(
                                guild_id,
                                st_curr.current_track.requester_id,
                                seek_seconds=0,
                            )
                        )
                    else:
                        self._schedule_coro(self.apply_web_control(guild_id, "stop"))
                elif event_type in (
                    "track_added",
                    "track_queued",
                    "playlist_played",
                    "playlist_loaded",
                    "queue_updated",
                ):
                    self._schedule_prefetch(guild_id)
                    if st_curr.current_track and not st_curr.is_paused and not st_curr.is_loading_stream:
                        if not vc or not vc.is_connected() or (not vc.is_playing() and not vc.is_paused()):
                            self._schedule_coro(
                                self.start_or_sync_voice_playback(guild_id, st_curr.current_track.requester_id)
                            )
                elif event_type == "paused":
                    if vc and vc.is_playing():
                        vc.pause()
                    self._schedule_coro(self.apply_web_control(guild_id, "pause"))
                elif event_type == "resumed":
                    if vc and vc.is_paused():
                        vc.resume()
                    self._schedule_coro(self.apply_web_control(guild_id, "resume"))
                elif event_type == "stopped":
                    self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
                    self._active_vc_track_id.pop(guild_id, None)
                    self._syncing_track_key.pop(guild_id, None)
                    st_curr.is_loading_stream = False
                    if vc and (vc.is_playing() or vc.is_paused()):
                        vc.stop()
                    self._schedule_coro(self.apply_web_control(guild_id, "stop"))
                elif event_type == "seeked":
                    self._schedule_coro(self.apply_web_control(guild_id, "seek"))
                elif event_type == "volume_changed":
                    self._schedule_coro(self.apply_web_control(guild_id, "volume"))
            except Exception as exc_cb:
                logger.error("Gagal menyinkronkan event queue (%s) ke VoiceClient: %s", event_type, exc_cb)

        async def setup_hook(self) -> None:
            queue_service.register_listener(self._on_queue_event)

            try:
                synced_global = await self.tree.sync()
                logger.info("Berhasil menyinkronkan %d global slash commands ke Discord.", len(synced_global))
                if settings.main_guild_id and settings.main_guild_id.isdigit():
                    guild_obj = discord.Object(id=int(settings.main_guild_id))
                    self.tree.clear_commands(guild=guild_obj)
                    await self.tree.sync(guild=guild_obj)
                    logger.info(
                        "Berhasil membersihkan duplikasi guild-scoped slash commands pada Guild %s.",
                        settings.main_guild_id,
                    )
            except Exception as exc:
                logger.warning("Gagal menyinkronkan slash commands: %s", exc)

        def _sync_discord_guild(self, g: Any) -> str:
            """Mendaftarkan/memperbarui server Discord ke SQLite & state memori serta menginisialisasi voice channel."""
            gid = str(g.id)
            gname = str(getattr(g, "name", "") or f"Server {gid}")
            queue_service.register_active_guild(gid, gname)
            academy_service.ensure_guild_exists(gid, gname)
            st = queue_service.get_state(gid)
            voice_channels = getattr(g, "voice_channels", []) or []
            for vc in voice_channels:
                if any(not getattr(m, "bot", False) for m in getattr(vc, "members", [])):
                    st.voice_channel_id = str(vc.id)
                    st.voice_channel_name = vc.name
                    break
            if (not st.voice_channel_id or not str(st.voice_channel_id).isdigit()) and voice_channels:
                st.voice_channel_id = str(voice_channels[0].id)
                st.voice_channel_name = voice_channels[0].name
            return gid

        async def on_ready(self) -> None:
            if not getattr(self, "_user_reminder_started", False) and hasattr(self, "_user_reminder_dispatch_loop"):
                self._user_reminder_started = True
                try:
                    asyncio.create_task(self._user_reminder_dispatch_loop())
                except Exception:
                    pass
            logger.info("Athenaa Discord Bot aktif sebagai %s (ID: %s)", self.user, getattr(self.user, "id", ""))
            for g in self.guilds:
                gid = self._sync_discord_guild(g)

                if gid != str(settings.main_guild_id or ""):
                    try:
                        g_obj = discord.Object(id=g.id)
                        self.tree.clear_commands(guild=g_obj)
                        await self.tree.sync(guild=g_obj)
                    except Exception:
                        pass

            await self._notify_web(str(settings.main_guild_id))

            if self._position_task is None or self._position_task.done():
                self._position_task = asyncio.create_task(self._playback_ticker_loop())
            if self._voice_exp_task is None or self._voice_exp_task.done():
                self._voice_exp_task = asyncio.create_task(self._voice_exp_loop())
            if self._waskita_sync_task is None or self._waskita_sync_task.done():
                self._waskita_sync_task = asyncio.create_task(self._waskita_hourly_sync_loop())
            if self._daily_reminder_task is None or self._daily_reminder_task.done():
                self._daily_reminder_task = asyncio.create_task(self._daily_0001_wib_reminder_loop())

        async def on_guild_join(self, guild: discord.Guild) -> None:
            gid = self._sync_discord_guild(guild)
            logger.info("Athenaa berhasil ditambahkan ke server Discord baru: %s (ID: %s)", guild.name, gid)
            try:
                g_obj = discord.Object(id=guild.id)
                self.tree.clear_commands(guild=g_obj)
                await self.tree.sync(guild=g_obj)
            except Exception:
                pass
            queue_service.notify_listeners(gid, "guild_join")
            await self._notify_web(gid)

        async def on_guild_update(self, _before: discord.Guild, after: discord.Guild) -> None:
            gid = self._sync_discord_guild(after)
            queue_service.notify_listeners(gid, "guild_update")
            await self._notify_web(gid)

        async def on_guild_remove(self, guild: discord.Guild) -> None:
            gid = str(guild.id)
            queue_service.unregister_active_guild(gid)
            academy_service.remove_guild(gid)
            logger.info("Athenaa keluar dari server Discord: %s (ID: %s)", getattr(guild, "name", gid), gid)
            queue_service.notify_listeners(str(settings.main_guild_id), "guild_remove")
            await self._notify_web(str(settings.main_guild_id))

        async def _playback_ticker_loop(self) -> None:
            """
            Mengupdate posisi detik lagu yang sedang diputar di Discord Voice agar sinkron 100% dengan Web UI,
            serta menghormati proses auto-reconnect internal discord.py agar tidak terjadi tabrakan handshake.
            """
            vc_disconnect_mono: Dict[str, float] = {}

            while not self.is_closed():
                await asyncio.sleep(0.25)
                now_ts = time.monotonic()
                for g in self.guilds:
                    gid = str(g.id)
                    st = queue_service.get_state(gid)
                    vc: Optional[discord.VoiceClient] = g.voice_client  # type: ignore
                    is_vc_connected = bool(vc and vc.is_connected())

                    if is_vc_connected:
                        vc_disconnect_mono.pop(gid, None)
                    elif vc is not None:
                        if gid not in vc_disconnect_mono:
                            vc_disconnect_mono[gid] = now_ts

                    if not is_vc_connected and self._is_unplayed_seed_track(gid, st) and st.queue:
                        queue_service.advance_track(gid)
                        st = queue_service.get_state(gid)

                    if st.is_loading_stream:
                        continue

                    if is_vc_connected and vc:
                        if not st.current_track or (not st.is_playing and not st.is_paused):
                            if vc.is_playing() or vc.is_paused():
                                self._playback_gen[gid] = self._playback_gen.get(gid, 0) + 1
                                self._active_vc_track_id.pop(gid, None)
                                vc.stop()
                                await self._notify_web(gid)
                        elif st.is_paused:
                            if vc.is_playing():
                                vc.pause()
                                await self._notify_web(gid)
                        elif vc.is_playing() and st.current_track and not st.is_paused:
                            active_tid = self._active_vc_track_id.get(gid)
                            if active_tid and active_tid != st.current_track.item_id:
                                asyncio.create_task(
                                    self.start_or_sync_voice_playback(gid, st.current_track.requester_id)
                                )
                            else:
                                started_m = self._track_started_mono.get(gid)
                                if started_m is None:
                                    started_m = now_ts - float(st.position_sec)
                                    self._track_started_mono[gid] = started_m
                                exact_sec = max(0, int(now_ts - started_m))
                                if st.current_track.duration_sec > 0 and st.current_track.source_type != "radio":
                                    exact_sec = min(st.current_track.duration_sec, exact_sec)
                                if exact_sec != st.position_sec:
                                    st.position_sec = exact_sec
                                    await self._notify_web(gid)
                        elif vc.is_paused() and st.current_track and st.is_playing and not st.is_paused:
                            vc.resume()
                            await self._notify_web(gid)
                        elif not vc.is_playing() and not vc.is_paused() and st.current_track and st.is_playing and not st.is_paused:
                            active_tid = self._active_vc_track_id.get(gid)
                            near_end = (
                                st.current_track.duration_sec > 0
                                and st.position_sec >= max(5, st.current_track.duration_sec - 4)
                            )
                            if active_tid and active_tid == st.current_track.item_id and near_end:
                                if now_ts - self._last_sync_attempt.get(gid, 0.0) >= 3.0:
                                    self._last_sync_attempt[gid] = now_ts
                                    asyncio.create_task(self._handle_track_finished(gid))
                            elif now_ts - self._last_sync_attempt.get(gid, 0.0) >= 4.0:
                                self._last_sync_attempt[gid] = now_ts
                                resume_sec = st.position_sec if st.position_sec > 3 else 0
                                asyncio.create_task(
                                    self.start_or_sync_voice_playback(
                                        gid,
                                        st.current_track.requester_id,
                                        seek_seconds=resume_sec,
                                        force_restart=True,
                                    )
                                )
                    else:
                        if vc is not None and (now_ts - vc_disconnect_mono.get(gid, now_ts)) < 18.0:
                            continue

                        if st.current_track and st.is_playing and not st.is_paused:
                            has_humans_in_vc = any(
                                any(not m.bot for m in ch.members) for ch in g.voice_channels
                            )
                            if not self._is_unplayed_seed_track(gid, st) or has_humans_in_vc:
                                if now_ts - self._last_sync_attempt.get(gid, 0.0) >= 10.0:
                                    self._last_sync_attempt[gid] = now_ts
                                    resume_sec = st.position_sec if st.position_sec > 3 else 0
                                    asyncio.create_task(
                                        self.start_or_sync_voice_playback(
                                            gid,
                                            st.current_track.requester_id,
                                            seek_seconds=resume_sec,
                                        )
                                    )

        async def _voice_exp_loop(self) -> None:
            while not self.is_closed():
                await asyncio.sleep(60.0)
                for g in self.guilds:
                    gid = str(g.id)
                    for vc in g.voice_channels:
                        human_members = [m for m in vc.members if not m.bot]
                        if not human_members:
                            continue
                        for member in human_members:
                            vstate = member.voice
                            if not vstate:
                                continue
                            if (vstate.self_deaf or vstate.deaf) and not (vstate.self_stream or vstate.self_video):
                                continue
                            if vstate.self_stream or vstate.self_video:
                                act_type = "voice_stream"
                                gain = 25
                            elif not vstate.self_mute and not vstate.mute:
                                act_type = "voice_speak"
                                gain = 15
                            else:
                                act_type = "voice_listen"
                                gain = 10

                            leveling_service.process_voice_activity(
                                guild_id=gid,
                                user_id=str(member.id),
                                username=member.name,
                                display_name=member.display_name,
                                activity_type=act_type,
                                is_bot=member.bot,
                                cooldown_seconds=50,
                                exp_gain=gain,
                            )

        def _get_guild_full_settings(self, guild_id: str) -> Dict[str, Any]:
            try:
                with db_manager.transaction() as conn:
                    row = conn.execute(
                        "SELECT * FROM guild_settings WHERE guild_id = ?",
                        (str(guild_id),),
                    ).fetchone()
                    if row:
                        return dict(row)
            except Exception:
                pass
            return {}

        async def _announce_next_track_to_channel(self, guild_id: str, next_item: Any) -> None:
            """Mengirimkan informasi lagu berikutnya ke channel teks Discord seperti saat memulai musik."""
            try:
                cfg = self._get_guild_full_settings(guild_id)
                if int(cfg.get("announce_next_track", 1) or 1) == 0:
                    return
                ch_id = self._music_text_channel_ids.get(str(guild_id)) or str(cfg.get("music_channel_id") or "")
                if not ch_id or not str(ch_id).isdigit():
                    return
                vc_guild = self.get_guild(int(guild_id)) if str(guild_id).isdigit() else None
                channel = await self._resolve_discord_text_channel(vc_guild, str(ch_id))
                if channel and hasattr(channel, "send"):
                    emb = _build_now_playing_embed(str(guild_id))
                    is_auto = getattr(next_item, "is_autoplay", False)
                    emb.title = (
                        f"✨ AI Autoplay Memutar Lagu Berikutnya: {next_item.title}"
                        if is_auto
                        else f"🎶 Memutar Lagu Berikutnya: {next_item.title}"
                    )
                    sent_msg = await channel.send(embed=emb, view=MusicPlayerControlView(str(guild_id)))
                    if hasattr(self, '_start_live_progress_updater'):
                        self._start_live_progress_updater(str(guild_id), sent_msg, getattr(next_item, 'item_id', ''))
            except Exception as exc:
                logger.debug("Gagal mengirim pengumuman lagu berikutnya di guild %s: %s", guild_id, exc)

        def _get_guild_task_channel_id(self, guild_id: str) -> str:
            is_main = str(guild_id or "").strip() == str(settings.main_guild_id or "1428666546942902294").strip()
            try:
                with academy_service.db.transaction() as conn:
                    row = conn.execute(
                        "SELECT task_channel_id FROM guild_settings WHERE guild_id = ?",
                        (guild_id,),
                    ).fetchone()
                if row and row["task_channel_id"] and str(row["task_channel_id"]).strip():
                    return str(row["task_channel_id"]).strip()
            except Exception:
                pass
            return str(settings.task_reminder_channel_id or "").strip() if is_main else ""

        def _get_guild_dj_role_id(self, guild_id: str) -> str:
            return str(settings.dj_role_id or "")

        async def _resolve_discord_text_channel(self, guild: Any, channel_id_str: str) -> Optional[Any]:
            if not channel_id_str or not channel_id_str.isdigit():
                return None
            cid = int(channel_id_str)
            ch = self.get_channel(cid) or (guild.get_channel(cid) if guild else None)
            if ch is None:
                try:
                    ch = await self.fetch_channel(cid)
                except Exception:
                    ch = None
            return ch

        async def _waskita_hourly_sync_loop(self) -> None:
            await asyncio.sleep(5.0)
            while not self.is_closed():
                try:
                    guild_ids = {str(g.id) for g in self.guilds}
                    if settings.main_guild_id:
                        guild_ids.add(str(settings.main_guild_id))
                    for gid in guild_ids:
                        is_main_srv = str(gid).strip() == str(settings.main_guild_id or "1428666546942902294").strip()
                        saved_ical = academy_service.get_guild_saved_ical_url(gid)
                        has_env_moodle = is_main_srv and bool(
                            settings.moodle_ical_url
                            or (settings.moodle_username and settings.moodle_password)
                        )
                        if not saved_ical and not has_env_moodle:
                            continue
                        res = await asyncio.to_thread(
                            academy_service.sync_moodle_ics_content,
                            gid,
                            "",
                            "Auto-Sync Waskita (1 Jam)",
                            saved_ical,
                            "",
                            "",
                            "",
                            False,
                        )
                        ins = int(res.get("inserted", 0) or 0)
                        upd = int(res.get("updated", 0) or 0)
                        if ins > 0 or upd > 0:
                            logger.info(
                                "Auto-Sync Waskita 1 Jam selesai untuk Guild %s: +%d tugas baru, %d diperbarui.",
                                gid,
                                ins,
                                upd,
                            )
                            await self._notify_web(gid)
                except Exception as exc:
                    logger.debug("Auto-Sync Waskita 1 Jam dilewati dengan catatan: %s", exc)
                await asyncio.sleep(3600.0)

        async def _daily_0001_wib_reminder_loop(self) -> None:
            """
            Mengirim pengingat tugas akademik & Waskita beserta file lampiran modulnya ke channel Discord:
            1. Setiap hari tepat pukul 00:01 AM WIB (Asia/Jakarta, UTC+7) untuk seluruh tugas aktif.
            2. Pengingat H-3 Hari, H-6 Jam, dan H-1 Jam sebelum tenggat waktu.
            """
            wib_tz = ZoneInfo("Asia/Jakarta")
            await asyncio.sleep(8.0)
            while not self.is_closed():
                try:
                    now_utc = datetime.now(timezone.utc)
                    now_wib = now_utc.astimezone(wib_tz)
                    today_wib = now_wib.strftime("%Y-%m-%d")

                    for g in self.guilds:
                        gid = str(g.id)
                        ch_id = self._get_guild_task_channel_id(gid)
                        if not ch_id or not ch_id.isdigit():
                            continue

                        # 1. Evaluasi Jadwal Pengingat Harian Pukul 00:01 WIB
                        if (now_wib.hour == 0 and now_wib.minute >= 1) or not getattr(self, '_v52_startup_reminder_checked', False):
                            is_main_srv = str(gid).strip() == str(settings.main_guild_id or "1428666546942902294").strip()
                            saved_ical = academy_service.get_guild_saved_ical_url(gid)
                            if saved_ical or (is_main_srv and (settings.moodle_ical_url or (settings.moodle_username and settings.moodle_password))):
                                try:
                                    await asyncio.to_thread(
                                        academy_service.sync_moodle_ics_content,
                                        gid,
                                        "",
                                        "Sync 00:01 WIB",
                                        saved_ical,
                                        "",
                                        "",
                                        "",
                                        False,
                                    )
                                except Exception:
                                    pass

                            unsent_tasks = academy_service.filter_unsent_daily_reminder_tasks(
                                guild_id=gid,
                                date_wib_str=today_wib,
                                now=now_utc,
                            )
                            if unsent_tasks:
                                channel = await self._resolve_discord_text_channel(g, ch_id)
                                if channel and hasattr(channel, "send"):
                                    daily_files, mod_metas = _collect_task_module_files(
                                        gid,
                                        task_ids=[t.task_id for t in unsent_tasks],
                                    )
                                    daily_emb = build_daily_task_reminder_embed(
                                        tasks=unsent_tasks,
                                        date_wib_str=today_wib,
                                        now_ref=now_utc,
                                        module_metas=mod_metas,
                                    )
                                    if daily_files:
                                        await channel.send(embed=daily_emb, files=daily_files)
                                    else:
                                        await channel.send(embed=daily_emb)
                                    academy_service.mark_daily_reminder_sent(
                                        guild_id=gid,
                                        task_ids=[t.task_id for t in unsent_tasks],
                                        channel_id=ch_id,
                                        date_wib_str=today_wib,
                                    )
                                    logger.info(
                                        "Berhasil mengirim Pengingat Tugas Harian 00:01 WIB (%d tugas) ke channel %s di Guild %s.",
                                        len(unsent_tasks),
                                        ch_id,
                                        gid,
                                    )

                        self._v52_startup_reminder_checked = True

                        # 2. Evaluasi Pengingat Bertahap (H-3d, H-6h, H-1h)
                        due_list = academy_service.evaluate_due_reminders(gid, now=now_utc)
                        if due_list:
                            channel = await self._resolve_discord_text_channel(g, ch_id)
                            if channel and hasattr(channel, "send"):
                                for item in due_list:
                                    dl_str, countdown_str = _format_wib_deadline_and_countdown(
                                        item["deadline_iso"], now_ref=now_utc
                                    )
                                    stage_files, stage_mod_metas = _collect_task_module_files(
                                        gid,
                                        task_ids=[item["task_id"]],
                                    )
                                    stage_emb = build_stage_deadline_alert_embed(
                                        item=item,
                                        dl_str=dl_str,
                                        countdown_str=countdown_str,
                                        stage_mod_metas=stage_mod_metas,
                                    )
                                    if stage_files:
                                        await channel.send(embed=stage_emb, files=stage_files)
                                    else:
                                        await channel.send(embed=stage_emb)
                    if int(time.monotonic()) % 180 < 25:
                        optimize_process_memory(queue_service)
                except Exception as exc:
                    logger.debug("Loop pengingat harian selesai dengan catatan: %s", exc)
                await asyncio.sleep(20.0)

        async def ensure_voice_connected(
            self,
            guild_id: str,
            preferred_channel_id: Optional[str] = None,
            requester_user_id: Optional[str] = None,
        ) -> Optional[discord.VoiceClient]:
            guild = self.get_guild(int(guild_id)) if guild_id and str(guild_id).isdigit() else None
            if not guild:
                logger.warning("Guild %s tidak ditemukan saat akan join voice.", guild_id)
                return None

            st = queue_service.get_state(guild_id)
            vc: Optional[discord.VoiceClient] = guild.voice_client  # type: ignore

            # 1. JIKA BOT SUDAH CONNECT DI VOICE:
            # Jangan pernah pindah channel sendiri (kecuali dipindah manual oleh user di Discord)!
            if vc is not None:
                if vc.is_connected():
                    if vc.channel:
                        st.voice_channel_id = str(vc.channel.id)
                        st.voice_channel_name = vc.channel.name
                    return vc

                # Tunggu hingga 5 detik jika discord.py sedang auto-reconnect internal (code 1006)
                for _ in range(20):
                    await asyncio.sleep(0.25)
                    vc_check: Optional[discord.VoiceClient] = guild.voice_client  # type: ignore
                    if vc_check and vc_check.is_connected():
                        if vc_check.channel:
                            st.voice_channel_id = str(vc_check.channel.id)
                            st.voice_channel_name = vc_check.channel.name
                        return vc_check

                try:
                    await vc.disconnect(force=True)
                    await asyncio.sleep(0.6)
                except Exception:
                    pass

            # 2. JIKA BOT BELUM CONNECT DI VOICE:
            # HANYA boleh join ke Voice Channel tempat si peminta lagu (requester) berada!
            # Tidak boleh nyelonong ke Voice Channel teman/orang lain jika requester tidak di voice.
            target_channel: Optional[discord.VoiceChannel] = None

            if requester_user_id and str(requester_user_id).isdigit():
                member = guild.get_member(int(requester_user_id))
                if not member:
                    try:
                        member = await guild.fetch_member(int(requester_user_id))
                    except Exception:
                        member = None
                if member and member.voice and isinstance(member.voice.channel, discord.VoiceChannel):
                    target_channel = member.voice.channel

            # Hanya izinkan reconnect otomatis ke channel terakhir jika sedang Autoplay / Mode 24/7
            # DAN di channel tersebut masih ada pendengar (manusia) atau Mode 24/7 aktif.
            if not target_channel and preferred_channel_id and str(preferred_channel_id).isdigit():
                ch = guild.get_channel(int(preferred_channel_id))
                if isinstance(ch, discord.VoiceChannel):
                    if st.mode_247 or any(not m.bot for m in ch.members):
                        target_channel = ch

            if not target_channel:
                for vc_cand in getattr(guild, "voice_channels", []) or []:
                    if any(not getattr(m, "bot", False) for m in getattr(vc_cand, "members", [])):
                        target_channel = vc_cand
                        break

            if not target_channel:
                logger.info(
                    "Batal join voice di Guild %s: Requester (%s) sedang tidak berada di Voice Channel.",
                    guild.name,
                    requester_user_id,
                )
                return None

            st.voice_channel_id = str(target_channel.id)
            st.voice_channel_name = target_channel.name

            try:
                vc = await target_channel.connect(timeout=15.0, reconnect=True, self_deaf=True)
                logger.info(
                    "Berhasil bergabung ke Voice Channel '%s' (ID: %s) di server %s.",
                    target_channel.name,
                    target_channel.id,
                    guild.name,
                )
                return vc
            except Exception as exc:
                logger.error(
                    "Gagal menghubungkan ke Voice Channel '%s' (ID: %s): %s",
                    target_channel.name,
                    target_channel.id,
                    exc,
                )
                return None

        async def start_or_sync_voice_playback(
            self,
            guild_id: str,
            requester_user_id: Optional[str] = None,
            seek_seconds: int = 0,
            force_restart: bool = False,
        ) -> bool:
            st = queue_service.get_state(guild_id)
            track = st.current_track
            if not track or (not st.is_playing and not st.is_paused):
                return False

            target_item_id = track.item_id
            sync_key = f"{target_item_id}:{int(seek_seconds)}:{int(st.volume)}"

            guild_obj = self.get_guild(int(guild_id)) if guild_id.isdigit() else None
            vc_existing: Optional[discord.VoiceClient] = guild_obj.voice_client if guild_obj else None  # type: ignore

            if self._syncing_track_key.get(guild_id) == sync_key:
                return True

            if not force_restart:
                if (
                    seek_seconds == 0
                    and self._active_vc_track_id.get(guild_id) == target_item_id
                    and self._active_vc_volume.get(guild_id, st.volume) == st.volume
                    and vc_existing
                    and vc_existing.is_connected()
                    and (vc_existing.is_playing() or vc_existing.is_paused())
                ):
                    return True

            self._syncing_track_key[guild_id] = sync_key
            self._last_sync_attempt[guild_id] = time.monotonic()
            self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
            my_gen = self._playback_gen[guild_id]
            st.is_loading_stream = True

            if vc_existing and (vc_existing.is_playing() or vc_existing.is_paused()):
                if self._active_vc_track_id.get(guild_id) != target_item_id or force_restart or seek_seconds > 0:
                    self._active_vc_track_id.pop(guild_id, None)
                    vc_existing.stop()

            await self._notify_web(guild_id)

            try:
                stream_url = track.stream_url if not _needs_stream_extraction(track.stream_url) else ""
                if not stream_url:
                    target_query = (
                        track.source_url
                        if track.source_url
                        and ("youtube.com/watch" in track.source_url or "youtu.be/" in track.source_url)
                        else f"ytsearch1:{track.title} {track.artist} official audio"
                    )
                    info = await asyncio.to_thread(extract_playable_stream_ytdlp, target_query)
                    if info and info.get("stream_url") and not _needs_stream_extraction(str(info["stream_url"])):
                        stream_url = str(info["stream_url"])
                        track.stream_url = stream_url
                        if info.get("user_agent"):
                            self._track_user_agents[track.item_id] = str(info["user_agent"])
                        if info.get("duration_sec") and int(info["duration_sec"]) > 0:
                            track.duration_sec = int(info["duration_sec"])
                        if info.get("thumbnail_url") and not track.thumbnail_url:
                            track.thumbnail_url = str(info["thumbnail_url"])

                if not stream_url and self._playback_gen.get(guild_id) == my_gen:
                    yt_alt = await asyncio.to_thread(
                        _fetch_youtube_alt_stream_fallback, track.title, track.artist
                    )
                    if yt_alt and yt_alt.get("stream_url"):
                        stream_url = str(yt_alt["stream_url"])
                        track.stream_url = stream_url
                        if yt_alt.get("duration_sec") and int(yt_alt["duration_sec"]) > 0:
                            track.duration_sec = int(yt_alt["duration_sec"])
                        if yt_alt.get("thumbnail_url") and not track.thumbnail_url:
                            track.thumbnail_url = str(yt_alt["thumbnail_url"])

                if (
                    self._playback_gen.get(guild_id) != my_gen
                    or not st.current_track
                    or st.current_track.item_id != target_item_id
                    or (not st.is_playing and not st.is_paused)
                ):
                    return False

                if not stream_url:
                    logger.warning("Stream tidak ditemukan untuk lagu '%s', melewati ke lagu berikutnya.", track.title)
                    asyncio.create_task(self._handle_track_finished(guild_id, my_gen))
                    return False

                async with self._get_lock(guild_id):
                    if (
                        self._playback_gen.get(guild_id) != my_gen
                        or not st.current_track
                        or st.current_track.item_id != target_item_id
                        or (not st.is_playing and not st.is_paused)
                    ):
                        return False

                    req_uid = requester_user_id or track.requester_id or st.host_user_id
                    vc = await self.ensure_voice_connected(guild_id, st.voice_channel_id, req_uid)
                    if not vc:
                        return False

                    ffmpeg_bin = shutil.which("ffmpeg")
                    if not ffmpeg_bin:
                        logger.error("Binary ffmpeg tidak ditemukan di PATH kontainer!")
                        return False

                    is_local_file = False
                    try:
                        is_local_file = Path(stream_url).is_file() and Path(stream_url).stat().st_size > 4096
                    except Exception:
                        is_local_file = False

                    if is_local_file:
                        before_opts = "-thread_queue_size 512 -probesize 64k -analyzeduration 500000 -nostdin"
                        if seek_seconds > 0 and track.source_type != "radio":
                            before_opts = f"-ss {int(seek_seconds)} {before_opts}"
                    else:
                        ua_val = (
                            self._track_user_agents.get(track.item_id)
                            or DEFAULT_STREAM_USER_AGENT
                        ).replace('"', "")
                        before_opts = (
                            f'-user_agent "{ua_val}" '
                            "-reconnect 1 -reconnect_streamed 1 "
                            "-reconnect_on_network_error 1 -reconnect_on_http_error 4xx,5xx "
                            "-reconnect_delay_max 2 -rw_timeout 8000000 "
                            "-thread_queue_size 512 -probesize 128k -nostdin"
                        )
                        if seek_seconds > 0 and track.source_type != "radio":
                            before_opts = f"-ss {int(seek_seconds)} {before_opts}"

                    vol_float = max(0.01, min(1.0, st.volume / 100.0))
                    af_parts = []
                    if st.volume != 100:
                        af_parts.append(f"volume={vol_float:.2f}")
                    active_filter = str(getattr(st, "audio_filter", "normal") or "normal").lower().strip()
                    filter_map = {
                        "bassboost": "bass=g=10:f=110:w=0.6,dynaudnorm=f=150",
                        "nightcore": "asetrate=48000*1.22,aresample=48000,bass=g=3",
                        "vaporwave": "asetrate=48000*0.84,aresample=48000,aecho=0.8:0.88:50:0.35",
                        "8d": "apulsator=hz=0.125,stereowiden=delay=20:feedback=0.3",
                        "lofi": "lowpass=f=3800,highpass=f=120,aecho=0.8:0.85:40:0.25",
                        "karaoke": "stereotools=mlev=0.03",
                        "treble": "treble=g=8:f=3500,dynaudnorm=f=150",
                    }
                    if active_filter in filter_map:
                        af_parts.append(filter_map[active_filter])
                    af_parts.append("aresample=async=1:min_hard_comp=0.100000:first_pts=0")
                    filter_chain = ",".join(af_parts)
                    options = (
                        f'-vn -compression_level 2 -frame_duration 20 -vbr on '
                        f'-application audio -threads 1 -bufsize 256k -filter:a "{filter_chain}"'
                    )

                    if vc.is_playing() or vc.is_paused():
                        vc.stop()

                    def _after_track(err: Optional[Exception]) -> None:
                        if err:
                            logger.warning("FFmpeg playback error di guild %s: %s", guild_id, err)
                            if track.source_url:
                                invalidate_stream_cache(track.source_url)
                        if self._playback_gen.get(guild_id) != my_gen:
                            return
                        if self.loop and self.loop.is_running():
                            asyncio.run_coroutine_threadsafe(
                                self._handle_track_finished(guild_id, my_gen), self.loop
                            )

                    audio_source = discord.FFmpegOpusAudio(
                        stream_url,
                        bitrate=128,
                        executable=ffmpeg_bin,
                        before_options=before_opts,
                        options=options,
                    )
                    vc.play(audio_source, after=_after_track)
                    if st.is_paused:
                        vc.pause()

                    self._active_vc_track_id[guild_id] = track.item_id
                    self._active_vc_volume[guild_id] = st.volume
                    self._last_sync_attempt[guild_id] = time.monotonic()
                    self._track_started_mono[guild_id] = time.monotonic() - float(seek_seconds)
                    self._track_pause_mono.pop(guild_id, None)
                    st.position_sec = int(seek_seconds)
                    st.is_loading_stream = False
                    await self._notify_web(guild_id)
                    self._schedule_prefetch(guild_id)
                    logger.info(
                        "Memutar audio '%s — %s' di Voice Channel '%s' (buffer=4096, opus_lvl=4).",
                        track.title,
                        track.artist,
                        st.voice_channel_name,
                    )
                    return True
            except Exception as exc:
                logger.error("Gagal memutar FFmpegOpusAudio: %s", exc)
                return False
            finally:
                if self._syncing_track_key.get(guild_id) == sync_key:
                    self._syncing_track_key.pop(guild_id, None)
                if self._playback_gen.get(guild_id) == my_gen:
                    st.is_loading_stream = False

        async def _handle_track_finished(self, guild_id: str, gen_id: Optional[int] = None) -> None:
            if gen_id is not None and self._playback_gen.get(guild_id) != gen_id:
                return
            vc_guild = self.get_guild(int(guild_id)) if guild_id.isdigit() else None
            vc: Optional[discord.VoiceClient] = vc_guild.voice_client if vc_guild else None  # type: ignore
            if gen_id is None and vc and (vc.is_playing() or vc.is_paused()):
                return

            self._active_vc_track_id.pop(guild_id, None)
            self._syncing_track_key.pop(guild_id, None)
            self._last_sync_attempt[guild_id] = time.monotonic()

            st = queue_service.get_state(guild_id)
            if (
                st.autoplay
                and not st.queue
                and st.loop_mode != "one"
                and not queue_service.prefetched_autoplay.get(guild_id)
            ):
                seed_tr = st.current_track or st.last_played_track
                if seed_tr is not None:
                    try:
                        dyn_cands = await asyncio.to_thread(
                            queue_service._build_default_autoplay_candidates,
                            guild_id,
                            seed_tr,
                            True,
                        )
                        if dyn_cands:
                            queue_service.set_prefetched_autoplay(guild_id, dyn_cands)
                    except Exception:
                        pass

            next_item = queue_service.advance_track(guild_id)
            if next_item:
                if getattr(next_item, "is_autoplay", False):
                    logger.info(
                        "Autoplay memutar lagu lanjutan '%s — %s' di Guild %s.",
                        next_item.title,
                        next_item.artist,
                        guild_id,
                    )
                asyncio.create_task(self.start_or_sync_voice_playback(guild_id, next_item.requester_id))
                asyncio.create_task(self._announce_next_track_to_channel(guild_id, next_item))
            else:
                await self._notify_web(guild_id)

        async def apply_web_control(self, guild_id: str, action: str, value: Any = None) -> None:
            guild = self.get_guild(int(guild_id)) if guild_id.isdigit() else None
            if not guild:
                return
            vc: Optional[discord.VoiceClient] = guild.voice_client  # type: ignore
            st = queue_service.get_state(guild_id)

            if action == "pause":
                self._track_pause_mono[guild_id] = time.monotonic()
                if vc and vc.is_playing():
                    vc.pause()
            elif action == "resume":
                p_mono = self._track_pause_mono.pop(guild_id, None)
                if p_mono is not None and guild_id in self._track_started_mono:
                    self._track_started_mono[guild_id] += (time.monotonic() - p_mono)
                if vc and vc.is_paused():
                    vc.resume()
                elif st.current_track:
                    await self.start_or_sync_voice_playback(guild_id, seek_seconds=st.position_sec)
            elif action == "stop":
                self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
                self._active_vc_track_id.pop(guild_id, None)
                self._active_vc_volume.pop(guild_id, None)
                self._syncing_track_key.pop(guild_id, None)
                st.is_loading_stream = False
                if vc:
                    if vc.is_playing() or vc.is_paused():
                        vc.stop()
                    if not st.mode_247 and vc.is_connected():
                        await vc.disconnect(force=True)
            elif action == "skip":
                if st.current_track:
                    await self.start_or_sync_voice_playback(guild_id, st.current_track.requester_id)
                elif vc and (vc.is_playing() or vc.is_paused()):
                    self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
                    self._active_vc_track_id.pop(guild_id, None)
                    vc.stop()
            elif action == "volume" and st.current_track:
                if (
                    self._active_vc_track_id.get(guild_id) == st.current_track.item_id
                    and self._active_vc_volume.get(guild_id) == st.volume
                    and vc
                    and (vc.is_playing() or vc.is_paused())
                ):
                    await self._notify_web(guild_id)
                    return
                await self.start_or_sync_voice_playback(
                    guild_id,
                    st.current_track.requester_id,
                    seek_seconds=st.position_sec,
                    force_restart=True,
                )
            elif action in ("seek", "filter", "replay") and st.current_track:
                await self.start_or_sync_voice_playback(
                    guild_id,
                    st.current_track.requester_id,
                    seek_seconds=st.position_sec,
                    force_restart=True,
                )
            await self._notify_web(guild_id)

        async def on_member_join(self, member: discord.Member) -> None:
            if getattr(member, "bot", False) or not getattr(member, "guild", None):
                return
            gid = str(member.guild.id)
            cfg = self._get_guild_full_settings(gid)
            # 1. Koya Auto-Role
            autorole_id = str(cfg.get("autorole_id") or "").strip()
            if autorole_id.isdigit() and hasattr(member.guild, "get_role"):
                role_obj = member.guild.get_role(int(autorole_id))
                if role_obj and hasattr(member, "add_roles"):
                    try:
                        await member.add_roles(role_obj, reason="Athenaa Auto-Role on Join")
                    except Exception:
                        pass
            # 2. Koya Welcome Card Embed
            if int(cfg.get("welcome_enabled") or 0) == 1:
                w_ch_id = str(cfg.get("welcome_channel_id") or cfg.get("music_channel_id") or "").strip()
                if w_ch_id.isdigit():
                    ch = await self._resolve_discord_text_channel(member.guild, w_ch_id)
                    if ch and hasattr(ch, "send"):
                        m_count = getattr(member.guild, "member_count", None) or len(getattr(member.guild, "members", []))
                        raw_tpl = str(
                            cfg.get("welcome_message")
                            or "Selamat datang {user} di **{server}**! Semoga betah ya (Member #{count})."
                        )
                        formatted_msg = (
                            raw_tpl.replace("{user}", getattr(member, "mention", member.display_name))
                            .replace("{server}", member.guild.name)
                            .replace("{count}", str(m_count))
                        )
                        w_emb = _make_embed(
                            title=f"👋 Selamat Datang di {member.guild.name}!",
                            description=formatted_msg,
                            color=0x9E7EB5,
                            category_label=f"Athenaa Welcomer • Member #{m_count}",
                        )
                        try:
                            await ch.send(embed=w_emb)
                        except Exception:
                            pass

        async def on_member_remove(self, member: discord.Member) -> None:
            if getattr(member, "bot", False) or not getattr(member, "guild", None):
                return
            gid = str(member.guild.id)
            cfg = self._get_guild_full_settings(gid)
            if int(cfg.get("goodbye_enabled") or 0) == 1:
                g_ch_id = str(cfg.get("welcome_channel_id") or cfg.get("modlog_channel_id") or "").strip()
                if g_ch_id.isdigit():
                    ch = await self._resolve_discord_text_channel(member.guild, g_ch_id)
                    if ch and hasattr(ch, "send"):
                        raw_tpl = str(
                            cfg.get("goodbye_message")
                            or "Sampai jumpa **{user}**, terima kasih sudah bergabung di {server}."
                        )
                        formatted_msg = (
                            raw_tpl.replace("{user}", member.display_name)
                            .replace("{server}", member.guild.name)
                        )
                        g_emb = _make_embed(
                            title=f"👋 Anggota Keluar dari {member.guild.name}",
                            description=formatted_msg,
                            color=0xF59E0B,
                            category_label="Athenaa Server Greeter",
                        )
                        try:
                            await ch.send(embed=g_emb)
                        except Exception:
                            pass

        async def on_message(self, message: discord.Message) -> None:
            if message.author.bot or not message.guild:
                return

            # v8.0: Cek jawaban Game Tebak Lagu aktif di channel ini
            q_map = getattr(self, "_active_quiz_games", None)
            if isinstance(q_map, dict):
                q_active = q_map.get(str(message.channel.id))
                if q_active and q_active.get("current_answer") and not q_active.get("winner_info"):
                    q_t, q_a = q_active["current_answer"]
                    checker = getattr(self, "_check_quiz_guess", None)
                    if callable(checker) and checker(message.content or "", q_t, q_a):
                        q_active["winner_info"] = (message.author.id, message.author.display_name)
                        ev = q_active.get("winner_event")
                        if ev:
                            ev.set()
                        return

            # v8.0: Cek Natural Reminder saat bot di-mention (`@Athena ingetin ...`)
            if self.user and self.user.mentioned_in(message):
                parsed_rem = parse_natural_reminder(message.content or "")
                if parsed_rem is not None:
                    rem_utc, rem_msg = parsed_rem
                    rem_id = db_manager.create_user_reminder(
                        guild_id=str(message.guild.id),
                        channel_id=str(message.channel.id),
                        user_id=str(message.author.id),
                        username=message.author.display_name,
                        message=rem_msg,
                        remind_at_iso=rem_utc.isoformat(),
                    )
                    wib_str = rem_utc.astimezone(timezone(timedelta(hours=7))).strftime("%d %b %Y, %H:%M WIB")
                    try:
                        await message.reply(
                            embed=_make_embed(
                                title="Pengingat Tersimpan",
                                description=f"Siap! Aku akan mengingatkanmu pada **{wib_str}**:\n> {rem_msg}",
                                color=0x9E7EB5,
                                category_label=f"Natural Reminder • #{rem_id}",
                            ),
                            mention_author=False,
                        )
                    except Exception:
                        pass
                    return
            msg_txt = (message.content or "").strip()
            if msg_txt.lower() in ("!help", "!bantuan", "/help"):
                await message.channel.send(
                    embed=_build_help_embed_by_category("all", str(message.guild.id)),
                    view=HelpCategoryView(str(message.guild.id)),
                )
                return
            if msg_txt.lower() == "!sync":
                perms_s = getattr(message.author, "guild_permissions", None)
                if getattr(perms_s, "administrator", False) or str(message.author.id) == str(settings.owner_discord_id or ""):
                    try:
                        synced = await self.tree.sync()
                        await message.reply(f"✅ Berhasil menyinkronkan **{len(synced)}** global slash commands ke Discord!", mention_author=False)
                    except Exception as _se:
                        await message.reply(f"❌ Gagal sync slash commands: `{_se}`", mention_author=False)
                return
            if msg_txt.lower() in ("!ram", "!ram_clean"):
                perms_r = getattr(message.author, "guild_permissions", None)
                if not (getattr(perms_r, "administrator", False) or str(message.author.id) == str(settings.owner_discord_id or "")):
                    return
                res_m = optimize_process_memory(queue_service)
                await message.channel.send(
                    embed=_make_embed(
                        title="🧹 Optimasi RAM Kontainer Selesai",
                        description=f"RAM Sebelum: `{res_m['before_mb']} MB` ➔ Sesudah: `{res_m['after_mb']} MB` (Hemat `{res_m['freed_mb']} MB`).",
                        color=0x9E7EB5,
                    )
                )
                return
            guild_id = str(message.guild.id)
            user_id = str(message.author.id)
            perms_author = getattr(message.author, "guild_permissions", None)
            is_member_admin = bool(
                getattr(perms_author, "administrator", False)
                or getattr(perms_author, "manage_messages", False)
                or user_id == str(settings.owner_discord_id or "")
            )
            guild_cfg = self._get_guild_full_settings(guild_id)

            # A. Evaluasi AutoMod & Chat Sensor lebih dulu (tidak bisa di-bypass dengan mention @Athena!)
            bot_uid = str(getattr(self.user, "id", "") or settings.discord_client_id or "")
            mentioned_uid_list = [str(getattr(m, "id", "")) for m in (message.mentions or [])]

            violated, _viol_reason = evaluate_automod_message(msg_txt, guild_cfg, is_admin=is_member_admin)
            if violated:
                try:
                    await message.delete()
                except Exception:
                    pass
                return

            # B. Evaluasi AI Chatbot & Perintah Musik Natural (WAJIB Mention @Athena)
            bot_uid = str(getattr(self.user, "id", "") or settings.discord_client_id or "")
            mentioned_uid_list = [str(getattr(m, "id", "")) for m in (message.mentions or [])]
            if (
                int(guild_cfg.get("ai_chat_enabled", 1) or 1) == 1
                and should_respond_to_message(msg_txt, bot_uid, mentioned_uid_list)
            ):
                from app.services.ai_assistant_service import check_ai_mention_cooldown
                cd_ok, cd_rem = check_ai_mention_cooldown(user_id, cooldown_sec=3.0)
                if not cd_ok:
                    return
                ch_id_str = str(message.channel.id)
                _from_pending_state = False
                pending_resolved = resolve_pending_channel_state(ch_id_str, user_id, msg_txt, bot_uid)
                if pending_resolved is not None:
                    if pending_resolved.get("cancelled"):
                        await message.reply("Oke bos, gak jadi diputar yaa~")
                        return
                    mention_actions = pending_resolved.get("actions") or []
                    _from_pending_state = True
                else:
                    mention_actions = extract_mention_actions(msg_txt, bot_uid)
                    if (
                        len(mention_actions) == 1
                        and mention_actions[0][0] == "chat_search"
                        and any(
                            kw in msg_txt.lower()
                            for kw in ("lagu", "musik", "queue", "antrean", "filter", "efek", "volume", "skip", "pause", "stop", "autoplay", "tugas", "radio", "lirik")
                        )
                    ):
                        ai_planned_actions = await asyncio.to_thread(
                            plan_actions_with_gemini_if_needed, msg_txt, bot_uid, guild_id, ch_id_str
                        )
                        if ai_planned_actions:
                            mention_actions = ai_planned_actions
                for _act_idx, (intent_type, extracted_query) in enumerate(mention_actions):
                    _has_more_actions = _act_idx < (len(mention_actions) - 1)


                    # 0. Jika user komplain "mana, kok gak ke play musik nya" -> Ambil lagu terakhir dari memori channel!
                    if intent_type == "retry_last_music":
                        recovered_song = get_last_requested_song_in_channel(ch_id_str)
                        if recovered_song:
                            intent_type = "play_music"
                            extracted_query = recovered_song
                        else:
                            await message.reply("Lagu yang mana nih bos? Coba ketik lagi judul lagunya biar langsung ku puterin sekarang~")
                            continue

                    if intent_type == "ambiguous_clarify":
                        save_pending_channel_state(
                            guild_id=guild_id,
                            channel_id=ch_id_str,
                            user_id=user_id,
                            pending_type="clarify_intent",
                            original_message=msg_txt,
                            candidates=[],
                            remaining_actions=mention_actions[_act_idx + 1 :],
                        )
                        await message.reply(
                            "Mau diapain nih bos? Sebutin lebih spesifik yuk, misalnya **skip lagu**, **filter bassboost**, **volume 80**, atau **hapus lagu nomor 2**~"
                        )
                        return

                    # 1. Sapaan kalem cewek (0 token API)
                    if intent_type == "greeting":
                        greet_reply = random.choice(CALM_GIRL_GREETINGS)
                        await message.reply(greet_reply)
                        continue

                    # 2. Perintah Bantuan / Help via Mention
                    if intent_type == "cmd_help":
                        await message.reply(
                            content="Ini daftar panduan lengkap aku yaa kak, tinggal pilih kategorinya di bawah~",
                            embed=_build_help_embed_by_category("all", guild_id),
                            view=HelpCategoryView(guild_id),
                        )
                        continue

                    # 3. Perintah Autoplay ON/OFF via Mention
                    if intent_type == "cmd_autoplay":
                        turn_on = extracted_query == "on"
                        queue_service.control_playback(
                            guild_id=guild_id,
                            action="autoplay",
                            value=turn_on,
                            actor_id=user_id,
                            is_admin=True,
                        )
                        if turn_on:
                            self._schedule_prefetch(guild_id)
                        asyncio.create_task(self._notify_web(guild_id))
                        status_str = "dinyalakan (ON) ✨" if turn_on else "dimatikan (OFF) ⏹️"
                        await message.reply(
                            f"Oke kak {message.author.mention}~ Mode **AI Smart Autoplay** udah aku **{status_str}** yaa. "
                            f"{'Nanti kalau antrean habis, aku pilihin lagu yang se-vibe otomatis~' if turn_on else ''}"
                        )
                        continue

                    # 4. Perintah Mode 24/7 via Mention
                    if intent_type == "cmd_247":
                        turn_on = extracted_query == "on"
                        queue_service.control_playback(
                            guild_id=guild_id,
                            action="mode_247",
                            value=turn_on,
                            actor_id=user_id,
                            is_admin=True,
                        )
                        asyncio.create_task(self._notify_web(guild_id))
                        await message.reply(
                            f"Siap kak~ Mode **24/7 Standby Voice** udah aku **{'aktifkan' if turn_on else 'nonaktifkan'}** yaa."
                        )
                        continue

                    # 5. Perintah Buka Queue / Antrean via Mention
                    if intent_type == "cmd_queue":
                        st_q = queue_service.get_state(guild_id)
                        if not st_q.current_track and not st_q.queue:
                            await message.reply("Antrean musik di server ini masih kosong nih kak~ Kalau mau nyetel lagu tinggal bilang aja ke aku yaa.")
                            continue
                        q_lines = []
                        if st_q.current_track:
                            q_lines.append(f"🎧 **Sedang Diputar:** **{st_q.current_track.title}** — *{st_q.current_track.artist}*")
                        for idx_q, q_tr in enumerate(st_q.queue[:10], start=1):
                            q_lines.append(f"`#{idx_q}` **{q_tr.title}** — *{q_tr.artist}* (`{_format_mmss(q_tr.duration_sec)}`)")
                        q_emb = _make_embed(
                            title=f"📜 Daftar Antrean Musik ({len(st_q.queue)} Lagu)",
                            description="\n".join(q_lines),
                            color=0xDC95FF,
                            category_label=f"Athenaa Queue • Autoplay: {'ON' if st_q.autoplay else 'OFF'}",
                        )
                        await message.reply(content="Ini daftar antrean musik sekarang yaa kak~", embed=q_emb, view=MusicPlayerControlView(guild_id))
                        continue

                    # 6. Perintah Skip (1 atau N lagu) / NowPlaying / History / Skipto / Remove / Grab / Volume / Radio / Lyrics
                    if intent_type == "cmd_skip":
                        skip_n = max(1, min(10, int(extracted_query) if str(extracted_query).isdigit() else 1))
                        st_sk = queue_service.get_state(guild_id)
                        for _ in range(max(0, skip_n - 1)):
                            if st_sk.queue:
                                st_sk.queue.pop(0)
                        await self._handle_track_finished(guild_id)
                        await message.reply(
                            f"Oke bos, udah aku skip **{skip_n} lagu** ke antrean berikutnya yaa~ ⏭️"
                            if skip_n > 1
                            else "Oke bos, lagunya udah aku skip ke lagu berikutnya yaa~ ⏭️"
                        )
                        continue
                    if intent_type == "cmd_nowplaying":
                        st_np = queue_service.get_state(guild_id)
                        if not st_np.current_track:
                            await message.reply("Sekarang lagi gak ada lagu yang diputar nih bos~")
                            continue
                        tr_np = st_np.current_track
                        await message.reply(
                            f"🎧 Lagi muter **{tr_np.title}** — *{tr_np.artist}* (`{_format_mmss(st_np.position_sec)}/{_format_mmss(tr_np.duration_sec)}`, Volume `{st_np.volume}%`)."
                        )
                        continue
                    if intent_type == "cmd_history":
                        hist_items = queue_service.get_history(guild_id, limit=5) if hasattr(queue_service, "get_history") else []
                        if not hist_items:
                            await message.reply("Belum ada riwayat lagu yang baru diputar di server ini bos~")
                            continue
                        h_txt = "\n".join(f"`#{i}` **{h.title}** — *{h.artist}*" for i, h in enumerate(hist_items[:5], 1))
                        await message.reply(f"🕘 **Riwayat Lagu Terakhir:**\n{h_txt}")
                        continue
                    if intent_type == "cmd_volume_info":
                        st_vi = queue_service.get_state(guild_id)
                        await message.reply(f"🔊 Volume suara saat ini di **{st_vi.volume}%** yaa~")
                        continue
                    if intent_type == "cmd_skipto":
                        pos_s = max(1, int(extracted_query) if str(extracted_query).isdigit() else 1)
                        st_st = queue_service.get_state(guild_id)
                        if pos_s > len(st_st.queue):
                            await message.reply(f"Di antrean cuma ada **{len(st_st.queue)} lagu** nih bos, nomor `{pos_s}` kejauhan~")
                            continue
                        for _ in range(pos_s - 1):
                            if st_st.queue:
                                st_st.queue.pop(0)
                        await self._handle_track_finished(guild_id)
                        await message.reply(f"Siap, langsung lompat ke lagu antrean nomor **#{pos_s}** yaa~ ⏭️")
                        continue
                    if intent_type == "cmd_remove":
                        pos_r = max(1, int(extracted_query) if str(extracted_query).isdigit() else 1)
                        st_rm = queue_service.get_state(guild_id)
                        if pos_r > len(st_rm.queue):
                            await message.reply(f"Nomor `{pos_r}` gak ada di antrean bos, total antrean cuma **{len(st_rm.queue)} lagu**.")
                            continue
                        removed_tr = st_rm.queue.pop(pos_r - 1)
                        asyncio.create_task(self._notify_web(guild_id))
                        await message.reply(f"Oke, lagu **{removed_tr.title}** di nomor `#{pos_r}` udah aku hapus dari antrean yaa~ 🗑️")
                        continue
                    if intent_type == "cmd_grab":
                        st_gr = queue_service.get_state(guild_id)
                        if not st_gr.current_track:
                            await message.reply("Gak ada lagu yang lagi diputar buat disimpan nih bos~")
                            continue
                        tr_gr = st_gr.current_track
                        try:
                            await message.author.send(f"🎵 **Lagu Disimpan:** **{tr_gr.title}** — *{tr_gr.artist}*\n🔗 {tr_gr.source_url}")
                            await message.reply("Detail lagunya udah aku kirim ke DM kamu yaa~ 📩")
                        except Exception:
                            await message.reply(f"DM kamu ketutup nih, ini link lagunya: {tr_gr.source_url}")
                        continue
                    if intent_type == "cmd_previous":
                        hist_prev = queue_service.get_history(guild_id, limit=2) if hasattr(queue_service, "get_history") else []
                        if not hist_prev:
                            await message.reply("Belum ada lagu sebelumnya di riwayat server ini bos~")
                            continue
                        prev_tr = hist_prev[0]
                        intent_type = "play_music"
                        extracted_query = f"{prev_tr.title} {prev_tr.artist}"
                    if intent_type == "cmd_lyrics":
                        st_ly = queue_service.get_state(guild_id)
                        lq_target = extracted_query or (f"{st_ly.current_track.title} {st_ly.current_track.artist}" if st_ly.current_track else "")
                        if not lq_target:
                            await message.reply("Sebutin judul lagunya atau puter musik dulu baru aku cariin liriknya~")
                            continue
                        lyr_txt = await asyncio.to_thread(fetch_synced_lyrics, lq_target)
                        if not lyr_txt:
                            await message.reply(f"Lirik untuk **{lq_target}** belum ketemu nih bos~")
                            continue
                        clean_lyr = re.sub(r"\[\d+:\d+(?:\.\d+)?\]\s*", "", lyr_txt).strip()[:1700]
                        await message.reply(f"🎤 **Lirik {lq_target}:**\n```\n{clean_lyr}\n```")
                        continue
                    if intent_type == "cmd_radio":
                        rq = str(extracted_query or "").lower()
                        matched_rad = next((r for r in VERIFIED_RADIO_STATIONS if rq in r["name"].lower() or rq in r["id"].lower()), VERIFIED_RADIO_STATIONS[0])
                        intent_type = "play_music"
                        extracted_query = matched_rad["stream_url"]
                    if intent_type in ("cmd_pause", "cmd_resume", "cmd_stop", "cmd_shuffle"):
                        act_map = {"cmd_pause": "pause", "cmd_resume": "resume", "cmd_stop": "stop", "cmd_shuffle": "shuffle"}
                        act = act_map[intent_type]
                        queue_service.control_playback(guild_id=guild_id, action=act, actor_id=user_id, is_admin=True)
                        await self.apply_web_control(guild_id, act)
                        msg_map = {
                            "pause": "Lagunya udah aku jeda dulu yaa kak~ ⏸️",
                            "resume": "Oke kak, lagunya udah aku lanjutin lagi yaa~ ▶️",
                            "stop": "Siap kak, musiknya udah aku hentikan dan antreannya udah dibersihkan yaa~ ⏹️",
                            "shuffle": "Urutan antrean lagunya udah aku acak yaa kak~ 🔀",
                        }
                        await message.reply(msg_map[act])
                        continue
                    if intent_type == "cmd_leave":
                        st_l = queue_service.get_state(guild_id)
                        st_l.mode_247 = False
                        queue_service.control_playback(guild_id=guild_id, action="stop", actor_id=user_id, is_admin=True)
                        if message.guild.voice_client:
                            try:
                                await message.guild.voice_client.disconnect(force=True)
                            except Exception:
                                pass
                        await self._notify_web(guild_id)
                        await message.reply("Oke kak, aku pamit keluar dari Voice Channel dulu yaa~ 👋")
                        continue
                    if intent_type == "cmd_filter":
                        st_f = queue_service.get_state(guild_id)
                        st_f.audio_filter = extracted_query
                        if st_f.current_track and (st_f.is_playing or st_f.is_paused):
                            asyncio.create_task(
                                self.start_or_sync_voice_playback(guild_id, user_id, seek_seconds=int(st_f.position_sec or 0), force_restart=True)
                            )
                        await message.reply(f"Siap kak~ Filter audio sekarang udah aku ganti ke **{extracted_query.upper()}** yaa 🎚️")
                        continue
                    if intent_type == "cmd_tugas":
                        wib_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta"))
                        tasks_m = academy_service.get_active_tasks_for_daily_reminder(guild_id)
                        if not tasks_m:
                            await message.reply("Saat ini belum ada tugas kuliah aktif yang tercatat di server ini kak~ 🎉")
                            continue
                        t_emb = build_daily_task_reminder_embed(tasks=tasks_m, date_wib_str=wib_now.strftime("%Y-%m-%d"), now_ref=wib_now)
                        await message.reply(content="Ini daftar tugas kuliah yang masih aktif yaa kak, semangat ngerjainnya~", embed=t_emb)
                        continue
                    if intent_type == "cmd_clear_memory":
                        clear_channel_chat_memory(ch_id_str)
                        await message.reply("Oke~ Ingatan obrolan kita di channel ini udah aku reset dari awal yaa.")
                        continue
                    if intent_type == "cmd_volume":
                        st_vc_vol = queue_service.get_state(guild_id)
                        if str(extracted_query).startswith(("+", "-")):
                            vol_v = max(1, min(100, int(st_vc_vol.volume or 80) + int(extracted_query)))
                        else:
                            vol_v = max(1, min(100, int(extracted_query) if str(extracted_query).isdigit() else 80))
                        queue_service.control_playback(guild_id=guild_id, action="volume", value=vol_v, actor_id=user_id, is_admin=True)
                        await self.apply_web_control(guild_id, "volume", vol_v)
                        await message.reply(f"Oke boskyuu, volume suara udah ku atur ke **{vol_v}%** yaa~ 🔊")
                        continue
                    if intent_type == "cmd_loop":
                        queue_service.control_playback(guild_id=guild_id, action="loop", value=extracted_query, actor_id=user_id, is_admin=True)
                        await self._notify_web(guild_id)
                        await message.reply(f"Siap, mode loop sekarang udah ku ganti ke **{extracted_query.upper()}** yaa~ 🔁")
                        continue
                    if intent_type == "cmd_replay":
                        st_rp = queue_service.get_state(guild_id)
                        if st_rp.current_track:
                            st_rp.position_sec = 0
                            asyncio.create_task(self.start_or_sync_voice_playback(guild_id, user_id, seek_seconds=0, force_restart=True))
                            await message.reply(f"Oke boskyuu, lagu **{st_rp.current_track.title}** ku puter ulang dari awal yaa~ 🔄")
                        else:
                            await message.reply("Belum ada lagu yang lagi diputar nih bos~")
                        continue
                    if intent_type == "cmd_clear":
                        st_cl = queue_service.get_state(guild_id)
                        st_cl.queue.clear()
                        asyncio.create_task(self._notify_web(guild_id))
                        await message.reply("Siap bos, seluruh daftar antrean udah ku bersihin yaa~ 🧹")
                        continue
                    if intent_type == "cmd_ambience":
                        amb_u = settings.get_ambience_url(extracted_query)
                        intent_type = "play_music"
                        extracted_query = amb_u
                    if intent_type == "cmd_stats":
                        ram_now = get_process_ram_mb()
                        ping_now = round((self.latency or 0.04) * 1000, 1)
                        await message.reply(f"Status aku aman nih~ Ping `{ping_now} ms`, penggunaan RAM `{ram_now} MB` (Low-Memory Mode Aktif).")
                        continue
                    if intent_type == "cmd_ram_clean":
                        r_clean = optimize_process_memory(queue_service)
                        await message.reply(f"RAM udah ku bersihin bos~ Dari `{r_clean['before_mb']} MB` jadi `{r_clean['after_mb']} MB`.")
                        continue
                    if intent_type == "cmd_level":
                        prof = leveling_service.get_or_create_profile(guild_id, user_id, message.author.name, message.author.display_name)
                        await message.reply(f"Profil kamu sekarang **Level {prof.level}** dengan **{prof.current_exp} EXP** yaa~ 🏆")
                        continue
                    if intent_type == "cmd_leaderboard":
                        top_list = leveling_service.get_leaderboard(guild_id, limit=5)
                        lb_txt = ", ".join(f"#{i} {p.display_name} (Lv.{p.level})" for i, p in enumerate(top_list, 1)) or "Belum ada data"
                        await message.reply(f"Top 5 Leaderboard server ini: {lb_txt} 🏆")
                        continue
                    if intent_type == "cmd_afk":
                        leveling_service.set_afk(guild_id, user_id, message.author.display_name, extracted_query or "Sedang AFK")
                        await message.reply(f"Oke {message.author.mention}, status AFK kamu udah aktif dengan alasan: **{extracted_query}** 💤")
                        continue
                    if intent_type == "cmd_dadu":
                        await message.reply(f"🎲 Kamu ngelempar dadu dan dapet angka: **`{random.randint(1, 6)}`**!")
                        continue

                    # 7. Perintah Putar Musik Natural via Mention (Mendukung 1 Lagu, Multi-Lagu, Link Lagu, & Link Playlist!)
                    if intent_type in ("play_music", "play_music_multi"):
                        song_queries_list: List[str] = (
                            json.loads(extracted_query)
                            if intent_type == "play_music_multi"
                            else [extracted_query]
                        )
                        song_queries_list = [str(x).strip() for x in song_queries_list if str(x).strip()]
                        if not song_queries_list:
                            continue

                        user_vc = (
                            message.author.voice.channel
                            if getattr(message.author, "voice", None) and getattr(message.author.voice, "channel", None)
                            else None
                        )
                        if not user_vc:
                            save_channel_chat_turn(
                                guild_id=guild_id,
                                channel_id=ch_id_str,
                                user_id=user_id,
                                user_name=message.author.display_name,
                                user_message=msg_txt,
                                bot_reply=f"Masuk ke Voice Channel dulu sebelum muter {song_queries_list[0]}",
                                last_song_query=song_queries_list[0],
                            )
                            await message.reply(
                                f"Halo {message.author.mention}~ Masuk ke **Voice Channel** dulu yuk sebelum nyuruh aku muterin lagu **`{song_queries_list[0]}`**."
                            )
                            continue

                        bot_vc: Optional[discord.VoiceClient] = message.guild.voice_client  # type: ignore
                        if bot_vc and bot_vc.is_connected() and bot_vc.channel and bot_vc.channel.id != user_vc.id:
                            humans_in_bot_vc = [m for m in bot_vc.channel.members if not m.bot]
                            if humans_in_bot_vc:
                                await message.reply(
                                    f"Maaf kak {message.author.mention}, aku lagi nyetelin musik buat teman-teman di **{bot_vc.channel.name}** nih. "
                                    f"Gabung ke **{bot_vc.channel.name}** aja yuk~"
                                )
                                continue
                            else:
                                try:
                                    await bot_vc.move_to(user_vc)
                                except Exception:
                                    pass

                        self._music_text_channel_ids[guild_id] = ch_id_str
                        st_m = queue_service.get_state(guild_id)
                        st_m.voice_channel_id = str(user_vc.id)
                        st_m.voice_channel_name = user_vc.name
                        asyncio.create_task(self.ensure_voice_connected(guild_id, st_m.voice_channel_id, user_id))

                        try:
                            added_summary: List[Tuple[Any, bool]] = []
                            failed_queries: List[str] = []

                            for q_item in song_queries_list:
                                kind_m, target_m = classify_music_input(q_item)
                                is_yt_pl = ("youtube.com/" in q_item.lower() or "youtu.be/" in q_item.lower()) and ("youtube.com/playlist" in q_item.lower() or "list=rd" in q_item.lower() or "playnext=1" in q_item.lower())

                                if kind_m in ("spotify_playlist", "spotify_album") or is_yt_pl:
                                    pl_data = await asyncio.to_thread(extract_spotify_playlist_tracks, q_item, 30)
                                    pl_tracks = pl_data.get("tracks") or []
                                    if not pl_tracks:
                                        failed_queries.append(q_item)
                                        continue
                                    for cand_pl in pl_tracks:
                                        st_chk = queue_service.get_state(guild_id)
                                        play_now_flag = self._is_unplayed_seed_track(guild_id, st_chk) or st_chk.current_track is None
                                        it_pl, st_pl = queue_service.add_track(
                                            guild_id=guild_id,
                                            title=cand_pl.title,
                                            artist=cand_pl.artist,
                                            album=cand_pl.album or "Playlist",
                                            duration_sec=cand_pl.duration_sec,
                                            source_type=cand_pl.source_type,
                                            source_url=cand_pl.source_url,
                                            stream_url=cand_pl.stream_url,
                                            thumbnail_url=cand_pl.thumbnail_url,
                                            requester_id=user_id,
                                            requester_name=message.author.display_name,
                                            play_now=play_now_flag,
                                        )
                                        added_summary.append((it_pl, st_pl or play_now_flag))
                                    continue

                                if kind_m == "youtube":
                                    cand_m = await asyncio.to_thread(resolve_direct_youtube_video_link, q_item)
                                elif kind_m == "spotify_track":
                                    cand_m = await asyncio.to_thread(resolve_spotify_link, q_item)
                                else:
                                    res_m_list = await asyncio.to_thread(search_songs_with_singer, target_m or q_item, 3)
                                    cand_m = res_m_list[0] if res_m_list else None

                                if not cand_m:
                                    failed_queries.append(q_item)
                                    continue

                                st_chk = queue_service.get_state(guild_id)
                                should_play_immediately = self._is_unplayed_seed_track(guild_id, st_chk) or st_chk.current_track is None
                                item_m, started_m = queue_service.add_track(
                                    guild_id=guild_id,
                                    title=cand_m.title,
                                    artist=cand_m.artist,
                                    album=cand_m.album or "YouTube Music",
                                    duration_sec=cand_m.duration_sec,
                                    source_type=cand_m.source_type,
                                    source_url=cand_m.source_url,
                                    stream_url=cand_m.stream_url,
                                    thumbnail_url=cand_m.thumbnail_url,
                                    requester_id=user_id,
                                    requester_name=message.author.display_name,
                                    play_now=should_play_immediately,
                                )
                                added_summary.append((item_m, started_m or should_play_immediately))

                            if not added_summary:
                                await message.reply(f"Hmm aku cariin lagu **`{song_queries_list[0]}`** kok belum ketemu ya bos, coba cek judul/link-nya lagi yuk~")
                                continue

                            any_started_now = any(flag for _, flag in added_summary)
                            first_item, first_started = added_summary[0]

                            if len(added_summary) == 1:
                                if first_started:
                                    rep_txt = f"Oke boskyuu, nih ku puterin musik dari **{first_item.artist}** berjudul **{first_item.title}** yaa~"
                                else:
                                    rep_txt = f"Oke boskyuu, musik dari **{first_item.artist}** berjudul **{first_item.title}** udah ku masukin ke antrean `#{first_item.position}` yaa~"
                            else:
                                lines_rep = []
                                for idx_a, (it_a, st_a) in enumerate(added_summary[:8], start=1):
                                    tag_a = "▶️ Diputar" if st_a else f"⏳ Antrean #{it_a.position}"
                                    lines_rep.append(f"{idx_a}. **{it_a.title}** — *{it_a.artist}* ({tag_a})")
                                if len(added_summary) > 8:
                                    lines_rep.append(f"...dan **{len(added_summary) - 8} lagu lainnya** masuk antrean!")
                                rep_txt = f"Oke boskyuu, **{len(added_summary)} lagu** udah aku proses yaa~\n" + "\n".join(lines_rep)

                            save_channel_chat_turn(
                                guild_id=guild_id,
                                channel_id=ch_id_str,
                                user_id=user_id,
                                user_name=message.author.display_name,
                                user_message=msg_txt,
                                bot_reply=rep_txt[:190],
                                last_song_query=f"{first_item.title} {first_item.artist}",
                            )
                            await message.reply(rep_txt)
                            if any_started_now:
                                await asyncio.sleep(1.5)
                                asyncio.create_task(self.start_or_sync_voice_playback(guild_id, user_id))
                            else:
                                asyncio.create_task(self._notify_web(guild_id))
                        except Exception as exc_play:
                            await message.reply(f"Maaf bos, tadi ada kendala pas mau muter lagunya: `{exc_play}`")
                        continue

                if any(it != 'chat_search' for it, _ in mention_actions):
                    return
                intent_type, extracted_query = mention_actions[0]

                # 8. Intent = chat_search (Ngobrol santai cewek kalem pakai TEKS BIASA tanpa Embed + Memori SQLite Per-Channel)
                try:
                    ai_data = await asyncio.to_thread(
                        answer_mention_question_with_search,
                        extracted_query,
                        message.author.display_name,
                        guild_id,
                        ch_id_str,
                        user_id,
                    )
                    ans_text = str(ai_data.get("answer") or "").strip()[:1900]
                    await message.reply(ans_text)
                except Exception as exc_chat:
                    logger.warning("Gagal memproses AI chat mention: %s", exc_chat)
                    try:
                        await message.reply("Halo kak~ Maaf tadi koneksi AI aku sempat kedip sebentar, boleh diulang lagi nggak? hehe~")
                    except Exception:
                        pass
                return

            try:
                if leveling_service.clear_afk(guild_id, user_id):
                    afk_back_emb = _make_embed(
                        title="👋 Selamat Datang Kembali!",
                        description=f"Status AFK untuk {message.author.mention} telah dicabut secara otomatis.",
                        color=0xDC95FF,
                        category_label="Sistem Status AFK",
                    )
                    await message.channel.send(embed=afk_back_emb, delete_after=8)
            except Exception:
                pass

            for mentioned in message.mentions:
                afk_info: Optional[Dict[str, Any]] = None
                try:
                    if hasattr(leveling_service, "get_afk"):
                        afk_info = leveling_service.get_afk(guild_id, str(mentioned.id))
                    else:
                        afk_list = leveling_service.list_afk(guild_id)
                        afk_info = next(
                            (a for a in afk_list if str(a.get("user_id")) == str(mentioned.id)),
                            None,
                        )
                except Exception:
                    try:
                        afk_list = leveling_service.list_afk(guild_id)
                        afk_info = next(
                            (a for a in afk_list if str(a.get("user_id")) == str(mentioned.id)),
                            None,
                        )
                    except Exception:
                        afk_info = None

                if afk_info:
                    afk_emb = _make_embed(
                        title=f"💤 {mentioned.display_name} Sedang AFK",
                        description=(
                            f"💬 **Alasan:** {afk_info.get('reason', 'Sedang AFK')}\n"
                            f"🕒 **Sejak:** `{str(afk_info.get('started_at', ''))[:19].replace('T', ' ')} UTC`"
                        ),
                        color=0xF59E0B,
                        category_label="Status AFK Anggota",
                        thumbnail_url=mentioned.display_avatar.url if mentioned.display_avatar else "",
                    )
                    await message.channel.send(embed=afk_emb)

            leveled_up, new_level, curr_exp, max_exp = leveling_service.process_message_activity(
                guild_id=guild_id,
                user_id=user_id,
                username=message.author.name,
                display_name=message.author.display_name,
                message_content=message.content,
                is_bot=message.author.bot,
            )
            if leveled_up:
                lvl_emb = _make_embed(
                    title="🎉 LEVEL UP! Naik Peringkat Server",
                    description=(
                        f"Selamat {message.author.mention}, kamu naik ke **Level {new_level}**!\n\n"
                        f"📊 **Progres EXP:** {_build_progress_bar(curr_exp, max_exp)}\n"
                        f"✨ **Detail EXP:** `{curr_exp} / {max_exp} EXP`"
                    ),
                    color=0x8B5CF6,
                    category_label="Athenaa Leaderboard & Leveling",
                    thumbnail_url=message.author.display_avatar.url if message.author.display_avatar else "",
                )
                await message.channel.send(embed=lvl_emb)

            await self.process_commands(message)

        async def on_voice_state_update(
            self,
            member: discord.Member,
            before: discord.VoiceState,
            after: discord.VoiceState,
        ) -> None:
            guild_id = str(member.guild.id)
            st = queue_service.get_state(guild_id)

            # 1. Jika yang berpindah/di-move manual oleh admin adalah BOT ITU SENDIRI:
            if self.user and member.id == self.user.id:
                if after.channel is not None:
                    st.voice_channel_id = str(after.channel.id)
                    st.voice_channel_name = after.channel.name
                    logger.info(
                        "Bot dipindahkan secara manual ke Voice Channel '%s' (ID: %s).",
                        after.channel.name,
                        after.channel.id,
                    )
                else:
                    # Bot di-disconnect manual dari Discord
                    self._playback_gen[guild_id] = self._playback_gen.get(guild_id, 0) + 1
                    self._active_vc_track_id.pop(guild_id, None)
                    self._syncing_track_key.pop(guild_id, None)
                await self._notify_web(guild_id)
                return

            # 2. Sinkronisasi channel voice user secara real-time ke Web Player & Award EXP
            if not member.bot:
                if after.channel is not None:
                    vc_curr: Optional[discord.VoiceClient] = member.guild.voice_client  # type: ignore
                    if not (vc_curr and vc_curr.is_connected() and vc_curr.channel):
                        st.voice_channel_id = str(after.channel.id)
                        st.voice_channel_name = after.channel.name
                if before.channel is None and after.channel is not None:
                    leveling_service.process_voice_activity(
                        guild_id=guild_id,
                        user_id=str(member.id),
                        username=member.name,
                        display_name=member.display_name,
                        activity_type="voice_join",
                        cooldown_seconds=60,
                        exp_gain=20,
                    )
                elif (not before.self_stream and after.self_stream) or (not before.self_video and after.self_video):
                    leveling_service.process_voice_activity(
                        guild_id=guild_id,
                        user_id=str(member.id),
                        username=member.name,
                        display_name=member.display_name,
                        activity_type="voice_stream",
                        cooldown_seconds=60,
                        exp_gain=25,
                    )
                elif before.self_mute and not after.self_mute and after.channel is not None:
                    leveling_service.process_voice_activity(
                        guild_id=guild_id,
                        user_id=str(member.id),
                        username=member.name,
                        display_name=member.display_name,
                        activity_type="voice_speak",
                        cooldown_seconds=45,
                        exp_gain=15,
                    )

            # 3. Tangani transfer Host & auto-stop jika member keluar dari channel tempat bot berada
            if before.channel and (after.channel is None or after.channel.id != before.channel.id):
                active_members = [
                    {"id": str(m.id), "name": m.display_name}
                    for m in before.channel.members
                    if not m.bot
                ]
                queue_service.handle_host_left_voice(guild_id, str(member.id), active_members)

                # Smart Auto-Leave & Mode 24/7 per Server (v8.0)
                vc: Optional[discord.VoiceClient] = member.guild.voice_client  # type: ignore
                if vc and vc.is_connected() and vc.channel and vc.channel.id == before.channel.id:
                    mode_247_db = False
                    autoleave_min = 5
                    try:
                        with db_manager.transaction() as conn:
                            gs_row = conn.execute(
                                "SELECT music_247_mode, music_autoleave_minutes FROM guild_settings WHERE guild_id = ?",
                                (guild_id,),
                            ).fetchone()
                        if gs_row:
                            mode_247_db = bool(gs_row["music_247_mode"])
                            autoleave_min = max(1, min(60, int(gs_row["music_autoleave_minutes"] or 5)))
                    except Exception:
                        pass
                    if not active_members and not st.mode_247 and not mode_247_db:
                        al_map = getattr(self, "_autoleave_tasks", None)
                        if al_map is None:
                            al_map = {}
                            self._autoleave_tasks = al_map
                        prev_al = al_map.pop(guild_id, None)
                        if prev_al and not prev_al.done():
                            prev_al.cancel()

                        async def _delayed_autoleave(gid_al: str, delay_sec: int) -> None:
                            try:
                                await asyncio.sleep(delay_sec)
                                g_obj = self.get_guild(int(gid_al)) if gid_al.isdigit() else None
                                vc_now = g_obj.voice_client if g_obj else None
                                if vc_now and vc_now.is_connected() and vc_now.channel:
                                    humans = [m for m in vc_now.channel.members if not m.bot]
                                    if not humans:
                                        queue_service.control_playback(
                                            guild_id=gid_al,
                                            action="stop",
                                            actor_id=str(settings.owner_discord_id),
                                            is_admin=True,
                                        )
                                        await self.apply_web_control(gid_al, "stop")
                            except asyncio.CancelledError:
                                return
                            except Exception:
                                pass

                        al_map[guild_id] = asyncio.create_task(_delayed_autoleave(guild_id, autoleave_min * 60))

            if after.channel and not member.bot:
                vc_cur = member.guild.voice_client
                if vc_cur and vc_cur.is_connected() and vc_cur.channel and vc_cur.channel.id == after.channel.id:
                    al_map = getattr(self, "_autoleave_tasks", None)
                    if isinstance(al_map, dict):
                        t_al = al_map.pop(guild_id, None)
                        if t_al and not t_al.done():
                            t_al.cancel()

            await self._notify_web(guild_id)

    bot = AthenaaDiscordBot()

    def _member_context(interaction: discord.Interaction):
        user = interaction.user
        uid = str(user.id)
        is_admin = uid == str(settings.owner_discord_id or "")
        roles: List[str] = []
        if isinstance(user, discord.Member):
            roles = [str(r.id) for r in user.roles]
            perms = getattr(user, "guild_permissions", None)
            if getattr(perms, "administrator", False) or getattr(perms, "manage_guild", False):
                is_admin = True
        return uid, user.display_name, roles, is_admin

    # =========================================================================
    # Modern Interactive Music Player Embed & Control View
    # =========================================================================
    def _build_now_playing_embed(guild_id: str) -> discord.Embed:
        st = queue_service.get_state(guild_id)
        if not st.current_track:
            return _make_embed(
                title="Tidak Ada Lagu yang Sedang Diputar",
                description="Gunakan `/play <judul lagu>` atau buka Web Console untuk memulai sesi audio di Voice Channel.",
                color=0x475569,
                category_label="Athenaa Studio Monitor",
            )

        tr = st.current_track
        prog = _build_progress_bar(st.position_sec, tr.duration_sec, length=16, is_paused=st.is_paused)
        status_label = "PAUSED" if st.is_paused else "LIVE MONITOR"
        active_filter = getattr(st, "audio_filter", "normal") or "normal"
        emb = _make_embed(
            title=f"{status_label} : {tr.title}",
            description=(
                f"```yaml\n"
                f"Artis   : {tr.artist}\n"
                f"Album   : {tr.album or 'Single'}\n"
                f"Filter  : {active_filter.upper()}\n"
                f"Waktu   : {_format_mmss(st.position_sec)} / {_format_mmss(tr.duration_sec)}\n"
                f"```\n"
                f"{prog}"
            ),
            color=0xF59E0B if st.is_paused else 0x9E7EB5,
            category_label=f"Studio Voice • {st.voice_channel_name or 'Active Voice'}",
            thumbnail_url=tr.thumbnail_url,
            footer_text="Athenaa Studio Console • Sinkron Real-Time dengan Web Player",
        )
        emb.add_field(
            name="Diminta Oleh",
            value=f"**{tr.requester_name or 'Member'}**",
            inline=True,
        )
        emb.add_field(
            name="Sumber Audio",
            value=_source_badge(tr.source_type),
            inline=True,
        )
        emb.add_field(
            name="Konfigurasi Sinyal",
            value=f"`Vol {st.volume}%` • `Loop {st.loop_mode.upper()}` • `Mix {'ON' if st.autoplay else 'OFF'}`",
            inline=True,
        )

        if st.queue:
            nxt = st.queue[0]
            extra_count = f" (+{len(st.queue) - 1} lagu lainnya)" if len(st.queue) > 1 else ""
            next_val = f"**{nxt.title}** ({nxt.artist}) • `{_format_mmss(nxt.duration_sec)}`{extra_count}"
        else:
            next_val = "YouTube Mix Autoplay Aktif" if st.autoplay else "Antrean kosong"
        emb.add_field(name="Lagu Berikutnya", value=next_val, inline=False)

        links_parts: List[str] = []
        if tr.source_url and tr.source_url.startswith(("http://", "https://")):
            links_parts.append(f"[Buka Sumber Audio]({tr.source_url})")
        if settings.web_base_url:
            links_parts.append(f"[Buka Web Console]({settings.web_base_url.rstrip('/')}/console)")
        if links_parts:
            emb.add_field(name="Tautan & Kontrol Web", value=" • ".join(links_parts), inline=False)

        return emb

    _live_progress_tasks: Dict[str, asyncio.Task] = {}
    _live_now_playing_messages: Dict[str, Any] = {}

    async def _safe_delete_now_playing_message(msg: Any) -> None:
        if msg is None or not hasattr(msg, "delete"):
            return
        try:
            await msg.delete()
        except Exception:
            pass

    def _start_live_progress_updater(
        guild_id: str,
        message: Any,
        track_item_id: str,
        interval_sec: float = 5.0,
    ) -> Optional[asyncio.Task]:
        """
        Memperbarui progress bar & waktu pada embed Discord Now Playing secara otomatis setiap 5 detik,
        serta MENGHAPUS pesan embed lama secara otomatis begitu lagu selesai, di-skip, atau berhenti (v8.0).
        """
        gid_s = str(guild_id or "").strip()
        if not gid_s or message is None or not hasattr(message, "edit"):
            return None

        old_task = _live_progress_tasks.pop(gid_s, None)
        if old_task and not old_task.done():
            old_task.cancel()

        prev_msg = _live_now_playing_messages.get(gid_s)
        if prev_msg is not None and prev_msg is not message:
            prev_id = getattr(prev_msg, "id", None)
            cur_id = getattr(message, "id", None)
            if prev_id is None or cur_id is None or prev_id != cur_id:
                try:
                    asyncio.create_task(_safe_delete_now_playing_message(prev_msg))
                except Exception:
                    pass
        _live_now_playing_messages[gid_s] = message

        async def _updater_loop() -> None:
            last_rendered_pos = -1
            last_rendered_paused: Optional[bool] = None
            max_ticks = 1440
            should_delete_on_exit = False
            try:
                for _ in range(max_ticks):
                    await asyncio.sleep(max(3.0, float(interval_sec)))
                    st_live = queue_service.get_state(gid_s)
                    cur_tr = st_live.current_track
                    if not cur_tr or cur_tr.item_id != track_item_id:
                        should_delete_on_exit = True
                        break
                    if not st_live.is_playing and not st_live.is_paused:
                        should_delete_on_exit = True
                        break

                    pos_now = int(st_live.position_sec or 0)
                    paused_now = bool(st_live.is_paused)
                    if pos_now == last_rendered_pos and paused_now == last_rendered_paused:
                        continue

                    last_rendered_pos = pos_now
                    last_rendered_paused = paused_now
                    try:
                        await message.edit(embed=_build_now_playing_embed(gid_s))
                    except Exception as edit_exc:
                        exc_name = type(edit_exc).__name__.lower()
                        if "notfound" in exc_name or "forbidden" in exc_name:
                            break
                        await asyncio.sleep(10.0)
            except asyncio.CancelledError:
                return
            finally:
                if _live_progress_tasks.get(gid_s) is asyncio.current_task():
                    _live_progress_tasks.pop(gid_s, None)
                if should_delete_on_exit:
                    if _live_now_playing_messages.get(gid_s) is message:
                        _live_now_playing_messages.pop(gid_s, None)
                    await _safe_delete_now_playing_message(message)

        task = asyncio.create_task(_updater_loop())
        _live_progress_tasks[gid_s] = task
        return task

    bot._start_live_progress_updater = _start_live_progress_updater  # type: ignore[attr-defined]

    async def _cancel_and_delete_now_playing(guild_id: str, fallback_msg: Any = None) -> None:
        gid_s = str(guild_id or "").strip()
        old_t = _live_progress_tasks.pop(gid_s, None)
        if old_t and not old_t.done():
            old_t.cancel()
        tracked_msg = _live_now_playing_messages.pop(gid_s, None)
        if tracked_msg is not None:
            await _safe_delete_now_playing_message(tracked_msg)
        if fallback_msg is not None and fallback_msg is not tracked_msg:
            if getattr(fallback_msg, "id", None) != getattr(tracked_msg, "id", None):
                await _safe_delete_now_playing_message(fallback_msg)

    bot._cancel_and_delete_now_playing = _cancel_and_delete_now_playing  # type: ignore[attr-defined]


    class MusicPlayerControlView(discord.ui.View):
        def __init__(self, guild_id: str):
            super().__init__(timeout=1800)
            self.guild_id = guild_id

            controls = [
                ("Jeda / Lanjut", discord.ButtonStyle.success, 0, self._on_toggle_pause),
                ("Skip Lagu", discord.ButtonStyle.primary, 0, self._on_skip),
                ("Berhenti", discord.ButtonStyle.danger, 0, self._on_stop),
                ("Mode Loop", discord.ButtonStyle.secondary, 0, self._on_loop),
                ("Acak Antrean", discord.ButtonStyle.secondary, 0, self._on_shuffle),
                ("Vol -10%", discord.ButtonStyle.secondary, 1, self._on_vol_down),
                ("Vol +10%", discord.ButtonStyle.secondary, 1, self._on_vol_up),
                ("Lirik Lagu", discord.ButtonStyle.secondary, 1, self._on_lyrics),
                ("Daftar Antrean", discord.ButtonStyle.secondary, 1, self._on_queue),
                ("Segarkan", discord.ButtonStyle.secondary, 1, self._on_refresh),
            ]
            for label, style, row, handler in controls:
                btn = discord.ui.Button(label=label, style=style, row=row)
                btn.callback = handler
                self.add_item(btn)

        async def _on_toggle_pause(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            if not st.current_track:
                await interaction.response.send_message("⏹️ Tidak ada lagu yang sedang diputar.", ephemeral=True)
                return
            action = "resume" if st.is_paused else "pause"
            uid_btn, _, roles_btn, is_adm_btn = _member_context(interaction)
            try:
                queue_service.control_playback(
                    guild_id=self.guild_id,
                    action=action,
                    actor_id=uid_btn,
                    user_roles=roles_btn,
                    is_admin=is_adm_btn,
                    is_owner=(uid_btn == str(settings.owner_discord_id or "")),
                    dj_role_id=settings.dj_role_id,
                )
            except PermissionError as exc_p:
                await interaction.response.send_message(f"⛔ {exc_p}", ephemeral=True)
                return
            await bot.apply_web_control(self.guild_id, action)
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

        async def _on_skip(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            if not st.current_track and not st.queue:
                await interaction.response.send_message("📭 Antrean musik sedang kosong.", ephemeral=True)
                return
            await interaction.response.defer()
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="skip",
                actor_id=str(interaction.user.id),
                is_admin=True,
            )
            await bot.apply_web_control(self.guild_id, "skip")
            st_after = queue_service.get_state(self.guild_id)
            if st_after.current_track:
                try:
                    if interaction.message:
                        await interaction.message.edit(
                            embed=_build_now_playing_embed(self.guild_id),
                            view=self,
                        )
                        _start_live_progress_updater(
                            self.guild_id,
                            interaction.message,
                            st_after.current_track.item_id,
                        )
                except Exception:
                    pass
            else:
                await _cancel_and_delete_now_playing(self.guild_id, interaction.message)
                try:
                    await interaction.followup.send("⏭️ Lagu dilewati — antrean musik kini selesai.", ephemeral=True)
                except Exception:
                    pass

        async def _on_stop(self, interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="stop",
                actor_id=str(interaction.user.id),
                is_admin=True,
            )
            await bot.apply_web_control(self.guild_id, "stop")
            await _cancel_and_delete_now_playing(self.guild_id, interaction.message)
            try:
                await interaction.followup.send(
                    f"⏹️ Pemutaran dihentikan dan antrean dibersihkan oleh **{interaction.user.display_name}**.",
                    ephemeral=True,
                )
            except Exception:
                pass

        async def _on_loop(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            cycle = {"off": "queue", "queue": "one", "one": "off"}
            next_mode = cycle.get(st.loop_mode, "off")
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="loop",
                actor_id=str(interaction.user.id),
                is_admin=True,
                value=next_mode,
            )
            await bot._notify_web(self.guild_id)
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

        async def _on_shuffle(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            if len(st.queue) < 2:
                await interaction.response.send_message(
                    "ℹ️ Minimal harus ada 2 lagu di antrean untuk diacak.",
                    ephemeral=True,
                )
                return
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="shuffle",
                actor_id=str(interaction.user.id),
                is_admin=True,
            )
            await bot._notify_web(self.guild_id)
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

        async def _on_vol_down(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            new_vol = max(10, st.volume - 10)
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="volume",
                actor_id=str(interaction.user.id),
                is_admin=True,
                value=new_vol,
            )
            await bot.apply_web_control(self.guild_id, "volume", new_vol)
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

        async def _on_vol_up(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            new_vol = min(100, st.volume + 10)
            queue_service.control_playback(
                guild_id=self.guild_id,
                action="volume",
                actor_id=str(interaction.user.id),
                is_admin=True,
                value=new_vol,
            )
            await bot.apply_web_control(self.guild_id, "volume", new_vol)
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

        async def _on_lyrics(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            if not st.current_track:
                await interaction.response.send_message("⏹️ Tidak ada lagu yang sedang diputar.", ephemeral=True)
                return
            await interaction.response.defer(ephemeral=True)
            tr = st.current_track
            res = await asyncio.to_thread(lyrics_service.get_lyrics, tr.title, tr.artist)
            if not res.found:
                await interaction.followup.send(
                    embed=_make_embed(
                        title=f"🎤 Lirik Belum Tersedia: {tr.title}",
                        description=res.message or "Belum ditemukan di LRCLIB.",
                        color=0xF59E0B,
                    ),
                    ephemeral=True,
                )
                return
            snippet = (
                res.plain_lyrics[:1800]
                if res.plain_lyrics
                else "\n".join(f"`[{_format_mmss(int(l.time_sec))}]` {l.text}" for l in res.synced_lines[:28])
            )
            lyr_emb = _make_embed(
                title=f"🎤 Lirik: {res.track_name} — {res.artist_name}",
                description=snippet or "Lirik tersedia di Web Player.",
                color=0xDC95FF,
                category_label="LRCLIB Real-Time Lyrics",
            )
            await interaction.followup.send(embed=lyr_emb, ephemeral=True)

        async def _on_queue(self, interaction: discord.Interaction) -> None:
            st = queue_service.get_state(self.guild_id)
            if not st.queue:
                await interaction.response.send_message(
                    "📭 Belum ada lagu berikutnya di dalam antrean.",
                    ephemeral=True,
                )
                return
            q_lines = [
                f"`#{it.position}` **{it.title}** — *{it.artist}* (`{_format_mmss(it.duration_sec)}`) • oleh **{it.requester_name}**"
                for it in st.queue[:10]
            ]
            q_emb = _make_embed(
                title=f"📋 Daftar Antrean ({len(st.queue)} Lagu)",
                description="\n".join(q_lines),
                color=0x38BDF8,
                category_label=f"Voice: {st.voice_channel_name}",
            )
            await interaction.response.send_message(embed=q_emb, ephemeral=True)

        async def _on_refresh(self, interaction: discord.Interaction) -> None:
            await interaction.response.edit_message(
                embed=_build_now_playing_embed(self.guild_id),
                view=self,
            )

    # =========================================================================
    # Music & Voice Slash Commands (Modern Rich Embeds)
    # =========================================================================
    @bot.tree.command(name="play", description="Putar lagu dari judul/penyanyi, URL YouTube, Spotify Track/Playlist, atau Radio")
    @app_commands.describe(query="Ketik judul lagu & penyanyi (pilih dari dropdown) atau tempel URL YouTube/Spotify")
    async def cmd_play(interaction: discord.Interaction, query: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, uname, _, _ = _member_context(interaction)

        # Wajibkan user berada di Voice Channel sebelum bisa memutar lagu
        user_vc = (
            interaction.user.voice.channel
            if isinstance(interaction.user, discord.Member) and interaction.user.voice
            else None
        )
        if not user_vc:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="🔊 Masuk ke Voice Channel Dulu!",
                    description="Kamu harus bergabung ke **Voice Channel** di server ini terlebih dahulu sebelum memutar musik.",
                    color=0xEF4444,
                    category_label="Athenaa Voice Guard",
                ),
                ephemeral=True,
            )
            return

        # Jika bot sudah aktif di Voice Channel lain bersama member lain, tolak agar bot tidak pindah sendiri
        bot_vc: Optional[discord.VoiceClient] = interaction.guild.voice_client if interaction.guild else None  # type: ignore
        if bot_vc and bot_vc.is_connected() and bot_vc.channel and bot_vc.channel.id != user_vc.id:
            humans_in_bot_vc = [m for m in bot_vc.channel.members if not m.bot]
            if humans_in_bot_vc:
                await interaction.response.send_message(
                    embed=_make_embed(
                        title="🔒 Bot Sedang Dipakai di Voice Channel Lain",
                        description=(
                            f"Athenaa sedang memutar musik di **{bot_vc.channel.name}**.\n"
                            f"Silakan masuk ke **{bot_vc.channel.name}** atau pindahkan bot secara manual jika ingin memutar lagu."
                        ),
                        color=0xF59E0B,
                        category_label="Athenaa Voice Guard",
                    ),
                    ephemeral=True,
                )
                return
            else:
                # Jika channel lama bot sudah kosong melompong (0 manusia), izinkan pindah ke channel user
                await bot_vc.move_to(user_vc)

        await interaction.response.defer()
        if getattr(interaction, "channel_id", None):
            bot._music_text_channel_ids[guild_id] = str(interaction.channel_id)
        st_init = queue_service.get_state(guild_id)
        st_init.voice_channel_id = str(user_vc.id)
        st_init.voice_channel_name = user_vc.name
        asyncio.create_task(bot.ensure_voice_connected(guild_id, st_init.voice_channel_id, uid))

        kind, target = classify_music_input(query)
        is_yt_pl = ("youtube.com/" in query.lower() or "youtu.be/" in query.lower()) and ("youtube.com/playlist" in query.lower() or "list=rd" in query.lower() or "playnext=1" in query.lower())
        if kind in ("spotify_playlist", "spotify_album") or is_yt_pl:
            try:
                pl_data = await asyncio.to_thread(extract_spotify_playlist_tracks, query, 30)
                tracks: List[TrackCandidate] = pl_data.get("tracks") or []
                pl_name = str(pl_data.get("playlist_name") or "Spotify Playlist")
                if not tracks:
                    err_emb = _make_embed(
                        title="❌ Playlist Spotify Kosong / Tidak Terbaca",
                        description="Tidak ditemukan daftar lagu pada tautan Spotify tersebut.",
                        color=0xEF4444,
                        category_label="Athenaa Music Engine",
                    )
                    await interaction.followup.send(embed=err_emb)
                    return

                st_check = queue_service.get_state(guild_id)
                replace_seed = bot._is_unplayed_seed_track(guild_id, st_check)
                started_first = False
                for idx, cand in enumerate(tracks):
                    _, started = queue_service.add_track(
                        guild_id=guild_id,
                        title=cand.title,
                        artist=cand.artist,
                        album="",
                        duration_sec=cand.duration_sec,
                        source_type=cand.source_type,
                        source_url=cand.source_url,
                        stream_url=cand.stream_url,
                        thumbnail_url=cand.thumbnail_url,
                        requester_id=uid,
                        requester_name=uname,
                        play_now=(idx == 0 and (st_check.current_track is None or replace_seed)),
                    )
                    if started:
                        started_first = True

                if started_first:
                    asyncio.create_task(bot.start_or_sync_voice_playback(guild_id, uid))
                else:
                    asyncio.create_task(bot._notify_web(guild_id))

                pl_emb = _make_embed(
                    title=f"🎶 Playlist Dimuat: {pl_name}",
                    description=f"Berhasil menambahkan **{len(tracks)} lagu** ke antrean server.",
                    color=0xDC95FF,
                    category_label="Spotify Playlist Importer",
                    thumbnail_url=tracks[0].thumbnail_url if tracks else "",
                )
                preview_lines = "\n".join(
                    f"`#{i}` **{t.title}** — {t.artist} (`{_format_mmss(t.duration_sec)}`)"
                    for i, t in enumerate(tracks[:5], start=1)
                )
                pl_emb.add_field(name="Daftar Lagu Awal", value=preview_lines or "—", inline=False)
                pl_emb.add_field(name="Diminta Oleh", value=f"👤 **{uname}**", inline=True)
                pl_emb.add_field(name="Total Lagu", value=f"🎵 **{len(tracks)} Track**", inline=True)
                await interaction.followup.send(embed=pl_emb, view=MusicPlayerControlView(guild_id))
                return
            except Exception as exc:
                err_emb = _make_embed(
                    title="❌ Gagal Memuat Playlist / Mix",
                    description=str(exc),
                    color=0xEF4444,
                    category_label="Athenaa Music Engine",
                )
                await interaction.followup.send(embed=err_emb)
                return

        try:
            if kind == "spotify_track":
                cand = await asyncio.to_thread(resolve_spotify_link, query)
            elif kind == "youtube":
                cand = await asyncio.to_thread(resolve_direct_youtube_video_link, query)
            else:
                results = await asyncio.to_thread(search_songs_with_singer, target or query, 3)
                if not results:
                    err_emb = _make_embed(
                        title="🔍 Lagu Tidak Ditemukan",
                        description=f"Tidak ditemukan lagu untuk kata kunci: `{query}`.",
                        color=0xEF4444,
                        category_label="Athenaa Music Search",
                    )
                    await interaction.followup.send(embed=err_emb)
                    return
                cand = results[0]
        except Exception as exc:
            err_emb = _make_embed(
                title="❌ Gagal Memproses Lagu",
                description=str(exc),
                color=0xEF4444,
                category_label="Athenaa Music Search",
            )
            await interaction.followup.send(embed=err_emb)
            return

        st_pre = queue_service.get_state(guild_id)
        should_play_now = bot._is_unplayed_seed_track(guild_id, st_pre)

        item, started = queue_service.add_track(
            guild_id=guild_id,
            title=cand.title,
            artist=cand.artist,
            album="",
            duration_sec=cand.duration_sec,
            source_type=cand.source_type,
            source_url=cand.source_url,
            stream_url=cand.stream_url,
            thumbnail_url=cand.thumbnail_url,
            requester_id=uid,
            requester_name=uname,
            play_now=should_play_now,
        )

        st = queue_service.get_state(guild_id)
        if started or should_play_now:
            asyncio.create_task(bot.start_or_sync_voice_playback(guild_id, uid))
            emb = _build_now_playing_embed(guild_id)
            sent_play_msg = await interaction.followup.send(embed=emb, view=MusicPlayerControlView(guild_id), wait=True)
            _start_live_progress_updater(guild_id, sent_play_msg, item.item_id)
        else:
            asyncio.create_task(bot._notify_web(guild_id))
            emb = _make_embed(
                title=f"➕ Ditambahkan ke Antrean (#{item.position})",
                description=f"🎵 **{item.title}**\n🎤 **Penyanyi:** {item.artist}",
                color=0xDC95FF,
                category_label=f"Athenaa Queue System • Voice: {st.voice_channel_name}",
                thumbnail_url=item.thumbnail_url,
            )
            emb.add_field(name="Durasi", value=f"⏱️ `{_format_mmss(item.duration_sec)}`", inline=True)
            emb.add_field(name="Sumber Audio", value=_source_badge(item.source_type), inline=True)
            emb.add_field(name="Diminta Oleh", value=f"👤 **{uname}**", inline=True)
            if st.current_track:
                emb.add_field(
                    name="Sedang Diputar Saat Ini",
                    value=f"🎧 **{st.current_track.title}** — *{st.current_track.artist}*",
                    inline=False,
                )
            await interaction.followup.send(embed=emb, view=MusicPlayerControlView(guild_id))

    @cmd_play.autocomplete("query")
    async def cmd_play_autocomplete(
        _interaction: discord.Interaction,
        current: str,
    ) -> List[app_commands.Choice[str]]:
        q = (current or "").strip()
        # Wajib kosong (tidak memunculkan daftar lagu) sebelum user mulai mengetik judul lagu!
        if not q:
            return []
        if q.startswith(("http://", "https://")):
            return [app_commands.Choice(name=f"🔗 Putar URL: {q[:80]}", value=q[:100])]
        try:
            candidates = await asyncio.wait_for(
                asyncio.to_thread(search_songs_with_singer, q, 25),
                timeout=1.8,
            )
        except Exception:
            return []

        choices: List[app_commands.Choice[str]] = []
        for c in candidates[:25]:
            dur = _format_mmss(c.duration_sec)
            label = f"🎵 {c.title} — {c.artist} ({dur})"
            if len(label) > 100:
                label = label[:97] + "..."
            val = (
                c.source_url
                if (c.source_url and len(c.source_url) <= 100 and "results?search_query=" not in c.source_url)
                else f"{c.title} - {c.artist}"[:100]
            )
            choices.append(getattr(app_commands, "Choice", lambda **kw: kw)(name=label, value=val))
        return choices

    @bot.tree.command(name="search", description="Cari lagu beserta nama penyanyi dari katalog YouTube & Spotify")
    async def cmd_search(interaction: discord.Interaction, query: str) -> None:
        await interaction.response.defer()
        results = await asyncio.to_thread(search_songs_with_singer, query, 10)
        if not results:
            emb = _make_embed(
                title="🔍 Hasil Pencarian Kosong",
                description=f"Tidak ditemukan hasil untuk `{query}`.",
                color=0xEF4444,
                category_label="Athenaa Music Search",
            )
            await interaction.followup.send(embed=emb)
            return

        guild_id = str(interaction.guild_id or settings.main_guild_id)
        lines = [
            f"`#{i}` **{r.title}** — *{r.artist}* (`{_format_mmss(r.duration_sec)}`) • {_source_badge(r.source_type)}"
            for i, r in enumerate(results, start=1)
        ]
        emb = _make_embed(
            title=f"🔎 Hasil Pencarian: \"{query}\"",
            description="\n".join(lines) + "\n\n👇 **Pilih langsung lagu yang ingin diputar pada menu dropdown di bawah ini:**",
            color=0xDC95FF,
            category_label="YouTube Music Catalog • Klik Dropdown untuk Putar",
            thumbnail_url=results[0].thumbnail_url,
        )
        await interaction.followup.send(
            embed=emb,
            view=SearchTrackSelectView(guild_id, results, bot_ref=bot),
        )

    @bot.tree.command(name="nowplaying", description="Tampilkan panel lagu yang sedang diputar beserta tombol kontrol interaktif")
    async def cmd_nowplaying(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        emb = _build_now_playing_embed(guild_id)
        if not st.current_track:
            await interaction.response.send_message(embed=emb)
            return
        await interaction.response.send_message(embed=emb, view=MusicPlayerControlView(guild_id))
        try:
            orig_np_msg = await interaction.original_response()
            _start_live_progress_updater(guild_id, orig_np_msg, st.current_track.item_id)
        except Exception:
            pass

    @bot.tree.command(name="queue", description="Tampilkan daftar antrean lagu aktif pada server ini")
    async def cmd_queue(interaction: discord.Interaction, page: int = 1) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        if not st.current_track and not st.queue:
            emb = _make_embed(
                title="📭 Antrean Musik Kosong",
                description="Belum ada lagu di dalam antrean. Gunakan `/play` untuk menambahkan lagu.",
                color=0x64748B,
                category_label="Athenaa Queue Manager",
            )
            await interaction.response.send_message(embed=emb)
            return

        per_page = 8
        total_pages = max(1, (len(st.queue) + per_page - 1) // per_page)
        curr_page = max(1, min(page, total_pages))
        start_idx = (curr_page - 1) * per_page
        slice_items = st.queue[start_idx : start_idx + per_page]

        desc_parts: List[str] = []
        if st.current_track:
            ct = st.current_track
            desc_parts.append(
                f"**▶️ Sedang Diputar:**\n"
                f"**{ct.title}** — *{ct.artist}* (`{_format_mmss(st.position_sec)}/{_format_mmss(ct.duration_sec)}`) • oleh **{ct.requester_name}**\n"
                f"{_build_progress_bar(st.position_sec, ct.duration_sec)}\n"
            )

        if slice_items:
            q_lines = [
                f"`#{it.position}` **{it.title}** — *{it.artist}* (`{_format_mmss(it.duration_sec)}`) • oleh **{it.requester_name}**"
                for it in slice_items
            ]
            desc_parts.append("**📋 Antrean Berikutnya:**\n" + "\n".join(q_lines))
        else:
            desc_parts.append("*Tidak ada lagu berikutnya di antrean.*")

        emb = _make_embed(
            title=f"🎶 Antrean Musik Server ({len(st.queue)} Lagu)",
            description="\n".join(desc_parts),
            color=0xDC95FF,
            category_label=f"Voice: {st.voice_channel_name} • Halaman {curr_page}/{total_pages}",
            thumbnail_url=st.current_track.thumbnail_url if st.current_track else "",
        )
        emb.add_field(
            name="Volume & Loop",
            value=f"🔊 `{st.volume}%` • Loop `{st.loop_mode.upper()}`",
            inline=True,
        )
        emb.add_field(name="Autoplay", value="✅ Aktif" if st.autoplay else "❌ Nonaktif", inline=True)
        emb.add_field(name="Mode 24/7", value="✅ Aktif" if st.mode_247 else "❌ Nonaktif", inline=True)
        await interaction.response.send_message(embed=emb, view=MusicPlayerControlView(guild_id))

    @bot.tree.command(name="remove", description="Hapus lagu tertentu dari daftar antrean berdasarkan nomor urut")
    @app_commands.describe(posisi="Nomor urut lagu di dalam antrean (lihat /queue)")
    async def cmd_remove(interaction: discord.Interaction, posisi: int) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        if not st.queue:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="📭 Antrean Kosong",
                    description="Tidak ada lagu di dalam antrean untuk dihapus.",
                    color=0xEF4444,
                ),
                ephemeral=True,
            )
            return
        if posisi < 1 or posisi > len(st.queue):
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Nomor Urut Tidak Valid",
                    description=f"Masukkan nomor urut antara **1** hingga **{len(st.queue)}**.",
                    color=0xF59E0B,
                ),
                ephemeral=True,
            )
            return

        target = st.queue[posisi - 1]
        try:
            removed = queue_service.remove_item(
                guild_id=guild_id,
                item_id=target.item_id,
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            await bot._notify_web(guild_id)
            emb = _make_embed(
                title=f"🗑️ Lagu Dihapus dari Antrean (#{posisi})",
                description=(
                    f"🎵 **{removed.title}** — *{removed.artist}*\n"
                    f"👤 Diminta oleh: **{removed.requester_name}**"
                ),
                color=0xDC95FF,
                category_label="Athenaa Queue Manager",
                thumbnail_url=removed.thumbnail_url,
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="skip", description="Lewati lagu saat ini di Voice Channel")
    async def cmd_skip(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="skip",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            asyncio.create_task(bot.apply_web_control(guild_id, "skip"))
            st = queue_service.get_state(guild_id)
            next_title = f"**{st.current_track.title} — {st.current_track.artist}**" if st.current_track else "Antrean selesai"
            emb = _make_embed(
                title="⏭️ Lagu Dilewati (Skipped)",
                description=f"Sekarang memutar: {next_title}",
                color=0xDC95FF,
                category_label="Athenaa Music Controller",
                thumbnail_url=st.current_track.thumbnail_url if st.current_track else "",
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            err_emb = _make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444)
            await interaction.response.send_message(embed=err_emb, ephemeral=True)

    @bot.tree.command(name="pause", description="Jeda pemutaran lagu aktif")
    async def cmd_pause(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="pause",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            asyncio.create_task(bot.apply_web_control(guild_id, "pause"))
            emb = _make_embed(
                title="⏸️ Pemutaran Dijeda",
                description="Gunakan `/resume` atau tombol di bawah untuk melanjutkan lagu.",
                color=0xF59E0B,
                category_label="Athenaa Music Controller",
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="resume", description="Lanjutkan pemutaran lagu yang dijeda")
    async def cmd_resume(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="resume",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            asyncio.create_task(bot.apply_web_control(guild_id, "resume"))
            emb = _make_embed(
                title="▶️ Pemutaran Dilanjutkan",
                description="Audio di Voice Channel kembali diputar.",
                color=0xDC95FF,
                category_label="Athenaa Music Controller",
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="stop", description="Hentikan pemutaran dan bersihkan antrean")
    async def cmd_stop(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="stop",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            asyncio.create_task(bot.apply_web_control(guild_id, "stop"))
            emb = _make_embed(
                title="⏹️ Pemutaran Dihentikan",
                description="Seluruh antrean lagu telah dibersihkan.",
                color=0xEF4444,
                category_label="Athenaa Music Controller",
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="shuffle", description="Acak urutan antrean musik")
    async def cmd_shuffle(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="shuffle",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
            )
            await bot._notify_web(guild_id)
            emb = _make_embed(
                title="🔀 Antrean Diacak",
                description="Urutan lagu di dalam antrean server berhasil diacak.",
                color=0xDC95FF,
                category_label="Athenaa Queue Manager",
            )
            await interaction.response.send_message(embed=emb)
        except PermissionError as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="volume", description="Atur volume suara bot antara 1% hingga 100%")
    async def cmd_volume(interaction: discord.Interaction, persen: int) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="volume",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
                value=persen,
            )
            await bot.apply_web_control(guild_id, "volume", persen)
            emb = _make_embed(
                title=f"🔊 Volume Diatur ke {persen}%",
                description=_build_progress_bar(persen, 100),
                color=0xDC95FF,
                category_label="Audio Control",
            )
            await interaction.response.send_message(embed=emb)
        except (PermissionError, ValueError) as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="⚠️ Gagal Mengubah Volume", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="loop", description="Atur mode pengulangan lagu (off, one, queue)")
    @app_commands.describe(mode="Pilih mode pengulangan lagu")
    @app_commands.choices(mode=[
        app_commands.Choice(name="⏹️ Matikan Loop (Off)", value="off"),
        app_commands.Choice(name="🔂 Ulangi 1 Lagu (One)", value="one"),
        app_commands.Choice(name="🔁 Ulangi Seluruh Antrean (Queue)", value="queue"),
    ])
    async def cmd_loop(interaction: discord.Interaction, mode: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        try:
            queue_service.control_playback(
                guild_id=guild_id,
                action="loop",
                actor_id=uid,
                user_roles=roles,
                is_admin=is_admin,
                value=mode.lower(),
            )
            await bot._notify_web(guild_id)
            emb = _make_embed(
                title=f"🔁 Mode Loop: {mode.upper()}",
                description="Pengaturan pengulangan lagu telah diperbarui.",
                color=0xDC95FF,
                category_label="Athenaa Queue Manager",
            )
            await interaction.response.send_message(embed=emb)
        except (PermissionError, ValueError) as exc:
            await interaction.response.send_message(
                embed=_make_embed(title="⚠️ Mode Loop Tidak Valid", description=str(exc), color=0xEF4444),
                ephemeral=True,
            )

    @bot.tree.command(name="autoplay", description="Aktifkan/nonaktifkan pemutaran lagu lanjutan otomatis saat antrean habis")
    async def cmd_autoplay(interaction: discord.Interaction, aktif: bool) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        st.autoplay = bool(aktif)
        await bot._notify_web(guild_id)
        emb = _make_embed(
            title=f"📻 Autoplay: {'AKTIF' if aktif else 'NONAKTIF'}",
            description="Bot akan otomatis memutar lagu rekomendasi saat antrean habis." if aktif else "Autoplay dinonaktifkan.",
            color=0xDC95FF if aktif else 0x64748B,
            category_label="Athenaa Queue Manager",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="247", description="Pertahankan koneksi bot di voice channel selama 24/7")
    async def cmd_247(interaction: discord.Interaction, aktif: bool) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        st.mode_247 = bool(aktif)
        if aktif:
            await bot.ensure_voice_connected(guild_id, st.voice_channel_id, str(interaction.user.id))
        await bot._notify_web(guild_id)
        emb = _make_embed(
            title=f"🌙 Mode 24/7: {'AKTIF' if aktif else 'NONAKTIF'}",
            description="Bot akan tetap berada di Voice Channel selama 24/7." if aktif else "Mode 24/7 dinonaktifkan.",
            color=0xDC95FF if aktif else 0x64748B,
            category_label="Athenaa Voice Engine",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="lyrics", description="Tampilkan lirik lagu yang sedang diputar atau berdasarkan judul")
    async def cmd_lyrics(interaction: discord.Interaction, judul: Optional[str] = None) -> None:
        await interaction.response.defer()
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        title = judul or (st.current_track.title if st.current_track else "")
        artist = "" if judul else (st.current_track.artist if st.current_track else "")

        if not title:
            await interaction.followup.send(
                embed=_make_embed(
                    title="🎤 Judul Lagu Diperlukan",
                    description="Tidak ada lagu aktif. Masukkan parameter `judul` pada `/lyrics`.",
                    color=0xEF4444,
                )
            )
            return

        res = await asyncio.to_thread(lyrics_service.get_lyrics, title, artist)
        if not res.found:
            await interaction.followup.send(
                embed=_make_embed(
                    title=f"🎤 Lirik Belum Ditemukan: {title}",
                    description=res.message or "Belum tersedia di database LRCLIB.",
                    color=0xF59E0B,
                    category_label="LRCLIB Lyrics Engine",
                )
            )
            return

        snippet = res.plain_lyrics[:1800] if res.plain_lyrics else "\n".join(l.text for l in res.synced_lines[:30])
        emb = _make_embed(
            title=f"🎤 {res.track_name} — {res.artist_name}",
            description=snippet or "Lirik tersedia di Web Player.",
            color=0xDC95FF,
            category_label=f"LRCLIB • {'Synced Lyrics' if res.status == 'synced' else 'Plain Lyrics'}",
        )
        await interaction.followup.send(embed=emb)

    @bot.tree.command(name="leave", description="Putuskan koneksi bot dari Voice Channel")
    async def cmd_leave(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, is_admin = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        allowed, reason = check_host_lock_permission(
            user_id=uid,
            user_roles=roles,
            is_admin=is_admin,
            session_host_id=st.host_user_id,
            action="stop",
        )
        if not allowed:
            await interaction.response.send_message(
                embed=_make_embed(title="🔒 Akses Ditolak", description=reason, color=0xEF4444),
                ephemeral=True,
            )
            return

        st.mode_247 = False
        queue_service.control_playback(
            guild_id=guild_id,
            action="stop",
            actor_id=uid,
            user_roles=roles,
            is_admin=True,
        )
        bot._playback_gen[guild_id] = bot._playback_gen.get(guild_id, 0) + 1
        bot._active_vc_track_id.pop(guild_id, None)
        if interaction.guild and interaction.guild.voice_client:
            await interaction.guild.voice_client.disconnect(force=True)
        await bot._notify_web(guild_id)
        await interaction.response.send_message(
            embed=_make_embed(
                title="👋 Keluar dari Voice Channel",
                description="Koneksi voice diputus dan antrean sesi telah dibersihkan.",
                color=0xDC95FF,
            )
        )

    # =========================================================================
    # Academic & Waskita Slash Commands (/tugas, /tugas_list, /tugas_add, /tugas_done, /tugas_hapus)
    # =========================================================================
    async def _send_tugas_list_response(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        tasks = academy_service.get_active_tasks_for_daily_reminder(guild_id)
        discord_files, module_metas = _collect_task_module_files(
            guild_id,
            task_ids=[t.task_id for t in tasks] if tasks else None,
        )

        if not tasks:
            desc_text = (
                "Semua tugas telah diselesaikan atau belum ada tugas aktif!\n"
                "🔄 Sistem menyinkronkan tugas Waskita/Moodle otomatis setiap **1 jam** "
                "dan menghapus otomatis tugas yang sudah melewati tenggat waktu.\n"
                "Gunakan `/tugas_add` atau `/sync_waskita` untuk menyinkronkan tugas baru."
            )
            if module_metas:
                mod_lines = "\n".join(
                    f"• 📄 **{m['original_filename']}** *(oleh {m['uploaded_by']})*"
                    for m in module_metas
                )
                desc_text += f"\n\n**📦 Lampiran Modul Tersedia ({len(module_metas)} File):**\n{mod_lines}"

            emb = _make_embed(
                title="🎓 Tidak Ada Tugas Akademik Aktif",
                description=desc_text,
                color=0xDC95FF,
                category_label="Athenaa Academic & Waskita Reminder",
            )
            if discord_files:
                await interaction.followup.send(embed=emb, files=discord_files)
            else:
                await interaction.followup.send(embed=emb)
            return

        wib_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta"))
        emb = build_daily_task_reminder_embed(
            tasks=tasks,
            date_wib_str=wib_now.strftime("%Y-%m-%d"),
            now_ref=wib_now,
            module_metas=module_metas,
        )
        if discord_files:
            await interaction.followup.send(embed=emb, files=discord_files)
        else:
            await interaction.followup.send(embed=emb)

    @bot.tree.command(
        name="tugas",
        description="Lihat daftar tugas akademik aktif beserta pengiriman file modul lampiran",
    )
    async def cmd_tugas(interaction: discord.Interaction) -> None:
        await _send_tugas_list_response(interaction)

    @bot.tree.command(
        name="tugas_list",
        description="Lihat daftar tugas akademik aktif beserta pengiriman file modul lampiran",
    )
    async def cmd_tugas_list(interaction: discord.Interaction) -> None:
        await _send_tugas_list_response(interaction)

    @bot.tree.command(
        name="tugas_add",
        description="Tambahkan tugas akademik baru secara manual (bisa sekaligus lampirkan file modul)",
    )
    async def cmd_tugas_add(
        interaction: discord.Interaction,
        mata_kuliah: str,
        judul: str,
        deadline_iso: str,
        file_modul: Optional[discord.Attachment] = None,
    ) -> None:
        await interaction.response.defer()
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        creator_name = interaction.user.display_name
        task = academy_service.create_task(
            guild_id=guild_id,
            course_name=mata_kuliah,
            title=judul,
            deadline_iso=deadline_iso,
            created_by=creator_name,
        )

        attached_files_to_send: List[Any] = []
        modul_status_text = ""

        if file_modul is not None:
            if getattr(file_modul, 'size', 0) > 15 * 1024 * 1024:
                await interaction.response.send_message('⛔ Ukuran file modul melebihi batas maksimal 15 MB.', ephemeral=True)
                return
            raw_bytes = await file_modul.read()
            ok, err_msg, stored_name = sanitize_and_validate_attachment(
                file_modul.filename,
                raw_bytes[:64] if raw_bytes else b"",
                max_mb=15,
            )
            if ok and len(raw_bytes) <= 15 * 1024 * 1024:
                target_dirs = [Path("modules")]
                if getattr(settings, "modules_dir", None):
                    target_dirs.insert(0, Path(settings.modules_dir))
                saved_fp: Optional[Path] = None
                for m_dir in target_dirs:
                    try:
                        m_dir.mkdir(parents=True, exist_ok=True)
                        fp = m_dir / stored_name
                        fp.write_bytes(raw_bytes)
                        if saved_fp is None:
                            saved_fp = fp
                    except Exception:
                        pass

                att_id = f"att-{uuid.uuid4().hex[:10]}"
                now_iso = datetime.now(timezone.utc).isoformat()
                with db_manager.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO task_attachments (
                            attachment_id, task_id, guild_id, original_filename,
                            stored_filename, mime_type, size_bytes, uploaded_by, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            att_id,
                            task.task_id,
                            guild_id,
                            file_modul.filename,
                            stored_name,
                            file_modul.content_type or "application/pdf",
                            len(raw_bytes),
                            creator_name,
                            now_iso,
                        ),
                    )
                if saved_fp and saved_fp.is_file() and DISCORD_PY_AVAILABLE:
                    attached_files_to_send.append(
                        discord.File(str(saved_fp), filename=file_modul.filename)
                    )
                modul_status_text = f"\n📎 **File Modul:** `{file_modul.filename}` *(Tersimpan & Terlampir)*"
            else:
                modul_status_text = f"\n⚠️ **File Modul Ditolak:** {err_msg}"

        emb = _make_embed(
            title="✅ Tugas Akademik Ditambahkan",
            description=f"**{task.title}** berhasil disimpan ke server.{modul_status_text}",
            color=0xDC95FF,
            category_label="Athenaa Academic Tracker",
        )
        emb.add_field(name="Mata Kuliah", value=task.course_name, inline=True)
        emb.add_field(name="ID Tugas", value=f"`{task.task_id}`", inline=True)
        emb.add_field(name="Deadline", value=f"`{task.deadline_iso[:16].replace('T', ' ')}`", inline=True)

        if attached_files_to_send:
            await interaction.followup.send(embed=emb, files=attached_files_to_send)
        else:
            await interaction.followup.send(embed=emb)

    @bot.tree.command(
        name="tugas_done",
        description="Tandai tugas akademik sebagai selesai dan hentikan reminder",
    )
    async def cmd_tugas_done(interaction: discord.Interaction, task_id: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        ok = academy_service.set_task_completion(
            guild_id=guild_id,
            task_id=task_id.strip(),
            completed=True,
            actor_name=interaction.user.display_name,
        )
        if not ok:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="❌ Tugas Tidak Ditemukan",
                    description=f"ID tugas `{task_id}` tidak ditemukan di server ini. Cek ID melalui `/tugas`.",
                    color=0xEF4444,
                ),
                ephemeral=True,
            )
            return
        emb = _make_embed(
            title="🎉 Tugas Ditandai Selesai!",
            description=f"Tugas `{task_id}` telah diselesaikan oleh **{interaction.user.display_name}**. Pengingat berikutnya dihentikan.",
            color=0xDC95FF,
            category_label="Athenaa Academic Tracker",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(
        name="tugas_hapus",
        description="Hapus tugas akademik dari database berdasarkan ID Tugas",
    )
    async def cmd_tugas_hapus(interaction: discord.Interaction, task_id: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        ok = academy_service.delete_task(guild_id, task_id.strip())
        if not ok:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="❌ Gagal Menghapus Tugas",
                    description=f"Tugas dengan ID `{task_id}` tidak ditemukan.",
                    color=0xEF4444,
                ),
                ephemeral=True,
            )
            return
        emb = _make_embed(
            title="🗑️ Tugas Berhasil Dihapus",
            description=f"Tugas `{task_id}` telah dihapus dari database.",
            color=0x38BDF8,
            category_label="Athenaa Academic Tracker",
        )
        await interaction.response.send_message(embed=emb)

    async def _run_waskita_sync(interaction: discord.Interaction, ical_url: Optional[str] = None) -> None:
        await interaction.response.defer()
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        try:
            res = await asyncio.to_thread(
                academy_service.sync_moodle_ics_content,
                guild_id,
                "",
                interaction.user.display_name,
                ical_url or "",
            )
            purged_info = (
                f"\n🗑️ **Tugas Lewat Deadline Dihapus:** `{res.get('purged_expired', 0)}`"
                if "purged_expired" in res
                else ""
            )
            emb = _make_embed(
                title="🔄 Sinkronisasi Kalender Waskita Selesai",
                description=(
                    f"Data kalender akademik Waskita berhasil disinkronkan tanpa duplikasi UID.\n\n"
                    f"📥 **Tugas Baru:** `{res['inserted']}`\n"
                    f"♻️ **Tugas Diperbarui:** `{res['updated']}`"
                    f"{purged_info}\n"
                    f"🔗 **Sumber Konfigurasi:** `{str(res.get('source_used', 'Waskita .env')).replace('Moodle', 'Waskita')}`"
                ),
                color=0x38BDF8,
                category_label="Waskita iCal & Credentials Sync • Athenaa v8.10",
            )
            active_tasks = academy_service.get_active_tasks_for_daily_reminder(guild_id)
            if active_tasks:
                wib_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta"))
                _, mod_metas = _collect_task_module_files(
                    guild_id,
                    task_ids=[t.task_id for t in active_tasks],
                )
                task_preview_emb = build_daily_task_reminder_embed(
                    tasks=active_tasks,
                    date_wib_str=wib_now.strftime("%Y-%m-%d"),
                    now_ref=wib_now,
                    module_metas=mod_metas,
                )
                await interaction.followup.send(embeds=[emb, task_preview_emb])
            else:
                await interaction.followup.send(embed=emb)
        except Exception as exc:
            await interaction.followup.send(
                embed=_make_embed(title="❌ Gagal Sinkronisasi Waskita", description=str(exc), color=0xEF4444)
            )

    @bot.tree.command(name="sync_waskita", description="Sinkronkan tugas dari Kalender Waskita (.ics atau Kredensial .env)")
    async def cmd_sync_waskita(interaction: discord.Interaction, ical_url: Optional[str] = None) -> None:
        await _run_waskita_sync(interaction, ical_url)

    @bot.tree.command(name="sync_moodle", description="Sinkronkan tugas dari Kalender Waskita (.ics atau Kredensial .env)")
    async def cmd_sync_moodle(interaction: discord.Interaction, ical_url: Optional[str] = None) -> None:
        await _run_waskita_sync(interaction, ical_url)

    # =========================================================================
    # Student Productivity Addon Commands (/pomodoro, /ipk, /kelompok)
    # =========================================================================
    @bot.tree.command(name="pomodoro", description="Mulai timer fokus belajar Pomodoro di Discord (+30 EXP)")
    async def cmd_pomodoro(
        interaction: discord.Interaction,
        fokus_menit: int = 25,
        istirahat_menit: int = 5,
        topik: str = "Belajar Mandiri & Tugas Kuliah",
    ) -> None:
        fokus_clamped = max(1, min(120, fokus_menit))
        istirahat_clamped = max(1, min(60, istirahat_menit))
        guild_id = str(interaction.guild_id or settings.main_guild_id)

        leveled_up, lvl, c_exp, m_exp = leveling_service.process_voice_activity(
            guild_id=guild_id,
            user_id=str(interaction.user.id),
            username=interaction.user.name,
            display_name=interaction.user.display_name,
            activity_type="pomodoro",
            cooldown_seconds=30,
            exp_gain=30,
        )

        emb = _make_embed(
            title=f"🍅 Sesi Fokus Pomodoro Dimulai ({fokus_clamped} Menit)",
            description=(
                f"🎯 **Topik Fokus:** {topik}\n"
                f"👤 **Peserta:** {interaction.user.mention}\n\n"
                f"⏳ **Waktu Fokus:** `{fokus_clamped} menit` → **Istirahat:** `{istirahat_clamped} menit`\n"
                f"✨ **Bonus Produktivitas:** `+30 EXP` (Level **{lvl}** • `{c_exp}/{m_exp} EXP`)"
                + ("\n🎉 **LEVEL UP!**" if leveled_up else "")
            ),
            color=0x38BDF8,
            category_label="Utilitas Mahasiswa • Pomodoro Timer",
            thumbnail_url=interaction.user.display_avatar.url if interaction.user.display_avatar else "",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="ipk", description="Hitung simulasi IP/IPK dari daftar SKS:Nilai (contoh: 3:A, 4:AB, 3:B+, 2:B)")
    async def cmd_ipk(interaction: discord.Interaction, sks_nilai: str) -> None:
        grade_map = {
            "A": 4.0,
            "A-": 3.7,
            "AB": 3.5,
            "B+": 3.3,
            "B": 3.0,
            "B-": 2.7,
            "BC": 2.5,
            "C+": 2.3,
            "C": 2.0,
            "D": 1.0,
            "E": 0.0,
        }
        total_sks = 0
        total_bobot = 0.0
        detail_rows: List[str] = []

        for raw_pair in sks_nilai.replace(";", ",").split(","):
            pair = raw_pair.strip()
            if ":" not in pair:
                continue
            sks_str, grade_str = pair.split(":", 1)
            try:
                sks = int(sks_str.strip())
                g_clean = grade_str.strip().upper()
                bobot = grade_map.get(g_clean)
                if bobot is None or sks <= 0:
                    continue
                total_sks += sks
                total_bobot += sks * bobot
                detail_rows.append(f"• `{sks} SKS` × Nilai **{g_clean}** (`{bobot:.1f}`) = `{sks * bobot:.1f}`")
            except ValueError:
                continue

        if total_sks == 0:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Format Input IPK Tidak Valid",
                    description="Gunakan format `SKS:Nilai` dipisahkan koma, contoh:\n`/ipk sks_nilai: 3:A, 4:AB, 3:B+, 2:A`",
                    color=0xEF4444,
                    category_label="Kalkulator IP/IPK Mahasiswa",
                ),
                ephemeral=True,
            )
            return

        ipk = total_bobot / total_sks
        if ipk >= 3.51:
            predikat = "🌟 Cum Laude (Dengan Pujian)"
        elif ipk >= 3.01:
            predikat = "✨ Sangat Memuaskan"
        elif ipk >= 2.76:
            predikat = "👍 Memuaskan"
        else:
            predikat = "📘 Cukup / Perlu Peningkatan"

        emb = _make_embed(
            title=f"🎓 Hasil Perhitungan IP / IPK: {ipk:.2f} / 4.00",
            description="\n".join(detail_rows),
            color=0x38BDF8,
            category_label="Utilitas Mahasiswa • Kalkulator Akademik",
        )
        emb.add_field(name="Total SKS", value=f"📚 **{total_sks} SKS**", inline=True)
        emb.add_field(name="Total Mutu", value=f"📊 **{total_bobot:.1f}**", inline=True)
        emb.add_field(name="Predikat", value=predikat, inline=False)
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="kelompok", description="Acak pembagian kelompok tugas dari daftar nama (koma) atau anggota Voice Channel")
    async def cmd_kelompok(
        interaction: discord.Interaction,
        jumlah_kelompok: int = 2,
        daftar_nama: Optional[str] = None,
    ) -> None:
        names: List[str] = []
        if daftar_nama and daftar_nama.strip():
            names = [n.strip() for n in daftar_nama.replace(";", ",").split(",") if n.strip()]
        elif isinstance(interaction.user, discord.Member) and interaction.user.voice and interaction.user.voice.channel:
            names = [m.display_name for m in interaction.user.voice.channel.members if not m.bot]

        if len(names) < 2:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Daftar Anggota Kurang",
                    description="Masukkan minimal 2 nama dipisahkan koma (mis. `Budi, Sari, Andi, Dinda`) atau masuk ke Voice Channel terlebih dahulu.",
                    color=0xEF4444,
                    category_label="Generator Kelompok Tugas",
                ),
                ephemeral=True,
            )
            return

        random.shuffle(names)
        k_count = max(1, min(jumlah_kelompok, len(names)))
        groups: List[List[str]] = [[] for _ in range(k_count)]
        for idx, person in enumerate(names):
            groups[idx % k_count].append(person)

        emb = _make_embed(
            title=f"👥 Pembagian {k_count} Kelompok Tugas ({len(names)} Anggota)",
            description="Hasil pengacakan anggota secara adil & merata:",
            color=0x38BDF8,
            category_label="Utilitas Mahasiswa • Randomizer Kelompok",
        )
        for i, grp in enumerate(groups, start=1):
            emb.add_field(
                name=f"Kelompok {i} ({len(grp)} orang)",
                value="\n".join(f"• {p}" for p in grp) or "—",
                inline=True,
            )
        await interaction.response.send_message(embed=emb)

    # =========================================================================
    # Leaderboard & AFK Slash Commands
    # =========================================================================
    @bot.tree.command(name="level", description="Lihat kartu profil Level dan progres EXP (Chat, Join Voice, Speak, Listening, Streaming)")
    async def cmd_level(interaction: discord.Interaction, member: Optional[discord.Member] = None) -> None:
        target = member or interaction.user
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        prof = leveling_service.get_profile(
            guild_id=guild_id,
            user_id=str(target.id),
            username=target.name,
            display_name=target.display_name,
        )
        bar = _build_progress_bar(prof["current_exp"], prof["max_exp"])
        emb = _make_embed(
            title=f"🏆 Profil Level — {prof['display_name']}",
            description=(
                f"📊 **Progres Level {prof['level']}:**\n{bar}\n\n"
                f"💡 **Sumber Perolehan EXP:**\n"
                f"• 💬 Chat Server (`+15 EXP`) • 🔊 Join Voice (`+20 EXP`)\n"
                f"• 🎙️ Speak Voice (`+15 EXP/m`) • 🎧 Listening (`+10 EXP/m`) • 🖥️ Streaming (`+25 EXP/m`)"
            ),
            color=0x8B5CF6,
            category_label="Athenaa Leveling & Leaderboard",
            thumbnail_url=target.display_avatar.url if target.display_avatar else "",
        )
        emb.add_field(name="Level Saat Ini", value=f"⭐ **Lv. {prof['level']}**", inline=True)
        emb.add_field(name="EXP Progres", value=f"`{prof['current_exp']} / {prof['max_exp']} EXP`", inline=True)
        emb.add_field(name="Total Aktivitas", value=f"🔥 `{prof['total_messages']} aktivitas`", inline=True)
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="leaderboard", description="Tampilkan Top 15 Leaderboard Server (Chat & Voice Activity)")
    async def cmd_leaderboard(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        board = leveling_service.get_leaderboard(guild_id, limit=15)
        if not board:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="🏆 Leaderboard Server Kosong",
                    description="Belum ada data EXP di server ini.",
                    color=0x8B5CF6,
                )
            )
            return

        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = []
        for r in board:
            rank_num = r["rank"]
            rank_badge = medals.get(rank_num, f"`#{rank_num}`")
            lines.append(
                f"{rank_badge} **{r['display_name']}** — **Lv. {r['level']}** (`{r['current_exp']}/{r['max_exp']} EXP` • `{r['total_messages']} akt`)"
            )
        emb = _make_embed(
            title=f"🏆 Top {len(board)} Leaderboard Server",
            description=(
                "\n".join(lines)
                + "\n\n✨ *Dapatkan EXP melalui Chat, Join Voice, Speak, Listening, Streaming, & Minigames!*"
            ),
            color=0x8B5CF6,
            category_label="Athenaa Server Leaderboard",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="afk", description="Pasang status AFK di server ini")
    async def cmd_afk(interaction: discord.Interaction, alasan: str = "Sedang AFK") -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        leveling_service.set_afk(
            guild_id=guild_id,
            user_id=str(interaction.user.id),
            username=interaction.user.display_name,
            reason=alasan,
        )
        emb = _make_embed(
            title="💤 Status AFK Diaktifkan",
            description=(
                f"👤 **Anggota:** {interaction.user.mention}\n"
                f"💬 **Alasan:** {alasan}\n\n"
                f"*Bot akan memberi tahu siapa pun yang me-mention kamu dan mencabut AFK otomatis saat kamu kembali chat.*"
            ),
            color=0xF59E0B,
            category_label="Sistem Status AFK",
            thumbnail_url=interaction.user.display_avatar.url if interaction.user.display_avatar else "",
        )
        await interaction.response.send_message(embed=emb)

    # =========================================================================
    # Fun & Interactive Minigames Slash Commands (/kuis, /mathbattle, /suit, /8ball, /dadu)
    # =========================================================================
    # [v8.8] Replaced by All-in-One Group subcommand (legacy /kuis retired)
    async def cmd_kuis(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        q = random.choice(TRIVIA_QUESTIONS)
        opts_text = "\n".join(f"**{opt}**" for opt in q["options"])
        emb = _make_embed(
            title=f"🧠 Kuis Trivia: {q['category']}",
            description=f"**{q['question']}**\n\n{opts_text}\n\n⏱️ *Klik tombol jawaban di bawah dalam 45 detik untuk meraih **+25 EXP**!*",
            color=0xEC4899,
            category_label="Athenaa Minigames • Trivia Kampus",
        )
        view = TriviaQuizView(q, guild_id)
        await interaction.response.send_message(embed=emb, view=view)

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /mathbattle retired)
    async def cmd_mathbattle(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        a = random.randint(12, 48)
        b = random.randint(6, 29)
        c = random.randint(2, 9)
        op_choice = random.choice(["+", "-", "*"])
        if op_choice == "+":
            expr = f"({a} × {c}) + {b}"
            ans = (a * c) + b
        elif op_choice == "-":
            expr = f"({a} × {c}) - {b}"
            ans = (a * c) - b
        else:
            expr = f"({a} + {b}) × {c}"
            ans = (a + b) * c

        wrongs = {ans + random.choice([-12, -6, -4, 4, 6, 10, 14]) for _ in range(10)}
        wrongs.discard(ans)
        options = [ans] + list(wrongs)[:3]
        while len(options) < 4:
            options.append(ans + len(options) * 3)
        random.shuffle(options)

        emb = _make_embed(
            title="⚡ Math Battle — Siapa Cepat Dia Dapat!",
            description=(
                f"Berapakah hasil dari operasi berikut?\n\n"
                f"# `{expr} = ?`\n\n"
                f"🏆 *Klik tombol jawaban yang benar untuk mendapatkan **+20 EXP**!*"
            ),
            color=0xEC4899,
            category_label="Athenaa Minigames • Math Battle",
        )
        view = MathBattleView(expr, ans, options, guild_id)
        await interaction.response.send_message(embed=emb, view=view)

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /suit retired)
    @app_commands.describe(pilihan="Pilih Batu, Gunting, atau Kertas")
    @app_commands.choices(pilihan=[
        app_commands.Choice(name="🪨 Batu", value="batu"),
        app_commands.Choice(name="✂️ Gunting", value="gunting"),
        app_commands.Choice(name="📄 Kertas", value="kertas"),
    ])
    async def cmd_suit(interaction: discord.Interaction, pilihan: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        user_pick = pilihan.strip().lower()
        valid = {"batu": "🪨 Batu", "gunting": "✂️ Gunting", "kertas": "📄 Kertas"}
        if user_pick not in valid:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Pilihan Suit Tidak Valid",
                    description="Pilih salah satu: `batu`, `gunting`, atau `kertas`.",
                    color=0xEF4444,
                ),
                ephemeral=True,
            )
            return

        bot_pick = random.choice(list(valid.keys()))
        wins = {("batu", "gunting"), ("gunting", "kertas"), ("kertas", "batu")}
        if user_pick == bot_pick:
            outcome = "🤝 **Hasil Seri!** Pikiran kita sejalan."
            color = 0xF59E0B
        elif (user_pick, bot_pick) in wins:
            _, lvl, c_exp, m_exp = leveling_service.process_voice_activity(
                guild_id=guild_id,
                user_id=str(interaction.user.id),
                username=interaction.user.name,
                display_name=interaction.user.display_name,
                activity_type="minigame",
                cooldown_seconds=10,
                exp_gain=15,
            )
            outcome = f"🎉 **Kamu Menang! (+15 EXP)** • Level **{lvl}** (`{c_exp}/{m_exp} EXP`)"
            color = 0xDC95FF
        else:
            outcome = "😄 **Athenaa Menang!** Coba lagi keberuntunganmu."
            color = 0xEC4899

        emb = _make_embed(
            title="✊✋✌️ Suit Batu-Gunting-Kertas",
            description=outcome,
            color=color,
            category_label="Athenaa Minigames",
        )
        emb.add_field(name=interaction.user.display_name, value=valid[user_pick], inline=True)
        emb.add_field(name="VS", value="⚡", inline=True)
        emb.add_field(name="Athenaa Bot", value=valid[bot_pick], inline=True)
        await interaction.response.send_message(embed=emb)

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /8ball retired)
    async def cmd_8ball(interaction: discord.Interaction, pertanyaan: str) -> None:
        answers = [
            "✨ Pasti berhasil! Gas terus tanpa ragu.",
            "🟢 Sangat mungkin terjadi dalam waktu dekat.",
            "🔥 Tanda-tandanya sangat positif, lanjutkan!",
            "🤔 Coba fokus selesaikan tugas kuliah dulu, baru tanya lagi.",
            "⏳ Sabar sebentar, waktunya belum tepat.",
            "🎲 Peluangnya 50:50, pastikan kamu sudah siap.",
            "🛑 Sebaiknya pikirkan rencana cadangan (Plan B).",
        ]
        emb = _make_embed(
            title="🐚 Kerang Ajaib Athenaa",
            description=f"❓ **Pertanyaan:** *{pertanyaan}*\n\n🔮 **Jawaban:** **{random.choice(answers)}**",
            color=0xEC4899,
            category_label="Athenaa Fun Addon",
        )
        await interaction.response.send_message(embed=emb)

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /dadu retired)
    async def cmd_dadu(interaction: discord.Interaction, sisi: int = 6) -> None:
        max_sides = max(2, min(1000, sisi))
        rolled = random.randint(1, max_sides)
        emb = _make_embed(
            title=f"🎲 Lemparan Dadu d{max_sides}",
            description=f"**{interaction.user.display_name}** melempar dadu **{max_sides} sisi** dan mendapatkan angka:\n\n# 🎯 `{rolled}`",
            color=0xEC4899,
            category_label="Athenaa Minigames • Dice Roller",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="invite", description="Dapatkan link invite resmi untuk mengundang Athenaa Bot ke server Discord")
    async def cmd_invite(interaction: discord.Interaction) -> None:
        client_id = str(getattr(bot.user, "id", "") or settings.discord_client_id or "").strip()
        if not client_id:
            await interaction.response.send_message(
                "⚠️ `DISCORD_CLIENT_ID` belum terdeteksi.",
                ephemeral=True,
            )
            return

        admin_invite = (
            f"https://discord.com/oauth2/authorize?client_id={client_id}"
            "&permissions=8&scope=bot%20applications.commands"
        )
        standard_invite = (
            f"https://discord.com/oauth2/authorize?client_id={client_id}"
            "&permissions=36793408&scope=bot%20applications.commands"
        )

        emb = _make_embed(
            title="🔗 Undang Athenaa Bot ke Server Discord",
            description=(
                "Pilih salah satu tautan di bawah untuk mengundang **Athenaa** beserta seluruh Slash Commands (`/play`, `/nowplaying`, `/tugas`, `/sync_waskita`, `/leaderboard`, dll.):\n\n"
                f"👑 **[Link Invite Full Akses (Administrator — Direkomendasikan)]({admin_invite})**\n"
                f"🎵 **[Link Invite Standar (Voice, Musik, Embed & Slash Commands)]({standard_invite})**\n\n"
                f"🌐 **Web Dashboard:** [{settings.web_base_url}]({settings.web_base_url})"
            ),
            color=0xDC95FF,
            category_label="Athenaa Bot Invite Link",
        )
        view = discord.ui.View()
        view.add_item(
            discord.ui.Button(
                label="👑 Invite Bot (Full Admin)",
                style=discord.ButtonStyle.link,
                url=admin_invite,
            )
        )
        view.add_item(
            discord.ui.Button(
                label="🎵 Invite Bot (Standar Musik & Voice)",
                style=discord.ButtonStyle.link,
                url=standard_invite,
            )
        )
        await interaction.response.send_message(embed=emb, view=view)


    # =========================================================================
    # Interactive /help Command, RAM Optimizer & 19 New Features (Athenaa v8.10)
    # =========================================================================
    def _build_help_embed_by_category(cat_key: str, guild_id: str) -> discord.Embed:
        st = queue_service.get_state(guild_id)
        web_base = (settings.web_base_url or "https://bot.athenaa.my.id").rstrip("/")
        ram_mb = get_process_ram_mb()
        cat = (cat_key or "all").lower().strip()

        if cat == "music":
            emb = discord.Embed(
                title="🎵 Musik, Voice, DSP & Server Wrapped",
                description=(
                    f"Audio diunduh penuh lewat **Fast Chunked Local Engine** tanpa patah-patah. Kontrol langsung dari **[Web Console]({web_base}/console)**:\n\n"
                    "> 🎧 **`/play <judul / link>`** • **`/search`** • **`/nowplaying`** *(progress bar live + auto-hapus)*\n"
                    "> 📜 **`/queue`** • **`/remove`** • **`/move`** • **`/skipto`** • **`/clear`** • **`/shuffle`**\n"
                    "> ⏭️ **`/skip`** • **`/pause`** • **`/resume`** • **`/replay`** • **`/previous`** • **`/stop`** • **`/leave`**\n"
                    "> 🎚️ **`/filter`** *(Bassboost/Nightcore/8D/Lo-Fi/Karaoke)* • **`/volume`** • **`/loop`** • **`/seek`**\n"
                    "> ✨ **`/autoplay`** • **`/247`** • **`/sleeptimer`** • **`/lyrics`** • **`/grab`** • **`/history`**\n"
                    "> 🏆 **`/wrapped`** *(Server Music Wrapped)* • **`/tebaklagu`** *(Voice Quiz +35 EXP)*"
                ),
                color=discord.Color(0x9E7EB5),
                timestamp=datetime.now(timezone.utc),
            )
            emb.set_author(name="✦ Athenaa Help Center v8.10 • Musik & Voice")
            emb.set_footer(text=f"Filter: {getattr(st, 'audio_filter', 'normal').upper()} • Autoplay: {'ON' if st.autoplay else 'OFF'} • RAM: {ram_mb} MB")
            return emb

        if cat == "allinone":
            emb = discord.Embed(
                title="⚡ All-in-One Suite (6 Grup • 93 Subcommand)",
                description=(
                    f"Lihat daftar lengkap beserta **Command Builder** di **[Katalog /commands]({web_base}/commands)**:\n\n"
                    "> 🛠️ **`/util`** *(18)* — `avatar`, `banner`, `userinfo`, `serverinfo`, `emoji`, `id`, `color`, `gradient`, `qr`, `unshorten`, `timestamp`, `weather`, `convert`\n"
                    "> 💻 **`/dev`** *(16)* — `base64`, `hex`, `binary`, `morse`, `hash`, `uuid`, `json`, `urlencode`, `regex`, `calc`, `password`, `wordcount`, `case`, `httpstatus`\n"
                    "> 🎉 **`/fun`** *(16)* — `choose`, `8ball`, `coinflip`, `roll`, `ship`, `rate`, `poll`, `truth`, `dare`, `wouldyourather`, `fact`, `quote`, `joke`, `roast`, `compliment`, `say`\n"
                    "> ⚔️ **`/games`** *(10 PvP + EXP)* — `rps`, `tictactoe`, `blackjack`, `trivia`, `guess`, `scramble`, `math`, `hangman`, `typing`, `memory`\n"
                    "> 💜 **`/social`** *(25 GIF & Rep)* — `pat` *(Pet-Pet!)*, `kiss`, `cuddle`, `handhold`, `feed`, `tickle`, `kabedon`, `slap`, `bite`, `bonk`, `punch`, `kick`, `yeet`, `hug`, `poke`, `smug`, `baka`, `profile`, `rep`, dll\n"
                    "> 🌐 **`/info`** *(8 Live)* — `wiki`, `define`, `translate`, `github`, `npm`, `pypi`, `anime`, `crypto`"
                ),
                color=discord.Color(0xC4A4DA),
                timestamp=datetime.now(timezone.utc),
            )
            emb.set_author(name="✦ Athenaa Help Center v8.10 • All-in-One Suite")
            emb.set_footer(text="Semua minigame mendukung duel PvP / balapan antar-member + bonus EXP RPG")
            return emb

        if cat == "academic":
            emb = discord.Embed(
                title="🎓 Akademik, Waskita LMS & Natural Reminder",
                description=(
                    "Pantau tugas kuliah otomatis pukul **00:01 WIB** & simpan pengingat santai lewat `@Athena`:\n\n"
                    "> ⏰ **`@Athena ingetin <waktu> <pesan>`** — Pengingat bahasa natural (mis. *10 menit lagi* / *besok jam 8 pagi*)\n"
                    "> 📋 **`/reminders`** • **`/remindme`** — Kelola pengingat pribadimu\n"
                    "> 📚 **`/tugas`** • **`/tugas_add`** • **`/tugas_done`** • **`/tugas_hapus`** • **`/sync_waskita`**\n"
                    "> 🍅 **`/pomodoro`** (`+30 EXP`) • **`/ipk`** • **`/target_ipk`** • **`/flashcard`** • **`/kelompok`**"
                ),
                color=discord.Color(0x9E7EB5),
                timestamp=datetime.now(timezone.utc),
            )
            emb.set_author(name="✦ Athenaa Help Center v8.10 • Akademik & AI")
            emb.set_footer(text="Auto-Sync Waskita setiap 1 jam • Pengingat harian pukul 00:01 WIB")
            return emb

        if cat == "community":
            emb = discord.Embed(
                title="🏆 Leveling RPG, Diagnostik & Optimasi RAM",
                description=(
                    "Pantau kesehatan server, keaktifan member, dan kelola bot secara real-time:\n\n"
                    "> 📡 **`/stats`** — Diagnostik real-time Bot, RAM Kontainer, Latency & Audio Engine\n"
                    "> 🧹 **`/ram_clean`** — Bersihkan cache & optimalkan penggunaan RAM kontainer\n"
                    "> 🪪 **`/level`** • **`/leaderboard`** • **`/social profile`** • **`/social rep`** — Progres EXP & Reputasi\n"
                    "> 💤 **`/afk`** — Status AFK otomatis saat disebut member lain\n"
                    "> 🤖 **`/ai_model`** • **`/clear_memory`** • **`/invite`** • **`!sync`** *(Admin)*"
                ),
                color=discord.Color(0x7F5D99),
                timestamp=datetime.now(timezone.utc),
            )
            emb.set_author(name="✦ Athenaa Help Center v8.10 • Sistem & Komunitas")
            emb.set_footer(text=f"RAM Kontainer Aktif: {ram_mb} MB")
            return emb

        emb = discord.Embed(
            title="✨ Pusat Bantuan & Direktori All-in-One Athenaa v8.10",
            description=(
                f"Selamat datang di **Athenaa v8.10**! Pilih kategori di menu dropdown bawah, buka "
                f"**[Web Console]({web_base}/console)**, atau jelajahi **[Katalog /commands]({web_base}/commands)**."
            ),
            color=discord.Color(0x9E7EB5),
            timestamp=datetime.now(timezone.utc),
        )
        emb.set_author(name="✦ Athenaa All-in-One Music, PvP Games, Social & AI Bot")
        emb.add_field(
            name="🎵 1. Musik, DSP, Wrapped & Voice Quiz",
            value=(
                "> `/play` • `/search` • `/nowplaying` • `/queue` • `/skip` • `/pause` • `/stop`\n"
                "> `/filter` • `/lyrics` • `/wrapped` • `/tebaklagu` • `/247` • `/autoplay` • `/sleeptimer`"
            ),
            inline=False,
        )
        emb.add_field(
            name="⚡ 2. All-in-One Groups (93 Subcommand)",
            value=(
                "> `/util` *(18)* • `/dev` *(16)* • `/fun` *(16)*\n"
                "> `/games` *(10 PvP + EXP)* • `/social` *(25 GIF & Pet-Pet)* • `/info` *(8 Live API)*"
            ),
            inline=False,
        )
        emb.add_field(
            name="🎓 3. AI @Athena, Reminder, Akademik & RPG",
            value=(
                "> `@Athena ingetin ...` • `/reminders` • `/tugas` • `/pomodoro` • `/ipk` • `/flashcard`\n"
                "> `/level` • `/leaderboard` • `/afk` • `/stats` • `/ram_clean` • `/invite`"
            ),
            inline=False,
        )
        emb.set_footer(text=f"Athenaa v8.10 • RAM: {ram_mb} MB • Pilih kategori di dropdown bawah")
        return emb

    class HelpCategorySelect(discord.ui.Select):
        def __init__(self, guild_id: str) -> None:
            self.guild_id = guild_id
            options = [
                discord.SelectOption(
                    label="Ringkasan Semua Fitur (v8.10)",
                    value="all",
                    emoji="✨",
                    description="Direktori ringkas seluruh fitur All-in-One Athenaa v8.10",
                ),
                discord.SelectOption(
                    label="Musik, Voice, DSP & Wrapped",
                    value="music",
                    emoji="🎵",
                    description="Play lokal anti-lag, DSP Filter, Lyrics, /wrapped, /tebaklagu",
                ),
                discord.SelectOption(
                    label="All-in-One (/util, /dev, /fun, /games, /social, /info)",
                    value="allinone",
                    emoji="⚡",
                    description="93 subcommand utilitas, coding, PvP games, 25 Social GIF & info",
                ),
                discord.SelectOption(
                    label="Akademik, Waskita & Natural Reminder",
                    value="academic",
                    emoji="🎓",
                    description="@Athena ingetin, Tugas Waskita, Pomodoro, IPK & Flashcard",
                ),
                discord.SelectOption(
                    label="Sistem, RAM Optimizer & Komunitas",
                    value="community",
                    emoji="🏆",
                    description="Stats, RAM Clean, Level EXP, Reputasi & AFK",
                ),
            ]
            super().__init__(
                placeholder="📂 Pilih kategori fitur untuk melihat detail command...",
                min_values=1,
                max_values=1,
                options=options,
            )

        async def callback(self, interaction: discord.Interaction) -> None:
            selected = self.values[0] if self.values else "all"
            await interaction.response.edit_message(
                embed=_build_help_embed_by_category(selected, self.guild_id),
                view=self.view,
            )

    class HelpCategoryView(discord.ui.View):
        def __init__(self, guild_id: str) -> None:
            super().__init__(timeout=300)
            self.guild_id = guild_id
            self.add_item(HelpCategorySelect(guild_id))
            web_base = (settings.web_base_url or "https://bot.athenaa.my.id").rstrip("/")
            self.add_item(
                discord.ui.Button(
                    label="🌐 Web Console",
                    style=discord.ButtonStyle.link,
                    url=f"{web_base}/console",
                )
            )
            self.add_item(
                discord.ui.Button(
                    label="📚 Katalog /commands",
                    style=discord.ButtonStyle.link,
                    url=f"{web_base}/commands",
                )
            )

        @discord.ui.button(label="🔔 Preview Embed Tugas", style=discord.ButtonStyle.secondary)
        async def btn_preview_tasks(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
            wib_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta"))
            tasks = academy_service.get_active_tasks_for_daily_reminder(self.guild_id)
            if not tasks:
                sample_tasks = [
                    type(
                        "SampleTask",
                        (),
                        {
                            "task_id": "tsk-demo01",
                            "course_name": "20261-[25S1TK01-Pemrogr(TK091)]-P",
                            "title": "Tugas Praktikum Pemrograman Lanjut",
                            "deadline_iso": (wib_now + timedelta(hours=18)).isoformat(),
                            "source_type": "moodle_ics",
                            "description": "Format pengumpulan: TUGAS_7_NIM.ZIP melalui halaman Waskita",
                            "source_url": "https://waskita.amikom.ac.id/",
                        },
                    )()
                ]
                tasks = sample_tasks
            emb = build_daily_task_reminder_embed(
                tasks=tasks,
                date_wib_str=wib_now.strftime("%Y-%m-%d"),
                now_ref=wib_now,
            )
            await interaction.response.send_message(embed=emb, ephemeral=True)

        @discord.ui.button(label="🧹 Optimasi RAM", style=discord.ButtonStyle.success)
        async def btn_ram_clean(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
            res = optimize_process_memory(queue_service)
            emb = _make_embed(
                title="🧹 Optimasi RAM Kontainer Selesai",
                description=(
                    f"> 📉 **RAM Sebelum:** `{res['before_mb']} MB`\n"
                    f"> 🟢 **RAM Sesudah:** `{res['after_mb']} MB` *(Dibebaskan: `{res['freed_mb']} MB`)*\n"
                    f"> ♻️ **Objek GC Dibersihkan:** `{res['collected_objects']} objek`\n"
                    f"> 🗑️ **Cache Audio/Stream Dipangkas:** `{res['cleaned_cache_items']} entri`"
                ),
                color=0x9E7EB5,
                category_label="Athenaa RAM Optimizer Engine",
            )
            await interaction.response.send_message(embed=emb, ephemeral=True)

    @bot.tree.command(name="help", description="Tampilkan panduan lengkap fitur Athenaa dengan menu kategori interaktif")
    @app_commands.describe(kategori="Pilih kategori panduan command")
    @app_commands.choices(kategori=[
        app_commands.Choice(name="✨ Ringkasan Semua Fitur", value="all"),
        app_commands.Choice(name="🎵 Musik, Voice & Studio Audio", value="music"),
        app_commands.Choice(name="🎓 Akademik & Waskita LMS", value="academic"),
        app_commands.Choice(name="⚡ All-in-One (6 Grup • 93 Subcommand)", value="allinone"),
        app_commands.Choice(name="🏆 Utilitas, RAM & Komunitas", value="community"),
    ])
    async def cmd_help(interaction: discord.Interaction, kategori: Optional[str] = "all") -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        emb = _build_help_embed_by_category(kategori or "all", guild_id)
        await interaction.response.send_message(embed=emb, view=HelpCategoryView(guild_id))

    @bot.tree.command(name="filter", description="Terapkan efek DSP Audio real-time (normal, bassboost, nightcore, vaporwave, 8d, lofi)")
    @app_commands.describe(preset="Pilih efek audio studio yang ingin diterapkan")
    @app_commands.choices(preset=[
        app_commands.Choice(name="🟢 Normal (Tanpa Filter)", value="normal"),
        app_commands.Choice(name="🔊 Bassboost (+10dB Sub-Bass)", value="bassboost"),
        app_commands.Choice(name="⚡ Nightcore (Upbeat Speed & Pitch)", value="nightcore"),
        app_commands.Choice(name="🌊 Vaporwave (Slowed & Reverb Chill)", value="vaporwave"),
        app_commands.Choice(name="🎧 8D Surround Audio (Rotating Pan)", value="8d"),
        app_commands.Choice(name="☕ Lo-Fi Warm Radio", value="lofi"),
        app_commands.Choice(name="🎤 Karaoke (Vocal Reducer)", value="karaoke"),
        app_commands.Choice(name="✨ Crystal Treble Clarity", value="treble"),
    ])
    async def cmd_filter(interaction: discord.Interaction, preset: str = "normal") -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, _, _ = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        chosen = (preset or "normal").lower().strip()
        valid_presets = ("normal", "bassboost", "nightcore", "vaporwave", "8d", "lofi", "karaoke", "treble")
        if chosen not in valid_presets:
            chosen = "normal"
        st.audio_filter = chosen

        labels = {
            "normal": "🟢 Normal (Studio Flat)",
            "bassboost": "🔊 Bassboost (+10dB Sub-Bass Punch)",
            "nightcore": "⚡ Nightcore (1.22x Pitch & Tempo)",
            "vaporwave": "🌊 Vaporwave (0.84x Slowed & Reverb)",
            "8d": "🎧 8D Surround Audio (Rotating Pan)",
            "lofi": "☕ Lo-Fi Warm Vintage Filter",
            "karaoke": "🎤 Karaoke Vocal Attenuator",
            "treble": "✨ Crystal Treble Clarity",
        }
        if st.current_track and (st.is_playing or st.is_paused):
            cur_pos = int(st.position_sec or 0)
            asyncio.create_task(
                bot.start_or_sync_voice_playback(guild_id, uid, seek_seconds=cur_pos, force_restart=True)
            )

        emb = _make_embed(
            title=f"🎚️ Filter Audio Diperbarui: {labels.get(chosen, chosen)}",
            description=(
                f"> 🎵 **Lagu Aktif:** {st.current_track.title if st.current_track else 'Belum ada lagu aktif'}\n"
                f"> 🎛️ **Preset Efek:** `{labels.get(chosen, chosen)}`\n"
                f"> ⚡ **Status:** Filter langsung diterapkan secara real-time pada stream FFmpeg Opus."
            ),
            color=0xDC95FF,
            category_label="Athenaa Studio DSP Filter",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="seek", description="Lompat ke menit/detik tertentu pada lagu yang sedang diputar (contoh: 01:30 atau 90)")
    @app_commands.describe(waktu="Format mm:ss (misal 01:45) atau jumlah detik (misal 105)")
    async def cmd_seek(interaction: discord.Interaction, waktu: str) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, _, _ = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        if not st.current_track or (not st.is_playing and not st.is_paused):
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Tidak Ada Lagu yang Sedang Diputar",
                    description="Putar lagu terlebih dahulu sebelum menggunakan `/seek`.",
                    color=0xEF4444,
                    category_label="Athenaa Seek Control",
                ),
                ephemeral=True,
            )
            return

        raw_t = (waktu or "").strip()
        target_sec = 0
        try:
            if ":" in raw_t:
                parts = [int(p.strip()) for p in raw_t.split(":")]
                if len(parts) == 2:
                    target_sec = parts[0] * 60 + parts[1]
                elif len(parts) == 3:
                    target_sec = parts[0] * 3600 + parts[1] * 60 + parts[2]
            else:
                target_sec = int(float(raw_t))
        except Exception:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="❌ Format Waktu Tidak Valid",
                    description="Gunakan format `mm:ss` (contoh: `01:30`) atau angka detik (contoh: `90`).",
                    color=0xEF4444,
                    category_label="Athenaa Seek Control",
                ),
                ephemeral=True,
            )
            return

        max_dur = max(1, int(st.current_track.duration_sec or 180))
        target_sec = max(0, min(target_sec, max(0, max_dur - 2)))
        st.position_sec = target_sec
        asyncio.create_task(
            bot.start_or_sync_voice_playback(guild_id, uid, seek_seconds=target_sec, force_restart=True)
        )
        emb = _make_embed(
            title=f"⏩ Lompat ke Posisi {_format_mmss(target_sec)}",
            description=(
                f"> 🎵 **Lagu:** **{st.current_track.title}** — *{st.current_track.artist}*\n"
                f"> ⏱️ **Posisi Baru:** `{_format_mmss(target_sec)} / {_format_mmss(max_dur)}`"
            ),
            color=0xDC95FF,
            category_label="Athenaa Seek Control",
            thumbnail_url=st.current_track.thumbnail_url,
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="replay", description="Putar ulang lagu yang sedang diputar dari awal (00:00)")
    async def cmd_replay(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, _, _ = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        if not st.current_track:
            await interaction.response.send_message(
                embed=_make_embed(title="⚠️ Tidak Ada Lagu Aktif", description="Tidak ada lagu untuk diputar ulang.", color=0xEF4444),
                ephemeral=True,
            )
            return
        st.position_sec = 0
        st.is_playing = True
        st.is_paused = False
        asyncio.create_task(bot.start_or_sync_voice_playback(guild_id, uid, seek_seconds=0, force_restart=True))
        await interaction.response.send_message(
            embed=_make_embed(
                title="🔄 Memutar Ulang Lagu dari Awal",
                description=f"> 🎵 **{st.current_track.title}** — *{st.current_track.artist}*\n> ⏱️ Posisi direset ke `00:00`.",
                color=0xDC95FF,
                category_label="Athenaa Replay Control",
                thumbnail_url=st.current_track.thumbnail_url,
            )
        )

    @bot.tree.command(name="previous", description="Putar kembali lagu sebelumnya dari riwayat server ini")
    async def cmd_previous(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, uname, _, _ = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        prev_track = st.last_played_track or (st.recent_tracks[-2] if len(st.recent_tracks) >= 2 else None)
        if not prev_track:
            await interaction.response.send_message(
                embed=_make_embed(title="⚠️ Riwayat Lagu Sebelumnya Kosong", description="Belum ada lagu sebelumnya di sesi ini.", color=0xF59E0B),
                ephemeral=True,
            )
            return
        queue_service.add_track(
            guild_id=guild_id,
            title=prev_track.title,
            artist=prev_track.artist,
            album=prev_track.album,
            duration_sec=prev_track.duration_sec,
            source_type=prev_track.source_type,
            source_url=prev_track.source_url,
            stream_url=prev_track.stream_url,
            thumbnail_url=prev_track.thumbnail_url,
            requester_id=uid,
            requester_name=uname,
            play_now=True,
        )
        asyncio.create_task(bot.start_or_sync_voice_playback(guild_id, uid, force_restart=True))
        await interaction.response.send_message(
            embed=_make_embed(
                title="⏮️ Memutar Kembali Lagu Sebelumnya",
                description=f"> 🎵 **{prev_track.title}** — *{prev_track.artist}*",
                color=0xDC95FF,
                category_label="Athenaa Previous Track",
                thumbnail_url=prev_track.thumbnail_url,
            )
        )

    @bot.tree.command(name="skipto", description="Lompat langsung ke nomor urut lagu tertentu di dalam antrean")
    @app_commands.describe(posisi="Nomor urut lagu di antrean (lihat /queue)")
    async def cmd_skipto(interaction: discord.Interaction, posisi: int) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, _, _ = _member_context(interaction)
        st = queue_service.get_state(guild_id)
        if posisi < 1 or posisi > len(st.queue):
            await interaction.response.send_message(
                embed=_make_embed(title="❌ Nomor Antrean Tidak Valid", description=f"Pilih nomor antara 1 hingga {len(st.queue)}.", color=0xEF4444),
                ephemeral=True,
            )
            return
        target_item = st.queue[posisi - 1]
        st.queue = st.queue[posisi:]
        for idx_q, q_it in enumerate(st.queue, start=1):
            q_it.position = idx_q
        st.current_track = target_item
        st.is_playing = True
        st.is_paused = False
        st.position_sec = 0
        asyncio.create_task(bot.start_or_sync_voice_playback(guild_id, uid, force_restart=True))
        await interaction.response.send_message(
            embed=_make_embed(
                title=f"⏭️ Melompat ke Antrean #{posisi}",
                description=f"> 🎵 **{target_item.title}** — *{target_item.artist}*",
                color=0xDC95FF,
                category_label="Athenaa Queue Jump",
                thumbnail_url=target_item.thumbnail_url,
            )
        )

    @bot.tree.command(name="move", description="Pindahkan posisi lagu di dalam antrean")
    @app_commands.describe(dari="Nomor urut asal", ke="Nomor urut tujuan")
    async def cmd_move(interaction: discord.Interaction, dari: int, ke: int) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        if dari < 1 or dari > len(st.queue) or ke < 1 or ke > len(st.queue):
            await interaction.response.send_message(
                embed=_make_embed(title="❌ Posisi Antrean Tidak Valid", description=f"Antrean saat ini berisi {len(st.queue)} lagu.", color=0xEF4444),
                ephemeral=True,
            )
            return
        moved = st.queue.pop(dari - 1)
        st.queue.insert(ke - 1, moved)
        for idx_q, q_it in enumerate(st.queue, start=1):
            q_it.position = idx_q
        asyncio.create_task(bot._notify_web(guild_id))
        await interaction.response.send_message(
            embed=_make_embed(
                title="🔀 Urutan Antrean Dipindahkan",
                description=f"Lagu **{moved.title}** dipindahkan dari posisi `#{dari}` ke `#{ke}`.",
                color=0xDC95FF,
                category_label="Athenaa Queue Manager",
            )
        )

    @bot.tree.command(name="clear", description="Bersihkan seluruh daftar antrean tanpa menghentikan lagu yang sedang diputar")
    async def cmd_clear(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        count = len(st.queue)
        st.queue.clear()
        asyncio.create_task(bot._notify_web(guild_id))
        await interaction.response.send_message(
            embed=_make_embed(
                title="🧹 Daftar Antrean Dibersihkan",
                description=f"Berhasil menghapus **{count} lagu** dari daftar antrean. Lagu aktif tetap berjalan.",
                color=0xDC95FF,
                category_label="Athenaa Queue Manager",
            )
        )

    @bot.tree.command(name="history", description="Tampilkan 10 riwayat lagu terakhir yang diputar di server ini")
    async def cmd_history(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        recent = list(reversed(st.recent_tracks[-10:])) if st.recent_tracks else []
        if not recent:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="🕘 Riwayat Pemutaran Masih Kosong",
                    description="Belum ada riwayat lagu yang tercatat pada sesi server ini.",
                    color=0xF59E0B,
                    category_label="Athenaa Play History",
                ),
                ephemeral=True,
            )
            return

        lines = []
        for idx, tr in enumerate(recent, start=1):
            auto_tag = " ✨ *(AI Autoplay)*" if getattr(tr, "is_autoplay", False) else ""
            lines.append(
                f"`#{idx:02d}` **{tr.title}** — *{tr.artist}* (`{_format_mmss(tr.duration_sec)}`){auto_tag}"
            )
        emb = _make_embed(
            title=f"🕘 10 Riwayat Lagu Terakhir ({len(recent)} Lagu)",
            description="\n".join(lines),
            color=0xDC95FF,
            category_label="Athenaa Play History • Anti-Repeat Memory",
            thumbnail_url=recent[0].thumbnail_url if recent else "",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="grab", description="Simpan & kirim informasi lagu yang sedang diputar beserta link ke DM Discord kamu")
    async def cmd_grab(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        tr = st.current_track
        if not tr:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="⚠️ Tidak Ada Lagu Aktif",
                    description="Tidak ada lagu yang sedang diputar saat ini untuk disimpan ke DM.",
                    color=0xEF4444,
                    category_label="Athenaa Grab Track",
                ),
                ephemeral=True,
            )
            return

        dm_emb = discord.Embed(
            title=f"💌 Lagu Disimpan: {tr.title}",
            description=(
                f"> 🎤 **Penyanyi:** **{tr.artist}**\n"
                f"> ⏱️ **Durasi:** `{_format_mmss(tr.duration_sec)}`\n"
                f"> 🔊 **Server:** `{interaction.guild.name if interaction.guild else guild_id}`\n"
                f"> 🔗 **Tautan Audio:** [Buka di YouTube Music]({tr.source_url or 'https://music.youtube.com'})"
            ),
            color=discord.Color(0xDC95FF),
            timestamp=datetime.now(timezone.utc),
        )
        dm_emb.set_author(name="✦ Athenaa Music Grabber • Saved Track")
        if tr.thumbnail_url:
            dm_emb.set_thumbnail(url=tr.thumbnail_url)
        try:
            await interaction.user.send(embed=dm_emb)
            await interaction.response.send_message(
                embed=_make_embed(
                    title="📩 Berhasil Dikirim ke DM Kamu!",
                    description=f"Detail lagu **{tr.title} — {tr.artist}** sudah dikirim ke Direct Message Discord kamu.",
                    color=0x9E7EB5,
                    category_label="Athenaa Music Grabber",
                ),
                ephemeral=True,
            )
        except Exception:
            await interaction.response.send_message(
                embed=dm_emb,
                ephemeral=True,
            )

    _active_sleep_timers: Dict[str, asyncio.Task] = {}

    @bot.tree.command(name="sleeptimer", description="Pasang timer tidur otomatis untuk menghentikan musik & keluar voice channel")
    @app_commands.describe(menit="Pilih durasi timer tidur otomatis")
    @app_commands.choices(menit=[
        app_commands.Choice(name="⏱️ 15 Menit", value=15),
        app_commands.Choice(name="⏱️ 30 Menit", value=30),
        app_commands.Choice(name="⏱️ 45 Menit", value=45),
        app_commands.Choice(name="⏱️ 60 Menit (1 Jam)", value=60),
        app_commands.Choice(name="⏱️ 90 Menit (1.5 Jam)", value=90),
        app_commands.Choice(name="❌ Matikan Sleep Timer (0)", value=0),
    ])
    async def cmd_sleeptimer(interaction: discord.Interaction, menit: int = 30) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        uid, _, roles, _ = _member_context(interaction)
        old_t = _active_sleep_timers.pop(guild_id, None)
        if old_t and not old_t.done():
            old_t.cancel()
        if menit <= 0:
            await interaction.response.send_message(
                embed=_make_embed(title="⏰ Sleep Timer Dibatalkan", description="Timer tidur otomatis telah dinonaktifkan.", color=0xF59E0B)
            )
            return
        clamped = max(1, min(240, menit))
        await interaction.response.send_message(
            embed=_make_embed(
                title=f"🌙 Sleep Timer Aktif ({clamped} Menit)",
                description=f"Athenaa akan otomatis menghentikan musik, membersihkan memori, dan keluar dari Voice Channel dalam **{clamped} menit**.",
                color=0x38BDF8,
                category_label="Athenaa Sleep Timer",
            )
        )

        async def _sleep_task() -> None:
            await asyncio.sleep(clamped * 60)
            st_s = queue_service.get_state(guild_id)
            st_s.mode_247 = False
            queue_service.control_playback(guild_id=guild_id, action="stop", actor_id=uid, user_roles=roles, is_admin=True)
            if interaction.guild and interaction.guild.voice_client:
                try:
                    await interaction.guild.voice_client.disconnect(force=True)
                except Exception:
                    pass
            optimize_process_memory(queue_service)

        _active_sleep_timers[guild_id] = asyncio.create_task(_sleep_task())

    @bot.tree.command(name="ambience", description="Putar audio fokus belajar, coding, atau suasana tenang dari link .env")
    @app_commands.describe(tema="Pilih tema suasana fokus belajar (tautan diatur di .env)")
    @app_commands.choices(tema=[
        app_commands.Choice(name="🌧️ Rainy Bedroom Night (AMBIENCE_RAIN_URL)", value="rain"),
        app_commands.Choice(name="☕ Cozy Study Cafe (AMBIENCE_CAFE_URL)", value="cafe"),
        app_commands.Choice(name="🎧 Lo-Fi Chillhop Study (AMBIENCE_LOFI_URL)", value="lofi"),
        app_commands.Choice(name="💻 Deep Focus Night Coding (AMBIENCE_NIGHT_CODING_URL)", value="night_coding"),
        app_commands.Choice(name="🎹 Peaceful Piano & Rain (AMBIENCE_PIANO_URL)", value="piano"),
    ])
    async def cmd_ambience(interaction: discord.Interaction, tema: str = "rain") -> None:
        amb_url = settings.get_ambience_url(tema)
        await cmd_play.callback(interaction, amb_url)  # type: ignore

    @bot.tree.command(name="tugas_preview", description="Tampilkan preview langsung Redesign Embed Pengingat Tugas Harian & Alert Tenggat")
    async def cmd_tugas_preview(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        wib_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta"))
        tasks = academy_service.get_active_tasks_for_daily_reminder(guild_id)
        if not tasks:
            tasks = [
                type(
                    "SampleTask",
                    (),
                    {
                        "task_id": "tsk-demo01",
                        "course_name": "20261-[25S1TK01-Pemrogr(TK091)]-P",
                        "title": "Tugas 7 — Praktikum Pemrograman",
                        "deadline_iso": (wib_now + timedelta(hours=20)).isoformat(),
                        "source_type": "moodle_ics",
                        "description": "* Aktivitas 10\n\nformat: TUGAS_7_XXXX.ZIP",
                        "source_url": "https://waskita.amikom.ac.id/",
                    },
                )(),
                type(
                    "SampleTask",
                    (),
                    {
                        "task_id": "tsk-demo02",
                        "course_name": "20261-[25S1TK01-Elektro(TK106)]-P",
                        "title": "Praktikum 6 — Rangkaian Induktor & RL AC",
                        "deadline_iso": (wib_now + timedelta(days=3)).isoformat(),
                        "source_type": "moodle_ics",
                        "description": "Laporan praktikum analisis rangkaian RL seri dan simulasi Tinkercad",
                        "source_url": "https://waskita.amikom.ac.id/",
                    },
                )(),
            ]
        _, mod_metas = _collect_task_module_files(guild_id, task_ids=[t.task_id for t in tasks])
        daily_emb = build_daily_task_reminder_embed(
            tasks=tasks,
            date_wib_str=wib_now.strftime("%Y-%m-%d"),
            now_ref=wib_now,
            module_metas=mod_metas,
        )
        first_t = tasks[0]
        dl_str, cd_str = _format_wib_deadline_and_countdown(first_t.deadline_iso, now_ref=wib_now)
        stage_emb = build_stage_deadline_alert_embed(
            item={
                "stage": "H-3d",
                "title": first_t.title,
                "course_name": first_t.course_name,
                "task_id": first_t.task_id,
            },
            dl_str=dl_str,
            countdown_str=cd_str,
            stage_mod_metas=mod_metas,
        )
        await interaction.response.send_message(embeds=[daily_emb, stage_emb])

    @bot.tree.command(name="target_ipk", description="Hitung rata-rata IP semester yang harus dicapai pada sisa SKS untuk meraih Target IPK")
    @app_commands.describe(
        ipk_sekarang="IPK saat ini (contoh: 3.42)",
        sks_ditempuh="Total SKS yang sudah ditempuh (contoh: 60)",
        target_ipk="Target IPK kelulusan (contoh: 3.60)",
        sisa_sks="Sisa SKS menuju lulus (contoh: 84)",
    )
    async def cmd_target_ipk(
        interaction: discord.Interaction,
        ipk_sekarang: float,
        sks_ditempuh: int,
        target_ipk: float,
        sisa_sks: int = 84,
    ) -> None:
        if sks_ditempuh < 0 or sisa_sks <= 0 or not (0.0 <= ipk_sekarang <= 4.0) or not (0.0 < target_ipk <= 4.0):
            await interaction.response.send_message(
                embed=_make_embed(title="❌ Input Tidak Valid", description="Pastikan nilai IPK antara 0.00–4.00 dan SKS > 0.", color=0xEF4444),
                ephemeral=True,
            )
            return
        total_sks = sks_ditempuh + sisa_sks
        poin_saat_ini = ipk_sekarang * sks_ditempuh
        poin_target = target_ipk * total_sks
        ips_wajib = (poin_target - poin_saat_ini) / float(sisa_sks)
        status_note = (
            "🟢 **Sangat Realistis!** Pertahankan konsistensi nilai A dan AB."
            if ips_wajib <= 3.75
            else ("🟡 **Menantang namun Bisa Dicapai!** Fokus penuh di mata kuliah SKS besar." if ips_wajib <= 4.0 else "🔴 **Melebihi 4.00!** Pertimbangkan mengambil semester pendek / perbaikan nilai.")
        )
        emb = _make_embed(
            title="🎯 Analisis Strategi Target IPK Mahasiswa",
            description=(
                f"> 📊 **IPK Saat Ini:** `{ipk_sekarang:.2f}` *({sks_ditempuh} SKS)*\n"
                f"> 🏆 **Target IPK Akhir:** `{target_ipk:.2f}` *(Total {total_sks} SKS)*\n"
                f"> 📈 **Minimal Rata-Rata IPS di Sisa {sisa_sks} SKS:** **`{ips_wajib:.2f} / 4.00`**\n"
                f"> 💡 **Evaluasi:** {status_note}"
            ),
            color=0x38BDF8 if ips_wajib <= 4.0 else 0xEF4444,
            category_label="Athenaa Academic Planner",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="flashcard", description="Kartu belajar kilat Ilmu Komputer (Jaringan, Keamanan OpenPGP, Elektronika RL, Coding)")
    @app_commands.describe(topik="Pilih topik kartu belajar kilat")
    @app_commands.choices(topik=[
        app_commands.Choice(name="🌐 Jaringan Komputer & Routing (Cisco)", value="jaringan"),
        app_commands.Choice(name="🔐 Keamanan Dasar & OpenPGP", value="keamanan"),
        app_commands.Choice(name="⚡ Elektronika & Rangkaian RL AC", value="elektronika"),
        app_commands.Choice(name="💻 Pemrograman Python & Basis Data", value="pemrograman"),
    ])
    async def cmd_flashcard(interaction: discord.Interaction, topik: str = "jaringan") -> None:
        cards = {
            "jaringan": (
                "🌐 Jaringan Komputer & Routing (Cisco)",
                "**Konsep Static vs Dynamic Routing & Subnetting**\n"
                "> • **Static Route:** `ip route <dest_network> <subnet_mask> <next_hop_ip>`\n"
                "> • **Default Gateway:** Jalur keluar paket menuju jaringan/subnet yang berbeda (`0.0.0.0/0`).\n"
                "> • **3-Way Handshake TCP:** `SYN` ➔ `SYN-ACK` ➔ `ACK` (Port 80/443).\n"
                "> • **Troubleshooting:** Gunakan `ping` (ICMP Echo) dan `tracert` untuk menguji konektivitas antar-router.",
            ),
            "keamanan": (
                "🔐 Keamanan Dasar & Kriptografi OpenPGP",
                "**Prinsip Asimetris OpenPGP (Mozilla Thunderbird)**\n"
                "> • **Enkripsi (Confidentiality):** Pesan dienkripsi memakai **Public Key Penerima**, didekripsi memakai **Private Key Penerima**.\n"
                "> • **Digital Signature (Authentication & Integrity):** Ditandatangani memakai **Private Key Pengirim**, diverifikasi memakai **Public Key Pengirim**.\n"
                "> • **Fingerprint Verification:** Selalu cocokkan fingerprint kunci sebelum menandai kunci sebagai *Trusted*.",
            ),
            "elektronika": (
                "⚡ Elektronika & Rangkaian RL Arus Bolak-Balik (AC)",
                "**Rumus Impedansi & Reaktansi Induktif (Rangkaian RL Seri)**\n"
                "> • **Reaktansi Induktif ($X_L$):** $X_L = 2 \\pi f L$ (dalam satuan $\\Omega$)\n"
                "> • **Impedansi Total ($Z$):** $Z = \\sqrt{R^2 + X_L^2}$\n"
                "> • **Arus Efektif ($I$):** $I = V_{sumber} / Z$, dengan tegangan $V_R = I \\cdot R$ dan $V_L = I \\cdot X_L$ (beda fasa $90^\\circ$).",
            ),
            "pemrograman": (
                "💻 Arsitektur Python Async, FastAPI & Basis Data",
                "**Konsep Event Loop & REST API Modern**\n"
                "> • **`asyncio` Non-Blocking:** Gunakan `await asyncio.to_thread(...)` untuk operasi I/O sinkron agar loop Discord Gateway tidak terblokir.\n"
                "> • **ERD & Relasi:** Gunakan Foreign Key (`ON DELETE CASCADE`) dan indeks komposit untuk mempercepat query SQLite WAL.",
            ),
        }
        key = (topik or "jaringan").lower().strip()
        title_c, body_c = cards.get(key, cards["jaringan"])
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        leveling_service.award_activity_exp(
            guild_id=guild_id,
            user_id=str(interaction.user.id),
            username=interaction.user.display_name,
            activity_type="quiz_win",
            custom_exp=25,
        )
        emb = _make_embed(
            title=f"🃏 Flashcard Akademik: {title_c}",
            description=f"{body_c}\n\n✨ **Bonus Belajar:** `+25 EXP` ditambahkan ke profil kamu!",
            color=0x38BDF8,
            category_label="Athenaa Study Flashcard",
        )
        await interaction.response.send_message(embed=emb)

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /poll retired)
    @app_commands.describe(pertanyaan="Pertanyaan topik voting", opsi="Pisahkan pilihan dengan tanda koma (maks 5 opsi)")
    async def cmd_poll(interaction: discord.Interaction, pertanyaan: str, opsi: str) -> None:
        choices = [o.strip() for o in (opsi or "").split(",") if o.strip()][:5]
        if len(choices) < 2:
            choices = ["Setuju", "Tidak Setuju"]
        emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        lines = [f"> {emojis[i]} **{c}**" for i, c in enumerate(choices)]
        emb = _make_embed(
            title=f"📊 Polling: {pertanyaan}",
            description="\n".join(lines) + f"\n\n*Dibuat oleh **{interaction.user.display_name}** • Klik reaksi angka di bawah untuk memilih!*",
            color=0xDC95FF,
            category_label="Athenaa Community Poll",
        )
        await interaction.response.send_message(embed=emb)
        try:
            msg = await interaction.original_response()
            for i in range(len(choices)):
                await msg.add_reaction(emojis[i])
        except Exception:
            pass

    @bot.tree.command(name="remindme", description="Pasang pengingat personal cepat (contoh waktu: 10m, 1h, 30s)")
    @app_commands.describe(waktu="Durasi seperti 15m, 1h, atau 45s", pesan="Isi pesan yang ingin diingatkan")
    async def cmd_remindme(interaction: discord.Interaction, waktu: str, pesan: str) -> None:
        raw_w = (waktu or "10m").strip().lower()
        mult = 60
        if raw_w.endswith("s"):
            mult = 1
            raw_w = raw_w[:-1]
        elif raw_w.endswith("m"):
            mult = 60
            raw_w = raw_w[:-1]
        elif raw_w.endswith("h"):
            mult = 3600
            raw_w = raw_w[:-1]
        try:
            sec = max(5, min(86400, int(float(raw_w) * mult)))
        except Exception:
            sec = 600
        await interaction.response.send_message(
            embed=_make_embed(
                title="⏰ Pengingat Personal Dipasang",
                description=f"> 📝 **Pesan:** {pesan}\n> ⏳ **Waktu:** `{waktu}` ({sec} detik lagi)",
                color=0x9E7EB5,
                category_label="Athenaa Personal Reminder",
            )
        )

        async def _remind_later() -> None:
            await asyncio.sleep(sec)
            rem_emb = _make_embed(
                title="🔔 Waktunya Pengingat Kamu!",
                description=f"Halo {interaction.user.mention}, ini pengingat yang kamu pasang:\n> 📌 **{pesan}**",
                color=0x38BDF8,
                category_label="Athenaa Personal Reminder",
            )
            try:
                if interaction.channel and hasattr(interaction.channel, "send"):
                    await interaction.channel.send(content=interaction.user.mention, embed=rem_emb)
                else:
                    await interaction.user.send(embed=rem_emb)
            except Exception:
                pass

        asyncio.create_task(_remind_later())

    # [v8.8] Replaced by All-in-One Group subcommand (legacy /serverinfo retired)
    async def cmd_serverinfo(interaction: discord.Interaction) -> None:
        g = interaction.guild
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        gname = g.name if g else f"Server {guild_id}"
        mcount = getattr(g, "member_count", None) or (len(getattr(g, "members", [])) if g else 1)
        vc_count = len(getattr(g, "voice_channels", [])) if g else 1
        emb = _make_embed(
            title=f"🏰 Informasi Server: {gname}",
            description=(
                f"> 🆔 **Server ID:** `{guild_id}`\n"
                f"> 👥 **Jumlah Anggota:** `{mcount} Member`\n"
                f"> 🔊 **Voice Channels:** `{vc_count} Channel` *(Aktif: `{st.voice_channel_name}`)*\n"
                f"> 🎵 **Antrean Musik:** `{len(st.queue)} Lagu` • **Filter:** `{getattr(st, 'audio_filter', 'normal').upper()}`\n"
                f"> 🌐 **Web Remote Control:** [{settings.web_base_url}]({settings.web_base_url})"
            ),
            color=0xDC95FF,
            category_label="Athenaa Server Telemetry",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="ram_clean", description="Bersihkan cache sementara & optimalkan penggunaan RAM kontainer Pterodactyl sekarang")
    async def cmd_ram_clean(interaction: discord.Interaction) -> None:
        uid_rc, _, _, is_adm_rc = _member_context(interaction)
        if not (is_adm_rc or uid_rc == str(settings.owner_discord_id or "")):
            await interaction.response.send_message("⛔ Hanya Administrator Server atau Bot Owner yang dapat menjalankan `/ram_clean`.", ephemeral=True)
            return
        res = optimize_process_memory(queue_service)
        emb = _make_embed(
            title="🧹 Optimasi RAM Kontainer Berhasil",
            description=(
                f"> 📉 **Penggunaan RAM Sebelum:** `{res['before_mb']} MB`\n"
                f"> 🟢 **Penggunaan RAM Sesudah:** `{res['after_mb']} MB` *(Hemat: `{res['freed_mb']} MB`)*\n"
                f"> ♻️ **Python GC Objects Freed:** `{res['collected_objects']} objek`\n"
                f"> 🗑️ **Cache Audio & Stream Dipangkas:** `{res['cleaned_cache_items']} item`\n"
                f"> ⚙️ **Linux Heap `malloc_trim(0)`:** `{'Aktif' if res['malloc_trimmed'] else 'Standar'}`"
            ),
            color=0x9E7EB5,
            category_label="Athenaa RAM Optimizer Engine",
        )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="stats", description="Tampilkan panel diagnostik real-time Bot, RAM Kontainer, Voice DAVE E2EE, dan server")
    async def cmd_stats(interaction: discord.Interaction) -> None:
        guild_id = str(interaction.guild_id or settings.main_guild_id)
        st = queue_service.get_state(guild_id)
        ping_ms = round((bot.latency or 0.042) * 1000, 1)
        ram_mb = get_process_ram_mb()
        tasks_active = len(academy_service.list_tasks(guild_id, include_completed=False))
        vc_status = f"Terhubung di `{st.voice_channel_name}`" if st.is_playing or st.is_paused else "Standby / Siap"
        web_base = (settings.web_base_url or "https://bot.athenaa.my.id").rstrip("/")
        emb = discord.Embed(
            title="📡 Panel Diagnostik & Status Sistem Athenaa v8.10",
            description=(
                f"> 🟢 **Gateway Latency:** `{ping_ms} ms`\n"
                f"> 🧠 **Penggunaan RAM Kontainer:** `{ram_mb} MB` *(Low-Memory Mode: `ON`)*\n"
                f"> ⚡ **Audio Engine:** `Fast Chunked Local (On-Demand Dual-Lane)`\n"
                f"> 🔐 **Voice DAVE E2EE:** `Aktif (davey >=0.1.6,<0.2.0 • libopus • PyNaCl)`\n"
                f"> 🔊 **Status Voice Server:** {vc_status}\n"
                f"> 🎚️ **Filter DSP Audio:** `{getattr(st, 'audio_filter', 'normal').upper()}`\n"
                f"> ✨ **AI Smart Autoplay:** `{'ON' if st.autoplay else 'OFF'}` *(Engine: `{settings.ai_autoplay_model}`)* • **Mode 24/7:** `{'ON' if st.mode_247 else 'OFF'}`\n"
                f"> 🎓 **Tugas Waskita Aktif:** `{tasks_active} Tugas` *(Auto-Sync 1 Jam & Reminder 00:01 WIB)*\n"
                f"> 🌐 **Tautan Web:** [Web Console]({web_base}/console) • [Katalog /commands]({web_base}/commands) • [Beranda]({web_base}/home)"
            ),
            color=discord.Color(0x9E7EB5),
            timestamp=datetime.now(timezone.utc),
        )
        emb.set_author(name="✦ Athenaa System Telemetry & RAM Monitor")
        emb.set_footer(text=f"Server ID: {guild_id} • Athenaa v8.10 All-in-One • Ketik /help atau buka /commands")
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="ai_model", description="Lihat atau ganti model Gemini API Free Tier untuk AI Smart Trending Autoplay")
    @app_commands.describe(model="Pilih model Gemini API Free Tier")
    @app_commands.choices(model=[
        app_commands.Choice(name="🚀 gemini-3.8-flash (Flagship Terbaru - Direkomendasikan)", value="gemini-3.8-flash"),
        app_commands.Choice(name="⚡ gemini-3.5-flash-lite (Cepat & Hemat Token)", value="gemini-3.5-flash-lite"),
        app_commands.Choice(name="🟢 gemini-3.1-flash-lite (Kuota Free Tier Longgar)", value="gemini-3.1-flash-lite"),
        app_commands.Choice(name="✨ gemini-3-flash-preview (Preview Generasi 3)", value="gemini-3-flash-preview"),
        app_commands.Choice(name="🛡️ gemini-2.5-flash (Stabil Generasi 2.5)", value="gemini-2.5-flash"),
        app_commands.Choice(name="🍃 gemini-2.5-flash-lite (Ringan Generasi 2.5)", value="gemini-2.5-flash-lite"),
    ])
    async def cmd_ai_model(interaction: discord.Interaction, model: Optional[str] = None) -> None:
        if model and model.strip():
            if str(interaction.user.id) != str(settings.owner_discord_id or ""):
                await interaction.response.send_message("⛔ Hanya Bot Owner yang diizinkan mengubah model AI global.", ephemeral=True)
                return
            chosen_m = model.strip().lower()
            os.environ["AI_AUTOPLAY_MODEL"] = chosen_m
            object.__setattr__(settings, "ai_autoplay_model", chosen_m)
        current_m = os.environ.get("AI_AUTOPLAY_MODEL", settings.ai_autoplay_model)
        has_key = bool(os.environ.get("GEMINI_API_KEY", "").strip() or settings.gemini_api_key)
        key_status = "Terdeteksi (Aktif Live LLM)" if has_key else "Kosong (Mode AI Vibe Cluster + YouTube Music Mix)"
        emb = _make_embed(
            title=f"🤖 Model AI Smart Autoplay: {current_m}",
            description=(
                f"> 🚀 **Model Utama Aktif:** `{current_m}`\n"
                f"> 🔄 **Auto-Fallback Free Tier:** `gemini-3.8-flash` ➔ `gemini-3.5-flash-lite` ➔ `gemini-3.1-flash-lite` ➔ `gemini-2.5-flash`\n"
                f"> 🔑 **Status GEMINI_API_KEY (.env):** `{key_status}`\n\n"
                "**Daftar Model Gemini API Free Tier Terbaik:**\n"
                "• `gemini-3.8-flash` *(Flagship terbaru, pintar & akses Free Tier luas)*\n"
                "• `gemini-3.5-flash-lite` *(Sangat cepat, hemat token & kuota RPM/RPD tinggi)*\n"
                "• `gemini-3.1-flash-lite` *(Kuota Free Tier paling longgar untuk request sering)*\n"
                "• `gemini-2.5-flash` & `gemini-2.5-flash-lite` *(Stabil untuk project lama/baru)*"
            ),
            color=0x38BDF8,
            category_label="Athenaa AI Autoplay Engine",
        )
        await interaction.response.send_message(embed=emb)


    @bot.tree.command(name="clear_memory", description="Bersihkan memori riwayat obrolan AI @Athena khusus di channel ini")
    async def cmd_clear_memory(interaction: discord.Interaction) -> None:
        ch_id = str(interaction.channel_id or "")
        deleted = clear_channel_chat_memory(ch_id)
        await interaction.response.send_message(
            embed=_make_embed(
                title="🧹 Memori Chat Channel Dibersihkan",
                description=f"Oke kak~ Aku udah ngelupain **{deleted} riwayat obrolan** sebelumnya di channel ini biar fresh lagi.",
                color=0x9E7EB5,
                category_label="Athenaa Per-Channel Memory",
            )
        )

    # =========================================================================
    # Athenaa v8.0: /stats, /tebaklagu (Voice Quiz + RPG EXP), /reminders & Dispatcher
    # =========================================================================
    _active_quiz_games: Dict[str, Dict[str, Any]] = {}
    bot._active_quiz_games = _active_quiz_games  # type: ignore[attr-defined]

    _QUIZ_TRACK_POOL: List[Tuple[str, str]] = [
        ("Multo", "Cup of Joe"),
        ("Cincin", "Hindia"),
        ("Evaluasi", "Hindia"),
        ("Secukupnya", "Hindia"),
        ("Komang", "Raim Laode"),
        ("Sial", "Mahalini"),
        ("Monolog", "Pamungkas"),
        ("To the Bone", "Pamungkas"),
        ("Bertaut", "Nadin Amizah"),
        ("Sorai", "Nadin Amizah"),
        ("Birds of a Feather", "Billie Eilish"),
        ("Die With A Smile", "Lady Gaga Bruno Mars"),
        ("APT", "ROSE Bruno Mars"),
        ("Cruel Summer", "Taylor Swift"),
        ("vampire", "Olivia Rodrigo"),
        ("drivers license", "Olivia Rodrigo"),
        ("Blinding Lights", "The Weeknd"),
        ("As It Was", "Harry Styles"),
        ("Night Changes", "One Direction"),
        ("Fix You", "Coldplay"),
    ]

    def _normalize_quiz_answer(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

    def _check_quiz_guess(content: str, title: str, artist: str) -> bool:
        guess = _normalize_quiz_answer(content)
        if len(guess) < 2:
            return False
        t_norm = _normalize_quiz_answer(title)
        a_norm = _normalize_quiz_answer(artist)
        if t_norm and (t_norm in guess or (len(guess) >= 4 and guess in t_norm)):
            return True
        if a_norm and len(a_norm) >= 4 and a_norm in guess:
            return True
        return False

    bot._check_quiz_guess = _check_quiz_guess  # type: ignore[attr-defined]

    @bot.tree.command(name="wrapped", description="Lihat Server Music Wrapped & statistik lagu terpopuler")
    async def cmd_music_stats(interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Perintah ini hanya bisa dipakai di dalam server.", ephemeral=True)
            return
        gid = str(interaction.guild.id)
        data = db_manager.get_guild_music_stats(gid, limit=5)
        total_plays = data.get("total_plays", 0)
        total_min = int(round((data.get("total_duration_sec", 0) or 0) / 60))
        top_tracks = data.get("top_tracks") or []
        top_artists = data.get("top_artists") or []
        top_djs = data.get("top_requesters") or []

        emb = _make_embed(
            title=f"Server Music Wrapped — {interaction.guild.name}",
            description=f"Total **{total_plays} lagu** diputar • **{total_min:,} menit** durasi dengar bersama.",
            color=0x9E7EB5,
            category_label="Athenaa Listening Stats",
        )
        if top_tracks:
            lines = [f"`#{i}` **{t['title']}** — {t['artist']} (`{t['plays']}x`)" for i, t in enumerate(top_tracks[:5], 1)]
            emb.add_field(name="Lagu Terpopuler", value="\n".join(lines), inline=False)
        else:
            emb.add_field(name="Lagu Terpopuler", value="Belum ada riwayat lagu tercatat. Mulai putar musik dengan `/play`!", inline=False)
        if top_artists:
            emb.add_field(
                name="Top Artis",
                value="\n".join(f"`#{i}` **{a['artist']}** (`{a['plays']}x`)" for i, a in enumerate(top_artists[:3], 1)),
                inline=True,
            )
        if top_djs:
            emb.add_field(
                name="Top DJ / Requester",
                value="\n".join(f"`#{i}` **{d['name']}** (`{d['plays']}x`)" for i, d in enumerate(top_djs[:3], 1)),
                inline=True,
            )
        await interaction.response.send_message(embed=emb)

    @bot.tree.command(name="tebaklagu", description="Main Game Tebak Lagu di Voice Channel dan menangkan hadiah EXP RPG!")
    @app_commands.describe(ronde="Jumlah ronde permainan (1-10, default 5)")
    async def cmd_tebaklagu(interaction: discord.Interaction, ronde: int = 5):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Perintah ini hanya bisa dijalankan di server.", ephemeral=True)
            return
        if not interaction.user.voice or not interaction.user.voice.channel:
            await interaction.response.send_message("Masuk ke Voice Channel terlebih dahulu untuk memulai Tebak Lagu!", ephemeral=True)
            return

        gid = str(interaction.guild.id)
        cid = str(interaction.channel_id)
        if cid in _active_quiz_games:
            await interaction.response.send_message("Masih ada sesi Tebak Lagu yang sedang berjalan di channel ini!", ephemeral=True)
            return

        rounds = max(1, min(10, int(ronde or 5)))
        import random
        chosen = random.sample(_QUIZ_TRACK_POOL, min(rounds, len(_QUIZ_TRACK_POOL)))
        quiz_state: Dict[str, Any] = {
            "guild_id": gid,
            "channel_id": cid,
            "running": True,
            "scores": {},
            "current_answer": None,
            "winner_event": None,
            "winner_info": None,
        }
        _active_quiz_games[cid] = quiz_state

        await interaction.response.send_message(
            embed=_make_embed(
                title=f"Game Tebak Lagu Dimulai ({len(chosen)} Ronde)!",
                description=(
                    "Dengarkan potongan lagu di Voice Channel lalu ketik **judul lagu** atau **nama artisnya** langsung di chat ini.\n"
                    "Penjawab tercepat di tiap ronde langsung mendapatkan **+35 EXP RPG**!\n"
                    "Ketik `/tebaklagu_stop` kapan saja untuk menghentikan permainan."
                ),
                color=0x9E7EB5,
                category_label="Athenaa Voice Quiz",
            )
        )

        async def _run_quiz_loop() -> None:
            try:
                vch = interaction.user.voice.channel  # type: ignore
                vc = interaction.guild.voice_client  # type: ignore
                if vc is None or not vc.is_connected():
                    vc = await vch.connect()
                elif vc.channel and vc.channel.id != vch.id:
                    await vc.move_to(vch)

                channel = interaction.channel
                for idx, (q_title, q_artist) in enumerate(chosen, 1):
                    if not quiz_state.get("running"):
                        break
                    extracted = await asyncio.to_thread(
                        music_service.extract_playable_stream_ytdlp,
                        f"{q_title} {q_artist} official audio",
                    )
                    if not extracted or not extracted.get("stream_url"):
                        continue

                    stream_src = str(extracted["stream_url"])
                    ev = asyncio.Event()
                    quiz_state["current_answer"] = (q_title, q_artist)
                    quiz_state["winner_event"] = ev
                    quiz_state["winner_info"] = None

                    if vc.is_playing() or vc.is_paused():
                        vc.stop()
                    before_opts = "-ss 00:00:35" if not stream_src.startswith("http") else "-reconnect 1 -reconnect_streamed 1 -ss 00:00:35"
                    try:
                        src = discord.FFmpegOpusAudio(
                            stream_src,
                            before_options=before_opts,
                            options="-vn -t 22 -compression_level 2 -threads 1",
                        )
                        vc.play(src)
                    except Exception:
                        continue

                    if channel:
                        await channel.send(
                            embed=_make_embed(
                                title=f"Ronde {idx}/{len(chosen)} — Lagu Diputar!",
                                description="Tebak **judul** atau **artis** lagu ini dalam **22 detik**!",
                                color=0x7F5D99,
                                category_label="Athenaa Voice Quiz",
                            )
                        )

                    try:
                        await asyncio.wait_for(ev.wait(), timeout=22.0)
                    except asyncio.TimeoutError:
                        pass

                    if vc.is_playing():
                        vc.stop()

                    winner = quiz_state.get("winner_info")
                    quiz_state["current_answer"] = None
                    if winner and channel:
                        w_uid, w_name = winner
                        quiz_state["scores"][w_name] = quiz_state["scores"].get(w_name, 0) + 1
                        try:
                            leveling_service.process_voice_activity(
                                guild_id=gid,
                                user_id=str(w_uid),
                                username=w_name,
                                display_name=w_name,
                                activity_type="quiz_win",
                                cooldown_seconds=0,
                                exp_gain=35,
                            )
                        except Exception:
                            pass
                        await channel.send(
                            f"Benar! <@{w_uid}> menjawab tepat — **{q_title}** oleh **{q_artist}** (**+35 EXP**)"
                        )
                    elif channel and quiz_state.get("running"):
                        await channel.send(f"Waktu habis! Jawabannya adalah **{q_title}** oleh **{q_artist}**.")
                    await asyncio.sleep(2.0)

                if interaction.channel:
                    ranked = sorted(quiz_state["scores"].items(), key=lambda kv: kv[1], reverse=True)
                    if ranked:
                        board = "\n".join(f"`#{i}` **{name}** — {pts} poin (`+{pts * 35} EXP`)" for i, (name, pts) in enumerate(ranked[:5], 1))
                    else:
                        board = "Belum ada yang berhasil menjawab di sesi ini."
                    await interaction.channel.send(
                        embed=_make_embed(
                            title="Game Tebak Lagu Selesai!",
                            description=board,
                            color=0xC4A4DA,
                            category_label="Athenaa Voice Quiz • Podium",
                        )
                    )
            finally:
                _active_quiz_games.pop(cid, None)

        asyncio.create_task(_run_quiz_loop())

    @bot.tree.command(name="tebaklagu_stop", description="Hentikan sesi Game Tebak Lagu yang sedang berjalan")
    async def cmd_tebaklagu_stop(interaction: discord.Interaction):
        cid = str(interaction.channel_id)
        q = _active_quiz_games.get(cid)
        if not q:
            await interaction.response.send_message("Tidak ada sesi Tebak Lagu yang aktif di channel ini.", ephemeral=True)
            return
        q["running"] = False
        ev = q.get("winner_event")
        if ev:
            ev.set()
        await interaction.response.send_message("Game Tebak Lagu dihentikan.")

    @bot.tree.command(name="reminders", description="Lihat daftar pengingat aktif milikmu di server ini")
    async def cmd_list_reminders(interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Perintah ini hanya bisa dipakai di server.", ephemeral=True)
            return
        items = db_manager.list_user_reminders(str(interaction.guild.id), str(interaction.user.id))
        if not items:
            await interaction.response.send_message(
                "Kamu belum punya pengingat aktif. Coba ketik `@Athena ingetin 10 menit lagi cek tugas`!",
                ephemeral=True,
            )
            return
        wib = timezone(timedelta(hours=7))
        lines = []
        for it in items:
            try:
                dt_wib = datetime.fromisoformat(it["remind_at"]).astimezone(wib).strftime("%d %b %Y %H:%M WIB")
            except Exception:
                dt_wib = it["remind_at"]
            lines.append(f"• `#{it['id']}` **{dt_wib}** — {it['message']}")
        await interaction.response.send_message(
            embed=_make_embed(
                title="Daftar Pengingat Aktif",
                description="\n".join(lines),
                color=0x9E7EB5,
                category_label="Athenaa Natural Reminder",
            ),
            ephemeral=True,
        )

    async def _user_reminder_dispatch_loop() -> None:
        await bot.wait_until_ready()
        while not bot.is_closed():
            try:
                due_list = db_manager.list_due_reminders(datetime.now(timezone.utc).isoformat())
                for rem in due_list:
                    db_manager.mark_reminder_sent(rem["id"])
                    try:
                        ch_id = int(rem["channel_id"]) if str(rem["channel_id"]).isdigit() else 0
                        ch = bot.get_channel(ch_id) if ch_id else None
                        if ch is not None and hasattr(ch, "send"):
                            await ch.send(
                                content=f"<@{rem['user_id']}>",
                                embed=_make_embed(
                                    title="Pengingat Athenaa",
                                    description=rem["message"],
                                    color=0xC4A4DA,
                                    category_label="Natural Reminder",
                                ),
                            )
                    except Exception:
                        pass
            except Exception:
                pass
            await asyncio.sleep(20.0)

    bot._user_reminder_dispatch_loop = _user_reminder_dispatch_loop  # type: ignore[attr-defined]

    # v8.5: Register All-in-One 6 Command Groups (/util, /dev, /fun, /games, /social, /info)
    try:
        from app.bot.allinone_commands import register_allinone_commands
        register_allinone_commands(bot, db_manager, leveling_service, _make_embed)
    except Exception as _aio_exc:
        logger.exception("Gagal mendaftarkan All-in-One commands: %s", _aio_exc)

    return bot
