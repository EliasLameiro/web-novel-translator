"""Extracción del número de capítulo a partir del título o la URL."""

import re
import unicodedata
from collections.abc import Sequence
from urllib.parse import unquote, urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Chapter

_NUMBER = r"(\d+(?:\.\d+)?)"
_CHINESE_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CHINESE_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}

_TITLE_PATTERNS = [
    # Chapter 400, Ch. 400, Capítulo 400, Cap 400, Episode 400, Ep.400
    re.compile(rf"\b(?:chapter|chap|ch|cap[ií]tulo|capitulo|cap|episode|ep)\s*\.?\s*#?\s*{_NUMBER}", re.IGNORECASE),
    # 400화, 400장, 第400章, 第400话
    re.compile(rf"{_NUMBER}\s*[화장]"),
    re.compile(rf"第\s*{_NUMBER}\s*[章话話回节節]"),
    # "400 - Título" o "400. Título"
    re.compile(rf"^\s*{_NUMBER}\s*(?:[.:\-–—)]|$)"),
]
_CHINESE_TITLE = re.compile(rf"第\s*([{''.join(_CHINESE_DIGITS)}十百千万]+)\s*[章话話回节節]")
_URL_PATTERNS = [
    re.compile(rf"(?:chapter|chap|ch|capitulo|episode|ep)[-_/]?{_NUMBER}(?:[-_/.]|$)", re.IGNORECASE),
]


def _chinese_to_int(text: str) -> int | None:
    total = section = digit = 0
    for char in text:
        if char in _CHINESE_UNITS:
            unit = _CHINESE_UNITS[char]
            if unit == 10000:
                total = (total + section + digit) * unit
                section = 0
            else:
                section += (digit or 1) * unit
            digit = 0
        elif char in _CHINESE_DIGITS:
            digit = _CHINESE_DIGITS[char]
        else:
            return None
    return total + section + digit or None


def parse_chapter_number(title: str | None, url: str | None = None) -> float | None:
    """Busca en el título y, si no, en la URL."""
    if title:
        text = unicodedata.normalize("NFKC", title)
        for pattern in _TITLE_PATTERNS:
            match = pattern.search(text)
            if match:
                return float(match.group(1))
        match = _CHINESE_TITLE.search(text)
        if match and (value := _chinese_to_int(match.group(1))):
            return float(value)
    if url:
        path = unquote(urlparse(url).path)
        for pattern in _URL_PATTERNS:
            matches = pattern.findall(path)
            if matches:
                return float(matches[-1])
    return None


def insertion_index(numbers: Sequence[float | None], number: float | None) -> int:
    """Índice de inserción en una lista ordenada. Los `None` se ignoran; sin número, al final."""
    if number is not None:
        for index, other in enumerate(numbers):
            if other is not None and other > number:
                return index
    return len(numbers)


def place_chapter(db: Session, chapter: Chapter) -> None:
    """Coloca el capítulo por número y renumera posiciones. Sin referencia, no se mueve (o va al final si es nuevo)."""
    stmt = select(Chapter).where(Chapter.work_id == chapter.work_id).order_by(Chapter.position, Chapter.id)
    if chapter.id is not None:
        stmt = stmt.where(Chapter.id != chapter.id)
    others = list(db.scalars(stmt))
    if chapter.number is None or all(other.number is None for other in others):
        if chapter.position is None:
            chapter.position = max((other.position for other in others), default=0) + 1
        return
    index = insertion_index([other.number for other in others], chapter.number)
    others.insert(index, chapter)
    for position, item in enumerate(others, start=1):
        if item.position != position:
            item.position = position


def display_number(chapter: Chapter) -> int | float:
    """Número real o, si no existe, la posición. 400.0 -> 400."""
    if chapter.number is None:
        return chapter.position
    return int(chapter.number) if chapter.number.is_integer() else chapter.number


def display_number_column():
    """Equivalente SQL de `display_number`."""
    return func.coalesce(Chapter.number, Chapter.position)
