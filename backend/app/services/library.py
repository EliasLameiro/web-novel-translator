from typing import Any
from urllib.parse import urlparse

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import utcnow
from app.models import Chapter, EngineProfile, Segment, Setting, Work
from app.sources.files import ParsedBook
from app.sources.titles import literal_title
from app.translation.segmenter import content_hash

DEFAULT_SETTINGS: dict[str, Any] = {"check_interval_hours": 6}


def shown_title(chapter: Chapter, translation_title: str | None = None) -> str:
    """Editado o traducido si lo hay; si no, el original."""
    return chapter.translated_title or translation_title or chapter.title


def apply_literal_titles(db: Session, work: Work) -> None:
    """Traduce ya los títulos tipo "Chapter 12", que no necesitan el modelo."""
    chapters = db.scalars(
        select(Chapter).where(
            Chapter.work_id == work.id, Chapter.translated_title.is_(None), Chapter.title_edited.is_(False)
        )
    )
    for chapter in chapters:
        if text := literal_title(chapter.title, work.target_lang):
            chapter.translated_title = text


def source_host(url: str | None) -> str | None:
    """Dominio de origen sin `www.` ni `m.`: webnovel.com."""
    host = (urlparse(url).hostname or "").lower() if url else ""
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host.removeprefix(prefix)
            break
    return host or None


def get_setting(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    return row.value if row else DEFAULT_SETTINGS[key]


def set_setting(db: Session, key: str, value: Any) -> None:
    db.merge(Setting(key=key, value=value))


def ensure_default_engine(db: Session) -> None:
    if db.scalar(select(EngineProfile.id).limit(1)) is None:
        db.add(EngineProfile(name="Ollama local", kind="ollama", model=settings.ollama_model, is_default=True))


def store_content(db: Session, chapter: Chapter, paragraphs: list[str]) -> None:
    db.execute(delete(Segment).where(Segment.chapter_id == chapter.id))
    db.add_all(Segment(chapter_id=chapter.id, idx=index, text=text) for index, text in enumerate(paragraphs))
    chapter.content_hash = content_hash(paragraphs)
    chapter.status = "fetched"
    chapter.error = None
    chapter.glossary_done = False
    chapter.fetched_at = utcnow()


def next_position(db: Session, work_id: int) -> int:
    current = db.scalar(select(func.max(Chapter.position)).where(Chapter.work_id == work_id))
    return 1 if current is None else current + 1


def create_from_book(db: Session, book: ParsedBook, source_lang: str, target_lang: str) -> Work:
    work = Work(
        title=(book.title or "Sin título")[:500],
        author=book.author,
        source_lang=source_lang,
        target_lang=target_lang,
    )
    db.add(work)
    db.flush()
    for position, parsed in enumerate(book.chapters, start=1):
        chapter = Chapter(work_id=work.id, position=position, title=parsed.title[:500])
        db.add(chapter)
        db.flush()
        store_content(db, chapter, parsed.paragraphs)
    return work
