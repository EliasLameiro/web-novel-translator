from sqlalchemy import select

from app.config import settings
from app.db import session_scope
from app.models import Chapter, Job, Work
from app.jobs.scheduler import enqueue_due_checks
from app.services import fetching
from app.sources.http import Page, SourceBlocked, SourceError, assert_public_url

import pytest

BODY = "<p>" + "그는 검을 들었다. " * 60 + "</p><p>" + "그리고 달렸다. " * 60 + "</p>"


class FakeSite:
    def __init__(self, chapters=3):
        self.chapters = chapters
        self.blocked: set[int] = set()
        self.paywalled: set[int] = set()

    def get(self, url):
        if url.endswith("/novel"):
            links = "".join(f'<a href="/novel/chapter-{n}">Chapter {n}</a>' for n in range(1, self.chapters + 1))
            return Page(url, f'<html><head><meta property="og:title" content="Novela Web"></head><body>{links}</body></html>')
        number = int(url.rsplit("-", 1)[1])
        if number in self.blocked:
            raise SourceBlocked("bloqueada")
        if number in self.paywalled:
            return Page(url, "<html><body><h1>Capítulo</h1><p>로그인 후 구매</p></body></html>")
        return Page(url, f"<html><body><article><h1>Chapter {number}</h1>{BODY}</article></body></html>")

    def render(self, url):
        return self.get(url)


@pytest.fixture()
def site(monkeypatch):
    fake = FakeSite()
    monkeypatch.setattr(fetching, "SourceHttp", lambda: fake)
    return fake


def import_novel(client, run_queue):
    work = client.post("/api/works/from-url", json={"url": "https://site.test/novel", "target_lang": "ko"}).json()
    assert work["status"] == "importing"
    run_queue("net")
    run_queue()  # títulos
    return client.get(f"/api/works/{work['id']}").json()


def test_import_from_url_lists_chapters(client, site, run_queue):
    work = import_novel(client, run_queue)
    assert work["title"] == "Novela Web"
    assert work["status"] == "ready"
    assert work["chapter_count"] == 3


def test_duplicate_url_is_rejected(client, site, run_queue):
    import_novel(client, run_queue)
    assert client.post("/api/works/from-url", json={"url": "https://site.test/novel"}).status_code == 409


def test_chapter_is_fetched_then_translated(client, site, fake_engine, run_queue):
    work = import_novel(client, run_queue)
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    run_queue()
    payload = client.get(f"/api/chapters/{chapters[0]['id']}/read").json()
    assert payload["translated"] is True
    assert payload["paragraphs"][0].startswith("ES: ")


def test_paywalled_chapter_is_locked_not_retried(client, site, fake_engine, run_queue):
    site.paywalled.add(1)
    work = import_novel(client, run_queue)
    chapter = client.get(f"/api/works/{work['id']}/chapters").json()[0]
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 1})
    assert run_queue() == 1
    payload = client.get(f"/api/chapters/{chapter['id']}/read").json()
    assert payload["chapter_status"] == "locked"
    assert payload["failure"]
    assert all(0 in call for call in fake_engine.calls)  # solo el lote de títulos


def test_manual_text_unlocks_a_locked_chapter(client, site, fake_engine, run_queue):
    site.paywalled.add(1)
    work = import_novel(client, run_queue)
    chapter = client.get(f"/api/works/{work['id']}/chapters").json()[0]
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 1})
    run_queue()

    assert client.put(f"/api/chapters/{chapter['id']}/text", json={"text": "유진은 달렸다."}).status_code == 202
    run_queue()
    payload = client.get(f"/api/chapters/{chapter['id']}/read").json()
    assert payload["translated"] is True
    assert payload["paragraphs"] == ["ES: 유진은 달렸다."]


def test_blocked_site_fails_with_reason(client, site, fake_engine, run_queue):
    site.blocked.add(1)
    work = import_novel(client, run_queue)
    chapter = client.get(f"/api/works/{work['id']}/chapters").json()[0]
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 1})
    run_queue()
    payload = client.get(f"/api/chapters/{chapter['id']}/read").json()
    assert payload["chapter_status"] == "failed"
    assert payload["chapter_error"] == "bloqueada"


def test_check_updates_adds_only_new_chapters(client, site, run_queue):
    work = import_novel(client, run_queue)
    site.chapters = 5
    client.post(f"/api/works/{work['id']}/check-updates")
    run_queue("net")

    updated = client.get(f"/api/works/{work['id']}").json()
    assert updated["chapter_count"] == 5
    assert updated["new_chapters"] == 2
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    assert [c["is_new"] for c in chapters] == [False, False, False, True, True]
    assert [c["position"] for c in chapters] == [1, 2, 3, 4, 5]

    client.post(f"/api/chapters/{chapters[3]['id']}/open")
    assert client.get(f"/api/works/{work['id']}").json()["new_chapters"] == 1


def test_auto_translate_enqueues_new_chapters(client, site, run_queue):
    work = import_novel(client, run_queue)
    client.patch(f"/api/works/{work['id']}", json={"auto_translate_new": True})
    site.chapters = 4
    client.post(f"/api/works/{work['id']}/check-updates")
    run_queue("net")
    with session_scope() as db:
        new = db.scalar(select(Chapter).where(Chapter.position == 4))
        assert db.scalar(select(Job).where(Job.chapter_id == new.id, Job.type == "translate_chapter")) is not None


def test_scheduler_only_checks_followed_due_works(client, site, run_queue):
    work = import_novel(client, run_queue)
    with session_scope() as db:
        db.get(Work, work["id"]).last_checked_at = None
    assert enqueue_due_checks() == 0

    client.patch(f"/api/works/{work['id']}", json={"followed": True})
    assert enqueue_due_checks() == 1
    assert enqueue_due_checks() == 0  # recién comprobada


def test_private_addresses_are_refused(monkeypatch):
    monkeypatch.setattr(settings, "allow_private_sources", False)
    for url in ("http://127.0.0.1/x", "http://192.168.1.10/x", "ftp://example.com/x"):
        with pytest.raises(SourceError):
            assert_public_url(url)


def test_import_translates_only_the_first_chapters(client, site, fake_engine, run_queue):
    work = client.post(
        "/api/works/from-url", json={"url": "https://site.test/novel", "target_lang": "ko", "translate_first": 2}
    ).json()
    run_queue("net")
    assert run_queue() == 3  # dos capítulos y los títulos
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    translated = [client.get(f"/api/chapters/{c['id']}/read").json()["translated"] for c in chapters]
    assert translated == [True, True, False]


def test_index_titles_are_cleaned_and_translated(client, site, fake_engine, run_queue, monkeypatch):
    original_get = site.get

    def noisy_index(url):
        page = original_get(url)
        if url.endswith("/novel"):
            html = page.html.replace("</a>", " 1 year ago 20</a>")
            html = html.replace("<body>", '<body><a href="/novel/chapter-1">Read Now</a>')
            return Page(url, html)
        return page

    monkeypatch.setattr(site, "get", noisy_index)
    work = client.post("/api/works/from-url", json={"url": "https://site.test/novel", "target_lang": "es"}).json()
    run_queue("net")
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    assert [c["original_title"] for c in chapters] == ["Chapter 1", "Chapter 2", "Chapter 3"]

    run_queue()
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    assert [c["title"] for c in chapters] == ["Capítulo 1", "Capítulo 2", "Capítulo 3"]
    assert client.get(f"/api/works/{work['id']}").json()["translated_title"] == "ES: Novela Web"
