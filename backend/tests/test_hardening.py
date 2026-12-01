from app.sources.http import Page
from app.translation.pipeline import EngineChain, normalize_quotes, translate_resilient
from app.translation.prompts import TranslationContext
from app.translation.segmenter import Item


def test_cross_site_writes_are_rejected(client):
    body = {"title": "X", "text": "Hola mundo", "target_lang": "es"}
    evil = client.post("/api/works/from-text", json=body, headers={"Origin": "https://evil.test"})
    assert evil.status_code == 403
    same = client.post("/api/works/from-text", json=body, headers={"Origin": "http://testserver"})
    assert same.status_code == 201
    extension = client.post("/api/jobs/cancel-translations", headers={"Origin": "chrome-extension://abc"})
    assert extension.status_code == 200
    assert client.get("/api/works", headers={"Origin": "https://evil.test"}).status_code == 200


def test_failed_import_can_be_retried(client, monkeypatch, run_queue):
    from app.services import fetching
    from app.sources.http import SourceBlocked

    class Blocked:
        def get(self, url):
            raise SourceBlocked("bloqueada")

        render = get

    monkeypatch.setattr(fetching, "SourceHttp", lambda: Blocked())
    work = client.post("/api/works/from-url", json={"url": "https://site.test/novel"}).json()
    run_queue("net")
    assert client.get(f"/api/works/{work['id']}").json()["status"] == "failed"

    retried = client.post(f"/api/works/{work['id']}/retry-import")
    assert retried.status_code == 202
    assert retried.json()["status"] == "importing"
    assert client.post(f"/api/works/{work['id']}/retry-import").status_code == 409


def test_text_import_queues_titles_and_original_is_readable(client):
    work = client.post(
        "/api/works/from-text", json={"title": "X", "text": "Chapter 1\nHola.\nChapter 2\nAdiós.", "target_lang": "es"}
    ).json()
    chapters = client.get(f"/api/works/{work['id']}/chapters").json()
    assert [c["title"] for c in chapters] == ["Capítulo 1", "Capítulo 2"]
    original = client.get(f"/api/chapters/{chapters[0]['id']}/original").json()
    assert original == {"title": "Chapter 1", "paragraphs": ["Hola."]}


class PickyEngine:
    """Rechazable si el lote tiene más de dos párrafos."""

    name = "picky"
    model = "picky-1"

    def __init__(self):
        self.sizes = []

    def translate(self, items, context):
        self.sizes.append(len(items))
        return {item.id: ("「hola」" if len(items) <= 2 else item.text) for item in items}


def test_rejected_batch_is_split_at_once_and_checks_for_priority():
    engine = PickyEngine()
    checks = []
    items = [Item(i, f"원문 문장 번호 {i} 입니다") for i in range(1, 5)]
    result, warnings = translate_resilient(
        EngineChain(engine, None), items, TranslationContext("ko", "es", [], []), lambda: checks.append(1)
    )
    assert engine.sizes == [4, 2, 2]
    assert len(checks) == 3
    assert result == {i: "«hola»" for i in range(1, 5)} and warnings == 0


def test_quotes_are_kept_for_cjk_targets():
    assert normalize_quotes("『剣』と「盾」", "es") == "«剣»と«盾»"
    assert normalize_quotes("「盾」", "ja") == "「盾」"


def test_syosetu_metadata_uses_summary_and_no_generic_cover():
    from app.sources.adapters.syosetu import SyosetuAdapter

    html = """<html><head><meta property="og:title" content="X"><meta property="og:description" content="tags">
    <meta property="og:image" content="https://sbo.syosetu.com/card.png"></head><body>
    <h1 class="p-novel__title">Título</h1><div class="p-novel__author">作者：<a>Autor</a></div>
    <div class="p-novel__summary">Sinopsis.</div></body></html>"""

    class Http:
        def get(self, url):
            return Page(url, html)

    assert SyosetuAdapter.matches("https://ncode.syosetu.com/n1/")
    meta = SyosetuAdapter().fetch_metadata("https://ncode.syosetu.com/n1/", Http())
    assert (meta.title, meta.author, meta.description, meta.cover_url) == ("Título", "Autor", "Sinopsis.", None)
