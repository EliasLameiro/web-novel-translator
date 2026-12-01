from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LanguageOptions(BaseModel):
    source_lang: str = Field(default="auto", max_length=12)
    target_lang: str = Field(default="es", max_length=12)


class WorkFromUrl(LanguageOptions):
    url: str = Field(max_length=1000)
    translate_first: int = Field(default=0, ge=0, le=10000)


class WorkFromText(LanguageOptions):
    title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1)


class WorkUpdate(BaseModel):
    translated_title: str | None = None
    source_lang: str | None = Field(default=None, max_length=12)
    target_lang: str | None = Field(default=None, max_length=12)
    followed: bool | None = None
    auto_translate_new: bool | None = None
    preload_count: int | None = Field(default=None, ge=0, le=20)
    engine_profile_id: int | None = None
    fallback_profile_id: int | None = None


class WorkOut(ORM):
    id: int
    kind: str
    title: str
    translated_title: str | None
    author: str | None
    description: str | None
    cover_url: str | None
    source_host: str | None
    source_lang: str
    target_lang: str
    status: str
    error: str | None
    followed: bool
    auto_translate_new: bool
    preload_count: int
    engine_profile_id: int | None
    fallback_profile_id: int | None
    new_chapters: int
    last_checked_at: datetime | None
    created_at: datetime
    has_source: bool = False
    chapter_count: int = 0
    translated_count: int = 0
    progress_chapter_id: int | None = None
    progress_position: float | None = None


class ProgressIn(BaseModel):
    chapter_id: int
    scroll_ratio: float = Field(ge=0, le=1)


class ChapterText(BaseModel):
    text: str = Field(min_length=1)


class ChapterUpdate(BaseModel):
    number: float | None = Field(default=None, ge=0, le=1_000_000)
    title: str | None = Field(default=None, max_length=500)


class TranslateRange(BaseModel):
    first: float | None = None
    last: float | None = None


class GlossaryIn(BaseModel):
    source: str = Field(min_length=1, max_length=300)
    target: str = Field(min_length=1, max_length=300)
    category: str = "other"
    notes: str | None = None


class GlossaryUpdate(BaseModel):
    target: str | None = Field(default=None, min_length=1, max_length=300)
    category: str | None = None
    notes: str | None = None


class GlossaryOut(ORM):
    id: int
    source: str
    target: str
    category: str
    origin: str
    notes: str | None


class EngineIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["ollama", "gemini", "openai_compatible"]
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = None
    api_key: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class EngineUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = None
    api_key: str | None = None
    options: dict[str, Any] | None = None


class EngineOut(ORM):
    id: int
    name: str
    kind: str
    model: str
    base_url: str | None
    is_default: bool
    is_cloud: bool
    has_api_key: bool
    options: dict[str, Any]


class CredentialIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255)
    cookies: str = Field(min_length=1)


class CredentialOut(ORM):
    id: int
    domain: str
    updated_at: datetime


class SettingsIn(BaseModel):
    check_interval_hours: float = Field(ge=0.5, le=168)


class JobOut(ORM):
    id: int
    type: str
    status: str
    priority: int
    origin: str
    work_id: int | None
    chapter_id: int | None
    attempts: int
    max_attempts: int
    run_after: datetime
    progress_done: int
    progress_total: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    work_title: str | None = None
    chapter_title: str | None = None
