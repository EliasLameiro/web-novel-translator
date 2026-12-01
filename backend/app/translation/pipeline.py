"""Traducción de capítulos. La sesión de BD no queda abierta durante las llamadas al modelo."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from sqlalchemy import delete, select

from app.db import session_scope, utcnow
from app.events import bus
from app.jobs.errors import PermanentJobError, RetryLater
from app.jobs.queue import JobContext
from app.models import Chapter, EngineProfile, Segment, Translation, TranslationSegment, Work
from app.translation import glossary
from app.translation.engines import build_engine
from app.translation.engines.base import (
    EngineBadResponse,
    EngineRateLimited,
    EngineUnavailable,
    TranslationEngine,
)
from app.translation.prompts import TranslationContext
from app.sources.titles import literal_title
from app.translation.segmenter import Item, detect_language, has_letters, make_chunks
from app.translation.validator import validate_batch

logger = logging.getLogger(__name__)

T = TypeVar("T")

TITLE_ID = 0
RETRIES_PER_BATCH = 2
CONTEXT_PARAGRAPHS = 3
ENGINE_RETRY_SECONDS = 60


_CJK_QUOTES = str.maketrans({"「": "«", "」": "»", "『": "«", "』": "»"})


def normalize_quotes(text: str, target_lang: str) -> str:
    """Las comillas japonesas y chinas no se usan fuera de esos idiomas."""
    if target_lang.split("-")[0] in ("ja", "zh"):
        return text
    return text.translate(_CJK_QUOTES)


class EngineChain:
    """Motor principal, con respaldo si no está disponible."""

    def __init__(self, primary: TranslationEngine, fallback: TranslationEngine | None) -> None:
        self.current = primary
        self.fallback = fallback

    def run(self, call: Callable[[TranslationEngine], T]) -> T:
        try:
            return call(self.current)
        except (EngineUnavailable, EngineRateLimited) as exc:
            if self.fallback is None:
                raise
            logger.warning("%s no disponible (%s); se usa %s", self.current.name, exc, self.fallback.name)
            self.current, self.fallback = self.fallback, None
            return call(self.current)


def resolve_profiles(db, work: Work) -> tuple[EngineProfile, EngineProfile | None]:
    profile = db.get(EngineProfile, work.engine_profile_id) if work.engine_profile_id else None
    profile = profile or db.scalar(select(EngineProfile).where(EngineProfile.is_default).limit(1))
    if profile is None:
        raise PermanentJobError("No hay ningún motor de traducción configurado")
    fallback = db.get(EngineProfile, work.fallback_profile_id) if work.fallback_profile_id else None
    if fallback is not None and fallback.id == profile.id:
        fallback = None
    return profile, fallback


def translate_resilient(
    chain: EngineChain,
    items: list[Item],
    context: TranslationContext,
    checkpoint: Callable[[], None] = lambda: None,
) -> tuple[dict[int, str], int]:
    """Divide el lote en cuanto se rechaza; reintenta solo los párrafos sueltos. Devuelve resultado y avisos."""
    best: dict[int, str] = {}
    for _ in range(RETRIES_PER_BATCH + 1):
        checkpoint()
        try:
            result = chain.run(lambda engine: engine.translate(items, context))
        except EngineBadResponse as exc:
            logger.warning("Respuesta inválida: %s", exc)
            continue
        result = {item_id: normalize_quotes(text, context.target_lang) for item_id, text in result.items()}
        problems = validate_batch(items, result, context.target_lang)
        if not problems:
            return result, 0
        logger.warning("Lote rechazado: %s", "; ".join(problems[:5]))
        best = result
        # Con lotes grandes el modelo suele fallar en unos pocos párrafos: mejor partir que repetir todo.
        if len(items) > 1:
            break

    if len(items) > 1:
        middle = len(items) // 2
        left, left_warnings = translate_resilient(chain, items[:middle], context, checkpoint)
        previous = [left[item.id] for item in items[:middle]][-CONTEXT_PARAGRAPHS:]
        right_context = TranslationContext(context.source_lang, context.target_lang, context.glossary, previous)
        right, right_warnings = translate_resilient(chain, items[middle:], right_context, checkpoint)
        return {**left, **right}, left_warnings + right_warnings

    # Un párrafo fallido no bloquea el capítulo.
    text = best.get(items[0].id, "").strip()
    if text:
        return {items[0].id: text}, 1
    raise RetryLater(f"El modelo no ha podido traducir el párrafo {items[0].id}", ENGINE_RETRY_SECONDS)


@dataclass
class _Snapshot:
    translation_id: int
    work_id: int
    title: str
    needs_title: bool
    source_lang: str
    target_lang: str
    needs_glossary: bool
    paragraphs: list[str]
    done: dict[int, str]
    chain: EngineChain


def _prepare(chapter_id: int, force: bool) -> _Snapshot | None:
    with session_scope() as db:
        chapter = db.get(Chapter, chapter_id)
        if chapter is None:
            raise PermanentJobError("El capítulo ya no existe")
        work = db.get(Work, chapter.work_id)
        paragraphs = list(
            db.scalars(select(Segment.text).where(Segment.chapter_id == chapter_id).order_by(Segment.idx))
        )
        if not paragraphs or chapter.content_hash is None:
            raise PermanentJobError("El capítulo no tiene texto")
        if work.source_lang == "auto":
            work.source_lang = detect_language("\n".join(paragraphs))

        translation = db.scalar(
            select(Translation)
            .where(
                Translation.chapter_id == chapter_id,
                Translation.status == "running",
                Translation.source_hash == chapter.content_hash,
            )
            .order_by(Translation.id.desc())
            .limit(1)
        )
        if translation is None and not force:
            finished = db.scalar(
                select(Translation.id)
                .where(
                    Translation.chapter_id == chapter_id,
                    Translation.status == "done",
                    Translation.source_hash == chapter.content_hash,
                )
                .limit(1)
            )
            if finished is not None:
                return None

        profile, fallback = resolve_profiles(db, work)
        if translation is None:
            translation = Translation(
                chapter_id=chapter_id,
                source_hash=chapter.content_hash,
                engine=profile.name,
                model=profile.model,
                glossary_version=work.glossary_version,
            )
            db.add(translation)
            db.flush()

        done = dict(
            db.execute(
                select(TranslationSegment.idx, TranslationSegment.text).where(
                    TranslationSegment.translation_id == translation.id
                )
            ).all()
        )
        return _Snapshot(
            translation_id=translation.id,
            work_id=work.id,
            title=chapter.title,
            needs_title=translation.title is None,
            source_lang=work.source_lang,
            target_lang=work.target_lang,
            needs_glossary=not chapter.glossary_done,
            paragraphs=paragraphs,
            done=done,
            chain=EngineChain(build_engine(profile), build_engine(fallback) if fallback else None),
        )


def _save_batch(snapshot: _Snapshot, result: dict[int, str], warnings: int) -> None:
    with session_scope() as db:
        translation = db.get(Translation, snapshot.translation_id)
        for item_id, text in result.items():
            if item_id == TITLE_ID:
                translation.title = text
            else:
                db.add(TranslationSegment(translation_id=translation.id, idx=item_id - 1, text=text))
        translation.warnings += warnings
        translation.engine = snapshot.chain.current.name
        translation.model = snapshot.chain.current.model


def _finish(snapshot: _Snapshot, chapter_id: int) -> None:
    with session_scope() as db:
        translation = db.get(Translation, snapshot.translation_id)
        work = db.get(Work, snapshot.work_id)
        translation.status = "done"
        translation.completed_at = utcnow()
        translation.glossary_version = work.glossary_version
        chapter = db.get(Chapter, chapter_id)
        if translation.title and not chapter.title_edited:
            chapter.translated_title = translation.title
        db.execute(delete(Translation).where(Translation.chapter_id == chapter_id, Translation.id != translation.id))
    bus.publish({"type": "translation", "work_id": snapshot.work_id, "chapter_id": chapter_id})


def _context(snapshot: _Snapshot, terms: list[tuple[str, str]], chunk: list[Item]) -> TranslationContext:
    first_index = min((item.id - 1 for item in chunk if item.id != TITLE_ID), default=0)
    previous = [snapshot.done[i] for i in range(max(0, first_index - CONTEXT_PARAGRAPHS), first_index) if i in snapshot.done]
    return TranslationContext(
        source_lang=snapshot.source_lang,
        target_lang=snapshot.target_lang,
        glossary=glossary.relevant_terms(terms, "\n".join(item.text for item in chunk)),
        previous=previous,
    )


def _translate(context: JobContext, chapter_id: int, snapshot: _Snapshot) -> None:
    total = len(snapshot.paragraphs)

    # Lo que no tiene letras ("***", "...") no necesita pasar por el modelo.
    literal = {
        index + 1: text
        for index, text in enumerate(snapshot.paragraphs)
        if index not in snapshot.done and not has_letters(text)
    }
    if literal:
        _save_batch(snapshot, literal, 0)
        snapshot.done.update({item_id - 1: text for item_id, text in literal.items()})

    context.progress(len(snapshot.done), total)

    if snapshot.needs_glossary:
        snapshot.chain.run(
            lambda engine: glossary.extract_for_chapter(
                engine,
                snapshot.work_id,
                chapter_id,
                snapshot.paragraphs,
                snapshot.source_lang,
                snapshot.target_lang,
                context.checkpoint,
            )
        )

    with session_scope() as db:
        terms = glossary.load_terms(db, snapshot.work_id)

    pending = [Item(index + 1, text) for index, text in enumerate(snapshot.paragraphs) if index not in snapshot.done]
    chunks = make_chunks(pending, snapshot.chain.current.max_chunk_tokens)
    if snapshot.needs_title and snapshot.title.strip():
        if chunks:
            chunks[0].insert(0, Item(TITLE_ID, snapshot.title))
        else:
            chunks = [[Item(TITLE_ID, snapshot.title)]]

    for chunk in chunks:
        context.checkpoint()
        result, warnings = translate_resilient(snapshot.chain, chunk, _context(snapshot, terms, chunk), context.checkpoint)
        _save_batch(snapshot, result, warnings)
        snapshot.done.update({item_id - 1: text for item_id, text in result.items() if item_id != TITLE_ID})
        context.progress(len(snapshot.done), total)
        bus.publish({"type": "translation_progress", "work_id": snapshot.work_id, "chapter_id": chapter_id})

    _finish(snapshot, chapter_id)


def translate_chapter(context: JobContext, chapter_id: int, force: bool = False) -> None:
    snapshot = _prepare(chapter_id, force)
    if snapshot is None:
        return
    try:
        _translate(context, chapter_id, snapshot)
    except EngineRateLimited as exc:
        raise RetryLater(str(exc), exc.retry_after, counts=False) from exc
    except EngineUnavailable as exc:
        raise RetryLater(str(exc), ENGINE_RETRY_SECONDS) from exc


TITLE_BATCH = 40
WORK_TITLE_ID = 0


def _save_titles(work_id: int, result: dict[int, str]) -> None:
    with session_scope() as db:
        for item_id, text in result.items():
            if item_id == WORK_TITLE_ID:
                work = db.get(Work, work_id)
                if work.translated_title is None:
                    work.translated_title = text
                continue
            chapter = db.get(Chapter, item_id)
            if chapter is not None and not chapter.title_edited and chapter.translated_title is None:
                chapter.translated_title = text
    bus.publish({"type": "work", "work_id": work_id})


def translate_titles(context: JobContext, work_id: int) -> None:
    """Traduce el título de la obra y los de los capítulos que aún no lo tienen."""
    with session_scope() as db:
        work = db.get(Work, work_id)
        if work is None:
            raise PermanentJobError("La obra ya no existe")
        rows = db.execute(
            select(Chapter.id, Chapter.title)
            .where(Chapter.work_id == work_id, Chapter.translated_title.is_(None), Chapter.title_edited.is_(False))
            .order_by(Chapter.position)
        ).all()
        target_lang = work.target_lang
        literal = {chapter_id: text for chapter_id, title in rows if (text := literal_title(title, target_lang))}
        pending = [Item(chapter_id, title) for chapter_id, title in rows if chapter_id not in literal and has_letters(title)]
        if work.translated_title is None:
            pending.insert(0, Item(WORK_TITLE_ID, work.title))
        if not pending:
            _save_titles(work_id, literal)
            return
        source_lang = work.source_lang
        if source_lang == "auto":
            source_lang = detect_language(" ".join(item.text for item in pending))
        terms = glossary.load_terms(db, work_id)
        profile, fallback = resolve_profiles(db, work)
        chain = EngineChain(build_engine(profile), build_engine(fallback) if fallback else None)

    _save_titles(work_id, literal)
    total = len(pending)
    try:
        for start in range(0, total, TITLE_BATCH):
            context.checkpoint()
            chunk = pending[start : start + TITLE_BATCH]
            text = " ".join(item.text for item in chunk)
            batch_context = TranslationContext(source_lang, target_lang, glossary.relevant_terms(terms, text), [])
            result, _ = translate_resilient(chain, chunk, batch_context, context.checkpoint)
            _save_titles(work_id, result)
            context.progress(start + len(chunk), total)
    except EngineRateLimited as exc:
        raise RetryLater(str(exc), exc.retry_after, counts=False) from exc
    except EngineUnavailable as exc:
        raise RetryLater(str(exc), ENGINE_RETRY_SECONDS) from exc
