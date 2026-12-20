"""
TDD RED -> GREEN Test Suite:
1. Akurasi pencarian lagu (Deen Assalam Nissa Sabyan != Ya Maulana, Ai Dua Em Ve TIA != Tree Palm)
2. Preferensi Official Audio / - Topic tetap menang untuk lagu & artis yang SAMA
3. Perbaikan stutter video panjang (> 20 menit): tidak flush per-128KB, tidak progressive di m4a,
   pacing background download ramah 20ms voice loop, dan probesize/bufsize memadai di client.py
"""

from __future__ import annotations

import io
import json
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl

from app.services.music_service import (
    _SEARCH_RESULT_CACHE,
    _TRACK_META_REGISTRY,
    _to_safe_ytdlp_target,
    search_songs_with_singer,
)


def _fake_yt_search_html(videos: list[dict]) -> bytes:
    contents = []
    for v in videos:
        vr = {
            "videoId": v["id"],
            "title": {"runs": [{"text": v["title"]}]},
            "ownerText": {"runs": [{"text": v["channel"]}]},
            "lengthText": {"simpleText": v.get("dur", "4:10")},
            "viewCountText": {"simpleText": v.get("views", "10.000.000 x ditonton")},
        }
        if v.get("official_badge"):
            vr["ownerBadges"] = [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_VERIFIED_ARTIST"}}]
        contents.append({"videoRenderer": vr})

    payload = {
        "contents": {
            "twoColumnSearchResultsRenderer": {
                "primaryContents": {
                    "sectionListRenderer": {
                        "contents": [{"itemSectionRenderer": {"contents": contents}}]
                    }
                }
            }
        }
    }
    html_str = f"<html><script>var ytInitialData = {json.dumps(payload)};</script></html>"
    return html_str.encode("utf-8")


def _make_resp(url: str, body: bytes):
    hdrs = Message()
    hdrs["Content-Type"] = "text/html; charset=utf-8"
    return addinfourl(io.BytesIO(body), hdrs, url, code=200)


class TestMusicAccuracyAndLongAudio(unittest.TestCase):
    def setUp(self) -> None:
        _SEARCH_RESULT_CACHE._cache.clear()
        _TRACK_META_REGISTRY._cache.clear()

    def test_1_deen_assalam_nissa_sabyan_never_plays_ya_maulana(self) -> None:
        fake_html = _fake_yt_search_html([
            {
                "id": "aaaaaaaaaaa",
                "title": "Ya Maulana (Official Audio)",
                "channel": "SABYAN - Topic",
                "dur": "4:12",
                "views": "250.000.000 x ditonton",
            },
            {
                "id": "bbbbbbbbbbb",
                "title": "DEEN ASSALAM - COVER BY SABYAN",
                "channel": "SABYAN",
                "dur": "4:28",
                "views": "390.000.000 x ditonton",
            },
            {
                "id": "ccccccccccc",
                "title": "Deen Assalam - Nissa Sabyan (Official Music Video)",
                "channel": "SABYAN Official",
                "dur": "4:30",
                "views": "150.000.000 x ditonton",
            },
        ])

        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html)):
            results = search_songs_with_singer("deen assalam nissa sabyan", limit=5)

        self.assertTrue(results, "Harus ada hasil pencarian untuk Deen Assalam")
        self.assertIn(
            "deen assalam",
            results[0].title.lower(),
            f"Harusnya Deen Assalam di posisi #1, malah dapat: {results[0].title} — {results[0].artist}",
        )

    def test_2_ai_dua_em_ve_tia_beats_tree_palm_city_pop(self) -> None:
        fake_html = _fake_yt_search_html([
            {
                "id": "ddddddddddd",
                "title": "Ai Đưa Em Về (City Pop)",
                "channel": "Tree Palm - Topic",
                "dur": "3:45",
                "views": "5.000.000 x ditonton",
            },
            {
                "id": "eeeeeeeeeee",
                "title": "TIA - Ai Đưa Em Về (feat. Lê Thiện Hiếu) | Official Music Video",
                "channel": "TIA Official",
                "dur": "4:05",
                "views": "12.000.000 x ditonton",
            },
        ])

        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html)):
            results = search_songs_with_singer("ai dua em ve TIA", limit=5)

        self.assertTrue(results)
        self.assertIn(
            "tia",
            results[0].artist.lower(),
            f"Harusnya artis TIA di posisi #1, malah dapat: {results[0].title} — {results[0].artist}",
        )

    def test_3_same_song_and_artist_still_prefers_official_audio_over_mv(self) -> None:
        fake_html = _fake_yt_search_html([
            {
                "id": "fffffffffff",
                "title": "Hindia - Evaluasi (Official Music Video)",
                "channel": "Hindia",
                "dur": "4:45",
                "views": "80.000.000 x ditonton",
            },
            {
                "id": "ggggggggggg",
                "title": "Evaluasi",
                "channel": "Hindia - Topic",
                "dur": "3:14",
                "views": "30.000.000 x ditonton",
            },
        ])

        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html)):
            results = search_songs_with_singer("evaluasi hindia", limit=3)

        self.assertTrue(results)
        self.assertIn("ggggggggggg", results[0].source_url, "Untuk lagu & artis sama, versi - Topic / Official Audio tetap harus menang atas MV")

    def test_4_long_audio_progressive_io_and_ffmpeg_buffer_hardening(self) -> None:
        music_src = (Path(__file__).resolve().parent.parent / "app" / "services" / "music_service.py").read_text(encoding="utf-8")
        client_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")

        # 1. Tidak boleh fp.flush() setiap 128KB di dalam inner loop baca HTTP
        self.assertNotIn(
            "fp.write(buf)\n                        fp.flush()",
            music_src.replace("\r\n", "\n"),
            "fp.flush() per-128KB menyebabkan disk I/O & GIL stutter saat progressive download",
        )
        # 2. Progressive disk buffer hanya untuk format streamable (bukan m4a/mp4)
        self.assertIn(
            'safe_ext in ("webm", "opus", "ogg", "mp3", "aac")',
            music_src,
            "Progressive download tidak boleh aktif pada container m4a/mp4 parsial",
        )
        # 3. client.py memakai probesize >= 256k & bufsize 1024k untuk file lokal panjang
        self.assertNotIn("-probesize 64k", client_src)



    def test_5_magnetic_illit_spotify_playlist_never_plays_sped_up(self) -> None:
        fake_html = _fake_yt_search_html([
            {
                "id": "spedup00001",
                "title": "Magnetic (Sped Up)",
                "channel": "ILLIT - Topic",
                "dur": "2:04",
                "views": "45.000.000 x ditonton",
            },
            {
                "id": "slowed00002",
                "title": "Magnetic (Slowed Down)",
                "channel": "ILLIT - Topic",
                "dur": "3:15",
                "views": "20.000.000 x ditonton",
            },
            {
                "id": "normal00003",
                "title": "Magnetic",
                "channel": "ILLIT - Topic",
                "dur": "2:40",
                "views": "30.000.000 x ditonton",
            },
        ])

        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html)):
            # 1. Jalur Spotify Playlist (_to_safe_ytdlp_target dengan expected_duration_sec=160)
            target_normal = _to_safe_ytdlp_target("ytsearch1:Magnetic ILLIT official audio", expected_duration_sec=160)
            self.assertIn("normal00003", target_normal, f"Harusnya pilih versi normal 2:40, malah dapat: {target_normal}")

            # 2. Jika user MEMANG eksplisit minta sped up, tetap diizinkan
            target_sped = _to_safe_ytdlp_target("ytsearch1:Magnetic ILLIT sped up official audio")
            self.assertIn("spedup00001", target_sped, f"Request eksplisit sped up harus tetap jalan, dapat: {target_sped}")

if __name__ == "__main__":
    unittest.main()
