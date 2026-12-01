from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Chapter, Work

DbSession = Annotated[Session, Depends(get_db)]


def get_work_or_404(db: Session, work_id: int) -> Work:
    work = db.get(Work, work_id)
    if work is None:
        raise HTTPException(404, "Obra no encontrada")
    return work


def get_chapter_or_404(db: Session, chapter_id: int) -> Chapter:
    chapter = db.get(Chapter, chapter_id)
    if chapter is None:
        raise HTTPException(404, "Capítulo no encontrado")
    return chapter
