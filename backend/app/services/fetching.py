from urllib.parse import urlparse

from sqlalchemy import select

from app.db import session_scope, utcnow
from app.events import bus
from app.jobs import queue
from app.jobs.errors import PermanentJobError, RetryLater
from app.models import Chapter, Work, WorkSource
from app.services.library import next_position, store_content
from app.sources.http import SourceBlocked, SourceError, SourceHttp
from app.sources.registry import adapter_by_name, adapter_for_url

NETWORK_RETRY_SECONDS = 60


def _publish_work(work_id: int) -> None:
    bus.publish({"type": "work", "work_id": work_id})


def _fail_work(work_id: int, message: str) -> None:
    with session_scope() as db:
        work = db.get(Work, work_id)
        if work:
            work.status = "failed"
            work.error = message
    _publish_work(work_id)


def import_work(work_id: int, url: str, translate_first: int = 0) -> None:
    from app.services.reading import request_title_translation, request_translation

    adapter = adapter_for_url(url)
    http = SourceHttp()
    try:
        meta = adapter.fetch_metadata(url, http)
        refs = adapter.list_chapters(url, http)
    except SourceError as exc:
        _fail_work(work_id, str(exc))
        raise PermanentJobError(str(exc)) from exc

    with session_scope() as db:
        work = db.get(Work, work_id)
        if work is None:
            raise PermanentJobError("La obra ya no existe")
        work.title = meta.title
        work.author = meta.author
        work.description = meta.description
        work.cover_url = meta.cover_url
        work.status = "ready"
        work.error = None
        work.last_checked_at = utcnow()
        source = WorkSource(work_id=work_id, adapter=adapter.name, url=url)
        db.add(source)
        db.flush()
        db.add_all(
            Chapter(work_id=work_id, source_id=source.id, position=position, title=ref.title[:500], url=ref.url)
            for position, ref in enumerate(refs, start=1)
        )
        db.flush()
        first = db.scalars(
            select(Chapter).where(Chapter.work_id == work_id).order_by(Chapter.position).limit(translate_first)
        )
        for chapter in first:
            request_translation(db, chapter, priority=queue.PRIORITY_BACKGROUND, origin="auto")
        request_title_translation(db, work_id)
    _publish_work(work_id)


def ensure_fetched(chapter_id: int) -> None:
    with session_scope() as db:
        chapter = db.get(Chapter, chapter_id)
        if chapter is None:
            raise PermanentJobError("El capítulo ya no existe")
        if chapter.status == "fetched":
            return
        source = db.get(WorkSource, chapter.source_id) if chapter.source_id else None
        url, work_id = chapter.url, chapter.work_id
        if source is None or url is None:
            raise PermanentJobError("Este capítulo no tiene una web de origen. Añade el texto a mano.")
        adapter_name = source.adapter

    adapter = adapter_by_name(adapter_name)
    try:
        content = adapter.fetch_chapter(url, SourceHttp())
    except SourceBlocked as exc:
        _set_chapter_state(chapter_id, work_id, "failed", str(exc))
        raise PermanentJobError(str(exc)) from exc
    except SourceError as exc:
        raise RetryLater(str(exc), NETWORK_RETRY_SECONDS) from exc

    if content.locked:
        message = "Capítulo de pago o con acceso restringido. Añade tu cuenta en Ajustes o importa el texto a mano."
        _set_chapter_state(chapter_id, work_id, "locked", message)
        raise PermanentJobError(message)

    with session_scope() as db:
        chapter = db.get(Chapter, chapter_id)
        store_content(db, chapter, content.paragraphs)
    _publish_work(work_id)


def _set_chapter_state(chapter_id: int, work_id: int, status: str, error: str) -> None:
    with session_scope() as db:
        chapter = db.get(Chapter, chapter_id)
        if chapter:
            chapter.status = status
            chapter.error = error
    _publish_work(work_id)


def source_domain(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def check_updates(work_id: int) -> int:
    """Añade los capítulos nuevos y devuelve cuántos."""
    from app.services.reading import request_title_translation, request_translation

    with session_scope() as db:
        source = db.scalar(select(WorkSource).where(WorkSource.work_id == work_id).limit(1))
        if source is None:
            return 0
        adapter_name, url, source_id = source.adapter, source.url, source.id

    try:
        refs = adapter_by_name(adapter_name).list_chapters(url, SourceHttp())
    except SourceBlocked as exc:
        raise PermanentJobError(str(exc)) from exc
    except SourceError as exc:
        raise RetryLater(str(exc), NETWORK_RETRY_SECONDS) from exc

    with session_scope() as db:
        work = db.get(Work, work_id)
        if work is None:
            return 0
        known = set(db.scalars(select(Chapter.url).where(Chapter.work_id == work_id)))
        new_refs = [ref for ref in refs if ref.url not in known]
        position = next_position(db, work_id)
        created: list[Chapter] = []
        for offset, ref in enumerate(new_refs):
            chapter = Chapter(
                work_id=work_id,
                source_id=source_id,
                position=position + offset,
                title=ref.title[:500],
                url=ref.url,
                is_new=True,
            )
            db.add(chapter)
            created.append(chapter)
        db.flush()
        work.new_chapters += len(created)
        work.last_checked_at = utcnow()
        if work.auto_translate_new:
            for chapter in created:
                request_translation(db, chapter, priority=queue.PRIORITY_BACKGROUND, origin="auto")
        if created:
            request_title_translation(db, work_id)
    _publish_work(work_id)
    return len(new_refs)
