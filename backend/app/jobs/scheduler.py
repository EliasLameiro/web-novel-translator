import logging
import threading
from datetime import timedelta

from sqlalchemy import exists, or_, select

from app.db import session_scope, utcnow
from app.jobs import queue
from app.models import Work, WorkSource
from app.services.library import get_setting

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


def enqueue_due_checks() -> int:
    """Encola las obras seguidas pendientes de comprobar."""
    with session_scope() as db:
        hours = float(get_setting(db, "check_interval_hours"))
        threshold = utcnow() - timedelta(hours=hours)
        works = list(
            db.scalars(
                select(Work).where(
                    Work.followed,
                    Work.status == "ready",
                    exists().where(WorkSource.work_id == Work.id),
                    or_(Work.last_checked_at.is_(None), Work.last_checked_at <= threshold),
                )
            )
        )
        for work in works:
            # Se marca antes para no reintentar cada minuto si la web falla.
            work.last_checked_at = utcnow()
            queue.enqueue(
                db,
                "check_updates",
                work_id=work.id,
                priority=queue.PRIORITY_BACKGROUND,
                origin="scheduler",
                dedupe_key=f"check:{work.id}",
            )
        return len(works)


class UpdateScheduler(threading.Thread):
    def __init__(self, stop: threading.Event) -> None:
        super().__init__(name="scheduler", daemon=True)
        self.stop_event = stop

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                enqueue_due_checks()
            except Exception:
                logger.exception("Error comprobando novedades")
            self.stop_event.wait(TICK_SECONDS)
