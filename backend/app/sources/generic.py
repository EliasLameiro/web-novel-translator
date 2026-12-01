"""Extractor heurístico para webs sin adaptador propio."""

import re
from collections import defaultdict
from urllib.parse import urldefrag, urljoin, urlparse

import trafilatura
from bs4 import BeautifulSoup

from app.sources.base import ChapterContent, ChapterRef, SourceAdapter, WorkMeta
from app.sources.http import Page, SourceError, SourceHttp
from app.sources.titles import clean_chapter_title, is_placeholder
from app.translation.segmenter import split_paragraphs

CHAPTER_HINT = re.compile(
    r"chapter|\bchap\b|\bch[._\- ]?\d|episode|\bep[._\- ]?\d|cap[ií]tulo"
    r"|第\s*[\d一二三四五六七八九十百千零]+\s*[章话話回节節]|\d+\s*[화장회]",
    re.IGNORECASE,
)
NEXT_LABELS = {"next", "next page", "siguiente", "다음", "下一页", "下一頁", "次へ", "›", "»", ">"}
PAYWALL_HINT = re.compile(
    r"구매|결제|로그인|대여|购买|訂閱|订阅|登录|登錄|vip|unlock|subscribe|sign in|log in|purchase|coins?\b",
    re.IGNORECASE,
)
MIN_CHAPTER_CHARS = 200
MIN_SINGLE_PAGE_CHARS = 500
MAX_INDEX_PAGES = 30


def _meta(soup: BeautifulSoup, *names: str) -> str | None:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and tag.get("content", "").strip():
            return tag["content"].strip()
    return None


def _heading(soup: BeautifulSoup) -> str | None:
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(" ", strip=True)
    return soup.title.get_text(strip=True) if soup.title else None


def find_chapter_links(page: Page) -> list[ChapterRef]:
    """Grupo más grande de enlaces con el mismo patrón de URL."""
    soup = BeautifulSoup(page.html, "lxml")
    host = urlparse(page.url).netloc
    groups: dict[str, dict[str, str]] = defaultdict(dict)
    for link in soup.find_all("a", href=True):
        url, _ = urldefrag(urljoin(page.url, link["href"]))
        parsed = urlparse(url)
        title = clean_chapter_title(link.get_text(" ", strip=True))
        if parsed.netloc != host or not title or url == page.url:
            continue
        if not (CHAPTER_HINT.search(title) or CHAPTER_HINT.search(parsed.path) or re.search(r"/\d+/?$", parsed.path)):
            continue
        shape = re.sub(r"\d+", "#", parsed.path) + ("?" + re.sub(r"\d+", "#", parsed.query) if parsed.query else "")
        known = groups[shape].get(url)
        if known is None or (is_placeholder(known) and not is_placeholder(title)):
            groups[shape][url] = title
    if not groups:
        return []
    best = max(groups.values(), key=len)
    return [ChapterRef(url=url, title=title) for url, title in best.items()]


def _next_page_url(page: Page) -> str | None:
    soup = BeautifulSoup(page.html, "lxml")
    link = soup.find("a", rel="next", href=True)
    if link is None:
        link = next(
            (a for a in soup.find_all("a", href=True) if a.get_text(strip=True).lower() in NEXT_LABELS),
            None,
        )
    if link is None:
        return None
    url, _ = urldefrag(urljoin(page.url, link["href"]))
    return url if url != page.url and urlparse(url).netloc == urlparse(page.url).netloc else None


def reading_order(chapters: list[ChapterRef]) -> list[ChapterRef]:
    """Muchas webs listan primero lo más reciente."""
    numbers = [int(m.group()) for m in (re.search(r"\d+", c.title) for c in chapters) if m]
    if len(numbers) >= 2:
        descending = sum(b < a for a, b in zip(numbers, numbers[1:]))
        if descending > (len(numbers) - 1) / 2:
            return list(reversed(chapters))
    return chapters


def extract_text(html: str) -> list[str]:
    text = trafilatura.extract(html, include_comments=False, include_tables=False, favor_recall=True) or ""
    return split_paragraphs(text)


class GenericAdapter(SourceAdapter):
    name = "generic"

    @classmethod
    def matches(cls, url: str) -> bool:
        return True

    def fetch_metadata(self, url: str, http: SourceHttp) -> WorkMeta:
        soup = BeautifulSoup(http.get(url).html, "lxml")
        title = _meta(soup, "og:title") or _heading(soup)
        if not title:
            raise SourceError("No se ha encontrado el título de la obra")
        cover = _meta(soup, "og:image")
        return WorkMeta(
            title=title[:500],
            author=_meta(soup, "author", "book:author", "og:novel:author"),
            description=_meta(soup, "og:description", "description"),
            cover_url=urljoin(url, cover) if cover else None,
        )

    def list_chapters(self, url: str, http: SourceHttp) -> list[ChapterRef]:
        page = http.get(url)
        links = find_chapter_links(page)
        if len(links) < 2:
            page = http.render(url)
            links = find_chapter_links(page)

        if len(links) >= 2:
            found = {link.url: link for link in links}
            visited = {page.url}
            for _ in range(MAX_INDEX_PAGES):
                next_url = _next_page_url(page)
                if next_url is None or next_url in visited or next_url in found:
                    break
                visited.add(next_url)
                page = http.get(next_url)
                for link in find_chapter_links(page):
                    found.setdefault(link.url, link)
            return reading_order(list(found.values()))

        # Sin índice: una página con texto largo se trata como capítulo suelto.
        paragraphs = extract_text(page.html)
        if sum(map(len, paragraphs)) >= MIN_SINGLE_PAGE_CHARS:
            title = _heading(BeautifulSoup(page.html, "lxml")) or "Capítulo"
            return [ChapterRef(url=url, title=title[:500])]
        raise SourceError("No se ha encontrado una lista de capítulos en esa página")

    def fetch_chapter(self, url: str, http: SourceHttp) -> ChapterContent:
        page = http.get(url)
        paragraphs = extract_text(page.html)
        if sum(map(len, paragraphs)) < MIN_CHAPTER_CHARS:
            page = http.render(url)
            paragraphs = extract_text(page.html)

        soup = BeautifulSoup(page.html, "lxml")
        title = _heading(soup)
        if sum(map(len, paragraphs)) >= MIN_CHAPTER_CHARS:
            return ChapterContent(title=title, paragraphs=paragraphs)
        if PAYWALL_HINT.search(soup.get_text(" ", strip=True)):
            return ChapterContent(title=title, paragraphs=[], locked=True)
        raise SourceError("No se ha podido extraer el texto del capítulo")
