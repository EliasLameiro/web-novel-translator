import io
import zipfile

from sqlalchemy import select

from app.db import session_scope
from app.jobs import queue
from app.jobs.errors import JobCancelled
from app.models import Job, TranslationSegment, Translation
from app.translation.engines.base import EngineRateLimited, EngineUnavailable

NOVEL = "\n".join(f"Chapter {n}\n유진은 검을 들었다. 문단 {n}\n***\n그리고 달렸다. 문단 {n}" for n in range(1, 7))


def add_novel(client, text=NOVEL):
    # Destino "ko": el motor falso no traduce y el validador lo rechazaría.
    response = client.post("/api/works/from-text", json={"title": "Prueba", "text": text, "target_lang": "ko"})
    assert response.status_code == 201
    work = response.json()
    # Los títulos tienen su propio test; aquí solo interesan los capítulos.
    with session_scope() as db:
        for job in db.scalars(select(Job).where(Job.work_id == work["id"], Job.type == "translate_titles")):
            job.status = "cancelled"
    return work, client.get(f"/api/works/{work['id']}/chapters").json()


def job_for(chapter_id):
    with session_scope() as db:
        return db.scalar(select(Job).where(Job.chapter_id == chapter_id).order_by(Job.id.desc()).limit(1))


def test_open_translates_chapter_and_preloads_next(client, fake_engine, run_queue):
    work, chapters = add_novel(client)
    assert client.post(f"/api/chapters/{chapters[0]['id']}/open").status_code == 204
    assert run_queue() == 4  # el capítulo y los tres siguientes

    chapter = client.get(f"/api/chapters/{chapters[0]['id']}/read").json()
    assert chapter["translated"] is True
    assert chapter["paragraphs"] == ["ES: 유진은 검을 들었다. 문단 1", "***", "ES: 그리고 달렸다. 문단 1"]
    assert chapter["title"] == "ES: Chapter 1"

    listing = client.get(f"/api/works/{work['id']}/chapters").json()
    assert [c["translated"] for c in listing] == [True, True, True, True, False, False]


def test_reader_chapter_runs_before_preload(client, fake_engine, run_queue):
    _, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    first_job = queue.claim_next("llm")
    with session_scope() as db:
        assert db.get(Job, first_job).chapter_id == chapters[0]["id"]


def test_jumping_away_cancels_stale_preload(client, fake_engine):
    _, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    client.post(f"/api/chapters/{chapters[4]['id']}/open")
    assert job_for(chapters[1]["id"]).status == "cancelled"
    assert job_for(chapters[4]["id"]).status == "queued"


def test_literal_paragraphs_skip_the_model(client, fake_engine, run_queue):
    _, chapters = add_novel(client)
    client.post(f"/api/works/{chapters[0]['id']}/translate", json={"first": 1, "last": 1})
    run_queue()
    assert all(2 not in call for call in fake_engine.calls)


def test_interrupted_translation_resumes_without_repeating(client, fake_engine, run_queue, monkeypatch):
    long_text = "\n".join(f"유진은 검을 들었다. 긴 문단 {n} " + "가" * 700 for n in range(6))
    _, chapters = add_novel(client, long_text)
    chapter_id = chapters[0]["id"]
    client.post(f"/api/works/1/translate", json={})

    def interrupt(call_number):
        if call_number == 2:
            with session_scope() as db:
                db.scalar(select(Job).where(Job.chapter_id == chapter_id)).status = "cancelled"

    fake_engine.on_call = interrupt
    job_id = queue.claim_next("llm")
    from app.jobs.worker import run_job

    run_job(job_id)
    calls_before = list(fake_engine.calls)
    assert len(calls_before) == 2

    with session_scope() as db:
        saved = len(list(db.scalars(select(TranslationSegment))))
        job = db.get(Job, job_id)
        job.status = "queued"
    assert saved > 0

    fake_engine.on_call = None
    run_queue()
    done_ids = {item for call in fake_engine.calls[2:] for item in call}
    assert done_ids.isdisjoint({item for call in calls_before[:2] for item in call})
    assert client.get(f"/api/chapters/{chapter_id}/read").json()["translated"] is True


def test_recover_returns_running_jobs_to_queue(client, fake_engine):
    _, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    job_id = queue.claim_next("llm")
    assert queue.recover_interrupted() == 1
    with session_scope() as db:
        assert db.get(Job, job_id).status == "queued"


def test_urgent_job_preempts_background_work(client, fake_engine):
    _, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    with session_scope() as db:
        job = db.scalar(select(Job).where(Job.chapter_id == chapters[1]["id"]))
        job.status = "running"
        job_id = job.id
    import pytest

    from app.jobs.errors import JobPreempted

    with pytest.raises(JobPreempted):
        queue.JobContext(job_id).checkpoint()


def test_cancelled_job_stops_at_checkpoint(client, fake_engine):
    _, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[0]['id']}/open")
    job_id = queue.claim_next("llm")
    client.post(f"/api/jobs/{job_id}/cancel")
    import pytest

    with pytest.raises(JobCancelled):
        queue.JobContext(job_id).checkpoint()


def test_rate_limit_reschedules_without_spending_attempts(client, fake_engine, run_queue):
    _, chapters = add_novel(client)
    fake_engine.fail_with = EngineRateLimited("límite", 300)
    client.post("/api/works/1/translate", json={"first": 1, "last": 1})
    assert run_queue() == 1
    job = job_for(chapters[0]["id"])
    assert job.status == "queued"
    assert job.attempts == 0


def test_engine_down_counts_attempts(client, fake_engine, run_queue):
    _, chapters = add_novel(client)
    fake_engine.fail_with = EngineUnavailable("apagado")
    client.post("/api/works/1/translate", json={"first": 1, "last": 1})
    run_queue()
    job = job_for(chapters[0]["id"])
    assert job.status == "queued"
    assert job.attempts == 1


def test_bad_batch_is_split_until_it_works(client, fake_engine, run_queue):
    _, chapters = add_novel(client)
    original = fake_engine.translate

    def picky(items, context):
        result = original(items, context)
        if len(items) > 1:
            result.pop(items[-1].id)
        return result

    fake_engine.translate = picky
    client.post("/api/works/1/translate", json={"first": 1, "last": 1})
    run_queue()
    assert client.get(f"/api/chapters/{chapters[0]['id']}/read").json()["translated"] is True


def test_glossary_terms_reach_the_prompt_and_user_terms_win(client, fake_engine, run_queue):
    work, chapters = add_novel(client)
    client.post(
        f"/api/works/{work['id']}/glossary",
        json={"source": "유진", "target": "Eugene", "category": "character"},
    )
    fake_engine.terms = [
        {"source": "유진", "target": "Yujin", "category": "character"},
        {"source": "검", "target": "Espada", "category": "item"},
    ]
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 1})
    run_queue()

    terms = {t["source"]: t for t in client.get(f"/api/works/{work['id']}/glossary").json()}
    assert terms["유진"]["target"] == "Eugene"
    assert terms["유진"]["origin"] == "user"
    assert terms["검"]["origin"] == "auto"
    assert ("유진", "Eugene") in fake_engine.contexts[0].glossary


def test_editing_a_term_reports_and_retranslates_affected(client, fake_engine, run_queue):
    work, _ = add_novel(client)
    created = client.post(f"/api/works/{work['id']}/glossary", json={"source": "유진", "target": "Yujin"}).json()
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 2})
    run_queue()

    term_id = created["term"]["id"]
    updated = client.patch(f"/api/works/{work['id']}/glossary/{term_id}", json={"target": "Eugene"}).json()
    assert updated["affected"] == 2

    assert client.post(f"/api/works/{work['id']}/glossary/{term_id}/retranslate").json()["queued"] == 2
    calls_before = len(fake_engine.calls)
    run_queue()
    assert len(fake_engine.calls) > calls_before
    with session_scope() as db:
        assert len(list(db.scalars(select(Translation)))) == 2  # no se acumulan versiones


def test_upload_txt_and_rejects_unknown_format(client):
    files = {"file": ("mi novela.txt", io.BytesIO(NOVEL.encode("utf-8")), "text/plain")}
    response = client.post("/api/works/from-file", files=files)
    assert response.status_code == 201
    assert response.json()["title"] == "mi novela"
    assert response.json()["chapter_count"] == 6

    files = {"file": ("x.pdf", io.BytesIO(b"%PDF"), "application/pdf")}
    assert client.post("/api/works/from-file", files=files).status_code == 400


def test_export_reports_missing_and_builds_files(client, fake_engine, run_queue):
    work, _ = add_novel(client)
    client.post(f"/api/works/{work['id']}/translate", json={"first": 1, "last": 2})
    run_queue()

    preview = client.get(f"/api/works/{work['id']}/export/preview").json()
    assert preview["translated"] == 2
    assert preview["missing"] == [3, 4, 5, 6]

    txt = client.get(f"/api/works/{work['id']}/export", params={"format": "txt"})
    assert "ES: 유진은" in txt.text
    assert "caps%201-2.txt" in txt.headers["content-disposition"]

    single = client.get(f"/api/works/{work['id']}/export", params={"format": "txt", "first": 2, "last": 2})
    assert "cap%202.txt" in single.headers["content-disposition"]

    book = client.get(f"/api/works/{work['id']}/export", params={"format": "epub"})
    assert book.status_code == 200
    with zipfile.ZipFile(io.BytesIO(book.content)) as archive:
        names = archive.namelist()
    assert any(name.endswith("chapter_00001.xhtml") for name in names)


def test_export_without_translations_is_404(client):
    work, _ = add_novel(client)
    assert client.get(f"/api/works/{work['id']}/export").status_code == 404


def test_progress_is_shared_between_devices(client, fake_engine):
    work, chapters = add_novel(client)
    client.post(f"/api/chapters/{chapters[2]['id']}/open")
    client.put(f"/api/works/{work['id']}/progress", json={"chapter_id": chapters[2]["id"], "scroll_ratio": 0.5})
    assert client.get(f"/api/works/{work['id']}").json()["progress_position"] == 3
    assert client.get(f"/api/chapters/{chapters[2]['id']}/read").json()["scroll_ratio"] == 0.5


def test_api_never_returns_secrets(client):
    created = client.post(
        "/api/engines",
        json={"name": "nube", "kind": "gemini", "model": "m", "api_key": "secreto-api"},
    )
    assert created.status_code == 201
    assert created.json()["has_api_key"] is True
    assert "secreto-api" not in client.get("/api/engines").text

    assert client.put("/api/credentials", json={"domain": "web.test", "cookies": "sid=secreto-cookie"}).status_code == 200
    assert "secreto-cookie" not in client.get("/api/credentials").text


def test_default_engine_cannot_be_deleted(client):
    default = next(e for e in client.get("/api/engines").json() if e["is_default"])
    assert client.delete(f"/api/engines/{default['id']}").status_code == 409
