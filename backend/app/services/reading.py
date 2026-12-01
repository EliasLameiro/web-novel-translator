from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.db import utcnow
from app.jobs import queue
from app.models import Chapter, Job, ReadingProgress, Segment, Translation, TranslationSegment, Work
from app.services import library

TRANSLATE_JOB = "translate_chapter"


def translate_key(chapter_id: int) -> str:
    return f"translate:{chapter_id}"


def done_translation(db: Session, chapter_id: int) -> Translation | None:
    return db.scalar(
        select(Translation)
        .where(Translation.chapter_id == chapter_id, Translation.status == "done")
        .order_by(Translation.id.desc())
        .limit(1)
    )


def request_title_translation(db: Session, work_id: int) -> Job:
    db.flush()
    library.apply_literal_titles(db, db.get(Work, work_id))
    return queue.enqueue(
        db,
        "translate_titles",
        work_id=work_id,
        priority=queue.PRIORITY_BACKGROUND,
        origin="auto",
        dedupe_key=f"titles:{work_id}",
    )


def latest_translated_title(db: Session, chapter_id: int) -> str | None:
    return db.scalar(
        select(Translation.title)
        .where(Translation.chapter_id == chapter_id, Translation.status == "done")
        .order_by(Translation.id.desc())
        .limit(1)
    )


def translated_ids(db: Session, chapter_ids: list[int]) -> set[int]:
    if not chapter_ids:
        return set()
    rows = db.scalars(
        select(Translation.chapter_id).where(Translation.chapter_id.in_(chapter_ids), Translation.status == "done")
    )
    return set(rows)


def request_translation(
    db: Session,
    chapter: Chapter,
    *,
    priority: int,
    origin: str,
    force: bool = False,
) -> Job:
    return queue.enqueue(
        db,
        TRANSLATE_JOB,
        work_id=chapter.work_id,
        chapter_id=chapter.id,
        payload={"force": force},
        priority=priority,
        origin=origin,
        dedupe_key=translate_key(chapter.id),
    )


def save_progress(db: Session, work_id: int, chapter_id: int, scroll_ratio: float) -> None:
    progress = db.get(ReadingProgress, work_id)
    if progress is None:
        db.add(ReadingProgress(work_id=work_id, chapter_id=chapter_id, scroll_ratio=scroll_ratio))
    else:
        progress.chapter_id = chapter_id
        progress.scroll_ratio = scroll_ratio
        progress.updated_at = utcnow()


def open_chapter(db: Session, chapter: Chapter) -> None:
    """Guarda la posición de lectura y reprioriza la cola."""
    work = db.get(Work, chapter.work_id)

    progress = db.get(ReadingProgress, work.id)
    if progress is None or progress.chapter_id != chapter.id:
        save_progress(db, work.id, chapter.id, 0.0)

    if chapter.is_new:
        chapter.is_new = False
        work.new_chapters = max(0, work.new_chapters - 1)

    upcoming = list(
        db.scalars(
            select(Chapter)
            .where(
                Chapter.work_id == work.id,
                Chapter.position > chapter.position,
                Chapter.status.in_(("pending", "fetched")),
            )
            .order_by(Chapter.position)
            .limit(work.preload_count)
        )
    )
    wanted = [chapter.id, *(item.id for item in upcoming)]

    # Se cancela lo encolado para otras zonas; el progreso se conserva.
    db.execute(
        update(Job)
        .where(
            Job.work_id == work.id,
            Job.type == TRANSLATE_JOB,
            Job.origin.in_(("reader", "preload")),
            Job.status.in_(queue.ACTIVE_STATUSES),
            Job.chapter_id.not_in(wanted),
        )
        .values(status="cancelled", finished_at=utcnow())
    )

    done = translated_ids(db, wanted)
    if chapter.id not in done and chapter.status != "locked":
        request_translation(db, chapter, priority=queue.PRIORITY_READER, origin="reader")
    for item in upcoming:
        if item.id not in done:
            request_translation(db, item, priority=queue.PRIORITY_PRELOAD, origin="preload")


def _active_job(db: Session, chapter_id: int) -> Job | None:
    return db.scalar(
        select(Job)
        .where(Job.dedupe_key == translate_key(chapter_id), Job.status.in_(queue.ACTIVE_STATUSES))
        .order_by(Job.id.desc())
        .limit(1)
    )


def _last_failure(db: Session, chapter_id: int) -> str | None:
    job = db.scalar(select(Job).where(Job.dedupe_key == translate_key(chapter_id)).order_by(Job.id.desc()).limit(1))
    return job.error if job and job.status == "failed" else None


def _neighbour(db: Session, chapter: Chapter, direction: int) -> int | None:
    position = Chapter.position > chapter.position if direction > 0 else Chapter.position < chapter.position
    order = Chapter.position if direction > 0 else Chapter.position.desc()
    return db.scalar(select(Chapter.id).where(Chapter.work_id == chapter.work_id, position).order_by(order).limit(1))


def _jobs_ahead(db: Session, job: Job) -> int:
    """Trabajos del mismo carril que se ejecutarán antes que este."""
    if job.status != "queued":
        return 0
    return db.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.lane == job.lane,
            Job.status.in_(queue.ACTIVE_STATUSES),
            Job.id != job.id,
            or_(Job.status == "running", Job.priority < job.priority, and_(Job.priority == job.priority, Job.id < job.id)),
        )
    )


def read_payload(db: Session, chapter: Chapter) -> dict[str, Any]:
    work = db.get(Work, chapter.work_id)
    translation = done_translation(db, chapter.id)
    partial = False
    if translation is None:
        translation = db.scalar(
            select(Translation)
            .where(Translation.chapter_id == chapter.id, Translation.status == "running")
            .order_by(Translation.id.desc())
            .limit(1)
        )
        partial = translation is not None

    paragraphs: list[str] = []
    if translation is not None:
        rows = db.execute(
            select(TranslationSegment.idx, TranslationSegment.text)
            .where(TranslationSegment.translation_id == translation.id)
            .order_by(TranslationSegment.idx)
        ).all()
        # Solo el tramo inicial sin huecos.
        for expected, (idx, text) in enumerate(rows):
            if idx != expected:
                break
            paragraphs.append(text)

    job = _active_job(db, chapter.id)
    progress = db.get(ReadingProgress, work.id)
    total = db.query(Segment).filter(Segment.chapter_id == chapter.id).count()
    return {
        "id": chapter.id,
        "work_id": work.id,
        "work_title": work.translated_title or work.title,
        "position": chapter.position,
        "number": chapter.number,
        "title": library.shown_title(chapter, translation.title if translation else None),
        "chapter_status": chapter.status,
        "chapter_error": chapter.error,
        "url": chapter.url,
        "translated": translation is not None and not partial,
        "partial": partial,
        "paragraphs": paragraphs,
        "total_paragraphs": total,
        "engine": translation.engine if translation else None,
        "model": translation.model if translation else None,
        "warnings": translation.warnings if translation else 0,
        "job": (
            {
                "id": job.id,
                "status": job.status,
                "done": job.progress_done,
                "total": job.progress_total,
                "error": job.error,
                "ahead": _jobs_ahead(db, job),
            }
            if job
            else None
        ),
        "failure": _last_failure(db, chapter.id),
        "prev_id": _neighbour(db, chapter, -1),
        "next_id": _neighbour(db, chapter, 1),
        "scroll_ratio": progress.scroll_ratio if progress and progress.chapter_id == chapter.id else 0.0,
    }
