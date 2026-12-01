import html
import io
import re
from dataclasses import dataclass

from ebooklib import epub
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chapter, Translation, TranslationSegment, Work
from app.services.library import shown_title
from app.services.numbering import display_number, display_number_column


@dataclass
class ExportChapter:
    position: float
    title: str
    paragraphs: list[str]


@dataclass
class ExportSelection:
    chapters: list[ExportChapter]
    missing: list[float]
    total: int


def select_chapters(db: Session, work_id: int, first: float | None, last: float | None) -> ExportSelection:
    stmt = select(Chapter).where(Chapter.work_id == work_id).order_by(Chapter.position)
    shown = display_number_column()
    if first is not None:
        stmt = stmt.where(shown >= first)
    if last is not None:
        stmt = stmt.where(shown <= last)
    chapters = list(db.scalars(stmt))

    latest: dict[int, Translation] = {}
    if chapters:
        rows = db.scalars(
            select(Translation)
            .where(Translation.chapter_id.in_([c.id for c in chapters]), Translation.status == "done")
            .order_by(Translation.id)
        )
        latest = {row.chapter_id: row for row in rows}

    exported: list[ExportChapter] = []
    missing: list[int] = []
    for chapter in chapters:
        translation = latest.get(chapter.id)
        if translation is None:
            missing.append(display_number(chapter))
            continue
        paragraphs = list(
            db.scalars(
                select(TranslationSegment.text)
                .where(TranslationSegment.translation_id == translation.id)
                .order_by(TranslationSegment.idx)
            )
        )
        exported.append(ExportChapter(display_number(chapter), shown_title(chapter, translation.title), paragraphs))
    return ExportSelection(exported, missing, len(chapters))


def to_txt(work: Work, selection: ExportSelection) -> bytes:
    blocks = [work.translated_title or work.title]
    for chapter in selection.chapters:
        blocks.append(f"{chapter.title}\n\n" + "\n\n".join(chapter.paragraphs))
    return ("\n\n\n".join(blocks) + "\n").encode("utf-8")


def to_epub(work: Work, selection: ExportSelection) -> bytes:
    book = epub.EpubBook()
    title = work.translated_title or work.title
    book.set_identifier(f"traductor-novelas-{work.id}")
    book.set_title(title)
    book.set_language(work.target_lang)
    if work.author:
        book.add_author(work.author)

    items: list[epub.EpubHtml] = []
    for index, chapter in enumerate(selection.chapters, start=1):
        item = epub.EpubHtml(
            title=chapter.title,
            file_name=f"chapter_{index:05d}.xhtml",
            lang=work.target_lang,
        )
        body = "".join(f"<p>{html.escape(paragraph)}</p>" for paragraph in chapter.paragraphs)
        item.content = f"<h1>{html.escape(chapter.title)}</h1>{body}"
        book.add_item(item)
        items.append(item)

    book.toc = tuple(items)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]

    buffer = io.BytesIO()
    epub.write_epub(buffer, book)
    return buffer.getvalue()


def export_filename(work: Work, selection: ExportSelection, extension: str) -> str:
    base = re.sub(r'[\\/:*?"<>|]+', " ", work.translated_title or work.title).strip()[:120] or "novela"
    positions = [chapter.position for chapter in selection.chapters]
    if len(positions) == 1:
        suffix = f" - cap {positions[0]}"
    elif positions:
        suffix = f" - caps {positions[0]}-{positions[-1]}"
    else:
        suffix = ""
    return f"{base}{suffix}.{extension}"
