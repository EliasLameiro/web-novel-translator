"""Limpieza de títulos de capítulo tomados de índices web."""

import re

_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
# Fechas y contadores que algunas webs meten en el enlace: "Chapter 5 1 year ago 20".
_TRAILING_NOISE = [
    re.compile(r"\s+\d+\s*(?:sec(?:ond)?|min(?:ute)?|hour|hr|day|week|month|year)s?\s+ago\b.*$", re.IGNORECASE),
    re.compile(r"\s+hace\s+\d+\s+(?:segundo|minuto|hora|día|dia|semana|mes|año)\w*\b.*$", re.IGNORECASE),
    re.compile(r"\s+\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b.*$"),
    re.compile(r"\s+\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b.*$"),
    re.compile(rf"\s+{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}\b.*$", re.IGNORECASE),
    re.compile(rf"\s+\d{{1,2}}\s+{_MONTHS},?\s+\d{{4}}\b.*$", re.IGNORECASE),
]
_PLACEHOLDER = re.compile(
    r"^(?:read(?: now| first(?: chapter)?)?|start reading|continue reading|first chapter|latest chapter|"
    r"leer(?: ahora)?|empezar a leer|primer capítulo|último capítulo)$",
    re.IGNORECASE,
)

_NUMBERED = [
    re.compile(r"^(?:chapter|chap|ch|cap[ií]tulo|cap)\s*\.?\s*(\d+(?:\.\d+)?)$", re.IGNORECASE),
    re.compile(r"^第\s*(\d+)\s*[章话話回节節]$"),
    re.compile(r"^(\d+)\s*[화장]$"),
]
_CHAPTER_WORD = {"es": "Capítulo", "en": "Chapter", "fr": "Chapitre", "pt": "Capítulo", "it": "Capitolo", "de": "Kapitel"}


def clean_chapter_title(title: str) -> str:
    text = " ".join(title.split())
    for pattern in _TRAILING_NOISE:
        text = pattern.sub("", text)
    return text.strip(" -–—|·•:")


def is_placeholder(title: str) -> bool:
    """Texto de botón ("Read Now") en lugar de un título."""
    return bool(_PLACEHOLDER.match(title.strip()))


def literal_title(title: str, target_lang: str) -> str | None:
    """Traducción directa de títulos como "Chapter 12" o "第12章", sin pasar por el modelo."""
    word = _CHAPTER_WORD.get(target_lang)
    if word is None:
        return None
    for pattern in _NUMBERED:
        if match := pattern.match(title.strip()):
            return f"{word} {match.group(1)}"
    return None
