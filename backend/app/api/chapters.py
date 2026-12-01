from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, get_chapter_or_404, get_work_or_404
from app.events import bus
from app.jobs import queue
from app.models import Chapter, Job, Segment, Translation
from app.schemas import ChapterText, ChapterUpdate, TranslateRange
from app.services import library, numbering, reading
from app.translation.segmenter import split_paragraphs

router = APIRouter(tags=["chapters"])


@router.get("/works/{work_id}/chapters")
def list_chapters(work_id: int, db: DbSession):
    get_work_or_404(db, work_id)
    chapters = list(db.scalars(select(Chapter).where(Chapter.work_id == work_id).order_by(Chapter.position)))
    titles = dict(
        db.execute(
            select(Translation.chapter_id, Translation.title)
            .join(Chapter, Chapter.id == Translation.chapter_id)
            .where(Chapter.work_id == work_id, Translation.status == "done")
            .order_by(Translation.id)
        ).all()
    )
    jobs = {
        job.chapter_id: job
        for job in db.scalars(
            select(Job).where(
                Job.work_id == work_id,
                Job.type == reading.TRANSLATE_JOB,
                Job.status.in_(queue.ACTIVE_STATUSES),
            )
        )
    }
    return [
        {
            "id": chapter.id,
            "position": chapter.position,
            "number": chapter.number,
            "title": library.shown_title(chapter, titles.get(chapter.id)),
            "original_title": chapter.title,
            "status": chapter.status,
            "error": chapter.error,
            "is_new": chapter.is_new,
            "translated": chapter.id in titles,
            "job_status": jobs[chapter.id].status if chapter.id in jobs else None,
        }
        for chapter in chapters
    ]


@router.post("/works/{work_id}/translate", status_code=202)
def translate_range(work_id: int, body: TranslateRange, db: DbSession):
    get_work_or_404(db, work_id)
    stmt = select(Chapter).where(Chapter.work_id == work_id, Chapter.status.in_(("pending", "fetched")))
    shown = numbering.display_number_column()
    if body.first is not None:
        stmt = stmt.where(shown >= body.first)
    if body.last is not None:
        stmt = stmt.where(shown <= body.last)
    chapters = list(db.scalars(stmt.order_by(Chapter.position)))
    done = reading.translated_ids(db, [chapter.id for chapter in chapters])
    pending = [chapter for chapter in chapters if chapter.id not in done]
    for chapter in pending:
        reading.request_translation(db, chapter, priority=queue.PRIORITY_BACKGROUND, origin="manual")
    db.commit()
    return {"queued": len(pending)}


@router.post("/works/{work_id}/translate-titles", status_code=202)
def translate_titles(work_id: int, db: DbSession):
    get_work_or_404(db, work_id)
    job = reading.request_title_translation(db, work_id)
    db.commit()
    return {"job_id": job.id}


@router.patch("/chapters/{chapter_id}")
def update_chapter(chapter_id: int, body: ChapterUpdate, db: DbSession):
    chapter = get_chapter_or_404(db, chapter_id)
    if "number" in body.model_fields_set:
        chapter.number = body.number
        db.flush()
        numbering.place_chapter(db, chapter)
    if "title" in body.model_fields_set:
        # Vacío: vuelve al título traducido por el modelo.
        title = (body.title or "").strip()
        chapter.title_edited = bool(title)
        chapter.translated_title = title or reading.latest_translated_title(db, chapter.id)
    db.commit()
    bus.publish({"type": "work", "work_id": chapter.work_id})
    return {"id": chapter.id, "position": chapter.position, "number": chapter.number, "title": library.shown_title(chapter)}


@router.post("/chapters/{chapter_id}/open", status_code=204)
def open_chapter(chapter_id: int, db: DbSession):
    reading.open_chapter(db, get_chapter_or_404(db, chapter_id))
    db.commit()


@router.get("/chapters/{chapter_id}/read")
def read_chapter(chapter_id: int, db: DbSession):
    return reading.read_payload(db, get_chapter_or_404(db, chapter_id))


@router.get("/chapters/{chapter_id}/original")
def read_original(chapter_id: int, db: DbSession):
    chapter = get_chapter_or_404(db, chapter_id)
    paragraphs = list(db.scalars(select(Segment.text).where(Segment.chapter_id == chapter.id).order_by(Segment.idx)))
    return {"title": chapter.title, "paragraphs": paragraphs}


@router.post("/chapters/{chapter_id}/retranslate", status_code=202)
def retranslate(chapter_id: int, db: DbSession):
    chapter = get_chapter_or_404(db, chapter_id)
    job = reading.request_translation(db, chapter, priority=queue.PRIORITY_MANUAL, origin="manual", force=True)
    db.commit()
    return {"job_id": job.id}


@router.put("/chapters/{chapter_id}/text", status_code=202)
def set_manual_text(chapter_id: int, body: ChapterText, db: DbSession):
    """Texto pegado a mano (capítulos bloqueados o sin extraer)."""
    chapter = get_chapter_or_404(db, chapter_id)
    paragraphs = split_paragraphs(body.text)
    if not paragraphs:
        raise HTTPException(400, "El texto está vacío")
    library.store_content(db, chapter, paragraphs)
    job = reading.request_translation(db, chapter, priority=queue.PRIORITY_READER, origin="reader", force=True)
    db.commit()
    bus.publish({"type": "work", "work_id": chapter.work_id})
    return {"job_id": job.id}
