import logging
from collections.abc import Callable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import session_scope
from app.models import Chapter, GlossaryTerm, Segment, Translation, Work
from app.translation.engines.base import EngineBadResponse, TranslationEngine
from app.translation.prompts import TERM_CATEGORIES
from app.translation.segmenter import estimate_tokens

logger = logging.getLogger(__name__)

MAX_WINDOW_TOKENS = 2500
MAX_WINDOWS = 3
MAX_NEW_TERMS_PER_CHAPTER = 30
MAX_TERM_LENGTH = 60
MAX_TERMS_PER_CHUNK = 60


def relevant_terms(terms: list[tuple[str, str]], text: str) -> list[tuple[str, str]]:
    """Solo los términos presentes en el texto, los más largos primero."""
    lowered = text.casefold()
    found = [term for term in terms if term[0].casefold() in lowered]
    return sorted(found, key=lambda term: len(term[0]), reverse=True)[:MAX_TERMS_PER_CHUNK]


def load_terms(db: Session, work_id: int) -> list[tuple[str, str]]:
    rows = db.execute(select(GlossaryTerm.source, GlossaryTerm.target).where(GlossaryTerm.work_id == work_id))
    return [(source, target) for source, target in rows]


def _windows(paragraphs: list[str]) -> list[str]:
    windows: list[str] = []
    current: list[str] = []
    used = 0
    for paragraph in paragraphs:
        cost = estimate_tokens(paragraph)
        if current and used + cost > MAX_WINDOW_TOKENS:
            windows.append("\n".join(current))
            current, used = [], 0
        current.append(paragraph)
        used += cost
    if current:
        windows.append("\n".join(current))
    return windows[:MAX_WINDOWS]


def clean_candidates(raw: list[dict[str, str]], chapter_text: str, known: set[str]) -> list[GlossaryTerm]:
    """Descarta términos que no aparecen en el capítulo."""
    lowered = chapter_text.casefold()
    seen = {term.casefold() for term in known}
    accepted: list[GlossaryTerm] = []
    for candidate in raw:
        source = str(candidate.get("source", "")).strip()
        target = str(candidate.get("target", "")).strip()
        category = str(candidate.get("category", "other"))
        key = source.casefold()
        if not source or not target or len(source) > MAX_TERM_LENGTH or len(target) > MAX_TERM_LENGTH:
            continue
        if key in seen or key not in lowered:
            continue
        seen.add(key)
        accepted.append(
            GlossaryTerm(
                source=source,
                target=target,
                category=category if category in TERM_CATEGORIES else "other",
                origin="auto",
            )
        )
    return accepted[:MAX_NEW_TERMS_PER_CHAPTER]


def extract_for_chapter(
    engine: TranslationEngine,
    work_id: int,
    chapter_id: int,
    paragraphs: list[str],
    source_lang: str,
    target_lang: str,
    checkpoint: Callable[[], None],
) -> None:
    with session_scope() as db:
        known = {source for source, _ in load_terms(db, work_id)}

    chapter_text = "\n".join(paragraphs)
    raw: list[dict[str, str]] = []
    for window in _windows(paragraphs):
        checkpoint()
        try:
            raw.extend(engine.extract_terms(window, sorted(known), source_lang, target_lang))
        except EngineBadResponse as exc:
            # No crítico: se traduce sin glosario.
            logger.warning("Extracción de glosario fallida en el capítulo %s: %s", chapter_id, exc)

    with session_scope() as db:
        # Releer: los términos añadidos entretanto por el usuario tienen prioridad.
        current = {source for source, _ in load_terms(db, work_id)}
        accepted = clean_candidates(raw, chapter_text, current)
        for term in accepted:
            term.work_id = work_id
            db.add(term)
        if accepted:
            db.execute(update(Work).where(Work.id == work_id).values(glossary_version=Work.glossary_version + 1))
        db.execute(update(Chapter).where(Chapter.id == chapter_id).values(glossary_done=True))


def affected_chapters(db: Session, work_id: int, source_term: str) -> list[int]:
    """Capítulos ya traducidos cuyo original contiene el término."""
    escaped = source_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    stmt = (
        select(Chapter.id)
        .join(Segment, Segment.chapter_id == Chapter.id)
        .join(Translation, Translation.chapter_id == Chapter.id)
        .where(
            Chapter.work_id == work_id,
            Translation.status == "done",
            func.lower(Segment.text).like(f"%{escaped.lower()}%", escape="\\"),
        )
        .distinct()
        .order_by(Chapter.position)
    )
    return list(db.scalars(stmt))
