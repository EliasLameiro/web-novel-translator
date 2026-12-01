"""Importación de EPUB, TXT y texto pegado."""

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import ebooklib
from bs4 import BeautifulSoup
from charset_normalizer import from_bytes
from ebooklib import epub

from app.translation.segmenter import split_paragraphs

CHAPTER_HEADING = re.compile(
    r"^\s*(chapter\s+\d+|cap[ií]tulo\s+\d+|ep(isode)?\.?\s*\d+"
    r"|第\s*[\d一二三四五六七八九十百千零]+\s*[章话話回节節]|제?\s*\d+\s*[화장](?=[\s:：.\-–—]|$)).*$",
    re.IGNORECASE,
)
MAX_HEADING_LENGTH = 80
MIN_EPUB_DOCUMENT_CHARS = 150


class FileImportError(Exception):
    pass


@dataclass
class ParsedChapter:
    title: str
    paragraphs: list[str]


@dataclass
class ParsedBook:
    title: str | None
    author: str | None
    chapters: list[ParsedChapter]


def split_text(text: str, default_title: str = "Capítulo 1") -> list[ParsedChapter]:
    """Divide por encabezados de capítulo; sin ellos, un único capítulo."""
    lines = split_paragraphs(text)
    chapters: list[ParsedChapter] = []
    current: ParsedChapter | None = None
    preface: list[str] = []
    for line in lines:
        if len(line) <= MAX_HEADING_LENGTH and CHAPTER_HEADING.match(line):
            current = ParsedChapter(title=line, paragraphs=[])
            chapters.append(current)
        elif current is not None:
            current.paragraphs.append(line)
        else:
            preface.append(line)
    if not chapters:
        return [ParsedChapter(title=default_title, paragraphs=preface)] if preface else []
    chapters = [chapter for chapter in chapters if chapter.paragraphs]
    return chapters


def parse_txt(content: bytes, filename: str) -> ParsedBook:
    best = from_bytes(content).best()
    if best is None:
        raise FileImportError("No se ha podido leer el archivo de texto")
    chapters = split_text(str(best))
    if not chapters:
        raise FileImportError("El archivo no contiene texto")
    return ParsedBook(title=Path(filename).stem, author=None, chapters=chapters)


def _epub_metadata(book: epub.EpubBook, name: str) -> str | None:
    values = book.get_metadata("DC", name)
    return values[0][0] if values else None


def parse_epub(content: bytes, filename: str) -> ParsedBook:
    with tempfile.NamedTemporaryFile(suffix=".epub") as handle:
        handle.write(content)
        handle.flush()
        try:
            book = epub.read_epub(handle.name, {"ignore_ncx": True})
        except Exception as exc:
            raise FileImportError(f"El EPUB no es válido: {exc}") from exc

    chapters: list[ParsedChapter] = []
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        soup = BeautifulSoup(item.get_content(), "lxml")
        for tag in soup(["script", "style"]):
            tag.decompose()
        heading = soup.find(["h1", "h2", "h3"])
        title = heading.get_text(" ", strip=True) if heading else None
        paragraphs = split_paragraphs(soup.body.get_text("\n") if soup.body else soup.get_text("\n"))
        if title and paragraphs and paragraphs[0] == title:
            paragraphs = paragraphs[1:]
        if sum(map(len, paragraphs)) < MIN_EPUB_DOCUMENT_CHARS:
            continue
        chapters.append(ParsedChapter(title=title or f"Capítulo {len(chapters) + 1}", paragraphs=paragraphs))
    if not chapters:
        raise FileImportError("El EPUB no contiene capítulos legibles")
    return ParsedBook(
        title=_epub_metadata(book, "title") or Path(filename).stem,
        author=_epub_metadata(book, "creator"),
        chapters=chapters,
    )


def parse_upload(content: bytes, filename: str) -> ParsedBook:
    suffix = Path(filename).suffix.lower()
    if suffix == ".epub":
        return parse_epub(content, filename)
    if suffix == ".txt":
        return parse_txt(content, filename)
    raise FileImportError("Formato no admitido: usa EPUB o TXT")
