import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import api_router
from app.config import settings
from app.db import session_scope
from app.events import bus
from app.jobs import queue
from app.jobs.scheduler import UpdateScheduler
from app.jobs.worker import LaneWorker
from app.services.library import ensure_default_engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    bus.bind_loop(asyncio.get_running_loop())
    with session_scope() as db:
        ensure_default_engine(db)

    stop = threading.Event()
    threads: list[threading.Thread] = []
    if not settings.disable_workers:
        queue.recover_interrupted()
        threads = [LaneWorker("llm", stop), LaneWorker("net", stop), UpdateScheduler(stop)]
        for thread in threads:
            thread.start()
    yield
    stop.set()
    for thread in threads:
        thread.join(timeout=2)


app = FastAPI(title="Traductor de novelas", lifespan=lifespan)
app.include_router(api_router)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
EXTENSION_SCHEMES = ("chrome-extension://", "moz-extension://")


@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    """Otra web abierta en el navegador no puede modificar datos (CSRF). Sí la propia app y la extensión."""
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and not origin.startswith(EXTENSION_SCHEMES):
        if urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Origen no permitido"}, status_code=403)
    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
