"""Cola persistente en SQLite con carriles separados para LLM y red."""

from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import session_scope, utcnow
from app.events import bus
from app.jobs.errors import JobCancelled, JobPreempted
from app.models import Job, Setting

PRIORITY_READER = 0
PRIORITY_MANUAL = 10
PRIORITY_PRELOAD = 20
PRIORITY_BACKGROUND = 30

LANE_BY_TYPE = {
    "translate_chapter": "llm",
    "translate_titles": "llm",
    "import_work": "net",
    "check_updates": "net",
}
ACTIVE_STATUSES = ("queued", "running")
PAUSE_KEY = "translations_paused"


def translations_paused(db: Session) -> bool:
    row = db.get(Setting, PAUSE_KEY)
    return bool(row and row.value)


def set_translations_paused(db: Session, paused: bool) -> None:
    row = db.get(Setting, PAUSE_KEY)
    if row is None:
        db.add(Setting(key=PAUSE_KEY, value=paused))
    else:
        row.value = paused


def publish_job(job: Job) -> None:
    bus.publish(
        {
            "type": "job",
            "job_id": job.id,
            "job_type": job.type,
            "status": job.status,
            "work_id": job.work_id,
            "chapter_id": job.chapter_id,
            "done": job.progress_done,
            "total": job.progress_total,
            "error": job.error,
        }
    )


def enqueue(
    db: Session,
    job_type: str,
    *,
    work_id: int | None = None,
    chapter_id: int | None = None,
    payload: dict[str, Any] | None = None,
    priority: int = PRIORITY_MANUAL,
    origin: str = "manual",
    dedupe_key: str | None = None,
) -> Job:
    """Si ya existe uno activo igual, solo se sube su prioridad."""
    if dedupe_key:
        existing = db.scalar(
            select(Job).where(Job.dedupe_key == dedupe_key, Job.status.in_(ACTIVE_STATUSES)).limit(1)
        )
        if existing:
            if priority < existing.priority:
                existing.priority = priority
                if existing.origin == "preload":
                    existing.origin = origin
            if payload and payload.get("force"):
                existing.payload = {**existing.payload, "force": True}
            return existing
    job = Job(
        type=job_type,
        lane=LANE_BY_TYPE[job_type],
        work_id=work_id,
        chapter_id=chapter_id,
        payload=payload or {},
        priority=priority,
        origin=origin,
        dedupe_key=dedupe_key,
    )
    db.add(job)
    db.flush()
    return job


def claim_next(lane: str) -> int | None:
    with session_scope() as db:
        if lane == "llm" and translations_paused(db):
            return None
        job = db.scalar(
            select(Job)
            .where(Job.lane == lane, Job.status == "queued", Job.run_after <= utcnow())
            .order_by(Job.priority, Job.id)
            .limit(1)
        )
        if job is None:
            return None
        claimed = db.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == "queued")
            .values(status="running", started_at=utcnow(), error=None)
        )
        if claimed.rowcount != 1:
            return None
        db.commit()
        db.refresh(job)
        publish_job(job)
        return job.id


def recover_interrupted() -> int:
    """Al arrancar, reencola los trabajos que estaban en ejecución."""
    with session_scope() as db:
        result = db.execute(update(Job).where(Job.status == "running").values(status="queued"))
        return result.rowcount


def _finish(job_id: int, **values: Any) -> None:
    with session_scope() as db:
        # No sobrescribir una cancelación hecha durante la ejecución.
        db.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(**values))
        db.commit()
        job = db.get(Job, job_id)
        if job:
            publish_job(job)


def mark_done(job_id: int) -> None:
    _finish(job_id, status="done", finished_at=utcnow(), error=None)


def mark_failed(job_id: int, message: str) -> None:
    _finish(job_id, status="failed", finished_at=utcnow(), error=message)


def requeue(job_id: int, *, delay_seconds: float = 0, error: str | None = None, count_attempt: bool = False) -> None:
    values: dict[str, Any] = {
        "status": "queued",
        "run_after": utcnow() + timedelta(seconds=delay_seconds),
        "error": error,
    }
    if count_attempt:
        values["attempts"] = Job.attempts + 1
    _finish(job_id, **values)


class JobContext:
    """Contexto de un trabajo en ejecución."""

    def __init__(self, job_id: int) -> None:
        self.job_id = job_id

    def progress(self, done: int, total: int) -> None:
        with session_scope() as db:
            job = db.get(Job, self.job_id)
            if job is None:
                raise JobCancelled
            job.progress_done = done
            job.progress_total = total
            db.commit()
            publish_job(job)

    def checkpoint(self) -> None:
        """Lanza JobCancelled o JobPreempted si procede."""
        with session_scope() as db:
            job = db.get(Job, self.job_id)
            if job is None or job.status != "running":
                raise JobCancelled
            if job.lane == "llm" and translations_paused(db):
                raise JobPreempted
            urgent = db.scalar(
                select(Job.id)
                .where(
                    Job.lane == job.lane,
                    Job.status == "queued",
                    Job.priority < job.priority,
                    Job.run_after <= utcnow(),
                )
                .limit(1)
            )
            if urgent is not None:
                raise JobPreempted
