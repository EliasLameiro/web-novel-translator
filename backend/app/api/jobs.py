from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update

from app.api.deps import DbSession
from app.db import utcnow
from app.events import bus
from app.jobs import queue
from app.models import Chapter, Job, Work
from app.schemas import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])

FINISHED_STATUSES = ("done", "failed", "cancelled")


@router.get("", response_model=list[JobOut])
def list_jobs(db: DbSession, limit: int = 200):
    rows = db.execute(
        select(Job, func.coalesce(Work.translated_title, Work.title), func.coalesce(Chapter.translated_title, Chapter.title))
        .outerjoin(Work, Work.id == Job.work_id)
        .outerjoin(Chapter, Chapter.id == Job.chapter_id)
        .order_by(Job.id.desc())
        .limit(min(limit, 500))
    ).all()
    result: list[JobOut] = []
    for job, work_title, chapter_title in rows:
        out = JobOut.model_validate(job)
        out.work_title = work_title
        out.chapter_title = chapter_title
        result.append(out)
    return result


class PauseIn(BaseModel):
    paused: bool


@router.get("/pause")
def get_pause(db: DbSession):
    return {"paused": queue.translations_paused(db)}


@router.put("/pause")
def set_pause(body: PauseIn, db: DbSession):
    queue.set_translations_paused(db, body.paused)
    db.commit()
    bus.publish({"type": "pause", "paused": body.paused})
    return {"paused": body.paused}


@router.post("/cancel-translations")
def cancel_translations(db: DbSession):
    result = db.execute(
        update(Job)
        .where(Job.type == "translate_chapter", Job.status.in_(queue.ACTIVE_STATUSES))
        .values(status="cancelled", finished_at=utcnow())
    )
    db.commit()
    bus.publish({"type": "jobs"})
    return {"cancelled": result.rowcount}


@router.post("/{job_id}/cancel", status_code=204)
def cancel_job(job_id: int, db: DbSession):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Trabajo no encontrado")
    if job.status not in queue.ACTIVE_STATUSES:
        return
    job.status = "cancelled"
    job.finished_at = utcnow()
    if job.type == "import_work" and job.work_id:
        work = db.get(Work, job.work_id)
        if work and work.status == "importing":
            work.status = "failed"
            work.error = "Importación cancelada"
    db.commit()
    queue.publish_job(job)


@router.post("/{job_id}/retry", status_code=204)
def retry_job(job_id: int, db: DbSession):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Trabajo no encontrado")
    if job.status not in ("failed", "cancelled"):
        raise HTTPException(409, "Ese trabajo sigue activo o ya ha terminado bien")
    if job.dedupe_key and db.scalar(
        select(Job.id).where(Job.dedupe_key == job.dedupe_key, Job.status.in_(queue.ACTIVE_STATUSES)).limit(1)
    ):
        raise HTTPException(409, "Ya hay un trabajo activo para esto")
    job.status = "queued"
    job.attempts = 0
    job.error = None
    job.run_after = utcnow()
    job.finished_at = None
    if job.type == "import_work" and job.work_id:
        work = db.get(Work, job.work_id)
        if work:
            work.status = "importing"
            work.error = None
    if job.type == "translate_chapter" and job.chapter_id:
        chapter = db.get(Chapter, job.chapter_id)
        if chapter and chapter.status in ("failed", "locked"):
            chapter.status = "pending"
            chapter.error = None
    db.commit()
    queue.publish_job(job)


@router.delete("/finished", status_code=204)
def clear_finished(db: DbSession):
    db.execute(delete(Job).where(Job.status.in_(FINISHED_STATUSES)))
    db.commit()
