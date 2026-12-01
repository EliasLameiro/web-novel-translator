from fastapi import APIRouter

from app.api import capture, chapters, events, exports, glossary, jobs, settings, works

api_router = APIRouter(prefix="/api")
for module in (works, chapters, capture, glossary, jobs, events, exports, settings):
    api_router.include_router(module.router)
