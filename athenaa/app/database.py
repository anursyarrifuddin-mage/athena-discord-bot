"""
Modul Database & Migrasi Skema Aman (SQLite + SQLAlchemy Compatible).
Mendukung operasi sinkron dan asinkron menggunakan sqlite3 stdlib dan SQLAlchemy
dengan pembuatan skema idempoten (CREATE TABLE IF NOT EXISTS) tanpa menghapus data lama.
Default Autoplay = 0 (Nonaktif) dan Mode 24/7 = 0 (Nonaktif).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Optional

from app.config import settings

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA cache_size = -4000;
PRAGMA temp_store = MEMORY;

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id TEXT PRIMARY KEY,
    guild_name TEXT NOT NULL,
    music_channel_id TEXT DEFAULT '',
    task_channel_id TEXT DEFAULT '',
    dj_role_id TEXT DEFAULT '',
    moodle_ics_url_encrypted TEXT DEFAULT '',
    moodle_last_sync TEXT DEFAULT '',
    classroom_connected INTEGER DEFAULT 0,
    classroom_last_sync TEXT DEFAULT '',
    reminder_days_before INTEGER DEFAULT 3,
    timezone TEXT DEFAULT 'Asia/Jakarta',
    idle_timeout_seconds INTEGER DEFAULT 300,
    mode_247 INTEGER DEFAULT 0,
    autoplay INTEGER DEFAULT 0,
    exp_cooldown_seconds INTEGER DEFAULT 60,
    exp_per_message INTEGER DEFAULT 15,
    max_attachment_mb INTEGER DEFAULT 15,
    automod_badwords_enabled INTEGER NOT NULL DEFAULT 0,
    automod_badwords_list TEXT DEFAULT 'slot gacor,judol,depo pulsa,maxwin',
    automod_antilink_enabled INTEGER NOT NULL DEFAULT 0,
    automod_antispam_enabled INTEGER NOT NULL DEFAULT 0,
    welcome_enabled INTEGER NOT NULL DEFAULT 0,
    welcome_channel_id TEXT DEFAULT '',
    welcome_message TEXT DEFAULT 'Selamat datang {user} di **{server}**! Semoga betah ya (Member #{count}).',
    goodbye_enabled INTEGER NOT NULL DEFAULT 0,
    goodbye_message TEXT DEFAULT 'Sampai jumpa **{user}**, terima kasih sudah bergabung di {server}.',
    autorole_id TEXT DEFAULT '',
    modlog_channel_id TEXT DEFAULT '',
    ai_chat_enabled INTEGER NOT NULL DEFAULT 1,
    announce_next_track INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    display_name TEXT NOT NULL,
    avatar_url TEXT DEFAULT '',
    preferred_locale TEXT DEFAULT 'id-ID',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS music_sessions (
    guild_id TEXT PRIMARY KEY,
    voice_channel_id TEXT DEFAULT '',
    voice_channel_name TEXT DEFAULT 'General Voice',
    host_user_id TEXT DEFAULT '',
    host_username TEXT DEFAULT '',
    current_item_id TEXT DEFAULT '',
    is_playing INTEGER DEFAULT 0,
    is_paused INTEGER DEFAULT 0,
    position_sec INTEGER DEFAULT 0,
    volume INTEGER DEFAULT 80,
    loop_mode TEXT DEFAULT 'off',
    autoplay INTEGER DEFAULT 0,
    mode_247 INTEGER DEFAULT 0,
    active_radio_name TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (guild_id) REFERENCES guild_settings(guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS queue_items (
    item_id TEXT PRIMARY KEY,
    guild_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT DEFAULT '',
    duration_sec INTEGER DEFAULT 0,
    source_type TEXT NOT NULL,
    source_url TEXT NOT NULL,
    stream_url TEXT DEFAULT '',
    thumbnail_url TEXT DEFAULT '',
    requester_id TEXT NOT NULL,
    requester_name TEXT NOT NULL,
    added_at TEXT NOT NULL,
    FOREIGN KEY (guild_id) REFERENCES guild_settings(guild_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_queue_guild_pos ON queue_items(guild_id, position);

CREATE TABLE IF NOT EXISTS favorites (
    favorite_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT DEFAULT '',
    duration_sec INTEGER DEFAULT 0,
    source_type TEXT NOT NULL,
    source_url TEXT NOT NULL,
    thumbnail_url TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(user_id, source_url)
);

CREATE TABLE IF NOT EXISTS playlists (
    playlist_id TEXT PRIMARY KEY,
    guild_id TEXT NOT NULL,
    owner_user_id TEXT NOT NULL,
    owner_username TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlist_items (
    id TEXT PRIMARY KEY,
    playlist_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT DEFAULT '',
    duration_sec INTEGER DEFAULT 0,
    source_type TEXT NOT NULL,
    source_url TEXT NOT NULL,
    thumbnail_url TEXT DEFAULT '',
    FOREIGN KEY (playlist_id) REFERENCES playlists(playlist_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    guild_id TEXT NOT NULL,
    external_uid TEXT DEFAULT '',
    course_name TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'manual',
    deadline_iso TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Jakarta',
    source_url TEXT DEFAULT '',
    is_completed INTEGER DEFAULT 0,
    completed_by TEXT DEFAULT '',
    completed_at TEXT DEFAULT '',
    created_by TEXT NOT NULL,
    last_synced_at TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (guild_id) REFERENCES guild_settings(guild_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tasks_guild_deadline ON tasks(guild_id, deadline_iso);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_guild_ext_uid
    ON tasks(guild_id, external_uid) WHERE external_uid != '';

CREATE TABLE IF NOT EXISTS task_attachments (
    attachment_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    uploaded_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reminder_deliveries (
    delivery_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    status TEXT NOT NULL,
    UNIQUE(task_id, stage),
    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS integration_connections (
    connection_id TEXT PRIMARY KEY,
    guild_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL,
    encrypted_credentials TEXT DEFAULT '',
    last_sync_at TEXT DEFAULT '',
    last_error TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(guild_id, provider)
);

CREATE TABLE IF NOT EXISTS level_profiles (
    guild_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    username TEXT NOT NULL,
    display_name TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 1,
    current_exp INTEGER NOT NULL DEFAULT 0,
    total_messages INTEGER NOT NULL DEFAULT 0,
    last_exp_at TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS afk_statuses (
    guild_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    username TEXT NOT NULL,
    reason TEXT NOT NULL,
    started_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS web_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    username TEXT NOT NULL,
    role TEXT NOT NULL,
    csrf_token TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discord_sessions (
    user_id TEXT PRIMARY KEY,
    session_token TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    discord_tag TEXT NOT NULL,
    role_label TEXT NOT NULL,
    is_owner INTEGER NOT NULL DEFAULT 0,
    has_dj_role INTEGER NOT NULL DEFAULT 0,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discord_user_sessions (
    session_token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    username TEXT NOT NULL,
    discord_tag TEXT NOT NULL,
    role_label TEXT NOT NULL,
    is_owner INTEGER NOT NULL DEFAULT 0,
    has_dj_role INTEGER NOT NULL DEFAULT 0,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_discord_user_sessions_uid ON discord_user_sessions(user_id, created_at ASC);


CREATE TABLE IF NOT EXISTS ai_channel_chat_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    user_name TEXT NOT NULL,
    user_message TEXT NOT NULL,
    bot_reply TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_chat_mem_channel ON ai_channel_chat_memory(channel_id, id DESC);


CREATE TABLE IF NOT EXISTS music_wrapped_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    track_title TEXT NOT NULL,
    track_artist TEXT NOT NULL,
    video_id TEXT DEFAULT '',
    duration_sec INTEGER NOT NULL DEFAULT 0,
    requester_id TEXT DEFAULT '',
    requester_name TEXT DEFAULT '',
    played_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_music_wrapped_guild ON music_wrapped_history(guild_id, played_at DESC);

CREATE TABLE IF NOT EXISTS user_reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    remind_at TEXT NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_reminders_due ON user_reminders(notified, remind_at);


CREATE TABLE IF NOT EXISTS user_reputations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    giver_id TEXT NOT NULL,
    receiver_id TEXT NOT NULL,
    given_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_rep_receiver ON user_reputations(guild_id, receiver_id);
CREATE INDEX IF NOT EXISTS idx_user_rep_giver ON user_reputations(guild_id, giver_id, given_at DESC);

CREATE TABLE IF NOT EXISTS social_interactions (
    guild_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    action TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, actor_id, target_id, action)
);
CREATE INDEX IF NOT EXISTS idx_social_inter_actor ON social_interactions(guild_id, actor_id);
CREATE INDEX IF NOT EXISTS idx_social_inter_target ON social_interactions(guild_id, target_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id TEXT PRIMARY KEY,
    guild_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class DatabaseManager:
    """Manajer koneksi SQLite dengan migrasi skema idempoten dan dukungan transaksi."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else settings.sqlite_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize_schema()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        conn = self.get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _safe_add_column(self, conn: sqlite3.Connection, table: str, column_def: str) -> None:
        col_name = column_def.split()[0]
        existing_cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col_name not in existing_cols:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
            except Exception:
                pass

    def initialize_schema(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.executescript(SCHEMA_SQL)

            self._safe_add_column(conn, "guild_settings", "dj_role_id TEXT DEFAULT ''")
            self._safe_add_column(conn, "guild_settings", "automod_badwords_enabled INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "automod_badwords_list TEXT DEFAULT 'slot gacor,judol,depo pulsa,maxwin'")
            self._safe_add_column(conn, "guild_settings", "automod_antilink_enabled INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "automod_antispam_enabled INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "welcome_enabled INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "welcome_channel_id TEXT DEFAULT ''")
            self._safe_add_column(conn, "guild_settings", "welcome_message TEXT DEFAULT 'Selamat datang {user} di **{server}**! Semoga betah ya (Member #{count}).'")
            self._safe_add_column(conn, "guild_settings", "goodbye_enabled INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "goodbye_message TEXT DEFAULT 'Sampai jumpa **{user}**, terima kasih sudah bergabung di {server}.'")
            self._safe_add_column(conn, "guild_settings", "autorole_id TEXT DEFAULT ''")
            self._safe_add_column(conn, "guild_settings", "modlog_channel_id TEXT DEFAULT ''")
            self._safe_add_column(conn, "guild_settings", "ai_chat_enabled INTEGER NOT NULL DEFAULT 1")
            self._safe_add_column(conn, "guild_settings", "announce_next_track INTEGER NOT NULL DEFAULT 1")
            self._safe_add_column(conn, "guild_settings", "music_247_mode INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "guild_settings", "music_autoleave_minutes INTEGER NOT NULL DEFAULT 5")
            self._safe_add_column(conn, "discord_sessions", "is_owner INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "discord_sessions", "has_dj_role INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "discord_sessions", "is_admin INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "discord_user_sessions", "is_owner INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "discord_user_sessions", "has_dj_role INTEGER NOT NULL DEFAULT 0")
            self._safe_add_column(conn, "discord_user_sessions", "is_admin INTEGER NOT NULL DEFAULT 0")

            dummy_guilds = ("109283746510293847", "209384756102938475")
            dummy_users = (
                "998877665544332211",
                "223344556677889900",
                "334455667788990011",
                "445566778899001122",
                "556677889900112233",
            )
            conn.executemany("DELETE FROM guild_settings WHERE guild_id = ?", [(g,) for g in dummy_guilds])
            conn.executemany("DELETE FROM discord_sessions WHERE user_id = ?", [(u,) for u in dummy_users])
            conn.executemany("DELETE FROM level_profiles WHERE user_id = ?", [(u,) for u in dummy_users])
            conn.executemany("DELETE FROM afk_statuses WHERE user_id = ?", [(u,) for u in dummy_users])
            conn.executemany("DELETE FROM favorites WHERE user_id = ?", [(u,) for u in dummy_users])
            conn.executemany("DELETE FROM playlists WHERE owner_user_id = ?", [(u,) for u in dummy_users])

            # Pastikan mode_247 dan autoplay nonaktif (0) secara default
            conn.execute("UPDATE guild_settings SET mode_247 = 0, autoplay = 0")
            conn.execute("UPDATE music_sessions SET mode_247 = 0, autoplay = 0")
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS system_migrations (migration_key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
                )
                mig_row = conn.execute(
                    "SELECT 1 FROM system_migrations WHERE migration_key = 'v52_redesign_reset'"
                ).fetchone()
                if not mig_row:
                    conn.execute("DELETE FROM reminder_deliveries")
                    conn.execute(
                        "INSERT INTO system_migrations (migration_key, applied_at) VALUES ('v52_redesign_reset', ?)",
                        (datetime.now(timezone.utc).isoformat(),),
                    )
            except Exception:
                pass

            conn.execute(
                """
                INSERT INTO guild_settings (
                    guild_id, guild_name, music_channel_id, task_channel_id,
                    dj_role_id, timezone, mode_247, autoplay, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'Asia/Jakarta', 0, 0, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    mode_247 = 0,
                    autoplay = 0,
                    guild_name = CASE
                        WHEN guild_settings.guild_name IN ('Athenaa Server Utama', 'Informatika & Musik Hub (Server Utama)')
                        THEN excluded.guild_name
                        ELSE guild_settings.guild_name
                    END,
                    task_channel_id = CASE
                        WHEN guild_settings.task_channel_id = '' OR guild_settings.task_channel_id = '1558142572164022362'
                        THEN excluded.task_channel_id
                        ELSE guild_settings.task_channel_id
                    END,
                    dj_role_id = CASE
                        WHEN guild_settings.dj_role_id = ''
                        THEN excluded.dj_role_id
                        ELSE guild_settings.dj_role_id
                    END
                """,
                (
                    settings.main_guild_id,
                    "TK1GACORKINK",
                    "1428666547701809159",
                    settings.task_reminder_channel_id,
                    settings.dj_role_id,
                    now_iso,
                ),
            )

            conn.execute(
                """
                INSERT INTO level_profiles (
                    guild_id, user_id, username, display_name, level, current_exp,
                    total_messages, last_exp_at, updated_at
                ) VALUES (?, ?, 'filisim', 'Aetheriaaa', 14, 340, 412, ?, ?)
                ON CONFLICT(guild_id, user_id) DO NOTHING
                """,
                (settings.main_guild_id, settings.owner_discord_id, now_iso, now_iso),
            )



    # =========================================================================
    # Athenaa v1.5.1: Server Music Wrapped Stats & Natural User Reminders
    # =========================================================================
    def record_music_play(
        self,
        guild_id: str,
        track_title: str,
        track_artist: str = "",
        video_id: str = "",
        duration_sec: int = 0,
        requester_id: str = "",
        requester_name: str = "",
    ) -> None:
        gid = str(guild_id or "").strip()
        title = str(track_title or "").strip()
        if not gid or not title:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO music_wrapped_history
                    (guild_id, track_title, track_artist, video_id, duration_sec, requester_id, requester_name, played_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    gid,
                    title[:180],
                    str(track_artist or "Unknown Artist")[:120],
                    str(video_id or "")[:32],
                    max(0, int(duration_sec or 0)),
                    str(requester_id or "")[:40],
                    str(requester_name or "Listener")[:80],
                    now_iso,
                ),
            )

    def get_guild_music_stats(self, guild_id: str, limit: int = 8) -> dict:
        gid = str(guild_id or "").strip()
        lim = max(1, min(20, int(limit or 8)))
        with self.transaction() as conn:
            totals = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(duration_sec), 0) AS total_sec FROM music_wrapped_history WHERE guild_id = ?",
                (gid,),
            ).fetchone()
            top_tracks = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT track_title AS title, track_artist AS artist, COUNT(*) AS plays,
                           COALESCE(SUM(duration_sec), 0) AS total_sec
                    FROM music_wrapped_history
                    WHERE guild_id = ?
                    GROUP BY LOWER(track_title), LOWER(track_artist)
                    ORDER BY plays DESC, total_sec DESC
                    LIMIT ?
                    """,
                    (gid, lim),
                ).fetchall()
            ]
            top_artists = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT track_artist AS artist, COUNT(*) AS plays
                    FROM music_wrapped_history
                    WHERE guild_id = ? AND TRIM(track_artist) != ''
                    GROUP BY LOWER(track_artist)
                    ORDER BY plays DESC
                    LIMIT ?
                    """,
                    (gid, lim),
                ).fetchall()
            ]
            top_requesters = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT requester_name AS name, requester_id AS user_id, COUNT(*) AS plays
                    FROM music_wrapped_history
                    WHERE guild_id = ? AND TRIM(requester_name) != '' AND LOWER(requester_name) NOT LIKE '%autoplay%'
                    GROUP BY COALESCE(NULLIF(requester_id, ''), LOWER(requester_name))
                    ORDER BY plays DESC
                    LIMIT ?
                    """,
                    (gid, lim),
                ).fetchall()
            ]
        return {
            "guild_id": gid,
            "total_plays": int(totals["cnt"] if totals else 0),
            "total_duration_sec": int(totals["total_sec"] if totals else 0),
            "top_tracks": top_tracks,
            "top_artists": top_artists,
            "top_requesters": top_requesters,
        }

    def get_global_public_stats(self) -> dict:
        with self.transaction() as conn:
            plays = conn.execute("SELECT COUNT(*) AS c FROM music_wrapped_history").fetchone()
            guilds = conn.execute("SELECT COUNT(*) AS c FROM guild_settings").fetchone()
            users = conn.execute("SELECT COUNT(*) AS c FROM level_profiles").fetchone()
        return {
            "total_plays": int(plays["c"] if plays else 0),
            "total_guilds_db": int(guilds["c"] if guilds else 0),
            "total_users_rpg": int(users["c"] if users else 0),
        }

    def create_user_reminder(
        self,
        guild_id: str,
        channel_id: str,
        user_id: str,
        username: str,
        message: str,
        remind_at_iso: str,
    ) -> int:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO user_reminders (guild_id, channel_id, user_id, username, message, remind_at, notified, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    str(guild_id or ""),
                    str(channel_id or ""),
                    str(user_id or ""),
                    str(username or "Member")[:80],
                    str(message or "").strip()[:400],
                    str(remind_at_iso or ""),
                    now_iso,
                ),
            )
            return int(cur.lastrowid or 0)

    def list_due_reminders(self, now_iso: str) -> list:
        with self.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM user_reminders WHERE notified = 0 AND remind_at <= ? ORDER BY remind_at ASC LIMIT 25",
                (now_iso,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_reminder_sent(self, reminder_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE user_reminders SET notified = 1 WHERE id = ?", (int(reminder_id),))

    def list_user_reminders(self, guild_id: str, user_id: str) -> list:
        with self.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM user_reminders WHERE guild_id = ? AND user_id = ? AND notified = 0 ORDER BY remind_at ASC LIMIT 20",
                (str(guild_id), str(user_id)),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_user_reminder(self, reminder_id: int, user_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM user_reminders WHERE id = ? AND user_id = ?",
                (int(reminder_id), str(user_id)),
            )
            return cur.rowcount > 0



    def get_user_reputation(self, guild_id: str, user_id: str) -> int:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM user_reputations WHERE guild_id = ? AND receiver_id = ?",
                (str(guild_id), str(user_id)),
            ).fetchone()
        return int(row["c"] if row else 0)

    def give_user_reputation(self, guild_id: str, giver_id: str, receiver_id: str) -> tuple:
        from datetime import timedelta
        now_dt = datetime.now(timezone.utc)
        cutoff = (now_dt - timedelta(hours=24)).isoformat()
        with self.transaction() as conn:
            recent = conn.execute(
                "SELECT given_at FROM user_reputations WHERE guild_id = ? AND giver_id = ? AND given_at > ? ORDER BY given_at DESC LIMIT 1",
                (str(guild_id), str(giver_id), cutoff),
            ).fetchone()
            if recent:
                return False, "Kamu sudah memberikan reputasi dalam 24 jam terakhir. Coba lagi besok ya!", self.get_user_reputation(guild_id, receiver_id)
            conn.execute(
                "INSERT INTO user_reputations (guild_id, giver_id, receiver_id, given_at) VALUES (?, ?, ?, ?)",
                (str(guild_id), str(giver_id), str(receiver_id), now_dt.isoformat()),
            )
            tot_row = conn.execute(
                "SELECT COUNT(*) AS c FROM user_reputations WHERE guild_id = ? AND receiver_id = ?",
                (str(guild_id), str(receiver_id)),
            ).fetchone()
            return True, "OK", int(tot_row["c"] if tot_row else 1)



    def record_social_interaction(
        self,
        guild_id: str,
        actor_id: str,
        target_id: str,
        action: str,
    ) -> int:
        """Catat interaksi /social antar-member di SQLite dan kembalikan jumlah total pasangan ini."""
        gid = str(guild_id or "global")
        aid = str(actor_id or "")
        tid = str(target_id or "")
        act = str(action or "").strip().lower()[:32]
        if not aid or not tid or not act:
            return 0
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO social_interactions (guild_id, actor_id, target_id, action, count, updated_at)
                VALUES (?, ?, ?, ?, 1, ?)
                ON CONFLICT(guild_id, actor_id, target_id, action)
                DO UPDATE SET count = count + 1, updated_at = excluded.updated_at
                """,
                (gid, aid, tid, act, now_iso),
            )
            row = conn.execute(
                """
                SELECT count FROM social_interactions
                WHERE guild_id = ? AND actor_id = ? AND target_id = ? AND action = ?
                """,
                (gid, aid, tid, act),
            ).fetchone()
            return int(row["count"] if row else 1)

    def get_social_interaction_summary(self, guild_id: str, user_id: str) -> Dict[str, Any]:
        """Ringkasan statistik interaksi /social (terkirim, diterima, aksi favorit & partner utama)."""
        gid = str(guild_id or "global")
        uid = str(user_id or "")
        with self.transaction() as conn:
            sent_row = conn.execute(
                "SELECT COALESCE(SUM(count), 0) AS total FROM social_interactions WHERE guild_id = ? AND actor_id = ?",
                (gid, uid),
            ).fetchone()
            recv_row = conn.execute(
                "SELECT COALESCE(SUM(count), 0) AS total FROM social_interactions WHERE guild_id = ? AND target_id = ?",
                (gid, uid),
            ).fetchone()
            top_recv = conn.execute(
                """
                SELECT action, SUM(count) AS total
                FROM social_interactions
                WHERE guild_id = ? AND target_id = ?
                GROUP BY action
                ORDER BY total DESC, action ASC
                LIMIT 1
                """,
                (gid, uid),
            ).fetchone()
            top_sent = conn.execute(
                """
                SELECT action, SUM(count) AS total
                FROM social_interactions
                WHERE guild_id = ? AND actor_id = ?
                GROUP BY action
                ORDER BY total DESC, action ASC
                LIMIT 1
                """,
                (gid, uid),
            ).fetchone()
            top_partner = conn.execute(
                """
                SELECT partner_id, SUM(total) AS grand_total FROM (
                    SELECT target_id AS partner_id, SUM(count) AS total
                    FROM social_interactions
                    WHERE guild_id = ? AND actor_id = ? AND target_id != ?
                    GROUP BY target_id
                    UNION ALL
                    SELECT actor_id AS partner_id, SUM(count) AS total
                    FROM social_interactions
                    WHERE guild_id = ? AND target_id = ? AND actor_id != ?
                    GROUP BY actor_id
                )
                GROUP BY partner_id
                ORDER BY grand_total DESC
                LIMIT 1
                """,
                (gid, uid, uid, gid, uid, uid),
            ).fetchone()
        return {
            "sent_total": int(sent_row["total"] if sent_row else 0),
            "received_total": int(recv_row["total"] if recv_row else 0),
            "top_received_action": (str(top_recv["action"]), int(top_recv["total"])) if top_recv else None,
            "top_sent_action": (str(top_sent["action"]), int(top_sent["total"])) if top_sent else None,
            "top_partner_id": str(top_partner["partner_id"]) if top_partner else None,
            "top_partner_count": int(top_partner["grand_total"]) if top_partner else 0,
        }


db_manager = DatabaseManager()
