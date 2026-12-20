"""
Athenaa v1.6 All-in-One Command Suite (7 Groups, 106 Subcommands):
- /util   (18): avatar, banner, servericon, serverbanner, userinfo, serverinfo, roleinfo,
                channelinfo, emoji, sticker, id, color, gradient, qr, unshorten, timestamp, weather, convert
- /dev    (16): base64, hex, binary, morse, hash, uuid, json, urlencode, regex, calc,
                password, wordcount, reverse, case, lorem, httpstatus
- /fun    (16): choose, 8ball, coinflip, roll, ship, rate, poll, truth, dare,
                wouldyourather, fact, quote, joke, roast, compliment, say
- /games  (10): rps, tictactoe, guess, trivia, scramble, math, blackjack, hangman, typing, memory
- /social (25): 23 aksi GIF + tombol balas balik + SQLite counter + profile + rep
- /emote  (13): facepalm, pout, stare, angry, laugh, shrug, salute, sleep, yawn, lurk, sip, tableflip, thumbsup
- /info   (8) : wiki, define, translate, github, npm, pypi, anime, crypto

Seluruh 106 subcommand dikemas dalam 7 top-level Group (+54 top-level = 61/100 slot global Discord)."""

from __future__ import annotations

import ast
import asyncio
import base64
import colorsys
import hashlib
import json
import math
import operator
import random
import re
import secrets
import string
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import discord
    from discord import app_commands
    DISCORD_AVAILABLE = True
except ImportError:  # pragma: no cover
    discord = None  # type: ignore
    app_commands = None  # type: ignore
    DISCORD_AVAILABLE = False

# =========================================================================
# Pure, Testable Helper Utilities
# =========================================================================
DISCORD_EPOCH_MS = 1420070400000

MORSE_MAP: Dict[str, str] = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---",
    "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", " ": "/",
}
MORSE_REV: Dict[str, str] = {v: k for k, v in MORSE_MAP.items()}

HTTP_STATUS_CODES: Dict[int, Tuple[str, str]] = {
    200: ("OK", "Permintaan berhasil diproses oleh server."),
    201: ("Created", "Resource baru berhasil dibuat."),
    204: ("No Content", "Berhasil tanpa isi body respons."),
    301: ("Moved Permanently", "URL berpindah permanen ke alamat baru."),
    302: ("Found", "Pengalihan sementara ke URL lain."),
    304: ("Not Modified", "Konten tidak berubah; gunakan cache browser."),
    400: ("Bad Request", "Format permintaan tidak valid atau parameter kurang."),
    401: ("Unauthorized", "Membutuhkan autentikasi/login yang sah."),
    403: ("Forbidden", "Akses ditolak meski sudah login."),
    404: ("Not Found", "Halaman atau resource tidak ditemukan."),
    405: ("Method Not Allowed", "Metode HTTP tidak diizinkan pada endpoint ini."),
    408: ("Request Timeout", "Koneksi klien terlalu lama tanpa respons."),
    418: ("I'm a Teapot", "Easter egg RFC 2324 — server menolak menyeduh kopi."),
    429: ("Too Many Requests", "Terkena rate limit; terlalu banyak permintaan."),
    500: ("Internal Server Error", "Terjadi galat tak terduga di sisi server."),
    502: ("Bad Gateway", "Server upstream mengirim respons tidak valid."),
    503: ("Service Unavailable", "Layanan sedang overload atau maintenance."),
    504: ("Gateway Timeout", "Server upstream tidak merespons tepat waktu."),
}

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_eval_math(expr: str) -> float:
    """Evaluator ekspresi matematika aman berbasis AST (tanpa eval/exec sembarangan)."""
    cleaned = (expr or "").strip().replace("^", "**").replace("×", "*").replace("÷", "/")
    if not cleaned or len(cleaned) > 120:
        raise ValueError("Ekspresi kosong atau terlalu panjang (maks 120 karakter).")
    tree = ast.parse(cleaned, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("Pangkat terlalu besar (maks 100).")
            return float(_SAFE_OPS[type(node.op)](left, right))
        raise ValueError("Operator tidak diizinkan.")

    return _eval(tree)


def decode_discord_snowflake(raw_id: str) -> Dict[str, Any]:
    digits = re.sub(r"\D", "", str(raw_id or ""))
    if not digits or len(digits) < 15 or len(digits) > 22:
        raise ValueError("ID Discord (Snowflake) tidak valid.")
    sf = int(digits)
    ts_ms = (sf >> 22) + DISCORD_EPOCH_MS
    dt_utc = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    return {
        "snowflake": sf,
        "timestamp_sec": int(ts_ms // 1000),
        "created_utc": dt_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "created_wib": dt_utc.astimezone(timezone(timedelta(hours=7))).strftime("%d %b %Y, %H:%M:%S WIB"),
        "worker_id": (sf & 0x3E0000) >> 17,
        "process_id": (sf & 0x1F000) >> 12,
        "increment": sf & 0xFFF,
    }


def parse_hex_color(raw: str) -> Tuple[str, Tuple[int, int, int]]:
    cleaned = (raw or "").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError("Format warna hex harus 6 digit (contoh: #9E7EB5).")
    r, g, b = int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)
    return f"#{cleaned.upper()}", (r, g, b)


def build_color_gradient(hex_start: str, hex_end: str, steps: int = 5) -> List[str]:
    _, (r1, g1, b1) = parse_hex_color(hex_start)
    _, (r2, g2, b2) = parse_hex_color(hex_end)
    n = max(2, min(10, int(steps or 5)))
    out: List[str] = []
    for i in range(n):
        t = i / (n - 1)
        r = int(round(r1 + (r2 - r1) * t))
        g = int(round(g1 + (g2 - g1) * t))
        b = int(round(b1 + (b2 - b1) * t))
        out.append(f"#{r:02X}{g:02X}{b:02X}")
    return out


def convert_unit(value: float, unit_from: str, unit_to: str) -> Tuple[float, str]:
    uf = (unit_from or "").strip().lower()
    ut = (unit_to or "").strip().lower()
    # Suhu
    if uf in ("c", "f", "k") and ut in ("c", "f", "k"):
        c_val = value if uf == "c" else ((value - 32.0) * 5.0 / 9.0 if uf == "f" else value - 273.15)
        res = c_val if ut == "c" else (c_val * 9.0 / 5.0 + 32.0 if ut == "f" else c_val + 273.15)
        return res, f"{value:g}°{uf.upper()} = **{res:.2f}°{ut.upper()}**"
    # Panjang (ke meter)
    len_m = {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "in": 0.0254, "ft": 0.3048, "mi": 1609.344}
    if uf in len_m and ut in len_m:
        res = value * len_m[uf] / len_m[ut]
        return res, f"{value:g} {uf} = **{res:.4g} {ut}**"
    # Berat (ke gram)
    wt_g = {"mg": 0.001, "g": 1.0, "kg": 1000.0, "oz": 28.3495, "lb": 453.592}
    if uf in wt_g and ut in wt_g:
        res = value * wt_g[uf] / wt_g[ut]
        return res, f"{value:g} {uf} = **{res:.4g} {ut}**"
    raise ValueError("Satuan tidak didukung. Gunakan suhu (c/f/k), panjang (mm/cm/m/km/in/ft/mi), atau berat (mg/g/kg/oz/lb).")


def encode_morse(text: str) -> str:
    return " ".join(MORSE_MAP.get(ch, ch) for ch in (text or "").upper())


def decode_morse(code: str) -> str:
    return "".join(MORSE_REV.get(tok, tok) for tok in (code or "").strip().split())


_NESTED_QUANTIFIER_RE = re.compile(r"\([^()]*[+*][^()]*\)[+*{]")


def safe_regex_findall(
    pattern: str,
    text: str,
    max_matches: int = 20,
    max_pattern_len: int = 120,
    max_text_len: int = 1000,
) -> List[Any]:
    """Menjalankan re.findall secara aman dengan batas panjang dan pencegahan ReDoS nested quantifier."""
    pat = str(pattern or "")
    txt = str(text or "")
    if not pat or len(pat) > max_pattern_len:
        raise ValueError(f"Pola regex kosong atau terlalu panjang (maks {max_pattern_len} karakter).")
    if len(txt) > max_text_len:
        raise ValueError(f"Teks uji terlalu panjang (maks {max_text_len} karakter).")
    if _NESTED_QUANTIFIER_RE.search(pat) or len(re.findall(r"[+*]|\{\d+,\d*\}", pat)) > 8:
        raise ValueError("Pola regex mengandung nested quantifier yang berisiko ReDoS dan diblokir.")
    return re.findall(pat, txt)[:max_matches]


def _http_get_json(url: str, timeout: float = 8.0, headers: Optional[Dict[str, str]] = None) -> Any:
    hdrs = {"User-Agent": "AthenaaBot/1.6 (https://bot.athenaa.my.id)"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _http_get_text(url: str, timeout: float = 8.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "AthenaaBot/1.6"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def safe_unshorten_url(url: str, timeout: float = 8.0) -> str:
    """Menelusuri tujuan asli tautan pendek dengan proteksi SSRF pada setiap hop HTTP redirect."""
    from app.security.validators import build_safe_url_opener, validate_external_url

    cleaned = (url or "").strip()
    ok, reason = validate_external_url(cleaned, resolve_dns=True)
    if not ok:
        raise ValueError(reason)
    opener = build_safe_url_opener()
    req = urllib.request.Request(cleaned, headers={"User-Agent": "AthenaaBot/1.6"}, method="HEAD")
    with opener.open(req, timeout=timeout) as resp:
        final_url = resp.geturl()
    ok_final, reason_final = validate_external_url(final_url, resolve_dns=True)
    if not ok_final:
        raise ValueError(reason_final)
    return final_url


from app.bot.social_commands import (
    EMOTE_ACTIONS,
    NEKOSBEST_USER_AGENT,
    SOCIAL_ACTIONS,
    SocialReplyBackView,
    build_social_and_emote_catalog_entries,
    check_reply_back_permission,
    fetch_social_reaction_gif,
    generate_petpet_gif,
    register_social_and_emote_commands,
)


# =========================================================================
# Static Data Pools (Fun, Games, Social)
# =========================================================================
_EIGHTBALL_ANSWERS = [
    "Pasti banget, gas aja!", "Kemungkinan besar iya.", "Kelihatannya bagus banget.",
    "Tanda-tandanya mengarah ke iya.", "Hmm, coba tanya lagi nanti ya.",
    "Agak buram nih, belum bisa dipastikan.", "Jangan terlalu berharap dulu deh.",
    "Sepertinya tidak untuk sekarang.", "Sangat meragukan, mending pikir ulang.",
    "100% cocok, langsung eksekusi!",
]
_TRUTHS = [
    "Apa hal paling memalukan yang pernah kamu lakukan di depan umum?",
    "Siapa orang terakhir yang kamu stalking di media sosial?",
    "Pernah bohong soal alasan telat masuk kelas/kerja? Ceritakan!",
    "Lagu guilty pleasure apa yang sering kamu putar diam-diam?",
    "Kalau bisa mengulang 1 keputusan tahun ini, apa yang mau kamu ubah?",
    "Apa kebiasaan anehmu saat sendirian di kamar?",
]
_DARES = [
    "Ganti status Discord kamu jadi kalimat puitis selama 10 menit!",
    "Ketik pesan berikutnya di channel ini tanpa memakai huruf 'a'.",
    "Putar lagu favoritmu pakai `/play` sekarang juga!",
    "Kirim pujian tulus ke 1 orang acak di channel ini.",
    "Ceritakan jokes paling garing yang kamu tahu sekarang.",
]
_WYR_PAIRS = [
    ("Bisa terbang tapi cuma setinggi 1 meter", "Bisa menghilang tapi cuma saat tidak ada yang lihat"),
    ("Hidup tanpa musik seumur hidup", "Hidup tanpa film/series seumur hidup"),
    ("Selalu punya kuota internet tak terbatas", "Selalu punya baterai HP 100% selamanya"),
    ("Kerja 4 hari seminggu 10 jam/hari", "Kerja 5 hari seminggu 7 jam/hari"),
    ("Bisa bicara semua bahasa manusia", "Bisa bicara dengan semua hewan"),
]
_FACTS = [
    "Madu alami tidak pernah basi — madu berusia 3.000 tahun di makam Mesir masih bisa dimakan.",
    "Gurita memiliki 3 jantung, 9 otak (1 pusat + 8 di lengan), dan darah berwarna biru.",
    "Satu hari di planet Venus lebih lama daripada satu tahun di Venus sendiri.",
    "Pisang secara botani termasuk buah beri (berry), sedangkan stroberi justru bukan.",
    "Suara tidak bisa merambat di ruang hampa luar angkasa karena tidak ada medium getaran.",
]
_QUOTES = [
    ("Kesederhanaan adalah kecanggihan tertinggi.", "Leonardo da Vinci"),
    ("Mulai dari tempatmu berada, gunakan apa yang kamu punya, lakukan apa yang kamu bisa.", "Arthur Ashe"),
    ("Hal kecil yang dilakukan konsisten setiap hari mengalahkan niat besar yang ditunda.", "Athenaa"),
    ("Kode yang baik itu seperti lelucon yang bagus: tidak perlu dijelaskan panjang lebar.", "Anonim"),
    ("Jangan bandingkan bab 1 milikmu dengan bab 20 milik orang lain.", "Anonim"),
]
_JOKES = [
    "Kenapa programmer selalu pakai kacamata? Karena mereka tidak bisa C#!",
    "Apa bedanya Wi-Fi sama gebetan? Kalau Wi-Fi putus masih bisa reconnect.",
    "Kenapa komputer sering masuk angin? Karena terlalu banyak buka Windows.",
    "Apa makanan favorit programmer? Cookies sama Chips!",
    "Kenapa keyboard tidak pernah bisa tidur? Karena ada dua Shift!",
]
_ROASTS = [
    "Sinyal Wi-Fi di basement aja masih lebih stabil daripada jadwal tidurmu.",
    "Kalau menunda pekerjaan ada olimpiadenya, kamu pasti udah koleksi medali emas.",
    "Playlist-mu bagus sih, tapi selera bercandamu perlu di-update ke patch terbaru.",
    "Kamu tuh ibarat tab browser ke-47: nggak tahu lagi ngapain, tapi tetap dibuka.",
]
_COMPLIMENTS = [
    "Kehadiranmu di server ini selalu bikin suasana jadi lebih hidup!",
    "Selera musik dan energimu keren banget, pertahankan ya!",
    "Kamu tipe orang yang bikin obrolan santai jadi makin seru.",
    "Kerja kerasmu hari ini layak dapat apresiasi penuh!",
]
_TRIVIA_BANK: List[Tuple[str, List[str], int]] = [
    ("Planet manakah yang dijuluki Planet Merah?", ["Venus", "Mars", "Jupiter", "Merkurius"], 1),
    ("Bahasa pemrograman apa yang dipakai untuk membangun bot Athenaa ini?", ["Java", "Python", "Ruby", "PHP"], 1),
    ("Apa ibu kota negara Jepang?", ["Kyoto", "Osaka", "Tokyo", "Sapporo"], 2),
    ("Berapa hasil dari 2^8?", ["128", "256", "512", "64"], 1),
    ("Unsur kimia dengan simbol 'Au' adalah?", ["Perak", "Emas", "Aluminium", "Argon"], 1),
    ("Port standar protokol HTTPS adalah?", ["80", "22", "443", "8080"], 2),
    ("Siapa pencipta sistem operasi Linux?", ["Bill Gates", "Linus Torvalds", "Guido van Rossum", "Dennis Ritchie"], 1),
    ("Samudra terluas di bumi adalah?", ["Atlantik", "Hindia", "Pasifik", "Arktik"], 2),
]
_SCRAMBLE_WORDS = [
    "discord", "musik", "python", "server", "lirik", "algoritma", "komputer",
    "jaringan", "keyboard", "playlist", "amethyst", "kreatif", "melodi", "studio",
]
_TYPING_SENTENCES = [
    "athenaa memutar musik jernih tanpa patah patah di server discord",
    "coding malam ditemani kopi hangat dan playlist favorit bikin fokus",
    "kecepatan mengetik meningkat saat jari terbiasa tanpa melihat keyboard",
    "server komunitas yang ramah selalu jadi tempat nongkrong paling seru",
]
_SOCIAL_ACTIONS: Dict[str, Tuple[str, str]] = {k: (v[0], v[1]) for k, v in SOCIAL_ACTIONS.items()}


# =========================================================================
# Structured Command Catalog for Web `/commands` Page (160 Slash + 1 @Athena Trigger = 161 Entries)
# =========================================================================
def build_public_command_catalog() -> List[Dict[str, Any]]:
    """Menghasilkan daftar lengkap seluruh perintah Athenaa untuk halaman katalog /commands."""
    items: List[Dict[str, Any]] = []

    def add(name: str, cat: str, desc: str, args: Optional[List[str]] = None, cooldown: str = "No cooldown", perm: bool = False, exp: bool = False) -> None:
        items.append({
            "name": name,
            "category": cat,
            "description": desc,
            "arguments": args or [],
            "cooldown": cooldown,
            "needs_permission": perm,
            "exp_reward": exp,
        })

    # Core Music & Audio
    add("/play", "Music", "Putar lagu versi resmi YouTube Music / Spotify (unduhan lokal anti-lag)", ["query"])
    add("/nowplaying", "Music", "Tampilkan panel Now Playing live beserta tombol kontrol", [])
    add("/skip", "Music", "Lewati lagu yang sedang diputar", [])
    add("/pause", "Music", "Jeda pemutaran lagu sementara", [])
    add("/resume", "Music", "Lanjutkan lagu yang sedang dijeda", [])
    add("/stop", "Music", "Hentikan musik dan bersihkan antrean", [])
    add("/queue", "Music", "Lihat daftar antrean lagu aktif di server", [])
    add("/shuffle", "Music", "Acak urutan lagu di antrean", [])
    add("/loop", "Music", "Atur mode pengulangan (OFF / ONE / QUEUE)", ["mode"])
    add("/volume", "Music", "Atur volume suara bot (1-100%)", ["level"])
    add("/filter", "Music", "Aktifkan efek DSP real-time (Bassboost, Nightcore, 8D, Lo-Fi, dll.)", ["preset"])
    add("/lyrics", "Music", "Cari dan tampilkan lirik lagu dari LRCLIB", ["query"])
    add("/wrapped", "Music", "Lihat Server Music Wrapped: top lagu, artis, dan top DJ", [])
    add("/tebaklagu", "Games", "Main Game Tebak Lagu di Voice Channel (+35 EXP per ronde!)", ["ronde"], cooldown="Per sesi", exp=True)
    add("/tebaklagu_stop", "Games", "Hentikan sesi Game Tebak Lagu yang sedang berjalan", [])

    # AI, Reminders, Academic, RPG & Server
    add("@Athena ingetin", "AI & Academic", "Simpan pengingat bahasa natural (mis. '10 menit lagi' / 'besok jam 8 pagi')", ["waktu", "pesan"])
    add("/reminders", "AI & Academic", "Lihat daftar pengingat aktif milikmu di server ini", [])
    add("/afk", "AI & Academic", "Pasang status AFK otomatis saat disebut member lain", ["alasan"])
    add("/stats", "AI & Academic", "Tampilkan panel diagnostik real-time Bot & RAM kontainer", [])
    add("/level", "AI & Academic", "Cek level dan progres EXP RPG milikmu", ["member"])
    add("/leaderboard", "AI & Academic", "Tampilkan peringkat Top 15 EXP server", [])
    add("/search", "Music", "Cari lagu beserta nama penyanyi dari katalog YouTube & Spotify", ["query"])
    add("/remove", "Music", "Hapus lagu tertentu dari daftar antrean berdasarkan nomor urut", ["nomor"])
    add("/autoplay", "Music", "Aktifkan/nonaktifkan pemutaran lagu lanjutan otomatis saat antrean habis", [])
    add("/247", "Music", "Pertahankan koneksi bot di voice channel selama 24/7", [])
    add("/leave", "Music", "Putuskan koneksi bot dari Voice Channel", [])
    add("/seek", "Music", "Lompat ke menit/detik tertentu pada lagu yang sedang diputar", ["waktu"])
    add("/replay", "Music", "Putar ulang lagu yang sedang diputar dari awal (00:00)", [])
    add("/previous", "Music", "Putar kembali lagu sebelumnya dari riwayat server ini", [])
    add("/skipto", "Music", "Lompat langsung ke nomor urut lagu tertentu di dalam antrean", ["nomor"])
    add("/move", "Music", "Pindahkan posisi lagu di dalam antrean", ["dari", "ke"])
    add("/clear", "Music", "Bersihkan seluruh daftar antrean tanpa menghentikan lagu aktif", [])
    add("/history", "Music", "Tampilkan 10 riwayat lagu terakhir yang diputar di server ini", [])
    add("/grab", "Music", "Simpan & kirim info lagu aktif beserta link ke DM Discord", [])
    add("/sleeptimer", "Music", "Pasang timer tidur otomatis untuk menghentikan musik & keluar voice", ["menit"])
    add("/ambience", "Music", "Putar audio fokus belajar, coding, atau suasana tenang", [])
    add("/pomodoro", "AI & Academic", "Mulai timer fokus belajar Pomodoro di Discord (+30 EXP)", ["menit"], exp=True)
    add("/tugas", "AI & Academic", "Lihat daftar tugas akademik aktif beserta file modul lampiran", [])
    add("/tugas_add", "AI & Academic", "Tambahkan tugas akademik baru secara manual (+lampiran)", ["matkul", "judul", "deadline"])
    add("/tugas_done", "AI & Academic", "Tandai tugas akademik sebagai selesai dan hentikan reminder", ["id"])
    add("/tugas_hapus", "AI & Academic", "Hapus tugas akademik dari database berdasarkan ID Tugas", ["id"])
    add("/sync_waskita", "AI & Academic", "Sinkronkan tugas otomatis dari Kalender Waskita (.ics)", [])
    add("/ipk", "AI & Academic", "Hitung simulasi IP/IPK dari daftar SKS:Nilai", ["daftar"])
    add("/target_ipk", "AI & Academic", "Hitung rata-rata IP semester untuk mencapai target IPK", ["ipk_skrg", "sks_skrg", "target"])
    add("/kelompok", "AI & Academic", "Acak pembagian kelompok tugas dari daftar nama atau anggota Voice", ["jumlah"])
    add("/flashcard", "AI & Academic", "Kartu belajar kilat Ilmu Komputer (Jaringan, OpenPGP, dll.)", [])
    add("/remindme", "AI & Academic", "Pasang pengingat personal cepat (contoh: 10m, 1h, 30s)", ["waktu", "pesan"])
    add("/ai_model", "AI & Academic", "Lihat atau ganti model Gemini API untuk AI @Athena", ["model"])
    add("/clear_memory", "AI & Academic", "Bersihkan memori riwayat obrolan AI @Athena di channel ini", [])
    add("/help", "AI & Academic", "Tampilkan panduan lengkap fitur Athenaa dengan menu kategori", [])
    add("/invite", "AI & Academic", "Dapatkan link invite resmi untuk mengundang Athenaa Bot", [])
    add("/ram_clean", "AI & Academic", "Bersihkan cache sementara & optimalkan RAM kontainer", [], perm=True)
    add("/tugas_list", "AI & Academic", "Lihat daftar seluruh tugas aktif lengkap beserta ID & status", [])
    add("/tugas_preview", "AI & Academic", "Pratinjau embed pengingat tugas harian 00:01 WIB secara instan", [])
    add("/sync_moodle", "AI & Academic", "Sinkronisasi kalender tugas Moodle (.ics) secara manual", [])

    # /util (18)
    for sub, desc, args in [
        ("avatar", "Ambil foto profil resolusi penuh milik member", ["user"]),
        ("banner", "Ambil banner profil Discord milik member", ["user"]),
        ("servericon", "Ambil ikon server Discord ukuran penuh", []),
        ("serverbanner", "Ambil banner server Discord jika tersedia", []),
        ("userinfo", "Lihat detail lengkap akun member (join date, role, ID)", ["user"]),
        ("serverinfo", "Lihat statistik server (jumlah member, channel, boost)", []),
        ("roleinfo", "Lihat warna, izin, dan jumlah pemilik sebuah role", ["role"]),
        ("channelinfo", "Lihat informasi detail channel teks/voice", ["channel"]),
        ("emoji", "Ambil file gambar PNG/GIF full-size dari custom emoji", ["emoji"]),
        ("sticker", "Ambil tautan gambar stiker dari pesan terakhir", []),
        ("id", "Decode Discord Snowflake ID menjadi waktu pembuatan persis", ["snowflake"]),
        ("color", "Inspect warna hex lengkap dengan nilai RGB, HSL & preview", ["hex"]),
        ("gradient", "Buat gradasi mulus antara dua kode warna hex", ["start", "end", "steps"]),
        ("qr", "Generate gambar QR Code instan dari tautan atau teks", ["text"]),
        ("unshorten", "Ungkap tujuan asli tautan pendek (anti-link jebakan)", ["url"]),
        ("timestamp", "Buat format timestamp dinamis Discord (<t:...:R>)", ["waktu"]),
        ("weather", "Cek cuaca real-time di kota pilihan", ["kota"]),
        ("convert", "Konversi satuan suhu (C/F/K), panjang, dan berat", ["nilai", "dari", "ke"]),
    ]:
        add(f"/util {sub}", "Utility", desc, args)

    # /dev (16)
    for sub, desc, args in [
        ("base64", "Encode atau decode teks Base64", ["mode", "text"]),
        ("hex", "Konversi teks ke heksadesimal atau sebaliknya", ["mode", "text"]),
        ("binary", "Konversi teks ke biner (0/1) atau sebaliknya", ["mode", "text"]),
        ("morse", "Ubah teks menjadi kode Morse atau terjemahkan balik", ["mode", "text"]),
        ("hash", "Hitung hash kriptografi (MD5, SHA1, SHA256, SHA512)", ["algo", "text"]),
        ("uuid", "Generate UUID v4 acak unik", ["jumlah"]),
        ("json", "Rapikan & validasi struktur JSON", ["raw_json"]),
        ("urlencode", "Encode atau decode string URL", ["mode", "text"]),
        ("regex", "Uji pola Regular Expression terhadap teks", ["pattern", "text"]),
        ("calc", "Kalkulator ekspresi matematika cepat & aman", ["ekspresi"]),
        ("password", "Buat kata sandi acak kuat (ephemeral/rahasia)", ["panjang"]),
        ("wordcount", "Hitung jumlah kata, karakter, dan baris dari teks", ["text"]),
        ("reverse", "Balikkan urutan karakter sebuah teks", ["text"]),
        ("case", "Ubah kapitalisasi teks (UPPER, lower, Title, camelCase)", ["style", "text"]),
        ("lorem", "Hasilkan teks placeholder Lorem Ipsum", ["paragraf"]),
        ("httpstatus", "Cek arti kode status HTTP (200, 404, 429, 502, dll.)", ["code"]),
    ]:
        add(f"/dev {sub}", "Dev", desc, args)

    # /fun (16)
    for sub, desc, args in [
        ("choose", "Pilih secara acak dari beberapa opsi dipisahkan koma", ["opsi"]),
        ("8ball", "Tanya bola ajaib untuk jawaban santai", ["pertanyaan"]),
        ("coinflip", "Lempar koin (Gambar / Angka)", []),
        ("roll", "Kocok dadu dengan jumlah sisi bebas (default 6)", ["sisi", "jumlah"]),
        ("ship", "Hitung persentase kecocokan seru antara dua orang", ["orang1", "orang2"]),
        ("rate", "Berikan rating acak 0-100% untuk apa pun", ["hal"]),
        ("poll", "Buat polling cepat dengan tombol voting interaktif", ["pertanyaan", "opsi"]),
        ("truth", "Dapatkan pertanyaan Truth acak untuk main bareng", []),
        ("dare", "Dapatkan tantangan Dare ringan yang seru", []),
        ("wouldyourather", "Pilih satu dari dua dilema seru", []),
        ("fact", "Tampilkan fakta unik acak", []),
        ("quote", "Tampilkan kutipan inspiratif acak", []),
        ("joke", "Dapatkan lelucon ringan di chat", []),
        ("roast", "Kirim sindiran bercanda ringan ke teman", ["target"]),
        ("compliment", "Kirim pujian hangat untuk member", ["target"]),
        ("say", "Ubah pesanmu menjadi kartu embed rapi", ["pesan"]),
    ]:
        add(f"/fun {sub}", "Fun", desc, args)

    # /games (10)
    for sub, desc, args, exp in [
        ("rps", "Duel Batu-Gunting-Kertas PvP rahasia lawan teman server (+20 EXP)", ["lawan"], True),
        ("tictactoe", "Duel Tic-Tac-Toe 3x3 PvP lawan teman atau Open Table (+25 EXP)", ["lawan"], True),
        ("guess", "Tebak angka rahasia 1-100 dalam 6 kesempatan", [], True),
        ("trivia", "Jawab pertanyaan kuis pilihan ganda berhadiah +25 EXP", [], True),
        ("scramble", "Susun kembali kata acak dalam 20 detik (+20 EXP)", [], True),
        ("math", "Tantangan hitung cepat 15 detik (+20 EXP)", [], True),
        ("blackjack", "Duel kartu Blackjack 21 PvP lawan teman atau Open Table (+25 EXP)", ["lawan"], True),
        ("hangman", "Tebak kata rahasia huruf demi huruf", [], True),
        ("typing", "Uji kecepatan mengetik (WPM) dan akurasimu", [], True),
        ("memory", "Hafalkan urutan emoji selama 4 detik lalu tebak!", [], True),
    ]:
        add(f"/games {sub}", "Games", desc, args, cooldown="5s", exp=exp)

    # /social (25) & /emote (13)
    items.extend(build_social_and_emote_catalog_entries())

    # /info (8)
    for sub, desc, args in [
        ("wiki", "Cari ringkasan artikel Wikipedia (Indonesia/Inggris)", ["topik"]),
        ("define", "Cari definisi kata bahasa Inggris dari Dictionary API", ["word"]),
        ("translate", "Terjemahkan teks ke bahasa tujuan (id/en/ja/ko/dll.)", ["target_lang", "text"]),
        ("github", "Cek profil pengguna atau repositori GitHub (user/repo)", ["target"]),
        ("npm", "Cek versi terbaru & deskripsi paket di npm registry", ["package"]),
        ("pypi", "Cek versi terbaru & info paket Python di PyPI", ["package"]),
        ("anime", "Cari info, skor MAL, dan sinopsis anime lewat Jikan API", ["judul"]),
        ("crypto", "Cek harga live koin kripto (BTC, ETH, SOL, dll.) dalam USD/IDR", ["coin"]),
    ]:
        add(f"/info {sub}", "Info", desc, args, cooldown="3s")

    return items


# =========================================================================
# Interactive Discord Views for /games & /fun
# =========================================================================
if DISCORD_AVAILABLE:
    class _QuickPollView(discord.ui.View):
        def __init__(self, question: str, options: List[str], make_embed: Callable):
            super().__init__(timeout=600)
            self.question = question
            self.options = options[:5]
            self.make_embed = make_embed
            self.votes: Dict[int, int] = {}  # user_id -> option_idx
            for idx, opt in enumerate(self.options):
                btn = discord.ui.Button(label=f"{idx + 1}. {opt[:60]}", style=discord.ButtonStyle.secondary)
                btn.callback = self._make_cb(idx)
                self.add_item(btn)

        def _render_embed(self) -> discord.Embed:
            total = max(1, len(self.votes))
            lines = []
            for idx, opt in enumerate(self.options):
                cnt = sum(1 for v in self.votes.values() if v == idx)
                pct = int(round((cnt / total) * 100)) if self.votes else 0
                bar = "━" * int(round(pct / 10)) + "─" * (10 - int(round(pct / 10)))
                lines.append(f"**{idx + 1}. {opt}**\n`{bar}` **{cnt} suara** ({pct}%)")
            return self.make_embed(
                title=f"Polling: {self.question}",
                description="\n\n".join(lines),
                color=0x9E7EB5,
                category_label=f"Athenaa Poll • {len(self.votes)} Pemilih",
            )

        def _make_cb(self, idx: int):
            async def _cb(interaction: discord.Interaction):
                self.votes[interaction.user.id] = idx
                await interaction.response.edit_message(embed=self._render_embed(), view=self)
            return _cb


    class _RPSView(discord.ui.View):
        """PvP Batu-Gunting-Kertas Rahasia antar-Member (bisa tag lawan atau Open Duel!)."""
        def __init__(self, p1: Any, p2: Optional[Any], guild_id: str, leveling_service: Any, make_embed: Callable):
            super().__init__(timeout=90)
            self.p1_id = p1.id
            self.p1_name = p1.display_name
            self.p2_id: Optional[int] = p2.id if p2 else None
            self.p2_name: str = p2.display_name if p2 else "Penantang Terbuka"
            self.guild_id = guild_id
            self.leveling_service = leveling_service
            self.make_embed = make_embed
            self.picks: Dict[int, str] = {}
            self.users: Dict[int, Any] = {p1.id: p1}
            if p2:
                self.users[p2.id] = p2
            for key, label in [("batu", "🪨 Batu"), ("gunting", "✂️ Gunting"), ("kertas", "📄 Kertas")]:
                btn = discord.ui.Button(label=label, style=discord.ButtonStyle.primary)
                btn.callback = self._make_cb(key)
                self.add_item(btn)

        def _make_cb(self, pick: str):
            async def _cb(interaction: discord.Interaction):
                uid = interaction.user.id
                if uid != self.p1_id:
                    if self.p2_id is None:
                        self.p2_id = uid
                        self.p2_name = interaction.user.display_name
                        self.users[uid] = interaction.user
                    elif uid != self.p2_id:
                        await interaction.response.send_message("Duel ini sudah penuh! Mulai duel baru pakai `/games rps`.", ephemeral=True)
                        return
                if uid in self.picks:
                    await interaction.response.send_message(f"Kamu sudah memilih **{self.picks[uid].title()}** — tunggu lawan memilih!", ephemeral=True)
                    return

                self.picks[uid] = pick
                if len(self.picks) < 2:
                    p1_st = "✅ Sudah memilih" if self.p1_id in self.picks else "⏳ Menunggu..."
                    p2_st = "✅ Sudah memilih" if (self.p2_id and self.p2_id in self.picks) else "⏳ Menunggu lawan klik tombol..."
                    p2_label = f"<@{self.p2_id}>" if self.p2_id else "**Siapa saja (Open Duel)**"
                    emb = self.make_embed(
                        title="⚔️ Duel Batu Gunting Kertas (PvP)",
                        description=f"<@{self.p1_id}>: {p1_st}\n{p2_label}: {p2_st}\n\n*(Pilihan disembunyikan sampai keduanya memilih!)*",
                        color=0x9E7EB5,
                        category_label="Athenaa PvP Games",
                    )
                    await interaction.response.edit_message(embed=emb, view=self)
                    return

                # Keduanya sudah memilih -> buka hasil!
                p1_pick = self.picks[self.p1_id]
                p2_pick = self.picks[self.p2_id]  # type: ignore[index]
                wins = {("batu", "gunting"), ("gunting", "kertas"), ("kertas", "batu")}
                if p1_pick == p2_pick:
                    res, col = "🤝 Seri!", 0x9E7EB5
                elif (p1_pick, p2_pick) in wins:
                    res, col = f"🏆 {self.p1_name} Menang! (+20 EXP)", 0x34D399
                    w_u = self.users.get(self.p1_id)
                    if w_u:
                        try:
                            self.leveling_service.process_voice_activity(guild_id=self.guild_id, user_id=str(w_u.id), username=w_u.name, display_name=w_u.display_name, activity_type="pvp_win", cooldown_seconds=0, exp_gain=20)
                        except Exception:
                            pass
                else:
                    res, col = f"🏆 {self.p2_name} Menang! (+20 EXP)", 0x34D399
                    w_u = self.users.get(self.p2_id)  # type: ignore[arg-type]
                    if w_u:
                        try:
                            self.leveling_service.process_voice_activity(guild_id=self.guild_id, user_id=str(w_u.id), username=w_u.name, display_name=w_u.display_name, activity_type="pvp_win", cooldown_seconds=0, exp_gain=20)
                        except Exception:
                            pass

                for child in self.children:
                    child.disabled = True  # type: ignore[attr-defined]
                emb = self.make_embed(
                    title=f"⚔️ Batu Gunting Kertas — {res}",
                    description=f"<@{self.p1_id}> memilih **{p1_pick.title()}**\n<@{self.p2_id}> memilih **{p2_pick.title()}**",
                    color=col,
                    category_label="Athenaa PvP Games",
                )
                await interaction.response.edit_message(embed=emb, view=self)
            return _cb


    class _TicTacToeView(discord.ui.View):
        def __init__(self, p1_id: int, p2_id: Optional[int], guild_id: str, leveling_service: Any, make_embed: Callable):
            super().__init__(timeout=180)
            self.p1_id = p1_id
            self.p2_id = p2_id  # None = vs Bot
            self.guild_id = guild_id
            self.leveling_service = leveling_service
            self.make_embed = make_embed
            self.board: List[str] = [""] * 9
            self.turn = "X"
            self.buttons: List[discord.ui.Button] = []
            for idx in range(9):
                b = discord.ui.Button(label="·", style=discord.ButtonStyle.secondary, row=idx // 3)
                b.callback = self._make_cb(idx)
                self.buttons.append(b)
                self.add_item(b)

        def _winner(self) -> Optional[str]:
            lines = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]
            for a, b, c in lines:
                if self.board[a] and self.board[a] == self.board[b] == self.board[c]:
                    return self.board[a]
            if all(self.board):
                return "DRAW"
            return None

        def _sync_buttons(self, done: bool = False) -> None:
            for i, btn in enumerate(self.buttons):
                val = self.board[i]
                btn.label = val if val else "·"
                btn.style = (
                    discord.ButtonStyle.primary if val == "X"
                    else (discord.ButtonStyle.danger if val == "O" else discord.ButtonStyle.secondary)
                )
                btn.disabled = done or bool(val)

        def _make_cb(self, idx: int):
            async def _cb(interaction: discord.Interaction):
                uid = interaction.user.id
                if self.turn == "X":
                    if uid != self.p1_id:
                        await interaction.response.send_message(f"Sekarang giliran <@{self.p1_id}> (X)!", ephemeral=True)
                        return
                else:
                    if self.p2_id is None:
                        if uid == self.p1_id:
                            await interaction.response.send_message("Tunggu teman lain klik kotak untuk bergabung sebagai pemain **O**!", ephemeral=True)
                            return
                        self.p2_id = uid
                    elif uid != self.p2_id:
                        await interaction.response.send_message(f"Sekarang giliran <@{self.p2_id}> (O)!", ephemeral=True)
                        return

                if self.board[idx]:
                    await interaction.response.send_message("Kotak sudah terisi!", ephemeral=True)
                    return
                self.board[idx] = self.turn
                w = self._winner()
                if not w:
                    self.turn = "O" if self.turn == "X" else "X"

                if w:
                    self._sync_buttons(done=True)
                    if w == "DRAW":
                        title = "Tic-Tac-Toe PvP — Seri!"
                    else:
                        win_uid = self.p1_id if w == "X" else self.p2_id
                        title = f"Tic-Tac-Toe PvP — {interaction.user.display_name} ({w}) Menang! (+25 EXP)"
                        try:
                            self.leveling_service.process_voice_activity(
                                guild_id=self.guild_id, user_id=str(win_uid),
                                username=interaction.user.name, display_name=interaction.user.display_name,
                                activity_type="pvp_win", cooldown_seconds=0, exp_gain=25,
                            )
                        except Exception:
                            pass
                    await interaction.response.edit_message(
                        embed=self.make_embed(title=title, description="Pertandingan PvP selesai!", color=0x34D399 if w != "DRAW" else 0xC4A4DA, category_label="Athenaa PvP Games"),
                        view=self,
                    )
                else:
                    self._sync_buttons(done=False)
                    nxt = f"<@{self.p1_id}> (X)" if self.turn == "X" else (f"<@{self.p2_id}> (O)" if self.p2_id else "**Siapa saja klik untuk jadi O!**")
                    await interaction.response.edit_message(
                        embed=self.make_embed(title="⚔️ Tic-Tac-Toe 3×3 (PvP)", description=f"Giliran: {nxt}", color=0x9E7EB5, category_label="Athenaa PvP Games"),
                        view=self,
                    )
            return _cb


    class _TriviaView(discord.ui.View):
        def __init__(self, user_id: int, guild_id: str, question: str, options: List[str], correct_idx: int, leveling_service: Any, make_embed: Callable):
            super().__init__(timeout=30)
            self.user_id = user_id
            self.guild_id = guild_id
            self.question = question
            self.options = options
            self.correct_idx = correct_idx
            self.leveling_service = leveling_service
            self.make_embed = make_embed
            for idx, opt in enumerate(options):
                b = discord.ui.Button(label=f"{chr(65 + idx)}. {opt}", style=discord.ButtonStyle.secondary)
                b.callback = self._make_cb(idx)
                self.add_item(b)

        def _make_cb(self, idx: int):
            async def _cb(interaction: discord.Interaction):
                for i, child in enumerate(self.children):
                    child.disabled = True  # type: ignore[attr-defined]
                    if i == self.correct_idx:
                        child.style = discord.ButtonStyle.success  # type: ignore[attr-defined]
                    elif i == idx and idx != self.correct_idx:
                        child.style = discord.ButtonStyle.danger  # type: ignore[attr-defined]
                if idx == self.correct_idx:
                    try:
                        self.leveling_service.process_voice_activity(
                            guild_id=self.guild_id, user_id=str(interaction.user.id),
                            username=interaction.user.name, display_name=interaction.user.display_name,
                            activity_type="trivia_win", cooldown_seconds=0, exp_gain=25,
                        )
                    except Exception:
                        pass
                    title = f"Benar! {interaction.user.display_name} (+25 EXP)"
                    col = 0x34D399
                else:
                    title = f"Kurang Tepat! Jawabannya: {self.options[self.correct_idx]}"
                    col = 0xEF4444
                await interaction.response.edit_message(
                    embed=self.make_embed(title=title, description=self.question, color=col, category_label="Athenaa Trivia"),
                    view=self,
                )
            return _cb


    class _BlackjackView(discord.ui.View):
        """PvP Blackjack 21 Duel antar-Member (bisa tag lawan atau Open Table!)."""
        def __init__(self, p1: Any, p2: Optional[Any], guild_id: str, leveling_service: Any, make_embed: Callable):
            super().__init__(timeout=120)
            self.p1 = p1
            self.p2 = p2
            self.guild_id = guild_id
            self.leveling_service = leveling_service
            self.make_embed = make_embed
            deck = [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10, 11] * 4
            random.shuffle(deck)
            self.deck = deck
            self.p1_hand = [self.deck.pop(), self.deck.pop()]
            self.p2_hand = [self.deck.pop(), self.deck.pop()]
            self.turn = 1  # 1 = P1 turn, 2 = P2 turn

        @staticmethod
        def _score(hand: List[int]) -> int:
            tot = sum(hand)
            aces = hand.count(11)
            while tot > 21 and aces > 0:
                tot -= 10
                aces -= 1
            return tot

        def render_embed(self, done: bool = False, status: Optional[str] = None) -> discord.Embed:
            s1 = self._score(self.p1_hand)
            s2 = self._score(self.p2_hand)
            p2_lbl = self.p2.mention if self.p2 else "**Penantang Terbuka (klik Hit/Stand saat giliran 2)**"
            p2_cards = f"`{self.p2_hand}` (Total: **{s2}**)" if (done or self.turn == 2) else f"`[{self.p2_hand[0]}, ?]`"
            if status is None:
                status = f"Giliran: {self.p1.mention} — pilih **Hit** atau **Stand**." if self.turn == 1 else f"Giliran: {p2_lbl} — pilih **Hit** atau **Stand**."
            return self.make_embed(
                title="🃏 Blackjack 21 (PvP)",
                description=f"{self.p1.mention}: `{self.p1_hand}` (Total: **{s1}**)\n{p2_lbl}: {p2_cards}\n\n{status}",
                color=0x34D399 if done else 0x9E7EB5,
                category_label="Athenaa PvP Games",
            )

        def _finish_game(self, interaction: discord.Interaction) -> discord.Embed:
            for c in self.children:
                c.disabled = True  # type: ignore[attr-defined]
            s1, s2 = self._score(self.p1_hand), self._score(self.p2_hand)
            winner = None
            if s1 > 21 and s2 > 21:
                msg = "💥 Keduanya Bust — **Seri!**"
            elif s1 > 21:
                winner = self.p2
                msg = f"💥 {self.p1.display_name} Bust! 🏆 **{self.p2.display_name if self.p2 else 'Pemain 2'} Menang! (+25 EXP)**"
            elif s2 > 21:
                winner = self.p1
                msg = f"💥 {self.p2.display_name if self.p2 else 'Pemain 2'} Bust! 🏆 **{self.p1.display_name} Menang! (+25 EXP)**"
            elif s1 > s2:
                winner = self.p1
                msg = f"🏆 **{self.p1.display_name} Menang ({s1} vs {s2})! (+25 EXP)**"
            elif s2 > s1:
                winner = self.p2
                msg = f"🏆 **{self.p2.display_name if self.p2 else 'Pemain 2'} Menang ({s2} vs {s1})! (+25 EXP)**"
            else:
                msg = f"🤝 **Seri ({s1} vs {s2})!**"
            if winner is not None:
                try:
                    self.leveling_service.process_voice_activity(
                        guild_id=self.guild_id, user_id=str(winner.id),
                        username=winner.name, display_name=winner.display_name,
                        activity_type="pvp_win", cooldown_seconds=0, exp_gain=25,
                    )
                except Exception:
                    pass
            return self.render_embed(done=True, status=msg)

        def _validate_actor(self, interaction: discord.Interaction) -> Optional[str]:
            uid = interaction.user.id
            if self.turn == 1:
                if uid != self.p1.id:
                    return f"Sekarang giliran {self.p1.mention}!"
                return None
            if self.p2 is None:
                if uid == self.p1.id:
                    return "Tunggu teman lain klik tombol untuk menjadi Pemain 2!"
                self.p2 = interaction.user
                return None
            if uid != self.p2.id:
                return f"Sekarang giliran {self.p2.mention}!"
            return None

        @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary)
        async def btn_hit(self, interaction: discord.Interaction, _btn: discord.ui.Button):
            err = self._validate_actor(interaction)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            if self.turn == 1:
                self.p1_hand.append(self.deck.pop())
                if self._score(self.p1_hand) > 21:
                    self.turn = 2
                    if self.p2 is not None:
                        await interaction.response.edit_message(embed=self._finish_game(interaction), view=self)
                        return
                await interaction.response.edit_message(embed=self.render_embed(False), view=self)
            else:
                self.p2_hand.append(self.deck.pop())
                if self._score(self.p2_hand) > 21:
                    await interaction.response.edit_message(embed=self._finish_game(interaction), view=self)
                else:
                    await interaction.response.edit_message(embed=self.render_embed(False), view=self)

        @discord.ui.button(label="Stand", style=discord.ButtonStyle.success)
        async def btn_stand(self, interaction: discord.Interaction, _btn: discord.ui.Button):
            err = self._validate_actor(interaction)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            if self.turn == 1:
                self.turn = 2
                await interaction.response.edit_message(embed=self.render_embed(False), view=self)
            else:
                await interaction.response.edit_message(embed=self._finish_game(interaction), view=self)



# =========================================================================
# Main Registration Entrypoint
# =========================================================================
def register_allinone_commands(
    bot: Any,
    db_manager: Any,
    leveling_service: Any,
    make_embed: Callable[..., discord.Embed],
) -> None:
    """Mendaftarkan 6 grup slash command All-in-One (/util, /dev, /fun, /games, /social, /info)."""
    if not DISCORD_AVAILABLE or bot is None:
        return

    # ---------------------------------------------------------------------
    # 1. GROUP /util (18 subcommands)
    # ---------------------------------------------------------------------
    util_group = app_commands.Group(name="util", description="Utilitas harian, profil Discord, warna, QR, cuaca & konversi")

    @util_group.command(name="avatar", description="Ambil foto profil resolusi penuh milik member")
    async def util_avatar(interaction: discord.Interaction, user: Optional[discord.Member] = None):
        target = user or interaction.user
        url = target.display_avatar.with_size(1024).url
        emb = make_embed(title=f"Avatar — {target.display_name}", description=f"[Buka Resolusi Penuh]({url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="banner", description="Ambil banner profil Discord milik member")
    async def util_banner(interaction: discord.Interaction, user: Optional[discord.Member] = None):
        target = user or interaction.user
        try:
            fetched = await bot.fetch_user(target.id)
        except Exception:
            fetched = target
        banner = getattr(fetched, "banner", None)
        if not banner:
            await interaction.response.send_message(f"**{target.display_name}** tidak memasang banner profil.", ephemeral=True)
            return
        url = banner.with_size(1024).url
        emb = make_embed(title=f"Banner — {target.display_name}", description=f"[Buka Resolusi Penuh]({url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="servericon", description="Ambil ikon server Discord ukuran penuh")
    async def util_servericon(interaction: discord.Interaction):
        if not interaction.guild or not interaction.guild.icon:
            await interaction.response.send_message("Server ini tidak memiliki ikon.", ephemeral=True)
            return
        url = interaction.guild.icon.with_size(1024).url
        emb = make_embed(title=f"Ikon Server — {interaction.guild.name}", description=f"[Buka Resolusi Penuh]({url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="serverbanner", description="Ambil banner server Discord jika tersedia")
    async def util_serverbanner(interaction: discord.Interaction):
        if not interaction.guild or not interaction.guild.banner:
            await interaction.response.send_message("Server ini tidak memasang banner.", ephemeral=True)
            return
        url = interaction.guild.banner.with_size(1024).url
        emb = make_embed(title=f"Banner Server — {interaction.guild.name}", description=f"[Buka Resolusi Penuh]({url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="userinfo", description="Lihat detail lengkap akun member Discord")
    async def util_userinfo(interaction: discord.Interaction, user: Optional[discord.Member] = None):
        target = user or interaction.user
        created_ts = int(target.created_at.timestamp())
        joined_ts = int(target.joined_at.timestamp()) if isinstance(target, discord.Member) and target.joined_at else None
        roles = [r.mention for r in getattr(target, "roles", []) if r.name != "@everyone"][-8:]
        emb = make_embed(title=f"Info Member — {target.display_name}", description=f"Username: `{target.name}` • ID: `{target.id}`", color=0x9E7EB5, category_label="Athenaa Utility", thumbnail_url=target.display_avatar.url)
        emb.add_field(name="Akun Dibuat", value=f"<t:{created_ts}:D> (<t:{created_ts}:R>)", inline=True)
        if joined_ts:
            emb.add_field(name="Bergabung Server", value=f"<t:{joined_ts}:D> (<t:{joined_ts}:R>)", inline=True)
        emb.add_field(name="Role", value=", ".join(roles) if roles else "Tidak ada", inline=False)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="serverinfo", description="Lihat statistik lengkap server Discord ini")
    async def util_serverinfo(interaction: discord.Interaction):
        g = interaction.guild
        if not g:
            await interaction.response.send_message("Hanya dapat dijalankan di dalam server.", ephemeral=True)
            return
        created_ts = int(g.created_at.timestamp())
        emb = make_embed(title=f"Info Server — {g.name}", description=f"ID: `{g.id}` • Dibuat <t:{created_ts}:D>", color=0x9E7EB5, category_label="Athenaa Utility", thumbnail_url=g.icon.url if g.icon else None)
        emb.add_field(name="Total Member", value=f"**{g.member_count or len(g.members):,}**", inline=True)
        emb.add_field(name="Channel", value=f"{len(g.text_channels)} teks · {len(g.voice_channels)} voice", inline=True)
        emb.add_field(name="Boost Level", value=f"Tier {g.premium_tier} ({g.premium_subscription_count} boost)", inline=True)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="roleinfo", description="Lihat detail sebuah role di server")
    async def util_roleinfo(interaction: discord.Interaction, role: discord.Role):
        emb = make_embed(title=f"Info Role — {role.name}", description=f"ID: `{role.id}` • Warna: `{str(role.color)}`", color=role.color.value or 0x9E7EB5, category_label="Athenaa Utility")
        emb.add_field(name="Anggota", value=str(len(role.members)), inline=True)
        emb.add_field(name="Mentionable", value="Ya" if role.mentionable else "Tidak", inline=True)
        emb.add_field(name="Hoisted", value="Ya" if role.hoist else "Tidak", inline=True)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="channelinfo", description="Lihat detail channel teks/voice")
    async def util_channelinfo(interaction: discord.Interaction, channel: Optional[discord.abc.GuildChannel] = None):
        ch = channel or interaction.channel
        if not ch:
            await interaction.response.send_message("Channel tidak ditemukan.", ephemeral=True)
            return
        ts = int(ch.created_at.timestamp()) if getattr(ch, "created_at", None) else 0
        emb = make_embed(title=f"Info Channel — #{getattr(ch, 'name', 'channel')}", description=f"ID: `{ch.id}` • Tipe: `{ch.type}`", color=0x9E7EB5, category_label="Athenaa Utility")
        if ts:
            emb.add_field(name="Dibuat", value=f"<t:{ts}:D>", inline=True)
        topic = getattr(ch, "topic", None)
        if topic:
            emb.add_field(name="Topik", value=str(topic)[:300], inline=False)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="emoji", description="Ambil gambar PNG/GIF full-size dari custom emoji Discord")
    async def util_emoji(interaction: discord.Interaction, emoji: str):
        m = re.search(r"<(a?):([a-zA-Z0-9_]+):(\d+)>", emoji or "")
        if not m:
            await interaction.response.send_message("Kirim custom emoji Discord yang valid (contoh: `:namaemoji:`).", ephemeral=True)
            return
        ext = "gif" if m.group(1) == "a" else "png"
        url = f"https://cdn.discordapp.com/emojis/{m.group(3)}.{ext}?size=512"
        emb = make_embed(title=f"Emoji :{m.group(2)}:", description=f"ID: `{m.group(3)}` • [Unduh {ext.upper()}]({url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="sticker", description="Ambil tautan gambar stiker dari pesan terakhir di channel ini")
    async def util_sticker(interaction: discord.Interaction):
        ch = interaction.channel
        if not ch or not hasattr(ch, "history"):
            await interaction.response.send_message("Tidak bisa membaca riwayat channel ini.", ephemeral=True)
            return
        found = None
        async for msg in ch.history(limit=25):
            if msg.stickers:
                found = msg.stickers[0]
                break
        if not found:
            await interaction.response.send_message("Tidak ditemukan stiker pada 25 pesan terakhir.", ephemeral=True)
            return
        emb = make_embed(title=f"Stiker — {found.name}", description=f"ID: `{found.id}` • [Buka URL]({found.url})", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=found.url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="id", description="Decode Discord Snowflake ID menjadi tanggal & waktu persis")
    async def util_id(interaction: discord.Interaction, snowflake: str):
        try:
            info = decode_discord_snowflake(snowflake)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        emb = make_embed(
            title=f"Discord ID Decoder — {info['snowflake']}",
            description=f"Dibuat pada: **{info['created_wib']}** (<t:{info['timestamp_sec']}:R>)\nUTC: `{info['created_utc']}`\nWorker: `{info['worker_id']}` • Process: `{info['process_id']}` • Inc: `{info['increment']}`",
            color=0x9E7EB5,
            category_label="Athenaa Utility",
        )
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="color", description="Inspect warna hex lengkap dengan RGB, HSL & warna komplementer")
    async def util_color(interaction: discord.Interaction, hex_code: str):
        try:
            hx, (r, g, b) = parse_hex_color(hex_code)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        comp = f"#{255 - r:02X}{255 - g:02X}{255 - b:02X}"
        emb = make_embed(
            title=f"Color Inspector — {hx}",
            description=f"**RGB:** `{r}, {g}, {b}`\n**HSL:** `{int(h*360)}°, {int(s*100)}%, {int(l*100)}%`\n**Komplementer:** `{comp}`",
            color=int(hx.lstrip("#"), 16),
            category_label="Athenaa Utility",
        )
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="gradient", description="Buat gradasi halus antara 2 kode warna hex")
    async def util_gradient(interaction: discord.Interaction, start: str, end: str, steps: int = 5):
        try:
            cols = build_color_gradient(start, end, steps)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        emb = make_embed(
            title=f"Color Gradient ({len(cols)} Langkah)",
            description=" → ".join(f"`{c}`" for c in cols),
            color=int(cols[0].lstrip("#"), 16),
            category_label="Athenaa Utility",
        )
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="qr", description="Buat QR Code instan dari link atau teks")
    async def util_qr(interaction: discord.Interaction, text: str):
        encoded = urllib.parse.quote(text.strip()[:500])
        qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&data={encoded}"
        emb = make_embed(title="QR Code Generator", description=f"Isi: `{text[:120]}`", color=0x9E7EB5, category_label="Athenaa Utility")
        emb.set_image(url=qr_url)
        await interaction.response.send_message(embed=emb)

    @util_group.command(name="unshorten", description="Cek tujuan asli link pendek (bit.ly, tinyurl, dll.)")
    async def util_unshorten(interaction: discord.Interaction, url: str):
        u = (url or "").strip()
        if not u.startswith(("http://", "https://")):
            await interaction.response.send_message("Masukkan URL lengkap dengan `https://`.", ephemeral=True)
            return
        await interaction.response.defer()
        try:
            final_url = await asyncio.to_thread(safe_unshorten_url, u, 8.0)
            emb = make_embed(title="Link Unshortener", description=f"**Asal:** `{u}`\n**Tujuan Asli:** `{final_url}`", color=0x9E7EB5, category_label="Athenaa Utility")
            await interaction.followup.send(embed=emb)
        except Exception as exc:
            await interaction.followup.send(f"Gagal menelusuri link: `{type(exc).__name__}`")

    @util_group.command(name="timestamp", description="Buat format timestamp dinamis Discord (<t:...:R>)")
    async def util_timestamp(interaction: discord.Interaction, menit_dari_sekarang: int = 0):
        ts = int(time.time()) + int(menit_dari_sekarang) * 60
        lines = [
            f"`<t:{ts}:F>` → <t:{ts}:F>",
            f"`<t:{ts}:f>` → <t:{ts}:f>",
            f"`<t:{ts}:D>` → <t:{ts}:D>",
            f"`<t:{ts}:t>` → <t:{ts}:t>",
            f"`<t:{ts}:R>` → <t:{ts}:R>",
        ]
        await interaction.response.send_message(embed=make_embed(title="Discord Timestamp Generator", description="\n".join(lines), color=0x9E7EB5, category_label="Athenaa Utility"))

    @util_group.command(name="weather", description="Cek prakiraan cuaca real-time untuk sebuah kota")
    async def util_weather(interaction: discord.Interaction, kota: str):
        await interaction.response.defer()
        try:
            url = f"https://wttr.in/{urllib.parse.quote(kota.strip())}?format=j1"
            data = await asyncio.to_thread(_http_get_json, url, 8.0)
            cur = (data.get("current_condition") or [{}])[0]
            temp = cur.get("temp_C", "?")
            feels = cur.get("FeelsLikeC", "?")
            hum = cur.get("humidity", "?")
            wind = cur.get("windspeedKmph", "?")
            desc = ((cur.get("weatherDesc") or [{}])[0]).get("value", "Cerah")
            emb = make_embed(
                title=f"Cuaca — {kota.title()}",
                description=f"**{desc}** • Suhu **{temp}°C** (terasa {feels}°C)\nKelembapan: **{hum}%** • Angin: **{wind} km/jam**",
                color=0x9E7EB5,
                category_label="Athenaa Weather",
            )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Tidak bisa mengambil data cuaca untuk **{kota}** saat ini.")

    @util_group.command(name="convert", description="Konversi suhu (c/f/k), panjang (mm/cm/m/km/in/ft/mi), & berat (g/kg/oz/lb)")
    async def util_convert(interaction: discord.Interaction, nilai: float, dari: str, ke: str):
        try:
            _, txt = convert_unit(nilai, dari, ke)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title="Konversi Satuan", description=txt, color=0x9E7EB5, category_label="Athenaa Utility"))

    # ---------------------------------------------------------------------
    # 2. GROUP /dev (16 subcommands)
    # ---------------------------------------------------------------------
    dev_group = app_commands.Group(name="dev", description="Tools coding, teks, hash, JSON, regex, kalkulator & HTTP status")

    @dev_group.command(name="base64", description="Encode atau decode teks Base64")
    @app_commands.choices(mode=[app_commands.Choice(name="encode", value="encode"), app_commands.Choice(name="decode", value="decode")])
    async def dev_base64(interaction: discord.Interaction, mode: str, text: str):
        try:
            res = base64.b64encode(text.encode("utf-8")).decode("ascii") if mode == "encode" else base64.b64decode(text.encode("ascii")).decode("utf-8", errors="replace")
        except Exception:
            await interaction.response.send_message("Input Base64 tidak valid.", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title=f"Base64 {mode.title()}", description=f"```\n{res[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="hex", description="Konversi teks ke heksadesimal atau sebaliknya")
    @app_commands.choices(mode=[app_commands.Choice(name="encode", value="encode"), app_commands.Choice(name="decode", value="decode")])
    async def dev_hex(interaction: discord.Interaction, mode: str, text: str):
        try:
            res = text.encode("utf-8").hex() if mode == "encode" else bytes.fromhex(text.replace(" ", "")).decode("utf-8", errors="replace")
        except Exception:
            await interaction.response.send_message("Input Hex tidak valid.", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title=f"Hex {mode.title()}", description=f"```\n{res[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="binary", description="Konversi teks ke biner (0/1) atau sebaliknya")
    @app_commands.choices(mode=[app_commands.Choice(name="encode", value="encode"), app_commands.Choice(name="decode", value="decode")])
    async def dev_binary(interaction: discord.Interaction, mode: str, text: str):
        try:
            if mode == "encode":
                res = " ".join(format(b, "08b") for b in text.encode("utf-8"))
            else:
                bits = text.strip().split()
                res = bytes(int(b, 2) for b in bits).decode("utf-8", errors="replace")
        except Exception:
            await interaction.response.send_message("Input Biner tidak valid.", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title=f"Binary {mode.title()}", description=f"```\n{res[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="morse", description="Encode teks ke kode Morse atau decode balik")
    @app_commands.choices(mode=[app_commands.Choice(name="encode", value="encode"), app_commands.Choice(name="decode", value="decode")])
    async def dev_morse(interaction: discord.Interaction, mode: str, text: str):
        res = encode_morse(text) if mode == "encode" else decode_morse(text)
        await interaction.response.send_message(embed=make_embed(title=f"Morse {mode.title()}", description=f"```\n{res[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="hash", description="Hitung hash MD5, SHA1, SHA256, atau SHA512")
    @app_commands.choices(algo=[app_commands.Choice(name=a.upper(), value=a) for a in ("md5", "sha1", "sha256", "sha512")])
    async def dev_hash(interaction: discord.Interaction, algo: str, text: str):
        digest = getattr(hashlib, algo)(text.encode("utf-8")).hexdigest()
        await interaction.response.send_message(embed=make_embed(title=f"Hash {algo.upper()}", description=f"`{digest}`", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="uuid", description="Generate UUID v4 unik")
    async def dev_uuid(interaction: discord.Interaction, jumlah: int = 1):
        n = max(1, min(10, int(jumlah or 1)))
        out = "\n".join(str(uuid.uuid4()) for _ in range(n))
        await interaction.response.send_message(embed=make_embed(title=f"UUID v4 ({n})", description=f"```\n{out}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="json", description="Rapikan dan validasi struktur JSON")
    async def dev_json(interaction: discord.Interaction, raw_json: str):
        try:
            parsed = json.loads(raw_json)
            pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
        except Exception as exc:
            await interaction.response.send_message(f"JSON tidak valid: `{exc}`", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title="JSON Formatter (Valid)", description=f"```json\n{pretty[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="urlencode", description="Encode atau decode teks URL")
    @app_commands.choices(mode=[app_commands.Choice(name="encode", value="encode"), app_commands.Choice(name="decode", value="decode")])
    async def dev_urlencode(interaction: discord.Interaction, mode: str, text: str):
        res = urllib.parse.quote(text, safe="") if mode == "encode" else urllib.parse.unquote(text)
        await interaction.response.send_message(embed=make_embed(title=f"URL {mode.title()}", description=f"```\n{res[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="regex", description="Uji pola Regular Expression terhadap teks")
    async def dev_regex(interaction: discord.Interaction, pattern: str, text: str):
        try:
            matches = await asyncio.wait_for(
                asyncio.to_thread(safe_regex_findall, pattern, text, 20),
                timeout=1.0,
            )
        except asyncio.TimeoutError:
            await interaction.response.send_message("Eksekusi pola regex melebihi batas waktu (ReDoS guard).", ephemeral=True)
            return
        except (re.error, ValueError) as exc:
            await interaction.response.send_message(f"Pola regex ditolak: `{exc}`", ephemeral=True)
            return
        desc = f"Ditemukan **{len(matches)}** kecocokan:\n```json\n{json.dumps(matches, ensure_ascii=False)}\n```" if matches else "Tidak ada teks yang cocok dengan pola tersebut."
        await interaction.response.send_message(embed=make_embed(title=f"Regex Tester — /{pattern}/", description=desc, color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="calc", description="Kalkulator ekspresi matematika aman")
    async def dev_calc(interaction: discord.Interaction, ekspresi: str):
        try:
            val = safe_eval_math(ekspresi)
            fmt = str(int(val)) if val.is_integer() else f"{val:.6g}"
        except Exception as exc:
            await interaction.response.send_message(f"Ekspresi tidak valid: {exc}", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title="Kalkulator", description=f"`{ekspresi}` = **{fmt}**", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="password", description="Generate kata sandi acak kuat (hanya terlihat olehmu)")
    async def dev_password(interaction: discord.Interaction, panjang: int = 16):
        n = max(8, min(64, int(panjang or 16)))
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
        pwd = "".join(secrets.choice(alphabet) for _ in range(n))
        await interaction.response.send_message(f"Kata sandi acak ({n} karakter):\n`{pwd}`", ephemeral=True)

    @dev_group.command(name="wordcount", description="Hitung kata, karakter, dan baris pada teks")
    async def dev_wordcount(interaction: discord.Interaction, text: str):
        words = len(text.split())
        chars = len(text)
        lines = len(text.splitlines()) or 1
        await interaction.response.send_message(embed=make_embed(title="Word Counter", description=f"Kata: **{words}** • Karakter: **{chars}** • Baris: **{lines}**", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="reverse", description="Balikkan urutan karakter teks")
    async def dev_reverse(interaction: discord.Interaction, text: str):
        await interaction.response.send_message(embed=make_embed(title="Reverse Text", description=f"```\n{text[::-1][:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="case", description="Ubah format huruf (UPPER, lower, Title, snake_case)")
    @app_commands.choices(style=[app_commands.Choice(name=s, value=s) for s in ("UPPER", "lower", "Title", "snake_case")])
    async def dev_case(interaction: discord.Interaction, style: str, text: str):
        if style == "UPPER":
            out = text.upper()
        elif style == "lower":
            out = text.lower()
        elif style == "Title":
            out = text.title()
        else:
            out = re.sub(r"\s+", "_", text.strip().lower())
        await interaction.response.send_message(embed=make_embed(title=f"Text Case ({style})", description=f"```\n{out[:1800]}\n```", color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="lorem", description="Buat teks placeholder Lorem Ipsum")
    async def dev_lorem(interaction: discord.Interaction, paragraf: int = 1):
        n = max(1, min(4, int(paragraf or 1)))
        base = "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua."
        await interaction.response.send_message(embed=make_embed(title=f"Lorem Ipsum ({n} Paragraf)", description="\n\n".join([base] * n), color=0x7F5D99, category_label="Athenaa Dev"))

    @dev_group.command(name="httpstatus", description="Cek arti kode status HTTP (200, 404, 429, 502, dll.)")
    async def dev_httpstatus(interaction: discord.Interaction, code: int):
        info = HTTP_STATUS_CODES.get(int(code))
        if not info:
            await interaction.response.send_message(f"Kode HTTP `{code}` tidak ada di daftar standar.", ephemeral=True)
            return
        await interaction.response.send_message(embed=make_embed(title=f"HTTP {code} — {info[0]}", description=info[1], color=0x7F5D99, category_label="Athenaa Dev"))

    # ---------------------------------------------------------------------
    # 3. GROUP /fun (16 subcommands)
    # ---------------------------------------------------------------------
    fun_group = app_commands.Group(name="fun", description="Hiburan ringan, polling tombol, truth/dare, ship & pilih acak")

    @fun_group.command(name="choose", description="Pilih secara acak dari beberapa opsi (pisahkan dengan koma)")
    async def fun_choose(interaction: discord.Interaction, opsi: str):
        parts = [p.strip() for p in opsi.split(",") if p.strip()]
        if len(parts) < 2:
            await interaction.response.send_message("Masukkan minimal 2 opsi dipisahkan koma (contoh: `geprek, ramen, nasgor`).", ephemeral=True)
            return
        pick = random.choice(parts)
        await interaction.response.send_message(embed=make_embed(title="Pilihan Athenaa", description=f"Dari {len(parts)} opsi, aku pilih: **{pick}**!", color=0xC4A4DA, category_label="Athenaa Fun"))

    @fun_group.command(name="8ball", description="Tanya bola ajaib Athenaa")
    async def fun_8ball(interaction: discord.Interaction, pertanyaan: str):
        ans = random.choice(_EIGHTBALL_ANSWERS)
        await interaction.response.send_message(embed=make_embed(title="Magic 8-Ball", description=f"**Tanya:** {pertanyaan}\n**Jawab:** {ans}", color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="coinflip", description="Lempar koin (Gambar atau Angka)")
    async def fun_coinflip(interaction: discord.Interaction):
        res = random.choice(["🪙 **Gambar**", "🪙 **Angka**"])
        await interaction.response.send_message(embed=make_embed(title="Lempar Koin", description=f"Hasilnya: {res}", color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="roll", description="Kocok dadu (default 1 dadu 6 sisi)")
    async def fun_roll(interaction: discord.Interaction, sisi: int = 6, jumlah: int = 1):
        s = max(2, min(1000, int(sisi or 6)))
        j = max(1, min(10, int(jumlah or 1)))
        rolls = [random.randint(1, s) for _ in range(j)]
        await interaction.response.send_message(embed=make_embed(title=f"Roll {j}d{s}", description=f"Hasil: `{rolls}` • Total: **{sum(rolls)}**", color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="ship", description="Cek kecocokan lucu antara dua orang")
    async def fun_ship(interaction: discord.Interaction, orang1: str, orang2: str):
        seed = "".join(sorted([orang1.strip().lower(), orang2.strip().lower()]))
        pct = int(hashlib.md5(seed.encode()).hexdigest()[:4], 16) % 101
        filled = int(round(pct / 10))
        bar = "💜" * filled + "🖤" * (10 - filled)
        verdict = "Jodoh banget sih ini!" if pct >= 80 else ("Cocok buat mabar & nongkrong bareng!" if pct >= 50 else "Mending temenan dulu deh wkwk.")
        await interaction.response.send_message(embed=make_embed(title=f"Ship Meter — {orang1} × {orang2}", description=f"{bar} **{pct}%**\n{verdict}", color=0xC4A4DA, category_label="Athenaa Fun"))

    @fun_group.command(name="rate", description="Beri rating 0-100% untuk apa pun")
    async def fun_rate(interaction: discord.Interaction, hal: str):
        pct = random.randint(0, 100)
        await interaction.response.send_message(embed=make_embed(title="Athenaa Rating", description=f"Aku kasih nilai **{pct}/100** untuk **{hal}**!", color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="poll", description="Buat polling cepat pakai tombol (pisahkan opsi dengan koma, maks 5)")
    async def fun_poll(interaction: discord.Interaction, pertanyaan: str, opsi: str):
        parts = [p.strip() for p in opsi.split(",") if p.strip()][:5]
        if len(parts) < 2:
            await interaction.response.send_message("Masukkan minimal 2 opsi dipisahkan koma (contoh: `Kopi, Ramen, Angkringan`).", ephemeral=True)
            return
        view = _QuickPollView(pertanyaan, parts, make_embed)
        await interaction.response.send_message(embed=view._render_embed(), view=view)

    @fun_group.command(name="truth", description="Dapatkan pertanyaan Truth acak")
    async def fun_truth(interaction: discord.Interaction):
        await interaction.response.send_message(embed=make_embed(title="Truth", description=random.choice(_TRUTHS), color=0x9E7EB5, category_label="Athenaa Truth or Dare"))

    @fun_group.command(name="dare", description="Dapatkan tantangan Dare ringan")
    async def fun_dare(interaction: discord.Interaction):
        await interaction.response.send_message(embed=make_embed(title="Dare", description=random.choice(_DARES), color=0xC4A4DA, category_label="Athenaa Truth or Dare"))

    @fun_group.command(name="wouldyourather", description="Dilema seru: pilih A atau B?")
    async def fun_wyr(interaction: discord.Interaction):
        a, b = random.choice(_WYR_PAIRS)
        view = _QuickPollView("Pilih Mana?", [a, b], make_embed)
        await interaction.response.send_message(embed=view._render_embed(), view=view)

    @fun_group.command(name="fact", description="Tampilkan fakta unik acak")
    async def fun_fact(interaction: discord.Interaction):
        await interaction.response.send_message(embed=make_embed(title="Fakta Unik", description=random.choice(_FACTS), color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="quote", description="Tampilkan kutipan inspiratif acak")
    async def fun_quote(interaction: discord.Interaction):
        q, author = random.choice(_QUOTES)
        await interaction.response.send_message(embed=make_embed(title="Kutipan Hari Ini", description=f"> *\"{q}\"*\n— **{author}**", color=0xC4A4DA, category_label="Athenaa Fun"))

    @fun_group.command(name="joke", description="Kirim lelucon ringan")
    async def fun_joke(interaction: discord.Interaction):
        await interaction.response.send_message(embed=make_embed(title="Jokes Athenaa", description=random.choice(_JOKES), color=0x9E7EB5, category_label="Athenaa Fun"))

    @fun_group.command(name="roast", description="Kirim sindiran bercanda ringan ke teman")
    async def fun_roast(interaction: discord.Interaction, target: Optional[discord.Member] = None):
        who = target.mention if target else interaction.user.mention
        await interaction.response.send_message(embed=make_embed(title="Roast Santai", description=f"{who}, {random.choice(_ROASTS)}", color=0xF59E0B, category_label="Athenaa Fun"))

    @fun_group.command(name="compliment", description="Kirim pujian hangat untuk member")
    async def fun_compliment(interaction: discord.Interaction, target: Optional[discord.Member] = None):
        who = target.mention if target else interaction.user.mention
        await interaction.response.send_message(embed=make_embed(title="Apresiasi", description=f"{who}, {random.choice(_COMPLIMENTS)}", color=0x34D399, category_label="Athenaa Fun"))

    @fun_group.command(name="say", description="Kirim pesan rapi dalam bentuk embed")
    async def fun_say(interaction: discord.Interaction, pesan: str):
        await interaction.response.send_message(embed=make_embed(title=f"Pesan dari {interaction.user.display_name}", description=pesan[:1500], color=0x9E7EB5, category_label="Athenaa Say"))

    # ---------------------------------------------------------------------
    # 4. GROUP /games (10 subcommands)
    # ---------------------------------------------------------------------
    games_group = app_commands.Group(name="games", description="Mini-game chat interaktif berhadiah EXP RPG")

    @games_group.command(name="rps", description="Duel Batu-Gunting-Kertas PvP lawan teman server (+20 EXP)")
    async def games_rps(interaction: discord.Interaction, lawan: Optional[discord.Member] = None):
        gid = str(interaction.guild_id or "")
        opp = lawan if (lawan and not lawan.bot and lawan.id != interaction.user.id) else None
        view = _RPSView(interaction.user, opp, gid, leveling_service, make_embed)
        opp_txt = opp.mention if opp else "**Siapa saja di chat (Open Duel!)**"
        await interaction.response.send_message(
            embed=make_embed(
                title="⚔️ Duel Batu Gunting Kertas (PvP)",
                description=f"{interaction.user.mention} menantang {opp_txt}!\nKlik gerakanmu di tombol bawah — pilihan tetap rahasia sampai keduanya memilih.",
                color=0x9E7EB5,
                category_label="Athenaa PvP Games",
            ),
            view=view,
        )

    @games_group.command(name="tictactoe", description="Duel Tic-Tac-Toe 3x3 PvP lawan teman server (+25 EXP)")
    async def games_ttt(interaction: discord.Interaction, lawan: Optional[discord.Member] = None):
        gid = str(interaction.guild_id or "")
        p2 = lawan.id if (lawan and not lawan.bot and lawan.id != interaction.user.id) else None
        view = _TicTacToeView(interaction.user.id, p2, gid, leveling_service, make_embed)
        desc = f"Giliran: <@{interaction.user.id}> (X) vs " + (f"<@{p2}> (O)" if p2 else "**Open Table — siapa saja klik setelah X untuk jadi O!**")
        await interaction.response.send_message(embed=make_embed(title="⚔️ Tic-Tac-Toe 3×3 (PvP)", description=desc, color=0x9E7EB5, category_label="Athenaa PvP Games"), view=view)

    @games_group.command(name="trivia", description="Kuis pilihan ganda pengetahuan umum (+25 EXP)")
    async def games_trivia(interaction: discord.Interaction):
        gid = str(interaction.guild_id or "")
        q, opts, ans_idx = random.choice(_TRIVIA_BANK)
        view = _TriviaView(interaction.user.id, gid, q, opts, ans_idx, leveling_service, make_embed)
        await interaction.response.send_message(embed=make_embed(title="Kuis Trivia (+25 EXP)", description=q, color=0x9E7EB5, category_label="Athenaa Trivia"), view=view)

    @games_group.command(name="blackjack", description="Duel kartu Blackjack 21 PvP lawan teman server (+25 EXP)")
    async def games_bj(interaction: discord.Interaction, lawan: Optional[discord.Member] = None):
        gid = str(interaction.guild_id or "")
        opp = lawan if (lawan and not lawan.bot and lawan.id != interaction.user.id) else None
        view = _BlackjackView(interaction.user, opp, gid, leveling_service, make_embed)
        await interaction.response.send_message(embed=view.render_embed(False), view=view)

    @games_group.command(name="guess", description="Tebak angka rahasia 1-100 dalam 6 percobaan (+20 EXP)")
    async def games_guess(interaction: discord.Interaction):
        secret = random.randint(1, 100)
        await interaction.response.send_message(embed=make_embed(title="Tebak Angka (1–100)", description="Aku sudah memilih angka antara **1 sampai 100**. Ketik angka tebakanmu di chat (maks 6 percobaan, 45 detik)!", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        ch = interaction.channel
        if not ch:
            return
        for attempt in range(1, 7):
            try:
                msg = await bot.wait_for("message", timeout=45.0, check=lambda m: m.channel.id == ch.id and not m.author.bot and m.content.strip().isdigit())
            except asyncio.TimeoutError:
                await ch.send(f"Waktu habis! Angka rahasianya adalah **{secret}**.")
                return
            val = int(msg.content.strip())
            if val == secret:
                try:
                    leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(msg.author.id), username=msg.author.name, display_name=msg.author.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=20)
                except Exception:
                    pass
                await ch.send(f"🎉 Tepat sekali! {msg.author.mention} menebak angka **{secret}** dalam {attempt} percobaan (**+20 EXP**).")
                return
            hint = "terlalu **kecil** ⬆️" if val < secret else "terlalu **besar** ⬇️"
            await ch.send(f"Percobaan {attempt}/6: `{val}` {hint}")
        await ch.send(f"Kesempatan habis! Angka rahasianya adalah **{secret}**.")

    @games_group.command(name="scramble", description="Susun kata acak dalam 20 detik (+20 EXP)")
    async def games_scramble(interaction: discord.Interaction):
        word = random.choice(_SCRAMBLE_WORDS)
        chars = list(word)
        random.shuffle(chars)
        scrambled = "".join(chars)
        await interaction.response.send_message(embed=make_embed(title="Susun Kata Acak (+20 EXP)", description=f"Susun huruf berikut dalam **20 detik**:\n# `{scrambled.upper()}`", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        ch = interaction.channel
        if not ch:
            return
        try:
            msg = await bot.wait_for("message", timeout=20.0, check=lambda m: m.channel.id == ch.id and not m.author.bot and m.content.strip().lower() == word)
            try:
                leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(msg.author.id), username=msg.author.name, display_name=msg.author.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=20)
            except Exception:
                pass
            await ch.send(f"🏆 Benar! {msg.author.mention} berhasil menyusun kata **{word.upper()}** (**+20 EXP**).")
        except asyncio.TimeoutError:
            await ch.send(f"Waktu habis! Kata yang benar adalah **{word.upper()}**.")

    @games_group.command(name="math", description="Tantangan hitung cepat 15 detik (+20 EXP)")
    async def games_math(interaction: discord.Interaction):
        a, b = random.randint(12, 49), random.randint(4, 19)
        op = random.choice(["+", "-", "*"])
        ans = a + b if op == "+" else (a - b if op == "-" else a * b)
        await interaction.response.send_message(embed=make_embed(title="Hitung Cepat (+20 EXP)", description=f"Berapa hasil dari:\n# `{a} {op} {b}`\nJawab dalam **15 detik**!", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        ch = interaction.channel
        if not ch:
            return
        try:
            msg = await bot.wait_for("message", timeout=15.0, check=lambda m: m.channel.id == ch.id and not m.author.bot and m.content.strip() == str(ans))
            try:
                leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(msg.author.id), username=msg.author.name, display_name=msg.author.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=20)
            except Exception:
                pass
            await ch.send(f"⚡ Cepat banget! {msg.author.mention} menjawab benar: **{ans}** (**+20 EXP**).")
        except asyncio.TimeoutError:
            await ch.send(f"Waktu habis! Jawaban yang benar adalah **{ans}**.")

    @games_group.command(name="hangman", description="Tebak kata rahasia huruf demi huruf (+25 EXP)")
    async def games_hangman(interaction: discord.Interaction):
        word = random.choice(_SCRAMBLE_WORDS)
        guessed: set = set()
        lives = 6
        def _fmt() -> str:
            return " ".join(c.upper() if c in guessed else "＿" for c in word)
        await interaction.response.send_message(embed=make_embed(title="Hangman", description=f"Kata: `{_fmt()}`\nNyawa: **{lives}** • Ketik 1 huruf atau langsung tebak katanya!", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        ch = interaction.channel
        if not ch:
            return
        while lives > 0:
            try:
                msg = await bot.wait_for("message", timeout=35.0, check=lambda m: m.channel.id == ch.id and not m.author.bot and m.content.strip().isalpha())
            except asyncio.TimeoutError:
                await ch.send(f"Waktu habis! Katanya adalah **{word.upper()}**.")
                return
            g = msg.content.strip().lower()
            if g == word or all(c in guessed for c in word):
                try:
                    leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(msg.author.id), username=msg.author.name, display_name=msg.author.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=25)
                except Exception:
                    pass
                await ch.send(f"🎉 Menang! Katanya adalah **{word.upper()}** (**+25 EXP**).")
                return
            if len(g) == 1:
                if g in word:
                    guessed.add(g)
                    if all(c in guessed for c in word):
                        try:
                            leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(msg.author.id), username=msg.author.name, display_name=msg.author.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=25)
                        except Exception:
                            pass
                        await ch.send(f"🎉 Menang! Katanya adalah **{word.upper()}** (**+25 EXP**).")
                        return
                    await ch.send(f"Ada! `{_fmt()}` • Nyawa: **{lives}**")
                else:
                    lives -= 1
                    await ch.send(f"Tidak ada huruf `{g.upper()}`! `{_fmt()}` • Sisa nyawa: **{lives}**")
            else:
                lives -= 1
                await ch.send(f"Bukan `{g.upper()}`! Sisa nyawa: **{lives}**")
        await ch.send(f"Game over! Katanya adalah **{word.upper()}**.")

    @games_group.command(name="typing", description="Tes kecepatan mengetik (WPM) di chat (+20 EXP)")
    async def games_typing(interaction: discord.Interaction):
        sentence = random.choice(_TYPING_SENTENCES)
        t0 = time.monotonic()
        await interaction.response.send_message(embed=make_embed(title="Tes Kecepatan Ketik (WPM)", description=f"Ketik kalimat berikut secepat mungkin:\n```\n{sentence}\n```", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        ch = interaction.channel
        if not ch:
            return
        try:
            msg = await bot.wait_for("message", timeout=40.0, check=lambda m: m.channel.id == ch.id and not m.author.bot and len((m.content or "").strip()) >= max(8, len(sentence) // 2))
            elapsed = max(0.5, time.monotonic() - t0)
            typed = (msg.content or "").strip().lower()
            wpm = int(round((len(typed.split()) / elapsed) * 60))
            exact = typed == sentence.lower()
            if exact:
                try:
                    leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(interaction.user.id), username=interaction.user.name, display_name=interaction.user.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=20)
                except Exception:
                    pass
            await ch.send(f"⌨️ {msg.author.mention} selesai dalam **{elapsed:.1f} detik** — **{wpm} WPM** • Akurasi: **{'100% (+20 EXP)' if exact else 'Ada typo'}**")
        except asyncio.TimeoutError:
            await ch.send("Waktu habis untuk tes mengetik!")

    @games_group.command(name="memory", description="Hafalkan urutan 5 emoji selama 4 detik lalu tulis ulang (+20 EXP)")
    async def games_memory(interaction: discord.Interaction):
        pool = ["🍎", "🎵", "⚡", "🌙", "🔥", "💜", "🎧", "⭐"]
        seq = random.sample(pool, 5)
        seq_str = " ".join(seq)
        await interaction.response.send_message(embed=make_embed(title="Tes Memori — Hafalkan!", description=f"# {seq_str}\n*(Pesan akan disembunyikan dalam 4 detik...)*", color=0xC4A4DA, category_label="Athenaa Mini-Games"))
        await asyncio.sleep(4.0)
        try:
            await interaction.edit_original_response(embed=make_embed(title="Tes Memori — Tulis Ulang!", description="Ketik ulang 5 emoji tadi secara berurutan di chat dalam **20 detik**!", color=0x9E7EB5, category_label="Athenaa Mini-Games"))
        except Exception:
            pass
        ch = interaction.channel
        if not ch:
            return
        try:
            msg = await bot.wait_for("message", timeout=20.0, check=lambda m: m.channel.id == ch.id and not m.author.bot)
            cleaned = re.sub(r"\s+", "", msg.content or "")
            if cleaned == "".join(seq):
                try:
                    leveling_service.process_voice_activity(guild_id=str(interaction.guild_id or ""), user_id=str(interaction.user.id), username=interaction.user.name, display_name=interaction.user.display_name, activity_type="minigame_win", cooldown_seconds=0, exp_gain=20)
                except Exception:
                    pass
                await ch.send(f"🧠 Ingatan tajam! {msg.author.mention} menjawab benar: {seq_str} (**+20 EXP**).")
            else:
                await ch.send(f"Belum tepat! Urutan yang benar: {seq_str}")
        except asyncio.TimeoutError:
            await ch.send(f"Waktu habis! Urutan yang benar: {seq_str}")

    # ---------------------------------------------------------------------
    # 5. GROUP /social (25/25) & GROUP /emote (13) — didelegasikan ke social_commands.py
    # ---------------------------------------------------------------------
    register_social_and_emote_commands(bot, db_manager, make_embed)

    # ---------------------------------------------------------------------
    # 6. GROUP /info (8 subcommands)
    # ---------------------------------------------------------------------
    info_group = app_commands.Group(name="info", description="Pencarian cepat Wikipedia, kamus, translate, GitHub, npm, PyPI, anime & kripto")

    @info_group.command(name="wiki", description="Cari ringkasan artikel Wikipedia (ID/EN)")
    async def info_wiki(interaction: discord.Interaction, topik: str):
        await interaction.response.defer()
        q = urllib.parse.quote(topik.strip().replace(" ", "_"))
        data = None
        for lang in ("id", "en"):
            try:
                data = await asyncio.to_thread(_http_get_json, f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{q}", 8.0)
                if data and data.get("extract"):
                    break
            except Exception:
                continue
        if not data or not data.get("extract"):
            await interaction.followup.send(f"Artikel Wikipedia untuk **{topik}** tidak ditemukan.")
            return
        page_url = ((data.get("content_urls") or {}).get("desktop") or {}).get("page", "")
        emb = make_embed(
            title=data.get("title", topik),
            description=str(data.get("extract", ""))[:900] + (f"\n\n[Baca Selengkapnya]({page_url})" if page_url else ""),
            color=0x9E7EB5,
            category_label="Athenaa Wikipedia",
            thumbnail_url=(data.get("thumbnail") or {}).get("source"),
        )
        await interaction.followup.send(embed=emb)

    @info_group.command(name="define", description="Cari definisi kata bahasa Inggris dari Dictionary API")
    async def info_define(interaction: discord.Interaction, word: str):
        await interaction.response.defer()
        try:
            data = await asyncio.to_thread(_http_get_json, f"https://api.dictionaryapi.dev/api/v2/entries/en/{urllib.parse.quote(word.strip())}", 8.0)
            entry = data[0]
            meaning = entry["meanings"][0]
            defn = meaning["definitions"][0]["definition"]
            pos = meaning.get("partOfSpeech", "")
            emb = make_embed(title=f"Definisi: {entry.get('word', word)}", description=f"*({pos})* {defn}", color=0x9E7EB5, category_label="Athenaa Dictionary")
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Definisi untuk kata `{word}` tidak ditemukan.")

    @info_group.command(name="translate", description="Terjemahkan teks ke bahasa tujuan (id, en, ja, ko, es, fr, de)")
    async def info_translate(interaction: discord.Interaction, target_lang: str, text: str):
        await interaction.response.defer()
        tl = re.sub(r"[^a-zA-Z-]", "", target_lang.strip().lower()) or "id"
        try:
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={tl}&dt=t&q={urllib.parse.quote(text.strip()[:800])}"
            data = await asyncio.to_thread(_http_get_json, url, 8.0)
            translated = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
            emb = make_embed(title=f"Terjemahan → {tl.upper()}", description=translated[:1500], color=0x9E7EB5, category_label="Athenaa Translate")
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send("Layanan terjemahan sedang sibuk, coba lagi sebentar.")

    @info_group.command(name="github", description="Cek info profil pengguna atau repo GitHub (contoh: torvalds atau python/cpython)")
    async def info_github(interaction: discord.Interaction, target: str):
        await interaction.response.defer()
        t = target.strip().strip("/")
        try:
            if "/" in t:
                d = await asyncio.to_thread(_http_get_json, f"https://api.github.com/repos/{t}", 8.0)
                emb = make_embed(
                    title=d.get("full_name", t),
                    description=f"{d.get('description') or 'Tanpa deskripsi'}\n\n⭐ **{d.get('stargazers_count', 0):,}** • 🍴 **{d.get('forks_count', 0):,}** • Bahasa: `{d.get('language') or '-'}`\n[Buka Repository]({d.get('html_url', '')})",
                    color=0x9E7EB5,
                    category_label="Athenaa GitHub",
                )
            else:
                d = await asyncio.to_thread(_http_get_json, f"https://api.github.com/users/{urllib.parse.quote(t)}", 8.0)
                emb = make_embed(
                    title=f"{d.get('name') or d.get('login', t)} (@{d.get('login', t)})",
                    description=f"{d.get('bio') or 'Tanpa bio'}\n\nRepo Publik: **{d.get('public_repos', 0)}** • Followers: **{d.get('followers', 0):,}**\n[Buka Profil]({d.get('html_url', '')})",
                    color=0x9E7EB5,
                    category_label="Athenaa GitHub",
                    thumbnail_url=d.get("avatar_url"),
                )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Target GitHub `{t}` tidak ditemukan.")

    @info_group.command(name="npm", description="Cek versi terbaru & deskripsi paket npm")
    async def info_npm(interaction: discord.Interaction, package: str):
        await interaction.response.defer()
        try:
            d = await asyncio.to_thread(_http_get_json, f"https://registry.npmjs.org/{urllib.parse.quote(package.strip())}/latest", 8.0)
            emb = make_embed(
                title=f"npm — {d.get('name', package)} v{d.get('version', '?')}",
                description=f"{d.get('description') or 'Tanpa deskripsi'}\n\n`npm install {d.get('name', package)}`",
                color=0x9E7EB5,
                category_label="Athenaa npm",
            )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Paket npm `{package}` tidak ditemukan.")

    @info_group.command(name="pypi", description="Cek versi terbaru & info paket Python di PyPI")
    async def info_pypi(interaction: discord.Interaction, package: str):
        await interaction.response.defer()
        try:
            d = await asyncio.to_thread(_http_get_json, f"https://pypi.org/pypi/{urllib.parse.quote(package.strip())}/json", 8.0)
            inf = d.get("info") or {}
            emb = make_embed(
                title=f"PyPI — {inf.get('name', package)} v{inf.get('version', '?')}",
                description=f"{inf.get('summary') or 'Tanpa deskripsi'}\n\n`pip install {inf.get('name', package)}`",
                color=0x9E7EB5,
                category_label="Athenaa PyPI",
            )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Paket PyPI `{package}` tidak ditemukan.")

    @info_group.command(name="anime", description="Cari info, skor MAL & sinopsis anime via Jikan API")
    async def info_anime(interaction: discord.Interaction, judul: str):
        await interaction.response.defer()
        try:
            d = await asyncio.to_thread(_http_get_json, f"https://api.jikan.moe/v4/anime?q={urllib.parse.quote(judul.strip())}&limit=1", 8.0)
            a = (d.get("data") or [None])[0]
            if not a:
                await interaction.followup.send(f"Anime `{judul}` tidak ditemukan.")
                return
            img = (((a.get("images") or {}).get("jpg") or {}).get("image_url"))
            emb = make_embed(
                title=a.get("title", judul),
                description=f"⭐ **{a.get('score') or 'N/A'}** • Episode: **{a.get('episodes') or '?'}** • Status: `{a.get('status') or '-'}`\n\n{str(a.get('synopsis') or '')[:550]}...",
                color=0xC4A4DA,
                category_label="Athenaa Anime (MAL)",
                thumbnail_url=img,
            )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Gagal mencari anime `{judul}` saat ini.")

    @info_group.command(name="crypto", description="Cek harga live kripto (bitcoin, ethereum, solana, dogecoin, dll.)")
    async def info_crypto(interaction: discord.Interaction, coin: str):
        await interaction.response.defer()
        alias = {"btc": "bitcoin", "eth": "ethereum", "sol": "solana", "doge": "dogecoin", "bnb": "binancecoin", "ton": "the-open-network"}
        cid = alias.get(coin.strip().lower(), coin.strip().lower())
        try:
            d = await asyncio.to_thread(_http_get_json, f"https://api.coingecko.com/api/v3/simple/price?ids={urllib.parse.quote(cid)}&vs_currencies=usd,idr&include_24hr_change=true", 8.0)
            row = d.get(cid)
            if not row:
                await interaction.followup.send(f"Koin `{coin}` tidak ditemukan di CoinGecko.")
                return
            usd = row.get("usd", 0)
            idr = row.get("idr", 0)
            chg = row.get("usd_24h_change", 0) or 0
            emb = make_embed(
                title=f"Harga Kripto — {cid.title()}",
                description=f"**USD:** `${usd:,.2f}`\n**IDR:** `Rp {idr:,.0f}`\n**Perubahan 24j:** `{chg:+.2f}%`",
                color=0x34D399 if chg >= 0 else 0xEF4444,
                category_label="Athenaa Crypto",
            )
            await interaction.followup.send(embed=emb)
        except Exception:
            await interaction.followup.send(f"Gagal mengambil harga kripto untuk `{coin}` saat ini.")

    # Register remaining 5 groups to bot.tree cleanly (/social & /emote registered above)
    for grp in (util_group, dev_group, fun_group, games_group, info_group):
        bot.tree.add_command(grp)
