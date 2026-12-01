from urllib.parse import urlparse

from fastapi import APIRouter, Form, HTTPException, UploadFile
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, get_work_or_404
from app.config import settings
from app.jobs import queue
from app.models import Chapter, EngineProfile, Job, ReadingProgress, Translation, Work, WorkSource
from app.schemas import ProgressIn, WorkFromText, WorkFromUrl, WorkOut, WorkUpdate
from app.services import library, numbering, reading
from app.sources.files import FileImportError, ParsedBook, parse_upload, split_text
from app.sources.http import SourceError, assert_public_url

router = APIRouter(prefix="/works", tags=["works"])


def _summaries(db: Session, works: list[Work]) -> list[WorkOut]:
    ids = [work.id for work in works]
    if not ids:
        return []
    chapter_counts = dict(
        db.execute(select(Chapter.work_id, func.count()).where(Chapter.work_id.in_(ids)).group_by(Chapter.work_id)).all()
    )
    translated = dict(
        db.execute(
            select(Chapter.work_id, func.count(distinct(Chapter.id)))
            .join(Translation, Translation.chapter_id == Chapter.id)
            .where(Chapter.work_id.in_(ids), Translation.status == "done")
            .group_by(Chapter.work_id)
        ).all()
    )
    progress = {
        work_id: (chapter_id, position)
        for work_id, chapter_id, position in db.execute(
            select(ReadingProgress.work_id, ReadingProgress.chapter_id, numbering.display_number_column())
            .join(Chapter, Chapter.id == ReadingProgress.chapter_id)
            .where(ReadingProgress.work_id.in_(ids))
        )
    }
    with_source = set(db.scalars(select(WorkSource.work_id).where(WorkSource.work_id.in_(ids))))

    result: list[WorkOut] = []
    for work in works:
        out = WorkOut.model_validate(work)
        out.has_source = work.id in with_source
        out.chapter_count = chapter_counts.get(work.id, 0)
        out.translated_count = translated.get(work.id, 0)
        out.progress_chapter_id, out.progress_position = progress.get(work.id, (None, None))
        result.append(out)
    return result


def _summary(db: Session, work: Work) -> WorkOut:
    return _summaries(db, [work])[0]


@router.get("", response_model=list[WorkOut])
def list_works(db: DbSession):
    works = list(db.scalars(select(Work).order_by(Work.created_at.desc())))
    return _summaries(db, works)


@router.post("/from-url", response_model=WorkOut, status_code=202)
def add_from_url(body: WorkFromUrl, db: DbSession):
    url = body.url.strip()
    try:
        assert_public_url(url)
    except SourceError as exc:
        raise HTTPException(400, str(exc)) from exc
    existing = db.scalar(select(WorkSource).where(WorkSource.url == url).limit(1))
    if existing:
        raise HTTPException(409, "Esa obra ya está en la biblioteca")
    work = Work(
        title=urlparse(url).hostname or url,
        source_host=library.source_host(url),
        source_lang=body.source_lang,
        target_lang=body.target_lang,
        status="importing",
    )
    db.add(work)
    db.flush()
    queue.enqueue(
        db,
        "import_work",
        work_id=work.id,
        payload={"url": url, "translate_first": body.translate_first},
        priority=queue.PRIORITY_READER,
        dedupe_key=f"import:{work.id}",
    )
    db.commit()
    return _summary(db, work)


@router.post("/from-file", response_model=WorkOut, status_code=201)
def add_from_file(
    db: DbSession,
    file: UploadFile,
    source_lang: str = Form(default="auto", max_length=12),
    target_lang: str = Form(default="es", max_length=12),
):
    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"El archivo supera los {settings.max_upload_mb} MB")
    try:
        book = parse_upload(content, file.filename or "archivo.txt")
    except FileImportError as exc:
        raise HTTPException(400, str(exc)) from exc
    work = library.create_from_book(db, book, source_lang, target_lang)
    reading.request_title_translation(db, work.id)
    db.commit()
    return _summary(db, work)


@router.post("/from-text", response_model=WorkOut, status_code=201)
def add_from_text(body: WorkFromText, db: DbSession):
    chapters = split_text(body.text)
    if not chapters:
        raise HTTPException(400, "El texto está vacío")
    book = ParsedBook(title=body.title, author=None, chapters=chapters)
    work = library.create_from_book(db, book, body.source_lang, body.target_lang)
    reading.request_title_translation(db, work.id)
    db.commit()
    return _summary(db, work)


@router.post("/{work_id}/retry-import", response_model=WorkOut, status_code=202)
def retry_import(work_id: int, db: DbSession):
    work = get_work_or_404(db, work_id)
    job = db.scalar(
        select(Job).where(Job.work_id == work_id, Job.type == "import_work").order_by(Job.id.desc()).limit(1)
    )
    if job is None or work.status != "failed":
        raise HTTPException(409, "Esta novela no tiene una importación fallida")
    queue.enqueue(
        db,
        "import_work",
        work_id=work.id,
        payload=job.payload,
        priority=queue.PRIORITY_READER,
        dedupe_key=f"import:{work.id}",
    )
    work.status = "importing"
    work.error = None
    db.commit()
    return _summary(db, work)


@router.get("/{work_id}", response_model=WorkOut)
def get_work(work_id: int, db: DbSession):
    return _summary(db, get_work_or_404(db, work_id))


@router.patch("/{work_id}", response_model=WorkOut)
def update_work(work_id: int, body: WorkUpdate, db: DbSession):
    work = get_work_or_404(db, work_id)
    changes = body.model_dump(exclude_unset=True)
    for field in ("engine_profile_id", "fallback_profile_id"):
        if changes.get(field) is not None and db.get(EngineProfile, changes[field]) is None:
            raise HTTPException(400, "Ese motor no existe")
    for field, value in changes.items():
        setattr(work, field, value)
    db.commit()
    return _summary(db, work)


@router.delete("/{work_id}", status_code=204)
def delete_work(work_id: int, db: DbSession):
    db.delete(get_work_or_404(db, work_id))
    db.commit()


@router.post("/{work_id}/check-updates", status_code=202)
def check_updates(work_id: int, db: DbSession):
    get_work_or_404(db, work_id)
    if db.scalar(select(WorkSource.id).where(WorkSource.work_id == work_id).limit(1)) is None:
        raise HTTPException(400, "Esta obra no procede de una web")
    job = queue.enqueue(
        db,
        "check_updates",
        work_id=work_id,
        priority=queue.PRIORITY_MANUAL,
        dedupe_key=f"check:{work_id}",
    )
    db.commit()
    return {"job_id": job.id}


@router.put("/{work_id}/progress", status_code=204)
def save_progress(work_id: int, body: ProgressIn, db: DbSession):
    get_work_or_404(db, work_id)
    chapter = db.get(Chapter, body.chapter_id)
    if chapter is None or chapter.work_id != work_id:
        raise HTTPException(400, "Ese capítulo no pertenece a la obra")
    reading.save_progress(db, work_id, body.chapter_id, body.scroll_ratio)
    db.commit()
