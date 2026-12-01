from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.sources.http import SourceHttp


@dataclass
class WorkMeta:
    title: str
    author: str | None = None
    description: str | None = None
    cover_url: str | None = None


@dataclass
class ChapterRef:
    url: str
    title: str


@dataclass
class ChapterContent:
    title: str | None
    paragraphs: list[str]
    locked: bool = False


class SourceAdapter(ABC):
    """Adaptador de una web. Las subclases en `sources/adapters/` se registran solas."""

    name: str

    @classmethod
    @abstractmethod
    def matches(cls, url: str) -> bool:
        """Indica si el adaptador soporta la URL."""

    @abstractmethod
    def fetch_metadata(self, url: str, http: SourceHttp) -> WorkMeta: ...

    @abstractmethod
    def list_chapters(self, url: str, http: SourceHttp) -> list[ChapterRef]:
        """Devuelve los capítulos en orden de lectura."""

    @abstractmethod
    def fetch_chapter(self, url: str, http: SourceHttp) -> ChapterContent: ...
