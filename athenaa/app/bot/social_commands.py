"""
Modul terdedikasi untuk grup /social (25/25 subcommand) & /emote (13 subcommand) — Athenaa v1.5.1.
Mencakup:
- Pet-Pet GIF tangan manusia asli pada /social pat (pet-pet-gif + fallback Popcat/SRA/NEKOSBEST)
- 23 aksi GIF sosial + profile + rep (tepat 25/25 batas subcommand Discord)
- Tombol balas balik khusus target (SocialReplyBackView) di semua 23 aksi /social
- Pencatatan counter interaksi sosial di SQLite (tampil di footer embed & /social profile)
- Grup /emote terpisah (13 ekspresi solo NEKOSBEST)
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.config import APP_VERSION

try:
    import discord
    from discord import app_commands
    DISCORD_AVAILABLE = True
except ImportError:  # pragma: no cover
    discord = None  # type: ignore
    app_commands = None  # type: ignore
    DISCORD_AVAILABLE = False

NEKOSBEST_USER_AGENT = "AthenaaBot (https://bot.athenaa.my.id)"

_NEKOSBEST_FALLBACKS: Dict[str, str] = {
    "kabedon": "blush",
    "bonk": "slap",
    "angry": "pout",
    "salute": "nod",
    "sip": "happy",
    "tableflip": "yeet",
}

SOCIAL_ACTIONS: Dict[str, Tuple[str, str, str, str]] = {
    "hug": ("🤗", "memeluk hangat", "🤗 Peluk Balik", "Kirim pelukan hangat ke member"),
    "pat": ("🫶", "mengusap kepala", "🫶 Pat-Pat Balik", "Generate GIF animasi tangan Pet-Pet pakai avatar member"),
    "poke": ("👉", "mencolek iseng", "👉 Colek Balik", "Colek iseng teman di chat"),
    "highfive": ("🙌", "tos semangat dengan", "🙌 Tos Balik", "Tos semangat bareng teman"),
    "slap": ("🖐️", "menampar", "🖐️ Tampar Balik", "Tampar teman di chat dengan GIF reaksi"),
    "wave": ("👋", "melambaikan tangan ke", "👋 Balas Lambaian", "Lambaikan tangan menyapa member"),
    "cry": ("😭", "menangis dramatis di depan", "😭 Tenangkan Balik", "Ekspresi menangis dramatis ke member"),
    "blush": ("😳", "tersipu malu melihat", "😳 Goda Balik", "Ekspresi tersipu malu melihat member"),
    "dance": ("💃", "joget asik bareng", "💃 Joget Balik", "Joget seru bareng teman di chat"),
    "wink": ("😉", "mengedipkan mata ke", "😉 Kedip Balik", "Kedipkan mata ke member"),
    "kiss": ("😘", "mencium manis", "😘 Cium Balik", "Kirim ciuman manis ke member"),
    "cuddle": ("🫂", "berpelukan manja dengan", "🫂 Cuddle Balik", "Berpelukan hangat dan nyaman bareng teman"),
    "handhold": ("🤝", "menggenggam tangan", "🤝 Genggam Balik", "Genggam tangan member dengan hangat"),
    "feed": ("🍰", "menyuapi", "🍰 Suapi Balik", "Suapi makanan enak ke member"),
    "tickle": ("😆", "menggelitik", "😆 Gelitik Balik", "Gelitik iseng teman di chat"),
    "kabedon": ("💥", "melakukan kabedon ke", "💥 Kabedon Balik", "Lakukan aksi kabedon dramatis ke member"),
    "bite": ("🦷", "menggigit gemas", "🦷 Gigit Balik", "Gigit gemas teman di chat"),
    "bonk": ("🔨", "menge-bonk kepala", "🔨 Bonk Balik", "Bonk kepala teman yang terlalu halu"),
    "punch": ("👊", "meninju", "👊 Tinju Balik", "Layangkan tinju anime ke member"),
    "kick": ("🦵", "menendang", "🦵 Tendang Balik", "Layangkan tendangan anime ke member"),
    "yeet": ("🚀", "melempar jauh", "🚀 Yeet Balik", "Lempar teman jauh-jauh ke angkasa"),
    "smug": ("😏", "menyeringai bangga ke", "😏 Smug Balik", "Ekspresi menyeringai penuh percaya diri"),
    "baka": ("💢", "memanggil baka ke", "💢 Balas Baka", "Panggil temanmu baka bergaya anime"),
}

EMOTE_ACTIONS: Dict[str, Tuple[str, str, str]] = {
    "facepalm": ("🤦", "menepuk jidat tidak habis pikir", "Ekspresi tepuk jidat (facepalm)"),
    "pout": ("😤", "cemberut ngambek", "Ekspresi cemberut manis (pout)"),
    "stare": ("👀", "menatap tajam dalam diam", "Ekspresi menatap tajam (stare)"),
    "angry": ("😠", "sedang kesal membara", "Ekspresi marah bergaya anime"),
    "laugh": ("😂", "tertawa terbahak-bahak", "Ekspresi tertawa lepas (laugh)"),
    "shrug": ("🤷", "mengangkat bahu pasrah", "Ekspresi angkat bahu santai (shrug)"),
    "salute": ("🫡", "memberi hormat penuh respek", "Ekspresi hormat tegas (salute)"),
    "sleep": ("😴", "ketiduran pulas", "Ekspresi tidur nyenyak (sleep)"),
    "yawn": ("🥱", "menguap ngantuk berat", "Ekspresi menguap ngantuk (yawn)"),
    "lurk": ("🕵️", "diam-diam mengintip dari balik layar", "Ekspresi diam-diam menyimak (lurk)"),
    "sip": ("🍵", "menyeruput minuman dengan santai", "Ekspresi menyeruput teh/kopi santai (sip)"),
    "tableflip": ("(╯°□°)╯︵ ┻━┻", "membalikkan meja penuh emosi", "Ekspresi balik meja penuh drama (tableflip)"),
    "thumbsup": ("👍", "mengacungkan jempol mantap", "Ekspresi jempol setuju (thumbsup)"),
}


def check_reply_back_permission(clicker_id: int, expected_target_id: int) -> Tuple[bool, str]:
    """Pastikan hanya user target yang boleh menekan tombol balas balik."""
    if int(clicker_id) != int(expected_target_id):
        return False, f"Tombol balas ini khusus untuk <@{expected_target_id}> saja!"
    return True, "OK"


def _fetch_nekosbest_once(endpoint: str, timeout: float = 6.0) -> Optional[str]:
    req = urllib.request.Request(
        f"https://nekos.best/api/v2/{endpoint}",
        headers={"User-Agent": NEKOSBEST_USER_AGENT},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    results = data.get("results") if isinstance(data, dict) else None
    if isinstance(results, list) and results and isinstance(results[0], dict):
        url = str(results[0].get("url") or "").strip()
        if url.startswith(("http://", "https://")):
            return url
    return None


def fetch_social_reaction_gif(action: str) -> Optional[str]:
    """Mengambil GIF reaksi anime asli dari API publik nekos.best (tanpa API key)."""
    act = re.sub(r"[^a-z]", "", (action or "").lower())
    if not act:
        return None
    candidates = [act]
    fb = _NEKOSBEST_FALLBACKS.get(act)
    if fb and fb not in candidates:
        candidates.append(fb)
    for ep in candidates:
        try:
            url = _fetch_nekosbest_once(ep, timeout=6.0)
            if url:
                return url
        except Exception:
            continue
    return None


def generate_petpet_gif(avatar_bytes: bytes, avatar_url: str = "") -> Optional[bytes]:
    """
    Membuat GIF animasi Pet-Pet asli bergaya tangan manusia realistis (seperti meme Tenor)
    memakai avatar Discord user target:
    - Tier 1: library `pet-pet-gif` (5-frame sprite tangan manusia asli, lokal ~30ms).
    - Tier 2: API publik `popcat.xyz/pet` & `some-random-api.com` (fallback langsung dari URL avatar).
    """
    if avatar_bytes:
        try:
            from PIL import Image  # type: ignore
            if not hasattr(Image, "ANTIALIAS") and hasattr(Image, "Resampling"):
                Image.ANTIALIAS = Image.Resampling.LANCZOS  # type: ignore[attr-defined]
            from petpetgif import petpet  # type: ignore
            src_buf = io.BytesIO(avatar_bytes)
            out_buf = io.BytesIO()
            petpet.make(src_buf, out_buf)
            data = out_buf.getvalue()
            if data and data.startswith(b"GIF"):
                return data
        except Exception:
            pass

    av_u = (avatar_url or "").strip()
    if av_u.startswith(("http://", "https://")):
        for api_tpl in (
            f"https://api.popcat.xyz/pet?image={urllib.parse.quote(av_u, safe='')}",
            f"https://api.some-random-api.com/premium/petpet?avatar={urllib.parse.quote(av_u, safe='')}",
        ):
            try:
                req = urllib.request.Request(
                    api_tpl,
                    headers={"User-Agent": NEKOSBEST_USER_AGENT},
                    method="GET",
                )
                with urllib.request.urlopen(req, timeout=7.0) as resp:
                    raw = resp.read()
                    if raw and raw.startswith(b"GIF") and len(raw) > 2048:
                        return raw
            except Exception:
                continue

    return None


def _build_social_footer(
    pair_count: int,
    actor_name: str,
    target_name: str,
    is_petpet: bool = False,
) -> str:
    prefix = "Pet-Pet GIF" if is_petpet else "Athenaa Social"
    if pair_count > 0:
        return f"{prefix} • Interaksi #{pair_count} ({actor_name} -> {target_name}) • v{APP_VERSION}"
    return f"{prefix} • Athenaa v{APP_VERSION}"


def _build_social_reply_view_class(discord_mod: Any) -> type:
    """Bangun kelas SocialReplyBackView terhadap modul discord (nyata maupun mock test)."""

    class SocialReplyBackView(discord_mod.ui.View):
        def __init__(
            self,
            *,
            action: str,
            actor: Any,
            target: Any,
            db_manager: Any,
            make_embed: Callable,
            timeout: float = 300.0,
        ) -> None:
            super().__init__(timeout=timeout)
            self.action = action
            self.actor = actor
            self.target = target
            self.actor_id = int(actor.id)
            self.target_id = int(target.id)
            self.db_manager = db_manager
            self.make_embed = make_embed
            self.used = False

            _icon, _verb, btn_label, _desc = SOCIAL_ACTIONS[action]
            parent_view = self

            class _SocialReplyButton(discord_mod.ui.Button):
                async def callback(self, interaction: discord.Interaction) -> None:
                    await parent_view._on_reply_click(interaction)

            self.reply_btn = _SocialReplyButton(
                label=btn_label[:80],
                style=discord_mod.ButtonStyle.secondary,
                custom_id=f"athenaa_social_reply:{action}:{self.actor_id}:{self.target_id}"[:100],
            )
            self.add_item(self.reply_btn)

        async def _on_reply_click(self, interaction: Any) -> None:
            allowed, deny_msg = check_reply_back_permission(interaction.user.id, self.target_id)
            if not allowed:
                await interaction.response.send_message(deny_msg, ephemeral=True)
                return
            if self.used:
                await interaction.response.send_message("Balasan ini sudah digunakan.", ephemeral=True)
                return

            self.used = True
            self.reply_btn.disabled = True
            self.stop()

            try:
                await interaction.response.edit_message(view=self)
            except Exception:
                try:
                    await interaction.response.defer()
                except Exception:
                    pass

            emoji_icon, verb_id, _btn_label, _desc = SOCIAL_ACTIONS[self.action]
            guild_id = str(getattr(interaction.guild, "id", None) or "global")
            pair_count = 0
            try:
                pair_count = self.db_manager.record_social_interaction(
                    guild_id,
                    str(interaction.user.id),
                    str(self.actor.id),
                    self.action,
                )
            except Exception:
                pair_count = 0

            next_view = SocialReplyBackView(
                action=self.action,
                actor=interaction.user,
                target=self.actor,
                db_manager=self.db_manager,
                make_embed=self.make_embed,
            )

            if self.action == "pat":
                try:
                    av_asset = self.actor.display_avatar.with_format("png").with_size(256)
                    av_url = av_asset.url
                    av_bytes = await av_asset.read()
                    gif_bytes = await asyncio.to_thread(generate_petpet_gif, av_bytes, av_url)
                    if gif_bytes:
                        f_gif = discord_mod.File(io.BytesIO(gif_bytes), filename="petpet.gif")
                        emb = self.make_embed(
                            title=f"{emoji_icon} Pet-Pet Balik untuk {self.actor.display_name}",
                            description=f"{interaction.user.mention} {verb_id} {self.actor.mention} balik!",
                            color=0xC4A4DA,
                            category_label="Athenaa Social • Pet-Pet GIF",
                        )
                        emb.set_image(url="attachment://petpet.gif")
                        emb.set_footer(
                            text=_build_social_footer(
                                pair_count, interaction.user.display_name, self.actor.display_name, is_petpet=True
                            )
                        )
                        await interaction.followup.send(embed=emb, file=f_gif, view=next_view)
                        return
                except Exception:
                    pass

            gif_url = await asyncio.to_thread(fetch_social_reaction_gif, self.action)
            emb = self.make_embed(
                title=f"{emoji_icon} {interaction.user.display_name} membalas!",
                description=f"{interaction.user.mention} {verb_id} {self.actor.mention} balik!",
                color=0xC4A4DA,
                category_label="Athenaa Social",
                thumbnail_url=getattr(self.actor.display_avatar, "url", ""),
            )
            if gif_url:
                emb.set_image(url=gif_url)
            emb.set_footer(
                text=_build_social_footer(pair_count, interaction.user.display_name, self.actor.display_name)
            )
            await interaction.followup.send(embed=emb, view=next_view)

    return SocialReplyBackView


if DISCORD_AVAILABLE:
    SocialReplyBackView = _build_social_reply_view_class(discord)
else:  # pragma: no cover
    SocialReplyBackView = None  # type: ignore


def build_social_and_emote_catalog_entries() -> List[Dict[str, Any]]:
    """Kembalikan entri katalog terstruktur untuk /social (25) dan /emote (13)."""
    entries: List[Dict[str, Any]] = []
    for act, (_icon, _verb, _reply_lbl, desc) in SOCIAL_ACTIONS.items():
        entries.append({
            "name": f"/social {act}",
            "category": "Social",
            "description": desc,
            "arguments": ["user"],
            "cooldown": "No cooldown",
            "needs_permission": False,
            "exp_reward": False,
        })
    entries.append({
        "name": "/social profile",
        "category": "Social",
        "description": "Lihat kartu profil gabungan Level EXP, Reputasi & Counter Interaksi Sosial",
        "arguments": ["user"],
        "cooldown": "No cooldown",
        "needs_permission": False,
        "exp_reward": False,
    })
    entries.append({
        "name": "/social rep",
        "category": "Social",
        "description": "Berikan +1 poin reputasi harian ke teman server",
        "arguments": ["user"],
        "cooldown": "24h cooldown",
        "needs_permission": False,
        "exp_reward": False,
    })
    for emo, (_icon, _verb, desc) in EMOTE_ACTIONS.items():
        entries.append({
            "name": f"/emote {emo}",
            "category": "Emote",
            "description": desc,
            "arguments": [],
            "cooldown": "No cooldown",
            "needs_permission": False,
            "exp_reward": False,
        })
    return entries


def register_social_and_emote_commands(
    bot: Any,
    db_manager: Any,
    make_embed: Callable,
    discord_mod: Any = None,
    app_commands_mod: Any = None,
) -> Tuple[Any, Any]:
    """Daftarkan grup /social (25/25) dan /emote (13/25) ke bot.tree."""
    d_mod = discord_mod or discord
    ac_mod = app_commands_mod or app_commands
    if d_mod is None or ac_mod is None:
        return None, None

    reply_view_cls = SocialReplyBackView if d_mod is discord else _build_social_reply_view_class(d_mod)

    social_group = ac_mod.Group(
        name="social",
        description="23 interaksi sosial GIF, Pet-Pet avatar, tombol balas balik, profil & reputasi",
    )

    def _register_social_action(cmd_name: str, emoji_icon: str, verb_id: str, short_desc: str) -> None:
        @social_group.command(name=cmd_name, description=short_desc[:100])
        async def _social_action(interaction: discord.Interaction, user: Optional[discord.Member] = None) -> None:
            await interaction.response.defer()
            target_member = user or interaction.user
            target_txt = user.mention if user else "semua orang di sini"
            is_other_human = (
                user is not None
                and int(user.id) != int(interaction.user.id)
                and not bool(getattr(user, "bot", False))
            )

            pair_count = 0
            if user is not None and int(user.id) != int(interaction.user.id):
                guild_id = str(getattr(interaction.guild, "id", None) or "global")
                try:
                    pair_count = db_manager.record_social_interaction(
                        guild_id,
                        str(interaction.user.id),
                        str(user.id),
                        cmd_name,
                    )
                except Exception:
                    pair_count = 0

            reply_view = (
                reply_view_cls(
                    action=cmd_name,
                    actor=interaction.user,
                    target=user,
                    db_manager=db_manager,
                    make_embed=make_embed,
                )
                if is_other_human
                else None
            )

            if cmd_name == "pat":
                try:
                    av_asset = target_member.display_avatar.with_format("png").with_size(256)
                    av_url = av_asset.url
                    av_bytes = await av_asset.read()
                    gif_bytes = await asyncio.to_thread(generate_petpet_gif, av_bytes, av_url)
                    if gif_bytes:
                        f_gif = d_mod.File(io.BytesIO(gif_bytes), filename="petpet.gif")
                        emb = make_embed(
                            title=f"{emoji_icon} Pet-Pet untuk {target_member.display_name}",
                            description=f"{interaction.user.mention} {verb_id} {target_txt}!",
                            color=0xC4A4DA,
                            category_label="Athenaa Social • Pet-Pet GIF",
                        )
                        emb.set_image(url="attachment://petpet.gif")
                        emb.set_footer(
                            text=_build_social_footer(
                                pair_count, interaction.user.display_name, target_member.display_name, is_petpet=True
                            )
                        )
                        send_kwargs: Dict[str, Any] = {"embed": emb, "file": f_gif}
                        if reply_view is not None:
                            send_kwargs["view"] = reply_view
                        await interaction.followup.send(**send_kwargs)
                        return
                except Exception:
                    pass

            gif_url = await asyncio.to_thread(fetch_social_reaction_gif, cmd_name)
            emb = make_embed(
                title=f"{emoji_icon} {interaction.user.display_name}",
                description=f"{interaction.user.mention} {verb_id} {target_txt}!",
                color=0xC4A4DA,
                category_label="Athenaa Social",
                thumbnail_url=target_member.display_avatar.url if user else "",
            )
            if gif_url:
                emb.set_image(url=gif_url)
            emb.set_footer(
                text=_build_social_footer(pair_count, interaction.user.display_name, target_member.display_name)
            )
            send_kwargs = {"embed": emb}
            if reply_view is not None:
                send_kwargs["view"] = reply_view
            await interaction.followup.send(**send_kwargs)

    for _s_name, (_s_icon, _s_verb, _s_reply, _s_desc) in SOCIAL_ACTIONS.items():
        _register_social_action(_s_name, _s_icon, _s_verb, _s_desc)

    @social_group.command(name="profile", description="Lihat kartu profil Level EXP, Reputasi & Counter Interaksi Sosial")
    async def social_profile(interaction: discord.Interaction, user: Optional[discord.Member] = None) -> None:
        if not interaction.guild:
            await interaction.response.send_message("Hanya bisa dipakai di dalam server.", ephemeral=True)
            return
        target = user or interaction.user
        gid = str(interaction.guild.id)
        uid = str(target.id)
        lvl, xp, rep_cnt = 1, 0, 0
        summary: Dict[str, Any] = {
            "sent_total": 0,
            "received_total": 0,
            "top_received_action": None,
            "top_sent_action": None,
            "top_partner_id": None,
            "top_partner_count": 0,
        }
        try:
            with db_manager.transaction() as conn:
                row = conn.execute(
                    "SELECT level, current_exp FROM level_profiles WHERE guild_id = ? AND user_id = ?",
                    (gid, uid),
                ).fetchone()
                if row:
                    lvl, xp = int(row["level"] or 1), int(row["current_exp"] or 0)
            rep_cnt = db_manager.get_user_reputation(gid, uid)
            summary = db_manager.get_social_interaction_summary(gid, uid)
        except Exception:
            pass

        top_recv_txt = (
            f"`/social {summary['top_received_action'][0]}` ({summary['top_received_action'][1]}x)"
            if summary.get("top_received_action")
            else "Belum ada"
        )
        top_partner_txt = (
            f"<@{summary['top_partner_id']}> ({summary['top_partner_count']}x)"
            if summary.get("top_partner_id")
            else "Belum ada"
        )

        emb = make_embed(
            title=f"Profil Sosial — {target.display_name}",
            description=(
                f"Level **{lvl}** • Total **{xp:,} EXP** • Reputasi: **+{rep_cnt} Rep**\n\n"
                f"**Statistik Interaksi Sosial**\n"
                f"> Terkirim: **{summary['sent_total']}x** • Diterima: **{summary['received_total']}x**\n"
                f"> Aksi Paling Sering Diterima: {top_recv_txt}\n"
                f"> Partner Interaksi Terbanyak: {top_partner_txt}"
            ),
            color=0x9E7EB5,
            category_label=f"Athenaa Social Profile • v{APP_VERSION}",
            thumbnail_url=target.display_avatar.url,
        )
        await interaction.response.send_message(embed=emb)

    @social_group.command(name="rep", description="Berikan +1 poin reputasi harian ke teman server")
    async def social_rep(interaction: discord.Interaction, user: discord.Member) -> None:
        if not interaction.guild:
            await interaction.response.send_message("Hanya bisa dipakai di dalam server.", ephemeral=True)
            return
        if user.bot or user.id == interaction.user.id:
            await interaction.response.send_message("Kamu tidak bisa memberi reputasi ke diri sendiri atau bot.", ephemeral=True)
            return
        ok, info_msg, new_total = db_manager.give_user_reputation(
            guild_id=str(interaction.guild.id),
            giver_id=str(interaction.user.id),
            receiver_id=str(user.id),
        )
        if not ok:
            await interaction.response.send_message(info_msg, ephemeral=True)
            return
        await interaction.response.send_message(
            embed=make_embed(
                title="Reputasi Bertambah!",
                description=f"{interaction.user.mention} memberikan **+1 Rep** kepada {user.mention} (Total: **{new_total} Rep**).",
                color=0x34D399,
                category_label="Athenaa Social",
            )
        )

    emote_group = ac_mod.Group(
        name="emote",
        description="13 ekspresi GIF anime solo dari NEKOSBEST (facepalm, pout, stare, laugh, dll.)",
    )

    def _register_emote_action(cmd_name: str, emoji_icon: str, verb_id: str, short_desc: str) -> None:
        @emote_group.command(name=cmd_name, description=short_desc[:100])
        async def _emote_action(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            gif_url = await asyncio.to_thread(fetch_social_reaction_gif, cmd_name)
            emb = make_embed(
                title=f"{emoji_icon} {interaction.user.display_name}",
                description=f"{interaction.user.mention} {verb_id}!",
                color=0xC4A4DA,
                category_label=f"Athenaa Emote • v{APP_VERSION}",
            )
            if gif_url:
                emb.set_image(url=gif_url)
            await interaction.followup.send(embed=emb)

    for _e_name, (_e_icon, _e_verb, _e_desc) in EMOTE_ACTIONS.items():
        _register_emote_action(_e_name, _e_icon, _e_verb, _e_desc)

    bot.tree.add_command(social_group)
    bot.tree.add_command(emote_group)
    return social_group, emote_group
