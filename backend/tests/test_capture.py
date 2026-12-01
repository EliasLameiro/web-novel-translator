def capture(client, **fields):
    body = {
        "chapter_title": "제1화",
        "text": "유진은 달렸다.\n\n그리고 멈췄다.",
        "url": "https://web.test/novel/1#top",
        "target_lang": "ko",
        **fields,
    }
    return client.post("/api/capture", json=body)


def test_capture_creates_work_and_translates(client, fake_engine, run_queue):
    response = capture(client, work_title="Mi novela")
    assert response.status_code == 201
    data = response.json()
    assert data["position"] == 1
    assert data["updated"] is False

    assert run_queue() == 1
    payload = client.get(f"/api/chapters/{data['chapter_id']}/read").json()
    assert payload["translated"] is True
    assert payload["paragraphs"] == ["ES: 유진은 달렸다.", "ES: 그리고 멈췄다."]
    assert payload["url"] == "https://web.test/novel/1"


def test_next_chapter_is_appended_to_the_same_work(client):
    first = capture(client, work_title="Mi novela").json()
    second = capture(client, work_id=first["work_id"], url="https://web.test/novel/2", translate=False).json()
    assert second["work_id"] == first["work_id"]
    assert second["position"] == 2


def test_recapture_replaces_text_and_drops_old_translation(client, fake_engine, run_queue):
    first = capture(client, work_title="Mi novela").json()
    run_queue()

    again = capture(client, work_id=first["work_id"], text="새로운 문장.").json()
    assert again["chapter_id"] == first["chapter_id"]
    assert again["updated"] is True
    assert client.get(f"/api/chapters/{first['chapter_id']}/read").json()["translated"] is False

    run_queue()
    payload = client.get(f"/api/chapters/{first['chapter_id']}/read").json()
    assert payload["paragraphs"] == ["ES: 새로운 문장."]


def test_recapture_of_same_text_keeps_translation(client, fake_engine, run_queue):
    first = capture(client, work_title="Mi novela").json()
    run_queue()
    calls = len(fake_engine.calls)
    capture(client, work_id=first["work_id"])
    run_queue()
    assert len(fake_engine.calls) == calls
    assert client.get(f"/api/chapters/{first['chapter_id']}/read").json()["translated"] is True


def test_capture_requires_a_destination_and_text(client):
    assert capture(client).status_code == 400
    assert capture(client, work_title="X", text="   \n ").status_code == 400
    assert capture(client, work_id=999).status_code == 404


def test_captured_chapters_are_ordered_by_their_real_number(client):
    work_id = capture(client, work_title="Mi novela", chapter_title="Chapter 400", url="https://web.test/c/400").json()["work_id"]
    capture(client, work_id=work_id, chapter_title="Chapter 300", url="https://web.test/c/300", translate=False)
    capture(client, work_id=work_id, chapter_title="Chapter 350", url="https://web.test/c/350", translate=False)
    capture(client, work_id=work_id, chapter_title="Epílogo", url="https://web.test/c/fin", translate=False)

    chapters = client.get(f"/api/works/{work_id}/chapters").json()
    assert [(c["position"], c["number"], c["title"]) for c in chapters] == [
        (1, 300, "Chapter 300"),
        (2, 350, "Chapter 350"),
        (3, 400, "Chapter 400"),
        (4, None, "Epílogo"),
    ]


def test_number_can_be_corrected_by_hand(client):
    work_id = capture(client, work_title="Mi novela", chapter_title="Chapter 10", url="https://web.test/c/10").json()["work_id"]
    odd = capture(client, work_id=work_id, chapter_title="Interludio", url="https://web.test/c/x", translate=False).json()
    capture(client, work_id=work_id, chapter_title="Chapter 5", url="https://web.test/c/5", translate=False)

    response = client.patch(f"/api/chapters/{odd['chapter_id']}", json={"number": 7})
    assert response.status_code == 200
    titles = [c["title"] for c in client.get(f"/api/works/{work_id}/chapters").json()]
    assert titles == ["Chapter 5", "Interludio", "Chapter 10"]
    assert client.get(f"/api/chapters/{odd['chapter_id']}/read").json()["number"] == 7


def test_ranges_use_the_real_number(client):
    work_id = capture(client, work_title="Mi novela", chapter_title="Chapter 400", url="https://web.test/c/400", translate=False).json()["work_id"]
    capture(client, work_id=work_id, chapter_title="Chapter 401", url="https://web.test/c/401", translate=False)
    preview = client.get(f"/api/works/{work_id}/export/preview?first=401").json()
    assert preview["total"] == 1


def test_works_are_separated_by_site(client):
    first = capture(client, work_title="Mi novela").json()
    work = client.get(f"/api/works/{first['work_id']}").json()
    assert work["source_host"] == "web.test"

    same_site = capture(client, work_id=first["work_id"], url="https://www.web.test/novel/2", translate=False)
    assert same_site.status_code == 201

    other_site = capture(client, work_id=first["work_id"], url="https://otra.test/novel/3", translate=False)
    assert other_site.status_code == 409
    assert "web.test" in other_site.json()["detail"]


def test_pause_stops_translations_until_resumed(client, fake_engine, run_queue):
    client.put("/api/jobs/pause", json={"paused": True})
    capture(client, work_title="Mi novela")
    assert run_queue() == 0
    assert client.get("/api/jobs/pause").json() == {"paused": True}

    client.put("/api/jobs/pause", json={"paused": False})
    assert run_queue() == 1


def test_cancel_all_translations(client, run_queue):
    first = capture(client, work_title="Mi novela").json()
    capture(client, work_id=first["work_id"], url="https://web.test/novel/2")
    assert client.post("/api/jobs/cancel-translations").json() == {"cancelled": 2}
    assert run_queue() == 0


def test_chapter_title_can_be_edited_and_reset(client):
    chapter = capture(client, work_title="Mi novela", translate=False).json()
    titles = lambda: [c["title"] for c in client.get(f"/api/works/{chapter['work_id']}/chapters").json()]

    client.patch(f"/api/chapters/{chapter['chapter_id']}", json={"title": "El comienzo"})
    assert titles() == ["El comienzo"]
    assert client.get(f"/api/chapters/{chapter['chapter_id']}/read").json()["title"] == "El comienzo"

    client.patch(f"/api/chapters/{chapter['chapter_id']}", json={"title": ""})
    assert titles() == ["제1화"]
