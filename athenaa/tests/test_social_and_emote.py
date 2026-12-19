"""
Suite Pengujian Modular untuk /social (25/25), /emote (13), SocialReplyBackView,
Counter Interaksi SQLite, dan Simulasi Registrasi Discord Tree (Athenaa v1.5.1).
"""

from __future__ import annotations

import asyncio
import re
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from app.bot.allinone_commands import build_public_command_catalog
from app.bot.social_commands import (
    EMOTE_ACTIONS,
    NEKOSBEST_USER_AGENT,
    SOCIAL_ACTIONS,
    _build_social_reply_view_class,
    check_reply_back_permission,
    register_social_and_emote_commands,
)
from app.database import DatabaseManager


class _MockEmbed:
    def __init__(self, title="", description="", color=0, **kwargs):
        self.title = title
        self.description = description
        self.color = color
        self.image_url = None
        self.footer_text = ""

    def set_image(self, url: str = ""):
        self.image_url = url

    def set_footer(self, text: str = ""):
        self.footer_text = text


class _MockButton:
    def __init__(self, label="", style=None, custom_id=""):
        self.label = label
        self.style = style
        self.custom_id = custom_id
        self.disabled = False


class _MockView:
    def __init__(self, timeout=300):
        self.timeout = timeout
        self.children = []
        self.stopped = False

    def add_item(self, item):
        self.children.append(item)

    def stop(self):
        self.stopped = True


class _MockGroup:
    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
        self.commands = []

    def command(self, name: str, description: str):
        def _dec(fn):
            self.commands.append({"name": name, "description": description, "callback": fn})
            return fn
        return _dec


class _MockTree:
    def __init__(self):
        self.commands = []

    def add_command(self, cmd):
        self.commands.append(cmd)


class _MockUser:
    def __init__(self, uid: int, name: str, bot: bool = False):
        self.id = uid
        self.display_name = name
        self.mention = f"<@{uid}>"
        self.bot = bot
        self.display_avatar = types.SimpleNamespace(
            url=f"https://cdn.discordapp.com/avatars/{uid}/avatar.png",
            with_format=lambda _fmt: types.SimpleNamespace(
                with_size=lambda _sz: types.SimpleNamespace(
                    url=f"https://cdn.discordapp.com/avatars/{uid}/avatar.png",
                    read=self._read_avatar,
                )
            ),
        )

    async def _read_avatar(self) -> bytes:
        return b""


class _MockInteraction:
    def __init__(self, user: _MockUser, guild_id: int = 9001):
        self.user = user
        self.guild = types.SimpleNamespace(id=guild_id)
        self.ephemeral_messages = []
        self.edits = []
        self.followups = []
        self.deferred = False

        async def _send_msg(content="", ephemeral=False, embed=None):
            self.ephemeral_messages.append({"content": content, "ephemeral": ephemeral, "embed": embed})

        async def _edit_msg(view=None):
            self.edits.append(view)

        async def _defer():
            self.deferred = True

        async def _followup_send(embed=None, file=None, view=None):
            self.followups.append({"embed": embed, "file": file, "view": view})

        self.response = types.SimpleNamespace(
            send_message=_send_msg,
            edit_message=_edit_msg,
            defer=_defer,
        )
        self.followup = types.SimpleNamespace(send=_followup_send)


def _make_mock_discord_modules():
    mock_discord = types.SimpleNamespace(
        ui=types.SimpleNamespace(View=_MockView, Button=_MockButton),
        ButtonStyle=types.SimpleNamespace(secondary=2),
        File=lambda buf, filename="": types.SimpleNamespace(buf=buf, filename=filename),
    )
    mock_ac = types.SimpleNamespace(Group=_MockGroup)
    return mock_discord, mock_ac


def _mock_make_embed(title="", description="", color=0, category_label="", thumbnail_url="", footer_text=""):
    return _MockEmbed(title=title, description=description, color=color)


class TestSocialAndEmoteV151(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "social_test.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_social_25_and_emote_13_limits_and_metadata(self) -> None:
        # /social: 23 actions + profile + rep = tepat 25/25 batas Discord
        self.assertEqual(len(SOCIAL_ACTIONS), 23)
        self.assertEqual(len(SOCIAL_ACTIONS) + 2, 25)
        # /social slap menggunakan "menampar"
        self.assertEqual(SOCIAL_ACTIONS["slap"][1], "menampar")
        # 13 aksi NEKOSBEST baru terpasang
        for act in ("kiss", "cuddle", "handhold", "feed", "tickle", "kabedon",
                    "bite", "bonk", "punch", "kick", "yeet", "smug", "baka"):
            self.assertIn(act, SOCIAL_ACTIONS)
        # /emote: 13 aksi solo
        self.assertEqual(len(EMOTE_ACTIONS), 13)
        for emo in ("facepalm", "pout", "stare", "angry", "laugh", "shrug",
                    "salute", "sleep", "yawn", "lurk", "sip", "tableflip", "thumbsup"):
            self.assertIn(emo, EMOTE_ACTIONS)
        self.assertEqual(NEKOSBEST_USER_AGENT, "AthenaaBot (https://bot.athenaa.my.id)")

    def test_sqlite_social_interaction_counter_and_summary(self) -> None:
        c1 = self.db.record_social_interaction("g1", "u_alice", "u_bob", "slap")
        c2 = self.db.record_social_interaction("g1", "u_alice", "u_bob", "slap")
        c3 = self.db.record_social_interaction("g1", "u_bob", "u_alice", "hug")
        self.assertEqual((c1, c2, c3), (1, 2, 1))

        bob_sum = self.db.get_social_interaction_summary("g1", "u_bob")
        self.assertEqual(bob_sum["received_total"], 2)
        self.assertEqual(bob_sum["sent_total"], 1)
        self.assertEqual(bob_sum["top_received_action"], ("slap", 2))
        self.assertEqual(bob_sum["top_partner_id"], "u_alice")
        self.assertEqual(bob_sum["top_partner_count"], 3)

    def test_reply_back_view_target_only_disable_and_counter(self) -> None:
        ok_no, msg_no = check_reply_back_permission(333, 222)
        self.assertFalse(ok_no)
        self.assertIn("<@222>", msg_no)
        ok_yes, _ = check_reply_back_permission(222, 222)
        self.assertTrue(ok_yes)

        mock_discord, _ = _make_mock_discord_modules()
        ViewCls = _build_social_reply_view_class(mock_discord)
        alice = _MockUser(111, "Alice")
        bob = _MockUser(222, "Bob")
        stranger = _MockUser(333, "Intruder")

        view = ViewCls(action="slap", actor=alice, target=bob, db_manager=self.db, make_embed=_mock_make_embed)
        self.assertEqual(view.reply_btn.label, "🖐️ Tampar Balik")
        self.assertFalse(view.reply_btn.disabled)

        async def _run():
            # 1. Orang lain klik -> ditolak lewat ephemeral, tombol tetap aktif
            inter_stranger = _MockInteraction(stranger, guild_id=9001)
            await view.reply_btn.callback(inter_stranger)
            self.assertEqual(len(inter_stranger.ephemeral_messages), 1)
            self.assertTrue(inter_stranger.ephemeral_messages[0]["ephemeral"])
            self.assertFalse(view.reply_btn.disabled)

            # 2. Target asli (Bob) klik -> tombol nonaktif, counter SQLite naik, balasan terkirim + view baru
            inter_bob = _MockInteraction(bob, guild_id=9001)
            with patch("app.bot.social_commands.fetch_social_reaction_gif", return_value="https://nekos.best/api/v2/slap/demo.gif"):
                await view.reply_btn.callback(inter_bob)
            self.assertTrue(view.reply_btn.disabled)
            self.assertTrue(view.stopped)
            self.assertEqual(len(inter_bob.followups), 1)
            fup = inter_bob.followups[0]
            self.assertIn("menampar", fup["embed"].description)
            self.assertIn("Interaksi #1", fup["embed"].footer_text)
            self.assertIsNotNone(fup["view"])
            self.assertEqual(fup["view"].target_id, 111)  # Sekarang giliran Alice yang boleh membalas

        asyncio.run(_run())

    def test_discord_registration_simulation_strict_limits(self) -> None:
        mock_discord, mock_ac = _make_mock_discord_modules()
        bot = types.SimpleNamespace(tree=_MockTree())
        social_g, emote_g = register_social_and_emote_commands(
            bot, self.db, _mock_make_embed, discord_mod=mock_discord, app_commands_mod=mock_ac
        )
        self.assertEqual(len(bot.tree.commands), 2)
        self.assertEqual(len(social_g.commands), 25)
        self.assertEqual(len(emote_g.commands), 13)

        # Validasi batas Discord: <=25 subcommand, deskripsi <=100 char, nama lowercase alfanumerik, tanpa duplikat
        for grp in (social_g, emote_g):
            self.assertLessEqual(len(grp.commands), 25)
            self.assertLessEqual(len(grp.description), 100)
            seen = set()
            for cmd in grp.commands:
                self.assertRegex(cmd["name"], r"^[a-z0-9_-]{1,32}$")
                self.assertLessEqual(len(cmd["description"]), 100)
                self.assertNotIn(cmd["name"], seen)
                seen.add(cmd["name"])

        # Cek total slot global Discord (54 top-level + 7 grup = 61/100 <= 100)
        cl_txt = (Path(__file__).resolve().parent.parent / "app" / "bot" / "client.py").read_text(encoding="utf-8")
        top_cmds = re.findall(r'@bot\.tree\.command\(\s*name="([^"]+)"', cl_txt)
        self.assertEqual(len(top_cmds), 54)
        self.assertEqual(len(set(top_cmds)), 54)
        total_global_slots = len(top_cmds) + 7
        self.assertLessEqual(total_global_slots, 100)
        self.assertEqual(total_global_slots, 61)

        # Cek katalog publik memuat 160 slash command + 1 @Athena trigger = 161
        cat = build_public_command_catalog()
        slash_items = [c for c in cat if c["name"].startswith("/")]
        self.assertEqual(len(slash_items), 160)
        self.assertEqual(len(cat), 161)


if __name__ == "__main__":
    unittest.main()
