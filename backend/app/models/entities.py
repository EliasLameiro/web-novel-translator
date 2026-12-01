from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UtcDateTime, utcnow


class EngineProfile(Base):
    __tablename__ = "engine_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(30))  # ollama | gemini | openai_compatible
    model: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str | None] = mapped_column(String(500))
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    @property
    def is_cloud(self) -> bool:
        return self.kind != "ollama"

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key_encrypted)


class Work(Base):
    __tablename__ = "works"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="novel")
    title: Mapped[str] = mapped_column(String(500))
    translated_title: Mapped[str | None] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(String(1000))
    source_host: Mapped[str | None] = mapped_column(String(255))
    # "auto" hasta detectarlo en el primer capítulo.
    source_lang: Mapped[str] = mapped_column(String(12), default="auto")
    target_lang: Mapped[str] = mapped_column(String(12), default="es")
    status: Mapped[str] = mapped_column(String(20), default="ready")  # importing | ready | failed
    error: Mapped[str | None] = mapped_column(Text)
    followed: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_translate_new: Mapped[bool] = mapped_column(Boolean, default=False)
    preload_count: Mapped[int] = mapped_column(Integer, default=3)
    engine_profile_id: Mapped[int | None] = mapped_column(ForeignKey("engine_profiles.id", ondelete="SET NULL"))
    fallback_profile_id: Mapped[int | None] = mapped_column(ForeignKey("engine_profiles.id", ondelete="SET NULL"))
    glossary_version: Mapped[int] = mapped_column(Integer, default=0)
    new_chapters: Mapped[int] = mapped_column(Integer, default=0)
    last_checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    sources: Mapped[list["WorkSource"]] = relationship(
        back_populates="work", cascade="all, delete-orphan", passive_deletes=True
    )


class WorkSource(Base):
    __tablename__ = "work_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    adapter: Mapped[str] = mapped_column(String(50))
    url: Mapped[str] = mapped_column(String(1000))

    work: Mapped[Work] = relationship(back_populates="sources")


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        Index("ix_chapters_work_position", "work_id", "position"),
        UniqueConstraint("work_id", "url", name="uq_chapters_work_url"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("work_sources.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(Integer)
    # Número real (p. ej. 400) cuando no hay índice, como en la extensión.
    number: Mapped[float | None] = mapped_column(Float)
    title: Mapped[str] = mapped_column(String(500))
    # Título mostrado: traducido por el modelo o editado a mano (`title_edited`).
    translated_title: Mapped[str | None] = mapped_column(String(500))
    title_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    url: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | fetched | locked | failed
    error: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    glossary_done: Mapped[bool] = mapped_column(Boolean, default=False)
    is_new: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Segment(Base):
    __tablename__ = "segments"
    __table_args__ = (UniqueConstraint("chapter_id", "idx", name="uq_segments_chapter_idx"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class Translation(Base):
    __tablename__ = "translations"
    __table_args__ = (Index("ix_translations_chapter_status", "chapter_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | done
    source_hash: Mapped[str] = mapped_column(String(64))
    engine: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(200))
    glossary_version: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str | None] = mapped_column(String(500))
    warnings: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class TranslationSegment(Base):
    __tablename__ = "translation_segments"
    __table_args__ = (UniqueConstraint("translation_id", "idx", name="uq_translation_segments_idx"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    translation_id: Mapped[int] = mapped_column(ForeignKey("translations.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"
    __table_args__ = (UniqueConstraint("work_id", "source", name="uq_glossary_work_source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(300))
    target: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(30), default="other")
    origin: Mapped[str] = mapped_column(String(10), default="auto")  # auto | user
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ReadingProgress(Base):
    __tablename__ = "reading_progress"

    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id", ondelete="CASCADE"))
    scroll_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class SiteCredential(Base):
    __tablename__ = "site_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True)
    cookies_encrypted: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_claim", "lane", "status", "priority", "id"),
        Index("ix_jobs_dedupe", "dedupe_key", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(30))
    lane: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(15), default="queued")  # queued | running | done | failed | cancelled
    priority: Mapped[int] = mapped_column(Integer, default=30)
    origin: Mapped[str] = mapped_column(String(15), default="manual")
    dedupe_key: Mapped[str | None] = mapped_column(String(100))
    work_id: Mapped[int | None] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    chapter_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id", ondelete="CASCADE"))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=4)
    run_after: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


# Sin AUTOINCREMENT, SQLite reutiliza los ids borrados y un enlace o la extensión acaban en otra novela.
for _table in Base.metadata.sorted_tables:
    if "id" in _table.c and _table.c.id.primary_key:
        _table.dialect_options["sqlite"]["autoincrement"] = True
