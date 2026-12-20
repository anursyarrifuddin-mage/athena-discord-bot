"""
TDD RED -> GREEN Test Suite untuk Klaster C3:
- create_source_zip() wajib mengecualikan .env, .env.* (kecuali .env.example),
  *.key/*.pem/*.crt, *.db* (wal/shm), data/, logs/, modules/, .git/, .remember/, .pytest_cache/
- File kode sumber & .env.example tetap ikut terkemas (0 fitur hilang)
- .env.example (root & athenaa/) bebas dari IP hosting 185-128-227-130
"""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app.cli_bridge as cli_bridge


class TestSecurityC3ZipAndEnvHygiene(unittest.TestCase):
    def test_1_create_source_zip_excludes_env_secrets_and_runtime_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_base = Path(td) / "athenaa"
            out_backups = Path(td) / "out_backups"
            (fake_base / "app").mkdir(parents=True)
            (fake_base / "data" / "certs").mkdir(parents=True)
            (fake_base / "logs").mkdir(parents=True)
            (fake_base / "modules").mkdir(parents=True)
            (fake_base / ".git").mkdir(parents=True)
            (fake_base / ".remember").mkdir(parents=True)
            (fake_base / ".pytest_cache").mkdir(parents=True)

            # File yang BOLEH & WAJIB masuk arsip
            (fake_base / "app" / "main.py").write_text("print('ok')\n", encoding="utf-8")
            (fake_base / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
            (fake_base / ".env.example").write_text("DISCORD_TOKEN=\n", encoding="utf-8")

            # File sensitif / runtime yang WAJIB DIBLOKIR
            forbidden_files = {
                ".env": "DISCORD_TOKEN=SUPER_SECRET_TOKEN\n",
                ".env.production": "GEMINI_API_KEY=AIzaFakeKey123\n",
                "data/athenaa.db-wal": "wal-data",
                "data/athenaa.db-shm": "shm-data",
                "data/certs/server.key": "PRIVATE KEY DATA",
                "data/certs/server.pem": "PEM DATA",
                "logs/bot.log": "token leak log",
                "modules/tugas_user.pdf": "%PDF-1.4 secret",
                ".git/config": "[core]\n",
                ".remember/memory.json": "{}",
                ".pytest_cache/README.md": "cache",
            }
            for rel, content in forbidden_files.items():
                (fake_base / rel).write_text(content, encoding="utf-8")

            fake_settings = SimpleNamespace(backups_dir=out_backups)
            with patch.object(cli_bridge, "BASE_DIR", fake_base), patch.object(
                cli_bridge, "settings", fake_settings
            ):
                zip_path = Path(cli_bridge.create_source_zip())

            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = {n.replace("\\", "/") for n in zf.namelist()}

            # File sumber & template tetap ada
            self.assertIn("app/main.py", names)
            self.assertIn("requirements.txt", names)
            self.assertIn(".env.example", names)

            # Semua file sensitif wajib tidak ada di dalam ZIP
            for forbidden in forbidden_files:
                self.assertNotIn(
                    forbidden,
                    names,
                    f"File sensitif '{forbidden}' bocor masuk ke dalam arsip ZIP!",
                )

    def test_2_env_examples_have_no_hosting_ip_leak(self) -> None:
        athenaa_root = Path(__file__).resolve().parent.parent
        repo_root = athenaa_root.parent
        for env_file in (athenaa_root / ".env.example", repo_root / ".env.example"):
            if env_file.exists():
                content = env_file.read_text(encoding="utf-8")
                self.assertNotIn(
                    "185-128-227-130",
                    content,
                    f"IP hosting masih bocor di {env_file}",
                )


if __name__ == "__main__":
    unittest.main()
