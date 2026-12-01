from collections.abc import Callable

from app.db import session_scope
from app.jobs.errors import PermanentJobError
from app.jobs.queue import JobContext
from app.models import Job
from app.services import fetching
from app.translation import pipeline


def _load(context: JobContext) -> Job:
    with session_scope() as db:
        job = db.get(Job, context.job_id)
        if job is None:
            raise PermanentJobError("El trabajo ya no existe")
        return job


def translate_chapter(context: JobContext) -> None:
    job = _load(context)
    fetching.ensure_fetched(job.chapter_id)
    context.checkpoint()
    pipeline.translate_chapter(context, job.chapter_id, force=bool(job.payload.get("force")))


def translate_titles(context: JobContext) -> None:
    job = _load(context)
    pipeline.translate_titles(context, job.work_id)


def import_work(context: JobContext) -> None:
    job = _load(context)
    fetching.import_work(job.work_id, job.payload["url"], translate_first=job.payload.get("translate_first", 0))


def check_updates(context: JobContext) -> None:
    job = _load(context)
    fetching.check_updates(job.work_id)


HANDLERS: dict[str, Callable[[JobContext], None]] = {
    "translate_chapter": translate_chapter,
    "translate_titles": translate_titles,
    "import_work": import_work,
    "check_updates": check_updates,
}
