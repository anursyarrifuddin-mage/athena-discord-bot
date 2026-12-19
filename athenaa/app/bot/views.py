"""
Modul Discord UI Views & Select Components yang diekstrak dari client.py (Athenaa v1.5.1).
Mengimpor _make_embed & _format_mmss dari app.bot.helpers sehingga bebas NameError saat runtime.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, List

try:
    import discord
except ImportError:  # pragma: no cover
    from app.bot.helpers import discord  # type: ignore

from app.bot.helpers import _format_mmss, _make_embed
from app.config import settings
from app.services.music_service import TrackCandidate
from app.services.queue_service import queue_service as default_queue_service

logger = logging.getLogger("athenaa.bot.views")


class SearchTrackSelect(discord.ui.Select):
    """Dropdown pemilihan lagu langsung pada output command /search."""

    def __init__(
        self,
        guild_id: str,
        tracks: List[TrackCandidate],
        bot_ref: Any = None,
    ) -> None:
        self.guild_id = str(guild_id)
        self.tracks = list(tracks[:10])
        self.bot_ref = bot_ref
        options = []
        for idx, tr in enumerate(self.tracks, start=1):
            dur = _format_mmss(tr.duration_sec)
            lbl = f"#{idx} {tr.title}"[:95]
            desc = f"{tr.artist} • {dur} (Klik untuk langsung putar)"[:95]
            options.append(
                discord.SelectOption(
                    label=lbl,
                    value=str(idx - 1),
                    emoji="🎵",
                    description=desc,
                )
            )
        super().__init__(
            placeholder="🎵 Pilih lagu dari hasil pencarian untuk langsung diputar...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        idx_sel = int(self.values[0]) if self.values and str(self.values[0]).isdigit() else 0
        if idx_sel < 0 or idx_sel >= len(self.tracks):
            return
        chosen = self.tracks[idx_sel]
        user_vc = (
            interaction.user.voice.channel
            if isinstance(interaction.user, discord.Member) and interaction.user.voice
            else None
        )
        if not user_vc:
            await interaction.response.send_message(
                embed=_make_embed(
                    title="🔊 Masuk ke Voice Channel Dulu Yuk!",
                    description="Kamu harus masuk ke **Voice Channel** di server ini dulu sebelum memilih lagu untuk diputar.",
                    color=0xEF4444,
                    category_label="Athenaa Voice Guard",
                ),
                ephemeral=True,
            )
            return

        bot_vc = interaction.guild.voice_client if interaction.guild else None
        if bot_vc and bot_vc.is_connected() and bot_vc.channel and bot_vc.channel.id != user_vc.id:
            humans = [m for m in bot_vc.channel.members if not m.bot]
            if humans:
                await interaction.response.send_message(
                    embed=_make_embed(
                        title="🔒 Bot Sedang Dipakai di Voice Channel Lain",
                        description=f"Athenaa sedang memutar musik di **{bot_vc.channel.name}**. Silakan gabung ke sana ya!",
                        color=0xF59E0B,
                    ),
                    ephemeral=True,
                )
                return
            else:
                try:
                    await bot_vc.move_to(user_vc)
                except Exception:
                    pass

        await interaction.response.defer()
        uid = str(interaction.user.id)
        uname = interaction.user.display_name
        q_svc = getattr(self.bot_ref, "queue_service", None) or default_queue_service
        st = q_svc.get_state(self.guild_id)
        st.voice_channel_id = str(user_vc.id)
        st.voice_channel_name = user_vc.name
        if self.bot_ref is not None and getattr(interaction, "channel_id", None):
            self.bot_ref._music_text_channel_ids[self.guild_id] = str(interaction.channel_id)
            asyncio.create_task(self.bot_ref.ensure_voice_connected(self.guild_id, st.voice_channel_id, uid))

        should_play_now = (
            self.bot_ref._is_unplayed_seed_track(self.guild_id, st)
            if self.bot_ref is not None and hasattr(self.bot_ref, "_is_unplayed_seed_track")
            else (st.current_track is None or not st.is_playing)
        )
        item, started = q_svc.add_track(
            guild_id=self.guild_id,
            title=chosen.title,
            artist=chosen.artist,
            album=chosen.album or "YouTube Music",
            duration_sec=chosen.duration_sec,
            source_type=chosen.source_type,
            source_url=chosen.source_url,
            stream_url=chosen.stream_url,
            thumbnail_url=chosen.thumbnail_url,
            requester_id=uid,
            requester_name=uname,
            play_now=should_play_now,
        )
        if self.bot_ref is not None:
            if started or should_play_now:
                asyncio.create_task(self.bot_ref.start_or_sync_voice_playback(self.guild_id, uid))
            else:
                asyncio.create_task(self.bot_ref._notify_web(self.guild_id))

        emb = _make_embed(
            title=f"🎧 Diputar dari Pencarian: {item.title}" if (started or should_play_now) else f"➕ Ditambahkan ke Antrean (#{item.position})",
            description=f"> 🎵 **Judul:** **{item.title}**\n> 🎤 **Penyanyi:** {item.artist}\n> ⏱️ **Durasi:** `{_format_mmss(item.duration_sec)}`",
            color=0x9E7EB5,
            category_label=f"Athenaa Search Player • Voice: {st.voice_channel_name}",
            thumbnail_url=item.thumbnail_url,
        )
        await interaction.followup.send(embed=emb)


class SearchTrackSelectView(discord.ui.View):
    """View interaktif di bawah hasil /search untuk langsung klik & putar lagu."""

    def __init__(self, guild_id: str, tracks: List[TrackCandidate], bot_ref: Any = None) -> None:
        super().__init__(timeout=180)
        if tracks:
            self.add_item(SearchTrackSelect(guild_id, tracks, bot_ref=bot_ref))
