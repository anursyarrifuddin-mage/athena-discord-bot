"""
Skema validasi request Pydantic (kompatibel Pydantic v1 & v2) untuk Athenaa Web API v1.5.1.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field

try:
    from pydantic import field_validator as _pydantic_field_validator  # type: ignore

    PYDANTIC_V2 = True
except ImportError:
    from pydantic import validator as _pydantic_validator  # type: ignore

    PYDANTIC_V2 = False


def compat_field_validator(*fields: str, mode: str = "before"):
    """Shim kompatibilitas validator untuk Pydantic v1 dan Pydantic v2."""
    if PYDANTIC_V2:
        return _pydantic_field_validator(*fields, mode=mode)
    return _pydantic_validator(*fields, pre=(mode == "before"), allow_reuse=True)


class CompatBaseModel(BaseModel):
    """BaseModel dengan dukungan .model_validate() di Pydantic v1 maupun v2."""

    @classmethod
    def model_validate(cls, obj: Any, *args: Any, **kwargs: Any):
        if PYDANTIC_V2 and hasattr(super(), "model_validate"):
            return super().model_validate(obj, *args, **kwargs)  # type: ignore
        return cls.parse_obj(obj)


class PlayMusicRequest(CompatBaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    artist: Optional[str] = Field(default="Unknown", max_length=500)
    album: Optional[str] = Field(default="", max_length=500)
    duration_sec: Optional[Union[int, float]] = Field(default=180, ge=0, le=86400)
    source_type: Optional[str] = Field(default="youtube", max_length=100)
    source_url: Optional[str] = Field(default="", max_length=4096)
    stream_url: Optional[str] = Field(default="", max_length=4096)
    thumbnail_url: Optional[str] = Field(default="", max_length=4096)
    play_now: Optional[bool] = False
    requester_id: Optional[str] = None
    requester_name: Optional[str] = None
    user_roles: Optional[List[str]] = None
    is_admin: Optional[bool] = None
    is_owner: Optional[bool] = None

    @compat_field_validator("artist", "album", "source_url", "stream_url", "thumbnail_url", "source_type", mode="before")
    @classmethod
    def coerce_none_to_str(cls, v: Any) -> str:
        return str(v or "")

    @compat_field_validator("duration_sec", mode="before")
    @classmethod
    def coerce_duration(cls, v: Any) -> int:
        try:
            return max(0, int(float(v or 0)))
        except (ValueError, TypeError):
            return 0


class ControlMusicRequest(CompatBaseModel):
    action: str = Field(..., min_length=1, max_length=50)
    item_id: Optional[str] = Field(default="")
    value: Optional[Union[int, float, str, bool]] = None
    actor_id: Optional[str] = None
    actor_name: Optional[str] = None
    user_roles: Optional[List[str]] = None
    is_admin: Optional[bool] = None
    is_owner: Optional[bool] = None

    @compat_field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, v: Any) -> str:
        return str(v or "").strip().lower()

    @compat_field_validator("item_id", mode="before")
    @classmethod
    def normalize_item_id(cls, v: Any) -> str:
        return str(v or "").strip()


class SpotifyPlaylistImportRequest(CompatBaseModel):
    spotify_url: Optional[str] = Field(default="", max_length=2048)
    url: Optional[str] = Field(default="", max_length=2048)
    name: Optional[str] = Field(default="", max_length=200)
    play_immediately: Optional[bool] = False
    queue_now: Optional[bool] = False
    owner_user_id: Optional[str] = None
    owner_username: Optional[str] = None


class TaskCreateRequest(CompatBaseModel):
    course_name: str = Field(default="Umum", max_length=100)
    title: str = Field(..., min_length=1, max_length=200)
    deadline_iso: str = Field(..., min_length=1)
    created_by: str = Field(default="Aetheriaaa", max_length=100)
    description: str = Field(default="", max_length=2000)
    source_url: str = Field(default="", max_length=2048)


class TaskPatchRequest(CompatBaseModel):
    is_completed: Optional[bool] = None
    actor_name: str = Field(default="Aetheriaaa", max_length=100)


class ModuleUploadRequest(CompatBaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    size_bytes: int = Field(..., ge=1, le=15 * 1024 * 1024)
    task_id: str = Field(default="", max_length=100)
    content_base64: Optional[str] = Field(default="")

    @compat_field_validator("filename", mode="before")
    @classmethod
    def validate_filename(cls, v: str) -> str:
        v_str = str(v or "").strip()
        if ".." in v_str or "/" in v_str or "\\" in v_str:
            raise ValueError("Invalid filename: path traversal detected")
        ext = Path(v_str).suffix.lower()
        if ext not in {".pdf", ".doc", ".docx"}:
            raise ValueError("Only .pdf, .doc, .docx files allowed")
        return v_str


class GuildSettingsUpdateRequest(CompatBaseModel):
    music_channel_id: Optional[str] = None
    task_channel_id: Optional[str] = None
    dj_role_id: Optional[str] = None
    moodle_ics_url_encrypted: Optional[str] = None
    reminder_days_before: Optional[int] = Field(default=None, ge=0, le=30)
    timezone: Optional[str] = Field(default=None, max_length=50)
    exp_cooldown_seconds: Optional[int] = Field(default=None, ge=1, le=3600)


class AdminActionRequest(CompatBaseModel):
    guild_id: Optional[str] = Field(default="")
