"""
Modul helper murni & embed builder yang diekstrak dari client.py (Athenaa v1.5.1).
Berisi utilitas formatting durasi, progress bar, parser natural reminder,
builder embed standar (_make_embed), format deadline WIB, lampiran modul, dan RAM optimizer.
"""

from __future__ import annotations

import ctypes
import gc
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

try:
    import discord
    DISCORD_PY_AVAILABLE = True
except ImportError:  # pragma: no cover
    DISCORD_PY_AVAILABLE = False
    class _DummyEmbed:
        def __init__(self, title="", description="", color=None, timestamp=None):
            self.title = title
            self.description = description
            self.color = color
            self.timestamp = timestamp
            self.fields = []
            self.author = {}
            self.footer = {}
            self.thumbnail = {}
            self.image = {}

        def set_author(self, name="", icon_url=""):
            self.author = {"name": name, "icon_url": icon_url}

        def set_footer(self, text=""):
            self.footer = {"text": text}

        def set_thumbnail(self, url=""):
            self.thumbnail = {"url": url}

        def set_image(self, url=""):
            self.image = {"url": url}

        def add_field(self, name="", value="", inline=False):
            from types import SimpleNamespace
            self.fields.append(SimpleNamespace(name=name, value=value, inline=inline))

    class _DummySelect:
        def __init__(self, *args, **kwargs):
            self.values = []

    class _DummyView:
        def __init__(self, *args, **kwargs):
            self.children = []

        def add_item(self, item):
            self.children.append(item)

    class _DummyDiscord:
        Embed = _DummyEmbed
        Member = object
        Interaction = object

        @staticmethod
        def Color(val):
            return val

        class SelectOption:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs

        class ui:
            Select = _DummySelect
            View = _DummyView

    discord = _DummyDiscord  # type: ignore

from app.config import APP_VERSION, settings
from app.database import db_manager
from app.services.music_service import (
    TrackCandidate,
    clear_music_memory_caches,
    extract_playable_stream_ytdlp,
    search_songs_with_singer,
)

logger = logging.getLogger("athenaa.bot.helpers")


def _make_embed(
    title: str,
    description: str = "",
    color: int = 0x9E7EB5,
    category_label: str = "Athenaa Studio Console",
    thumbnail_url: str = "",
    footer_text: str = f"Athenaa Console v{APP_VERSION} • Sinkron Real-Time dengan Web Player",
) -> Any:
    """Builder embed Discord terpusat bergaya Obsidian Amethyst."""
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


def _format_mmss(seconds: int) -> str:
    sec = max(0, int(seconds))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _build_progress_bar(current: int, total: int, length: int = 16, is_paused: bool = False) -> str:
    """Progress bar modern & lebar (v1.5.1) dengan knob penunjuk posisi, waktu tebal, dan persentase jelas."""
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
    Parser pengingat bahasa natural Indonesia & Inggris (WIB / UTC+7 aware) untuk `@Athena ingetin ...` (v1.5.1).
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
