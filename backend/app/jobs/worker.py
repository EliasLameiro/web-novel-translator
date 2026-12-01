import logging
import threading

from app.db import session_scope
from app.jobs import queue
from app.jobs.errors import JobCancelled, JobPreempted, PermanentJobError, RetryLater
from app.jobs.handlers import HANDLERS
from app.models import Job

logger = logging.getLogger(__name__)

BACKOFF_SECONDS = 30


def run_job(job_id: int) -> None:
    """Ejecuta un trabajo reclamado y actualiza su estado."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job_type, attempts, max_attempts = job.type, job.attempts, job.max_attempts

    context = queue.JobContext(job_id)
    try:
        HANDLERS[job_type](context)
    except JobCancelled:
        return
    except JobPreempted:
        queue.requeue(job_id)
    except PermanentJobError as exc:
        queue.mark_failed(job_id, str(exc))
    except RetryLater as exc:
        if exc.counts and attempts + 1 >= max_attempts:
            queue.mark_failed(job_id, str(exc))
        else:
            queue.requeue(job_id, delay_seconds=exc.delay_seconds, error=str(exc), count_attempt=exc.counts)
    except Exception as exc:
        logger.exception("Fallo en el trabajo %s (%s)", job_id, job_type)
        message = f"{type(exc).__name__}: {exc}"
        if attempts + 1 >= max_attempts:
            queue.mark_failed(job_id, message)
        else:
            queue.requeue(job_id, delay_seconds=BACKOFF_SECONDS * (attempts + 1), error=message, count_attempt=True)
    else:
        queue.mark_done(job_id)


class LaneWorker(threading.Thread):

    def __init__(self, lane: str, stop: threading.Event, poll_seconds: float = 1.0) -> None:
        super().__init__(name=f"worker-{lane}", daemon=True)
        self.lane = lane
        self.stop_event = stop
        self.poll_seconds = poll_seconds

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                job_id = queue.claim_next(self.lane)
                if job_id is None:
                    self.stop_event.wait(self.poll_seconds)
                    continue
                run_job(job_id)
            except Exception:
                logger.exception("Error en el bucle del carril %s", self.lane)
                self.stop_event.wait(5)
