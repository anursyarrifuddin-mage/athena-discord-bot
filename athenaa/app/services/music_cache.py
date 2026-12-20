"""
Modul Cache LRU, Katalog Radio Terverifikasi, Detektor Genre, & Model TrackCandidate (Athenaa v1.5.1).
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


class LRUCache:
    """Thread-safe LRU cache with TTL support."""

    def __init__(self, max_size: int = 500, ttl_seconds: int = 3600):
        self.max_size = max_size
        self.ttl = ttl_seconds
        self._cache: OrderedDict[str, Tuple[Any, float]] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                return None
            value, timestamp = self._cache[key]
            if time.time() - timestamp > self.ttl:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            elif len(self._cache) >= self.max_size:
                self._cache.popitem(last=False)
            self._cache[key] = (value, time.time())

    def pop(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._cache:
                value, _ = self._cache.pop(key)
                return value
            return default

    def clear_expired(self) -> int:
        with self._lock:
            now = time.time()
            expired = [k for k, (_, ts) in self._cache.items() if now - ts > self.ttl]
            for k in expired:
                del self._cache[k]
            return len(expired)

    def __contains__(self, key: str) -> bool:
        with self._lock:
            if key not in self._cache:
                return False
            _, timestamp = self._cache[key]
            if time.time() - timestamp > self.ttl:
                del self._cache[key]
                return False
            return True

    def __len__(self) -> int:
        with self._lock:
            self.clear_expired()
            return len(self._cache)

    def __getitem__(self, key: str) -> Any:
        value = self.get(key)
        if value is None:
            raise KeyError(key)
        return value

    def __setitem__(self, key: str, value: Any) -> None:
        self.set(key, value)


SPOTIFY_URL_RE = re.compile(
    r"^https?://open\.spotify\.com/(?:intl-[a-z0-9-]+/)?(track|album|playlist)/([A-Za-z0-9]+)",
    re.IGNORECASE,
)
YOUTUBE_URL_RE = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|playlist\?(?:[^#\s]*&)?list=|live/|shorts/)|youtu\.be/)([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)

NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0400-\u04ff\u0e00-\u0e7f]"
)

# Rentang durasi lagu satuan (35 detik s/d 540 detik = 9 menit)
MIN_SINGLE_DURATION_SEC = 35
MAX_SINGLE_DURATION_SEC = 540
MIN_VIRAL_VIEWS_THRESHOLD = 25_000

VERIFIED_RADIO_STATIONS: List[Dict[str, str]] = [
    {
        "id": "prambors",
        "name": "Prambors FM 102.2 Jakarta",
        "artist": "Live Radio Stream · Top 40 Indonesia",
        "genre": "Top 40 / Pop Indonesia & Internasional",
        "stream_url": "https://s7.alhastream.com/radio/8030/radio",
    },
    {
        "id": "hardrockfm",
        "name": "Hard Rock FM 87.6 Jakarta",
        "artist": "Live Radio Stream · Pop & Rock",
        "genre": "Lifestyle / Rock / Pop Hits",
        "stream_url": "https://n09.radiojar.com/7csmg90fuqruv",
    },
    {
        "id": "genfm",
        "name": "Gen FM 98.7 Jakarta",
        "artist": "Live Radio Stream · Musik Hits Indonesia",
        "genre": "Musik Hits Terbaik Indonesia",
        "stream_url": "https://n07.radiojar.com/4ywdgup3bnzuv",
    },
    {
        "id": "lofigirl",
        "name": "Lofi Hip Hop Beats 24/7 Stream",
        "artist": "StreamAfrica · Chill & Focus",
        "genre": "Chill / Study Beats",
        "stream_url": "https://play.streamafrica.net/lofiradio",
    },
]


def get_verified_radios() -> List[Dict[str, str]]:
    """Mengembalikan daftar stasiun radio internet terverifikasi."""
    return list(VERIFIED_RADIO_STATIONS)


# Katalog Lagu Satuan Populer YouTube Music & Spotify (Fallback & Referensi Cepat)
CURATED_YOUTUBE_SPOTIFY_CATALOG: List[Dict[str, Any]] = [
    {"title": "Ain't in LA", "artist": "Adela", "album": "Single", "duration_sec": 192, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "global_viral"},
    {"title": "Cincin", "artist": "Hindia", "album": "Lagipula Hidup Akan Berakhir", "duration_sec": 266, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Evaluasi", "artist": "Hindia", "album": "Menari Dengan Bayangan", "duration_sec": 194, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Secukupnya", "artist": "Hindia", "album": "Menari Dengan Bayangan", "duration_sec": 205, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Rumah Ke Rumah", "artist": "Hindia", "album": "Menari Dengan Bayangan", "duration_sec": 277, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Kita Ke Sana", "artist": "Hindia", "album": "Lagipula Hidup Akan Berakhir", "duration_sec": 248, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Untungnya, Hidup Harus Tetap Berjalan", "artist": "Bernadya", "album": "Sialnya, Hidup Harus Tetap Berjalan", "duration_sec": 184, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Satu Bulan", "artist": "Bernadya", "album": "Terlintas", "duration_sec": 200, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Kata Mereka Ini Berlebihan", "artist": "Bernadya", "album": "Sialnya, Hidup Harus Tetap Berjalan", "duration_sec": 191, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Sial", "artist": "Mahalini", "album": "Fabula", "duration_sec": 243, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Mati-Matian", "artist": "Mahalini", "album": "Single", "duration_sec": 244, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Bawa Dia Kembali", "artist": "Mahalini", "album": "Fabula", "duration_sec": 228, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Monokrom", "artist": "Tulus", "album": "Monokrom", "duration_sec": 214, "source_type": "spotify_matched", "source_url": "https://www.youtube.com/watch?v=QqJ-Vp8mvbk", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Hati-Hati di Jalan", "artist": "Tulus", "album": "Manusia", "duration_sec": 242, "source_type": "spotify_matched", "source_url": "https://www.youtube.com/watch?v=_N6vSc_mT6I", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Lantas", "artist": "Juicy Luicy", "album": "Sentimental", "duration_sec": 234, "source_type": "spotify_matched", "source_url": "https://www.youtube.com/watch?v=ba-XAIskH_g", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Sialan", "artist": "Adrian Khalif, Juicy Luicy", "album": "Nonfiksi", "duration_sec": 241, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Tampar", "artist": "Juicy Luicy", "album": "Nonfiksi", "duration_sec": 218, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Gala Bunga Matahari", "artist": "Sal Priadi", "album": "MARKERS AND SUCH PENS FLASHDISKS", "duration_sec": 209, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Bertaut", "artist": "Nadin Amizah", "album": "Selamat Ulang Tahun", "duration_sec": 316, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Sorai", "artist": "Nadin Amizah", "album": "Sorai", "duration_sec": 278, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Serana", "artist": "for Revenge", "album": "Perayaan Patah Hati", "duration_sec": 245, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/ba-XAIskH_g/hqdefault.jpg", "genre": "rock_alt"},
    {"title": "Jakarta Hari Ini", "artist": "for Revenge, Stereo Wall", "album": "Perayaan Patah Hati", "duration_sec": 225, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/pBZs_Py-1_0/hqdefault.jpg", "genre": "rock_alt"},
    {"title": "Nina", "artist": ".Feast", "album": "Membangun & Menghancurkan", "duration_sec": 262, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "indie_indo"},
    {"title": "Penjaga Hati", "artist": "Nadhif Basalamah", "album": "Nadhif", "duration_sec": 260, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Komang", "artist": "Raim Laode", "album": "Komang", "duration_sec": 222, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/_N6vSc_mT6I/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Dan", "artist": "Sheila On 7", "album": "Sheila On 7", "duration_sec": 286, "source_type": "spotify_matched", "source_url": "https://www.youtube.com/watch?v=pBZs_Py-1_0", "thumbnail_url": "https://i.ytimg.com/vi/pBZs_Py-1_0/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Hujan", "artist": "Utopia", "album": "Kekal", "duration_sec": 258, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/pBZs_Py-1_0/hqdefault.jpg", "genre": "pop_indo"},
    {"title": "Die With A Smile", "artist": "Lady Gaga, Bruno Mars", "album": "Single", "duration_sec": 251, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "rnb_hiphop"},
    {"title": "luther", "artist": "Kendrick Lamar, SZA", "album": "GNX", "duration_sec": 177, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "rnb_hiphop"},
    {"title": "we can't be friends (wait for your love)", "artist": "Ariana Grande", "album": "eternal sunshine", "duration_sec": 228, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "rnb_hiphop"},
    {"title": "BIRDS OF A FEATHER", "artist": "Billie Eilish", "album": "HIT ME HARD AND SOFT", "duration_sec": 210, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "rnb_hiphop"},
    {"title": "Blinding Lights", "artist": "The Weeknd", "album": "After Hours", "duration_sec": 200, "source_type": "spotify_matched", "source_url": "", "thumbnail_url": "https://i.ytimg.com/vi/QqJ-Vp8mvbk/hqdefault.jpg", "genre": "rnb_hiphop"},
]


def detect_track_genre(title: str, artist: str) -> str:
    combined = f"{title or ''} {artist or ''}".strip().lower()
    if re.search(r"\b(lofi|lo-fi|chillhop|study\s*beats|streamafrica)\b", combined):
        return "lofi_chill"
    if NON_LATIN_SCRIPT_RE.search(combined):
        return "asian_viral"
    return "global_viral"


@dataclass
class TrackCandidate:
    title: str
    artist: str
    album: str
    duration_sec: int
    source_type: str  # spotify_matched | youtube | radio
    source_url: str
    stream_url: str
    thumbnail_url: str
    notice: str = ""
    views: int = 0
    quality_score: int = 0
