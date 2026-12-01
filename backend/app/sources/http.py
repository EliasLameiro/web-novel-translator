"""Cliente HTTP: una petición por dominio a la vez, sin red local y sin sortear bloqueos."""

import ipaddress
import json
import socket
import threading
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from charset_normalizer import from_bytes
from sqlalchemy import select

from app.config import settings
from app.db import session_scope
from app.models import SiteCredential
from app.security import decrypt

MIN_SECONDS_PER_DOMAIN = 2.0
MAX_REDIRECTS = 5
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
BLOCK_MARKERS = ("just a moment...", "cf-chl", "cf_chl", "g-recaptcha", "hcaptcha.com", "verify you are human")
BLOCK_MESSAGE = "La web ha bloqueado el acceso automático. Puedes añadir el texto con un EPUB, un TXT o pegándolo."


class SourceError(Exception):
    """No se ha podido leer la web."""


class SourceBlocked(SourceError):
    """La web rechaza el acceso."""


@dataclass
class Page:
    url: str
    html: str


def _detect_encoding(content: bytes) -> str:
    best = from_bytes(content).best()
    return best.encoding if best else "utf-8"


def assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SourceError("La URL debe empezar por http:// o https://")
    if settings.allow_private_sources:
        return
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise SourceError(f"No se encuentra el dominio {parsed.hostname}") from exc
    for address in addresses:
        if not ipaddress.ip_address(address[4][0]).is_global:
            raise SourceError("No se permiten direcciones de la red local")


def parse_cookies(raw: str) -> dict[str, str]:
    """Acepta cabecera `a=b; c=d` o JSON exportado por extensiones de cookies."""
    text = raw.strip()
    if text.startswith("["):
        entries = json.loads(text)
        return {entry["name"]: entry["value"] for entry in entries if "name" in entry and "value" in entry}
    cookies: dict[str, str] = {}
    for part in text.split(";"):
        name, separator, value = part.strip().partition("=")
        if separator and name:
            cookies[name] = value
    return cookies


def _cookies_for(host: str) -> dict[str, str]:
    with session_scope() as db:
        credentials = list(db.scalars(select(SiteCredential)))
    for credential in credentials:
        domain = credential.domain.lower().lstrip(".")
        if host == domain or host.endswith(f".{domain}"):
            return parse_cookies(decrypt(credential.cookies_encrypted))
    return {}


class _DomainLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_allowed: dict[str, float] = {}

    def wait(self, host: str) -> None:
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_allowed.get(host, 0.0))
            self._next_allowed[host] = slot + MIN_SECONDS_PER_DOMAIN
        if slot > now:
            time.sleep(slot - now)


_limiter = _DomainLimiter()


def _looks_blocked(html: str) -> bool:
    head = html[:20000].lower()
    return any(marker in head for marker in BLOCK_MARKERS)


class SourceHttp:
    def get(self, url: str) -> Page:
        current = url
        with httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "*"},
            timeout=30,
            default_encoding=_detect_encoding,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                assert_public_url(current)
                host = urlparse(current).hostname.lower()
                _limiter.wait(host)
                try:
                    response = client.get(current, cookies=_cookies_for(host))
                except httpx.HTTPError as exc:
                    raise SourceError(f"Error de conexión con {host}: {exc}") from exc
                if response.is_redirect:
                    current = urljoin(current, response.headers["location"])
                    continue
                return self._to_page(current, response)
        raise SourceError("Demasiadas redirecciones")

    @staticmethod
    def _to_page(url: str, response: httpx.Response) -> Page:
        if response.status_code in (401, 403, 429, 503):
            raise SourceBlocked(f"{BLOCK_MESSAGE} (HTTP {response.status_code})")
        if response.status_code != 200:
            raise SourceError(f"La web respondió con HTTP {response.status_code}")
        html = response.text
        if _looks_blocked(html):
            raise SourceBlocked(BLOCK_MESSAGE)
        return Page(url=url, html=html)

    def render(self, url: str) -> Page:
        """Carga la página en un navegador para contenido generado por JavaScript."""
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright

        assert_public_url(url)
        host = urlparse(url).hostname.lower()
        _limiter.wait(host)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    context = browser.new_context(user_agent=USER_AGENT)
                    cookies = _cookies_for(host)
                    if cookies:
                        context.add_cookies([{"name": k, "value": v, "url": url} for k, v in cookies.items()])
                    page = context.new_page()
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(2500)
                    html = page.content()
                    final_url = page.url
                finally:
                    browser.close()
        except PlaywrightError as exc:
            raise SourceError(f"No se ha podido cargar la página: {exc}") from exc
        if _looks_blocked(html):
            raise SourceBlocked(BLOCK_MESSAGE)
        return Page(url=final_url, html=html)
