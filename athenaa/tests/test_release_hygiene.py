"""
Suite Pengujian Kebersihan Rilis, Keamanan Kredensial & Sinkronisasi Versi (Athenaa v1.5.1).
"""

from __future__ import annotations

import json
import py_compile
import re
import unittest
from pathlib import Path

from app.config import APP_VERSION, settings


class TestReleaseHygieneV151(unittest.TestCase):
    @property
    def athenaa_root(self) -> Path:
        return Path(__file__).resolve().parent.parent

    @property
    def repo_root(self) -> Path:
        return self.athenaa_root.parent

    def test_version_synchronized_to_1_6(self) -> None:
        self.assertEqual(APP_VERSION, "1.6")
        self.assertEqual(settings.app_version, "1.6")

        home_html = (self.athenaa_root / "app" / "web" / "static" / "home.html").read_text(encoding="utf-8")
        self.assertIn("v1.6", home_html)
        self.assertNotIn("v8.8", home_html)

        cmd_html = (self.athenaa_root / "app" / "web" / "static" / "commands.html").read_text(encoding="utf-8")
        self.assertIn("'Emote'", cmd_html)

        fe_pkg = self.repo_root / "frontend" / "package.json"
        if fe_pkg.exists():
            pkg = json.loads(fe_pkg.read_text(encoding="utf-8"))
            self.assertEqual(pkg.get("version"), "1.6")

    def test_zero_leaked_secrets_and_private_keys(self) -> None:
        env_example = (self.athenaa_root / ".env.example").read_text(encoding="utf-8")
        forbidden_patterns = [
            r"MT[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{20,}",
            r"AIza[0-9A-Za-z_-]{35}",
            "-" * 5 + "BEGIN " + r"[A-Z ]+PRIVATE KEY" + "-" * 5,
            r"3d9b56a8f32338010504eec54270050d",
            r"c6637d62f31a2c7119c5a17e525bbf3342a2f6bb",
            r"3N3PFGaU",
            r"185-128-227-130",
        ]
        for pat in forbidden_patterns:
            self.assertIsNone(re.search(pat, env_example), f"Secret pattern leaked in .env.example: {pat}")

        # Pastikan tidak ada file .key / .pem / .db / dummy PDF di paket
        for ext in ("*.key", "*.pem", "*.enc"):
            matches = list(self.athenaa_root.rglob(ext))
            self.assertEqual(matches, [], f"Forbidden sensitive/runtime files found: {matches}")

        pdfs = list((self.athenaa_root / "modules").glob("*.pdf"))
        self.assertEqual(pdfs, [], f"Dummy PDF files remain in athenaa/modules/: {pdfs}")

    def test_all_refactored_modules_compile_and_expose_clean_seams(self) -> None:
        expected_modules = [
            "app/config.py",
            "app/database.py",
            "app/bot/helpers.py",
            "app/bot/views.py",
            "app/bot/social_commands.py",
            "app/bot/allinone_commands.py",
            "app/bot/client.py",
            "app/web/schemas.py",
            "app/web/routes/public_routes.py",
            "app/web/routes/api.py",
            "app/services/music_cache.py",
            "app/services/music_service.py",
        ]
        for rel in expected_modules:
            fp = self.athenaa_root / rel
            self.assertTrue(fp.exists(), f"Missing refactored module: {rel}")
            py_compile.compile(str(fp), doraise=True)

        # Pastikan views.py memiliki _make_embed dan bebas warna legacy 0xDC95FF
        from app.bot import views as views_mod
        self.assertTrue(callable(views_mod._make_embed))
        self.assertNotIn("0xDC95FF", (self.athenaa_root / "app" / "bot" / "views.py").read_text(encoding="utf-8"))


    def test_all_discord_slash_command_annotations_and_limits_valid(self) -> None:
        """
        Simulasi ketat validator discord.py 2.7 `annotation_to_parameter`:
        Pastikan 100% slash command (@bot.tree.command & @*_group.command) di seluruh
        aplikasi memakai tipe parameter yang didukung Discord (TIDAK BOLEH `Any` / `Optional[Any]`),
        nama valid, deskripsi <= 100 karakter, dan describe/choices cocok dengan parameter.
        """
        import ast

        allowed_types = {
            "str", "int", "float", "bool",
            "discord.Member", "discord.User", "discord.Role", "discord.Attachment",
            "discord.TextChannel", "discord.VoiceChannel", "discord.CategoryChannel",
            "discord.StageChannel", "discord.ForumChannel", "discord.Thread",
            "discord.abc.GuildChannel", "discord.Emoji", "discord.PartialEmoji",
        }
        scanned = 0
        for py_file in sorted((self.athenaa_root / "app").rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                    continue
                cmd_dec = None
                for dec in node.decorator_list:
                    ds = ast.unparse(dec)
                    if ".command(" in ds and ("tree.command" in ds or "_group.command" in ds):
                        cmd_dec = dec
                        break
                if cmd_dec is None:
                    continue
                scanned += 1
                for kw in cmd_dec.keywords:
                    if kw.arg == "description" and isinstance(kw.value, ast.Constant):
                        self.assertLessEqual(len(str(kw.value.value)), 100, f"{py_file.name}:{node.name} desc > 100")
                args = node.args.args
                start_idx = 2 if (args and args[0].arg == "self") else 1
                if len(args) >= start_idx and args[start_idx - 1].annotation is not None:
                    inter_ann = ast.unparse(args[start_idx - 1].annotation)
                    self.assertIn(
                        inter_ann,
                        ("discord.Interaction", "Interaction"),
                        f"{py_file.name}:{node.name} interaction annotated as {inter_ann}",
                    )
                for arg in args[start_idx:]:
                    if arg.annotation is None:
                        continue
                    ann = ast.unparse(arg.annotation).strip()
                    if ann.startswith("Optional[") and ann.endswith("]"):
                        ann = ann[len("Optional["):-1].strip()
                    ann = ann.replace(" | None", "").replace("None | ", "").strip()
                    if ann.startswith(("app_commands.Choice[", "app_commands.Range[", "Literal[")):
                        continue
                    if ann.startswith("Union[") and ann.endswith("]"):
                        for part in (p.strip() for p in ann[6:-1].split(",")):
                            self.assertIn(part, allowed_types | {"None"}, f"Unsupported Union {ann} in {node.name}")
                        continue
                    self.assertIn(ann, allowed_types, f"Unsupported discord.py annotation {ann!r} in {py_file.name}:{node.name}({arg.arg})")
        self.assertGreaterEqual(scanned, 120)

    def test_zero_undefined_globals_across_entire_app(self) -> None:
        """Pastikan tidak ada 1 pun variabel global tak terdefinisi (NameError laten) di seluruh app/."""
        import builtins
        import symtable

        builtin_names = set(dir(builtins)) | {
            "__name__", "__file__", "__doc__", "__package__", "__spec__", "__annotations__", "__conditional_annotations__",
        }
        all_undefs = []
        for py_file in sorted((self.athenaa_root / "app").rglob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            st = symtable.symtable(src, str(py_file), "exec")
            mod_defined = set(builtin_names)
            for sym in st.get_symbols():
                if sym.is_assigned() or sym.is_imported() or sym.is_namespace() or sym.is_parameter():
                    mod_defined.add(sym.get_name())

            def _walk(tbl):
                for sym in tbl.get_symbols():
                    if sym.is_referenced() and sym.is_global() and sym.get_name() not in mod_defined:
                        all_undefs.append((str(py_file.relative_to(self.athenaa_root)), tbl.get_name(), sym.get_name()))
                for ch in tbl.get_children():
                    _walk(ch)

            _walk(st)
        self.assertEqual(all_undefs, [], f"Undefined globals detected: {all_undefs}")


if __name__ == "__main__":
    unittest.main()
