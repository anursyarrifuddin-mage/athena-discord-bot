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


    def test_6_psycho_red_velvet_typo_never_plays_short_speedup_superbass(self) -> None:
        # Skenario A: Klip 01:01 Speed Up + Superbass bersaing dengan versi Topic 03:30 dan MV 03:35
        fake_html_full = _fake_yt_search_html([
            {
                "id": "sbclip00001",
                "title": "Red Velvet (레드벨벳) - Psycho | Speed Up + Superbass",
                "channel": "Superbass TikTok",
                "dur": "1:01",
                "views": "85.000.000 x ditonton",
            },
            {
                "id": "sbclip00002",
                "title": "Red Velvet (레드벨벳) - Psycho",
                "channel": "Full Bass Remix Channel",
                "dur": "1:01",
                "views": "60.000.000 x ditonton",
            },
            {
                "id": "psychomv003",
                "title": "Red Velvet 레드벨벳 'Psycho' MV",
                "channel": "SMTOWN",
                "dur": "3:35",
                "views": "410.000.000 x ditonton",
                "official_badge": True,
            },
            {
                "id": "psychotop04",
                "title": "Psycho",
                "channel": "Red Velvet - Topic",
                "dur": "3:30",
                "views": "120.000.000 x ditonton",
            },
        ])

        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html_full)):
            res_a = search_songs_with_singer("psychoo redvelved", limit=5)

        self.assertTrue(res_a)
        self.assertIn("psychotop04", res_a[0].source_url, f"Harusnya pilih Red Velvet - Topic 3:30, malah dapat: {res_a[0]}")
        self.assertGreaterEqual(res_a[0].duration_sec, 180)

        # Skenario B: Hanya ada klip 01:01 vs Official MV 03:35 -> MV resmi tetap harus menang atas klip 01:01
        _SEARCH_RESULT_CACHE._cache.clear()
        fake_html_mv_only = _fake_yt_search_html([
            {
                "id": "sbclip00009",
                "title": "Red Velvet (레드벨벳) - Psycho (Audio)",
                "channel": "Random Fan Edit",
                "dur": "1:01",
                "views": "90.000.000 x ditonton",
            },
            {
                "id": "psychomv003",
                "title": "Red Velvet 레드벨벳 'Psycho' MV",
                "channel": "SMTOWN",
                "dur": "3:35",
                "views": "410.000.000 x ditonton",
                "official_badge": True,
            },
        ])
        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_html_mv_only)):
            res_b = search_songs_with_singer("psychoo redvelved", limit=5)

        self.assertTrue(res_b)
        self.assertIn("psychomv003", res_b[0].source_url, f"MV resmi 3:35 harus menang atas klip 1:01, malah dapat: {res_b[0]}")

    def test_7_client_consistently_announces_track_changes_on_voice_start(self) -> None:
        client_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        self.assertIn("self._last_announced_track_id: Dict[str, str] = {}", client_src)
        self.assertIn(
            "if self._last_announced_track_id.get(guild_id) != track.item_id:",
            client_src,
        )
        self.assertIn('logger.warning("Gagal mengirim pengumuman lagu berikutnya', client_src)


    def test_8_official_priority_mv_request_and_clean_lyrics_fallback(self) -> None:
        # 1. Poker Face: Official Music Video Lady Gaga harus mengalahkan Fan Lyrics reuploader
        _SEARCH_RESULT_CACHE._cache.clear()
        fake_poker_mv_vs_fan = _fake_yt_search_html([
            {
                "id": "fanlyr00001",
                "title": "Lady Gaga - Poker Face (Lyrics)",
                "channel": "7clouds",
                "dur": "3:58",
                "views": "250.000.000 x ditonton",
            },
            {
                "id": "gagaoffvid2",
                "title": "Lady Gaga - Poker Face (Official Music Video)",
                "channel": "Lady Gaga",
                "dur": "3:36",
                "views": "1,3 M x ditonton",
                "official_badge": True,
            },
        ])
        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_poker_mv_vs_fan)):
            res_pf = search_songs_with_singer("poker face", limit=5)
        self.assertTrue(res_pf)
        self.assertIn("gagaoffvid2", res_pf[0].source_url, f"Official Video harus menang atas fan lyrics, dapat: {res_pf[0]}")

        # 2. Into You Ariana Grande (normal): Official Video (04:15) harus menang atas Official Lyric Video (04:03) bila Topic tidak ada
        _SEARCH_RESULT_CACHE._cache.clear()
        fake_into_you = _fake_yt_search_html([
            {
                "id": "intolyric01",
                "title": "Ariana Grande - Into You (Official Lyric Video)",
                "channel": "Ariana Grande",
                "dur": "4:03",
                "views": "120.000.000 x ditonton",
                "official_badge": True,
            },
            {
                "id": "intooffvid2",
                "title": "Ariana Grande - Into You (Official Video)",
                "channel": "Ariana Grande",
                "dur": "4:15",
                "views": "1,2 M x ditonton",
                "official_badge": True,
            },
        ])
        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_into_you)):
            res_iy = search_songs_with_singer("ariana grande into you", limit=5)
        self.assertTrue(res_iy)
        self.assertIn("intooffvid2", res_iy[0].source_url, f"Official Video 4:15 harus menang atas Lyric Video 4:03, dapat: {res_iy[0]}")

        # 3. Eksplisit minta MV: "into you ariana grande MV" harus menang atas - Topic maupun Lyric Video
        _SEARCH_RESULT_CACHE._cache.clear()
        fake_into_you_mv = _fake_yt_search_html([
            {
                "id": "intotopic00",
                "title": "Into You",
                "channel": "Ariana Grande - Topic",
                "dur": "4:04",
                "views": "80.000.000 x ditonton",
            },
            {
                "id": "intolyric01",
                "title": "Ariana Grande - Into You (Official Lyric Video)",
                "channel": "Ariana Grande",
                "dur": "4:03",
                "views": "120.000.000 x ditonton",
                "official_badge": True,
            },
            {
                "id": "intooffvid2",
                "title": "Ariana Grande - Into You (Official Video)",
                "channel": "Ariana Grande",
                "dur": "4:15",
                "views": "1,2 M x ditonton",
                "official_badge": True,
            },
        ])
        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_into_you_mv)):
            res_mv = search_songs_with_singer("into you ariana grande MV", limit=5)
        self.assertTrue(res_mv)
        self.assertIn("intooffvid2", res_mv[0].source_url, f"Request MV harus pilih Official Video 4:15, dapat: {res_mv[0]}")

        # 4. Fallback Opsi #2: Jika versi resmi tidak ada, clean Lyrics tetap boleh diputar (bukan Sped Up)
        _SEARCH_RESULT_CACHE._cache.clear()
        fake_indie_lyrics = _fake_yt_search_html([
            {
                "id": "indiesped01",
                "title": "Senja Biru - Indie Band (Sped Up Lyrics)",
                "channel": "SpeedUp Channel",
                "dur": "2:20",
                "views": "9.000.000 x ditonton",
            },
            {
                "id": "indielyr002",
                "title": "Senja Biru - Indie Band (Lyrics)",
                "channel": "Lyrics Indonesia",
                "dur": "3:42",
                "views": "1.200.000 x ditonton",
            },
        ])
        with patch("urllib.request.urlopen", side_effect=lambda req, timeout=5.5: _make_resp(req.full_url, fake_indie_lyrics)):
            res_fb = search_songs_with_singer("senja biru indie band", limit=5)
        self.assertTrue(res_fb)
        self.assertIn("indielyr002", res_fb[0].source_url, f"Fallback #2 clean lyrics harus menang atas Sped Up, dapat: {res_fb[0]}")

if __name__ == "__main__":
    unittest.main()

