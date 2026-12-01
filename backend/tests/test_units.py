from app.sources.files import split_text
from app.sources.generic import find_chapter_links, reading_order
from app.sources.base import ChapterRef
from app.sources.http import Page, parse_cookies
from app.translation.engines.base import EngineBadResponse, parse_json_loose
from app.translation.glossary import clean_candidates, relevant_terms
from app.translation.segmenter import Item, detect_language, make_chunks, split_paragraphs
from app.translation.validator import validate_batch

import pytest


def test_split_paragraphs_drops_blank_lines():
    assert split_paragraphs("uno\r\n\r\n  dos  \n\n") == ["uno", "dos"]


def test_chunks_keep_order_and_never_split_a_paragraph():
    items = [Item(i, "palabra " * 200) for i in range(1, 8)]
    chunks = make_chunks(items, 900)
    assert [item for chunk in chunks for item in chunk] == items
    assert len(chunks) > 1


def test_oversized_paragraph_gets_its_own_chunk():
    items = [Item(1, "corto"), Item(2, "x" * 20000), Item(3, "corto")]
    assert [[i.id for i in chunk] for chunk in make_chunks(items, 900)] == [[1], [2], [3]]


@pytest.mark.parametrize(
    ("text", "language"),
    [("그는 검을 들었다.", "ko"), ("他举起了剑。", "zh"), ("彼は剣を握りしめた。", "ja")],
)
def test_detects_language_by_script(text, language):
    assert detect_language(text) == language


def test_validator_accepts_good_batch():
    items = [Item(1, "그는 검을 들었다.")]
    assert validate_batch(items, {1: "Levantó la espada."}, "es") == []


def test_validator_rejects_missing_and_extra_paragraphs():
    items = [Item(1, "a"), Item(2, "b")]
    assert validate_batch(items, {1: "x"}, "es")
    assert validate_batch(items, {1: "x", 2: "y", 3: "z"}, "es")


def test_validator_rejects_untranslated_hangul():
    items = [Item(1, "그는 검을 들었다. 그리고 달렸다.")]
    assert validate_batch(items, {1: "그는 검을 들었다. 그리고 달렸다."}, "es")


def test_validator_tolerates_a_stray_character():
    long_text = "Levantó la espada mientras todos miraban en silencio " * 3
    assert validate_batch([Item(1, "그")], {1: long_text + "검"}, "es") == []


def test_validator_rejects_english_left_unchanged():
    text = "He raised his sword and charged."
    assert validate_batch([Item(1, text)], {1: text}, "es")


def test_validator_allows_cjk_when_target_is_cjk():
    assert validate_batch([Item(1, "He raised his sword.")], {1: "그는 검을 들었다."}, "ko") == []


def test_parse_json_loose_handles_code_fences_and_prose():
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_loose('Claro: {"a": 1} listo') == {"a": 1}
    with pytest.raises(EngineBadResponse):
        parse_json_loose("nada de json")


def test_relevant_terms_only_returns_terms_in_text():
    terms = [("유진", "Yujin"), ("마왕", "Rey Demonio")]
    assert relevant_terms(terms, "유진은 달렸다") == [("유진", "Yujin")]


def test_clean_candidates_rejects_invented_and_known_terms():
    raw = [
        {"source": "유진", "target": "Yujin", "category": "character"},
        {"source": "없는말", "target": "Inventado", "category": "other"},
        {"source": "마왕", "target": "Rey", "category": "character"},
        {"source": "검성", "target": "Santo", "category": "rara"},
    ]
    accepted = clean_candidates(raw, "유진은 마왕과 검성을 만났다", {"마왕"})
    assert [term.source for term in accepted] == ["유진", "검성"]
    assert accepted[1].category == "other"


def test_split_text_detects_headings_in_several_languages():
    text = "Chapter 1\nhola\n第2章 开始\nmundo\n제3화\nfin"
    chapters = split_text(text)
    assert [c.title for c in chapters] == ["Chapter 1", "第2章 开始", "제3화"]
    assert chapters[1].paragraphs == ["mundo"]


def test_split_text_without_headings_is_one_chapter():
    assert len(split_text("solo\ntexto")) == 1


def test_chapter_links_ignore_navigation():
    html = """
    <a href="/about">About</a><a href="/novel/x/genre/1">Fantasy</a>
    <a href="/novel/x/chapter-1">Chapter 1</a>
    <a href="/novel/x/chapter-2">Chapter 2</a>
    <a href="/novel/x/chapter-3">Chapter 3</a>
    """
    links = find_chapter_links(Page(url="https://site.test/novel/x", html=html))
    assert [link.title for link in links] == ["Chapter 1", "Chapter 2", "Chapter 3"]


def test_reading_order_reverses_newest_first_lists():
    refs = [ChapterRef(f"u{n}", f"Chapter {n}") for n in (3, 2, 1)]
    assert [r.title for r in reading_order(refs)] == ["Chapter 1", "Chapter 2", "Chapter 3"]


def test_parse_cookies_accepts_header_and_json():
    assert parse_cookies("a=1; b=2") == {"a": "1", "b": "2"}
    assert parse_cookies('[{"name": "a", "value": "1"}]') == {"a": "1"}


def test_parse_chapter_number():
    from app.services.numbering import parse_chapter_number

    cases = {
        "Chapter 400": 400,
        "Ch. 12 - El regreso": 12,
        "Capítulo 7": 7,
        "제400화": 400,
        "第400章 归来": 400,
        "第四百零五章": 405,
        "第十二章": 12,
        "１２３ - título": 123,
        "Episode 12.5": 12.5,
        "Prólogo": None,
        "Escape from the cave": None,
    }
    for title, expected in cases.items():
        assert parse_chapter_number(title) == expected, title
    assert parse_chapter_number("Sin número", "https://web.test/book/x-99/chapter-23") == 23
    assert parse_chapter_number("Sin número", "https://web.test/book/x") is None


def test_insertion_index():
    from app.services.numbering import insertion_index

    assert insertion_index([300, 400], 350) == 1
    assert insertion_index([300, None, 400], 500) == 3
    assert insertion_index([300, None, 400], 100) == 0
    assert insertion_index([300, 400], None) == 2


def test_clean_chapter_title():
    from app.sources.titles import clean_chapter_title, is_placeholder, literal_title

    assert clean_chapter_title("Chapter 2 1 year ago") == "Chapter 2"
    assert clean_chapter_title("Chapter 1134 19 hours ago 20") == "Chapter 1134"
    assert clean_chapter_title("Chapter 7 - The Duel Jan 5, 2024") == "Chapter 7 - The Duel"
    assert clean_chapter_title("Capítulo 3 hace 2 días") == "Capítulo 3"
    assert clean_chapter_title("Chapter 12: 2024 Olympics") == "Chapter 12: 2024 Olympics"
    assert is_placeholder("Read Now") and not is_placeholder("Chapter 1")
    assert literal_title("Chapter 12", "es") == "Capítulo 12"
    assert literal_title("第12章", "es") == "Capítulo 12"
    assert literal_title("Chapter 12: The Duel", "es") is None
