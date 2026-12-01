"""Syosetu (小説家になろう): índice y capítulos como la web genérica, con mejores metadatos."""

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.sources.base import WorkMeta
from app.sources.generic import GenericAdapter, _meta
from app.sources.http import SourceError, SourceHttp

_HOSTS = ("ncode.syosetu.com", "novel18.syosetu.com")


def _text(soup: BeautifulSoup, *selectors: str) -> str | None:
    for selector in selectors:
        if (element := soup.select_one(selector)) and (text := element.get_text("\n", strip=True)):
            return text
    return None


class SyosetuAdapter(GenericAdapter):
    name = "syosetu"

    @classmethod
    def matches(cls, url: str) -> bool:
        return urlparse(url).hostname in _HOSTS

    def fetch_metadata(self, url: str, http: SourceHttp) -> WorkMeta:
        soup = BeautifulSoup(http.get(url).html, "lxml")
        title = _text(soup, ".p-novel__title", ".novel_title") or _meta(soup, "og:title")
        if not title:
            raise SourceError("No se ha encontrado el título de la obra")
        author = _text(soup, ".p-novel__author", ".novel_writername")
        # `og:description` son etiquetas y `og:image` una tarjeta genérica de la web.
        return WorkMeta(
            title=title[:500],
            author=re.sub(r"^作者[:：]\s*", "", author) if author else None,
            description=_text(soup, ".p-novel__summary", "#novel_ex"),
            cover_url=None,
        )
