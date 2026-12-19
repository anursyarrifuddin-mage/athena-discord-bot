"""Pengujian menyeluruh untuk Athenaa v1.6: Crypto Lab (/crypto), 18 cipher, multi-stage pipeline, navbar Kripto, dan halaman 404."""

from __future__ import annotations

import unittest
from fastapi.testclient import TestClient

from app.services.crypto_service import (
    ALGORITHMS,
    BASE64_PRODUCERS,
    CLASSIC_ALGORITHMS,
    RSA_MAX_PLAINTEXT_BYTES,
    PipelineCompatibilityError,
    PipelineStage,
    execute_pipeline,
    generate_key_for_algorithm,
)
from app.web.routes.api import create_fastapi_app


class TestCryptoLabAndRoutesV16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_fastapi_app()
        cls.client = TestClient(cls.app)

    def test_all_18_algorithms_roundtrip_encrypt_decrypt(self) -> None:
        self.assertGreaterEqual(len(ALGORITHMS), 18)
        for algo_id, info in ALGORITHMS.items():
            key_data = generate_key_for_algorithm(algo_id)
            enc_key = key_data["public_key"] if isinstance(key_data, dict) else key_data
            dec_key = key_data["private_key"] if isinstance(key_data, dict) else key_data
            sample = "AKU LAPAR BANGET" if algo_id in ("playfair", "hill") else "aku lapar 42!"

            enc = execute_pipeline(sample, "encrypt", [PipelineStage(algo_id, enc_key)])
            dec = execute_pipeline(enc.result, "decrypt", [PipelineStage(algo_id, dec_key)])

            if algo_id in ("playfair", "hill"):
                expected_prefix = sample.replace(" ", "").replace("J", "I")
                self.assertTrue(
                    dec.result.startswith(expected_prefix),
                    f"{algo_id} failed: {dec.result!r} vs {expected_prefix!r}",
                )
            elif algo_id in ("block_transposition", "columnar_transposition"):
                self.assertTrue(
                    dec.result.startswith(sample),
                    f"{algo_id} failed: {dec.result!r} vs {sample!r}",
                )
            else:
                self.assertEqual(dec.result, sample, f"{algo_id} mismatch: {dec.result!r}")

    def test_multistage_stacked_pipeline_and_reverse_decrypt(self) -> None:
        aes_key = str(generate_key_for_algorithm("aes_gcm"))
        chacha_key = str(generate_key_for_algorithm("chacha20_poly1305"))
        poly_key = "QWERTYUIOPASDFGHJKLZXCVBNM,MNBVCXZLKJHGFDSAPOIUYTREWQ"

        stages = [
            PipelineStage("caesar", "4"),
            PipelineStage("vigenere", "ATHENA"),
            PipelineStage("polyalphabetic", poly_key),
            PipelineStage("autokey", "KRIPTO"),
            PipelineStage("affine", "5,8"),
            PipelineStage("gronsfeld", "69374"),
            PipelineStage("rail_fence", "4"),
            PipelineStage("aes_gcm", aes_key),
            PipelineStage("chacha20_poly1305", chacha_key),
        ]

        enc_resp = self.client.post(
            "/api/crypto/execute",
            json={
                "text": "aku lapar",
                "mode": "encrypt",
                "stages": [{"algorithm": s.algorithm, "key": s.key} for s in stages],
            },
        )
        self.assertEqual(enc_resp.status_code, 200)
        enc_json = enc_resp.json()
        self.assertEqual(len(enc_json["trace"]), len(stages) + 1)
        self.assertEqual(len(enc_json["trace_steps"]), len(stages) + 1)

        dec_resp = self.client.post(
            "/api/crypto/execute",
            json={
                "text": enc_json["result"],
                "mode": "decrypt",
                "stages": [{"algorithm": s.algorithm, "key": s.key} for s in stages],
            },
        )
        self.assertEqual(dec_resp.status_code, 200)
        dec_json = dec_resp.json()
        self.assertEqual(dec_json["result"], "aku lapar")
        self.assertEqual(dec_json["trace_steps"][1]["stage_number"], len(stages))
        self.assertEqual(dec_json["trace_steps"][-1]["stage_number"], 1)

    def test_base64_compatibility_guard_returns_stage_index(self) -> None:
        aes_key = str(generate_key_for_algorithm("aes_gcm"))
        resp = self.client.post(
            "/api/crypto/execute",
            json={
                "text": "aku lapar",
                "mode": "encrypt",
                "stages": [
                    {"algorithm": "aes_gcm", "key": aes_key},
                    {"algorithm": "vigenere", "key": "KUNCI"},
                ],
            },
        )
        self.assertEqual(resp.status_code, 400)
        payload = resp.json()
        self.assertEqual(payload.get("stage_index"), 1)
        self.assertIn("Base64", payload.get("detail", ""))

    def test_rsa_190_byte_limit_enforced(self) -> None:
        key_pair = generate_key_for_algorithm("rsa_oaep")
        assert isinstance(key_pair, dict)
        over_limit = "A" * (RSA_MAX_PLAINTEXT_BYTES + 1)
        resp = self.client.post(
            "/api/crypto/execute",
            json={
                "text": over_limit,
                "mode": "encrypt",
                "stages": [{"algorithm": "rsa_oaep", "key": key_pair["public_key"]}],
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("190", resp.json().get("detail", ""))

    def test_web_routes_home_console_commands_crypto_and_404(self) -> None:
        r_home = self.client.get("/home")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("Audio Discord", r_home.text)
        self.assertIn('<a href="/crypto">Kripto</a>', r_home.text)

        r_console = self.client.get("/console")
        self.assertEqual(r_console.status_code, 200)
        self.assertIn("athenaa-raycast-v66.js", r_console.text)
        self.assertNotIn("Super-Admin", r_console.text)

        r_commands = self.client.get("/commands")
        self.assertEqual(r_commands.status_code, 200)
        self.assertIn("Command Builder", r_commands.text)
        self.assertIn('<a href="/crypto">Kripto</a>', r_commands.text)
        self.assertIn("min(1160px, 92vw)", r_commands.text)
        self.assertIn("@view-transition", r_commands.text)

        self.assertIn("min(1160px, 92vw)", r_home.text)
        self.assertIn("@view-transition", r_home.text)
        self.assertNotIn("@view-transition", r_console.text)

        r_crypto = self.client.get("/crypto")
        self.assertEqual(r_crypto.status_code, 200)
        self.assertIn("no-store", r_crypto.headers.get("cache-control", ""))
        self.assertIn("lenis.min.js", r_crypto.text)

        r_missing = self.client.get("/memek")
        self.assertEqual(r_missing.status_code, 404)
        self.assertIn("Halaman Tidak Ditemukan", r_missing.text)

    def test_cryptii_caesar_custom_alphabet_and_keyword_modes(self) -> None:
        # 1. Exact Cryptii reproduction: "aku ingin makan", shift 10, alphabet "aku tmpn", maintain case, ignore foreign
        resp = self.client.post(
            "/api/crypto/execute",
            json={
                "text": "aku ingin makan",
                "mode": "encrypt",
                "stages": [
                    {
                        "algorithm": "caesar",
                        "key": "10",
                        "options": {
                            "alphabet": "aku tmpn",
                            "case_strategy": "maintain",
                            "foreign_chars": "ignore",
                        },
                    }
                ],
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["result"], "u tmkkmnu uk")

        # 2. Same custom alphabet with foreign_chars="include" must roundtrip 100% losslessly
        stage_inc = PipelineStage(
            "caesar",
            "10",
            options={"alphabet": "aku tmpn", "case_strategy": "maintain", "foreign_chars": "include"},
        )
        enc_inc = execute_pipeline("Aku Ingin Makan!", "encrypt", [stage_inc])
        dec_inc = execute_pipeline(enc_inc.result, "decrypt", [stage_inc])
        self.assertEqual(dec_inc.result, "Aku Ingin Makan!")

        # 3. Keyword Caesar when user types a phrase ("aku ganteng") directly into Caesar key
        stage_kw = PipelineStage("caesar", "aku ganteng")
        enc_kw = execute_pipeline("aku ingin makan", "encrypt", [stage_kw])
        self.assertNotEqual(enc_kw.result, "aku ingin makan")
        dec_kw = execute_pipeline(enc_kw.result, "decrypt", [stage_kw])
        self.assertEqual(dec_kw.result, "aku ingin makan")

    def test_full_custom_options_across_classic_matrix_transposition_and_modern(self) -> None:
        # 1. Vigenere with spaces in key + custom alphabet + Variant Beaufort
        st_vig = PipelineStage(
            "vigenere",
            "aku ganteng",
            options={"alphabet": "abcdefghijklmnopqrstuvwxyz0123456789", "variant": "variant_beaufort"},
        )
        e_vig = execute_pipeline(" Rahasia 2026! ", "encrypt", [st_vig])
        d_vig = execute_pipeline(e_vig.result, "decrypt", [st_vig])
        self.assertEqual(d_vig.result, " Rahasia 2026! ")

        # 2. Affine over custom 10-char digit alphabet (M=10, gcd(3, 10)=1)
        st_aff = PipelineStage("affine", "3,7", options={"alphabet": "0123456789"})
        e_aff = execute_pipeline("PIN: 1945-08", "encrypt", [st_aff])
        self.assertNotEqual(e_aff.result, "PIN: 1945-08")
        d_aff = execute_pipeline(e_aff.result, "decrypt", [st_aff])
        self.assertEqual(d_aff.result, "PIN: 1945-08")

        # 3. Polyalphabetic chained multi-table + per-table Reverse matching Excel workbook
        st_poly = PipelineStage(
            "polyalphabetic",
            "DONYARIUS\nGUNUNG MERAPI\nAMIKOM YOGYAKARTA",
            options={"reverse_tables": "2", "foreign_chars": "ignore"},
        )
        e_poly = execute_pipeline("YOGYAKARTA SUDAH MULAI HUJAN", "encrypt", [st_poly])
        self.assertEqual(e_poly.result, "WFTWDCDLRDKPXDMEPODQMPBDA")
        d_poly = execute_pipeline(e_poly.result, "decrypt", [st_poly])
        self.assertEqual(d_poly.result, "YOGYAKARTASUDAHMULAIHUJAN")

        # Block Transposition exact Excel workbook verification (auto 5x5 blocks & custom 5x6 padded blocks)
        st_bt_auto = PipelineStage("block_transposition", "52143")
        e_bt_auto = execute_pipeline("WFTWDCDLRDKPXDMEPODQMPBDA", "encrypt", [st_bt_auto])
        self.assertEqual(e_bt_auto.result, "MPBDACDLRDWFTWDEPODQKPXDM")
        d_bt_auto = execute_pipeline(e_bt_auto.result, "decrypt", [st_bt_auto])
        self.assertEqual(d_bt_auto.result, "WFTWDCDLRDKPXDMEPODQMPBDA")

        st_bt_6 = PipelineStage("block_transposition", "52143", options={"block_size": 6})
        e_bt_6 = execute_pipeline("WFTWDCDLRDKPXDMEPODQMPBDA", "encrypt", [st_bt_6])
        self.assertEqual(e_bt_6.result, "AXXXXXDLRDKPWFTWDCDQMPBDXDMEPO")
        d_bt_6 = execute_pipeline(e_bt_6.result, "decrypt", [st_bt_6])
        self.assertTrue(d_bt_6.result.startswith("WFTWDCDLRDKPXDMEPODQMPBDA"))

        # 4. Playfair 6x6 alphanumeric preserving letter J, digits, and spaces (foreign_chars="include")
        st_pf6 = PipelineStage(
            "playfair",
            "ATHENA2026",
            options={"grid_mode": "6x6", "foreign_chars": "include"},
        )
        e_pf6 = execute_pipeline("Jakarta 17", "encrypt", [st_pf6])
        d_pf6 = execute_pipeline(e_pf6.result, "decrypt", [st_pf6])
        self.assertTrue(d_pf6.result.upper().startswith("JAKARTA 17"), d_pf6.result)

        # 5. Hill Cipher using 4-letter keyword ("DDCF" -> [3,3,2,5] 2x2) & 9-letter keyword ("GYBNQKURP" -> 3x3)
        st_hill2 = PipelineStage("hill", "DDCF")
        e_hill2 = execute_pipeline("HELP", "encrypt", [st_hill2])
        self.assertEqual(e_hill2.result, "HIAT")
        d_hill2 = execute_pipeline(e_hill2.result, "decrypt", [st_hill2])
        self.assertEqual(d_hill2.result, "HELP")

        st_hill3 = PipelineStage("hill", "GYBNQKURP")
        e_hill3 = execute_pipeline("ACT", "encrypt", [st_hill3])
        self.assertEqual(e_hill3.result, "POH")
        d_hill3 = execute_pipeline(e_hill3.result, "decrypt", [st_hill3])
        self.assertEqual(d_hill3.result, "ACT")

        # 6. Columnar & Block Transposition with phrase key ("aku ganteng") and pad_mode="none" (zero trailing X!)
        for algo_t in ("columnar_transposition", "block_transposition"):
            st_tr = PipelineStage(algo_t, "aku ganteng", options={"pad_mode": "none"})
            e_tr = execute_pipeline("aku ingin makan nasi", "encrypt", [st_tr])
            d_tr = execute_pipeline(e_tr.result, "decrypt", [st_tr])
            self.assertEqual(d_tr.result, "aku ingin makan nasi")

        # 7. Rail Fence with custom offset
        st_rf = PipelineStage("rail_fence", "4", options={"offset": 3})
        e_rf = execute_pipeline("Laboratorium Kriptografi", "encrypt", [st_rf])
        d_rf = execute_pipeline(e_rf.result, "decrypt", [st_rf])
        self.assertEqual(d_rf.result, "Laboratorium Kriptografi")

        # 8. AES-256-GCM with plain passphrase ("aku ganteng"), AAD, and Hex output + stacked custom-alphabet Caesar!
        b64_strict_alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="
        stacked = [
            PipelineStage(
                "aes_gcm",
                "aku ganteng",
                options={"key_format": "passphrase", "aad": "athenaa-v1.6", "output_encoding": "base64"},
            ),
            PipelineStage(
                "caesar",
                "13",
                options={"alphabet": b64_strict_alpha, "case_strategy": "strict", "foreign_chars": "include"},
            ),
        ]
        e_mod = execute_pipeline("pesan super rahasia", "encrypt", stacked)
        d_mod = execute_pipeline(e_mod.result, "decrypt", stacked)
        self.assertEqual(d_mod.result, "pesan super rahasia")

    def test_long_audio_progressive_disk_buffer_retry_and_safe_pruner(self) -> None:
        import http.server
        import tempfile
        import threading
        import time
        from pathlib import Path
        from app.services import music_service as ms

        # 1. Cache dir must not use /tmp RAM tmpfs
        self.assertNotEqual(str(ms._LOCAL_AUDIO_CACHE_DIR).replace("\\", "/"), "/tmp/athenaa_audio_cache")

        # 2. Per-chunk retry + progressive local disk buffer for >20 min (e.g. 5400s = 90 min)
        total_payload = b"OPUS_LONG_STREAM_BLOCK__" * 6000  # 144 KB
        attempt_counts = {}

        class _FlakySlowRangeHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                rng = self.headers.get("Range") or "bytes=0-"
                attempt_counts[rng] = attempt_counts.get(rng, 0) + 1
                # Fail first attempt of second chunk to prove auto-retry works!
                if not rng.startswith("bytes=0-") and attempt_counts[rng] == 1:
                    self.send_response(503)
                    self.end_headers()
                    return
                start_s, end_s = rng.replace("bytes=", "").split("-", 1)
                start = int(start_s)
                end = min(int(end_s) if end_s else len(total_payload) - 1, len(total_payload) - 1)
                if start > 0:
                    time.sleep(0.06)
                chunk = total_payload[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(total_payload)}")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)

            def log_message(self, fmt, *args):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FlakySlowRangeHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "longhour999.webm"
                ok_head = ms._start_progressive_direct_download(
                    direct_url=f"http://127.0.0.1:{port}/longaudio",
                    dest_path=dest,
                    timeout_s=30,
                    chunk_bytes=32768,
                    head_bytes=32768,
                )
                self.assertTrue(ok_head)
                self.assertTrue(dest.is_file())
                self.assertGreaterEqual(dest.stat().st_size, 32768)

                # Pruner must NOT delete in-progress progressive file
                old_dir = ms._LOCAL_AUDIO_CACHE_DIR
                try:
                    ms._LOCAL_AUDIO_CACHE_DIR = Path(td)
                    for i in range(4):
                        extra = Path(td) / f"old_{i}.webm"
                        extra.write_bytes(b"x" * 1024)
                    ms._prune_audio_cache(max_files=1)
                    self.assertTrue(dest.exists(), "Pruner deleted active progressive download!")
                finally:
                    ms._LOCAL_AUDIO_CACHE_DIR = old_dir

                # Wait for background completion and verify full byte-exact payload + retry occurred
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    if not dest.with_name(dest.name + ".downloading").exists() and dest.stat().st_size == len(total_payload):
                        break
                    time.sleep(0.05)
                self.assertEqual(dest.read_bytes(), total_payload)
                self.assertFalse(dest.with_name(dest.name + ".downloading").exists())
                self.assertTrue(any(cnt >= 2 for cnt in attempt_counts.values()))
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
