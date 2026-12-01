from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response

from app.api.deps import DbSession, get_work_or_404
from app.services import export

router = APIRouter(prefix="/works/{work_id}/export", tags=["exports"])

MEDIA_TYPES = {"epub": "application/epub+zip", "txt": "text/plain; charset=utf-8"}
MAX_MISSING_LISTED = 50


@router.get("/preview")
def preview(work_id: int, db: DbSession, first: float | None = None, last: float | None = None):
    get_work_or_404(db, work_id)
    selection = export.select_chapters(db, work_id, first, last)
    return {
        "total": selection.total,
        "translated": len(selection.chapters),
        "missing": selection.missing[:MAX_MISSING_LISTED],
        "missing_count": len(selection.missing),
    }


@router.get("")
def download(
    work_id: int,
    db: DbSession,
    format: Literal["epub", "txt"] = "epub",
    first: float | None = None,
    last: float | None = None,
):
    work = get_work_or_404(db, work_id)
    selection = export.select_chapters(db, work_id, first, last)
    if not selection.chapters:
        raise HTTPException(404, "No hay capítulos traducidos en esa selección")
    content = export.to_epub(work, selection) if format == "epub" else export.to_txt(work, selection)
    filename = quote(export.export_filename(work, selection, format))
    return Response(
        content=content,
        media_type=MEDIA_TYPES[format],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
