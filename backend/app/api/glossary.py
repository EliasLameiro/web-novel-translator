from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import DbSession, get_work_or_404
from app.jobs import queue
from app.models import Chapter, GlossaryTerm, Work
from app.schemas import GlossaryIn, GlossaryOut, GlossaryUpdate
from app.services import reading
from app.translation.glossary import affected_chapters

router = APIRouter(tags=["glossary"])


def _term_or_404(db: Session, work_id: int, term_id: int) -> GlossaryTerm:
    term = db.get(GlossaryTerm, term_id)
    if term is None or term.work_id != work_id:
        raise HTTPException(404, "Término no encontrado")
    return term


def _bump_version(db: Session, work_id: int) -> None:
    db.execute(update(Work).where(Work.id == work_id).values(glossary_version=Work.glossary_version + 1))


@router.get("/works/{work_id}/glossary", response_model=list[GlossaryOut])
def list_terms(work_id: int, db: DbSession):
    get_work_or_404(db, work_id)
    return list(db.scalars(select(GlossaryTerm).where(GlossaryTerm.work_id == work_id).order_by(GlossaryTerm.source)))


@router.post("/works/{work_id}/glossary", status_code=201)
def create_term(work_id: int, body: GlossaryIn, db: DbSession):
    get_work_or_404(db, work_id)
    source = body.source.strip()
    if db.scalar(select(GlossaryTerm.id).where(GlossaryTerm.work_id == work_id, GlossaryTerm.source == source)):
        raise HTTPException(409, "Ese término ya existe")
    term = GlossaryTerm(
        work_id=work_id,
        source=source,
        target=body.target.strip(),
        category=body.category,
        notes=body.notes,
        origin="user",
    )
    db.add(term)
    _bump_version(db, work_id)
    db.commit()
    return {"term": GlossaryOut.model_validate(term), "affected": len(affected_chapters(db, work_id, source))}


@router.patch("/works/{work_id}/glossary/{term_id}")
def update_term(work_id: int, term_id: int, body: GlossaryUpdate, db: DbSession):
    term = _term_or_404(db, work_id, term_id)
    changes = body.model_dump(exclude_unset=True)
    target_changed = "target" in changes and changes["target"].strip() != term.target
    for field, value in changes.items():
        setattr(term, field, value.strip() if field == "target" else value)
    term.origin = "user"
    if target_changed:
        _bump_version(db, work_id)
    db.commit()
    affected = len(affected_chapters(db, work_id, term.source)) if target_changed else 0
    return {"term": GlossaryOut.model_validate(term), "affected": affected}


@router.delete("/works/{work_id}/glossary/{term_id}", status_code=204)
def delete_term(work_id: int, term_id: int, db: DbSession):
    db.delete(_term_or_404(db, work_id, term_id))
    _bump_version(db, work_id)
    db.commit()


@router.post("/works/{work_id}/glossary/{term_id}/retranslate", status_code=202)
def retranslate_affected(work_id: int, term_id: int, db: DbSession):
    term = _term_or_404(db, work_id, term_id)
    chapter_ids = affected_chapters(db, work_id, term.source)
    for chapter_id in chapter_ids:
        reading.request_translation(
            db,
            db.get(Chapter, chapter_id),
            priority=queue.PRIORITY_BACKGROUND,
            origin="manual",
            force=True,
        )
    db.commit()
    return {"queued": len(chapter_ids)}
