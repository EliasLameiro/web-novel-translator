import hashlib
import re
import unicodedata
from dataclasses import dataclass

from langdetect import DetectorFactory, LangDetectException, detect

DetectorFactory.seed = 0

HANGUL = re.compile(r"[ᄀ-ᇿ㄰-㆏가-힯]")
KANA = re.compile(r"[぀-ヿ]")
HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿]")


@dataclass(frozen=True)
class Item:
    id: int
    text: str


def split_paragraphs(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    return [line.strip() for line in normalized.split("\n") if line.strip()]


def content_hash(paragraphs: list[str]) -> str:
    return hashlib.sha256("\n".join(paragraphs).encode()).hexdigest()


def has_letters(text: str) -> bool:
    return any(char.isalpha() for char in text)


def estimate_tokens(text: str) -> int:
    cjk = len(HANGUL.findall(text)) + len(KANA.findall(text)) + len(HAN.findall(text))
    return int(cjk * 1.2 + (len(text) - cjk) / 4) + 1


def make_chunks(items: list[Item], max_tokens: int) -> list[list[Item]]:
    """Agrupa párrafos consecutivos sin partir ninguno."""
    chunks: list[list[Item]] = []
    current: list[Item] = []
    used = 0
    for item in items:
        cost = estimate_tokens(item.text)
        if current and used + cost > max_tokens:
            chunks.append(current)
            current, used = [], 0
        current.append(item)
        used += cost
    if current:
        chunks.append(current)
    return chunks


def detect_language(text: str) -> str:
    sample = text[:5000]
    if HANGUL.search(sample):
        return "ko"
    if KANA.search(sample):
        return "ja"
    if HAN.search(sample):
        return "zh"
    try:
        return detect(sample)
    except LangDetectException:
        return "en"
