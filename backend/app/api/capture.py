from urllib.parse import urldefrag

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.api.deps import DbSession, get_work_or_404
from app.events import bus
from app.jobs import queue
from app.models import Chapter, Translation, Work
from app.schemas import LanguageOptions
from app.services import library, numbering, reading
from app.translation.segmenter import split_paragraphs

router = APIRouter(tags=["capture"])


class CaptureIn(LanguageOptions):
    """Capítulo enviado por la extensión."""

    work_id: int | None = None
    work_title: str | None = Field(default=None, max_length=500)
    chapter_title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1)
    url: str | None = Field(default=None, max_length=1000)
    translate: bool = True


@router.post("/capture", status_code=201)
def capture_chapter(body: CaptureIn, db: DbSession):
    paragraphs = split_paragraphs(body.text)
    if not paragraphs:
        raise HTTPException(400, "El texto está vacío")

    url = urldefrag(body.url.strip()).url if body.url else None
    host = library.source_host(url)
    if body.work_id is not None:
        work = get_work_or_404(db, body.work_id)
        if host and work.source_host and work.source_host != host:
            raise HTTPException(
                409, f"Esta novela es de {work.source_host}. Los capítulos de {host} van en otra novela."
            )
        work.source_host = work.source_host or host
    elif body.work_title and body.work_title.strip():
        work = Work(
            title=body.work_title.strip(),
            source_host=host,
            source_lang=body.source_lang,
            target_lang=body.target_lang,
        )
        db.add(work)
        db.flush()
    else:
        raise HTTPException(400, "Indica la novela de destino")

    chapter = None
    if url:
        chapter = db.scalar(select(Chapter).where(Chapter.work_id == work.id, Chapter.url == url).limit(1))
    updated = chapter is not None
    if chapter is None:
        title = body.chapter_title.strip()
        chapter = Chapter(work_id=work.id, title=title, url=url, number=numbering.parse_chapter_number(title, url))
        numbering.place_chapter(db, chapter)
        db.add(chapter)
        db.flush()

    library.store_content(db, chapter, paragraphs)
    # Texto distinto: se descarta la traducción previa.
    db.execute(
        delete(Translation).where(Translation.chapter_id == chapter.id, Translation.source_hash != chapter.content_hash)
    )
    if body.translate:
        reading.request_translation(db, chapter, priority=queue.PRIORITY_MANUAL, origin="manual")
    db.commit()
    bus.publish({"type": "work", "work_id": work.id})
    return {
        "work_id": work.id,
        "chapter_id": chapter.id,
        "position": chapter.position,
        "number": chapter.number,
        "updated": updated,
    }
