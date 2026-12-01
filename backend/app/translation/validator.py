from app.translation.segmenter import HAN, HANGUL, KANA, Item

CJK_TARGETS = {"ko", "zh", "ja"}
MIN_UNCHANGED_LENGTH = 20


def residue_count(text: str) -> int:
    return len(HANGUL.findall(text)) + len(HAN.findall(text)) + len(KANA.findall(text))


def has_residue(text: str, target_lang: str) -> bool:
    """Tolera algún carácter suelto, pero no frases sin traducir."""
    if target_lang.split("-")[0] in CJK_TARGETS:
        return False
    letters = sum(char.isalpha() for char in text)
    return residue_count(text) > max(2, letters * 0.03)


def validate_batch(items: list[Item], result: dict[int, str], target_lang: str) -> list[str]:
    problems: list[str] = []
    expected = {item.id for item in items}
    if set(result) != expected:
        problems.append(f"Párrafos esperados {len(expected)}, recibidos {len(set(result) & expected)}")
    for item in items:
        text = result.get(item.id, "").strip()
        if not text:
            problems.append(f"Párrafo {item.id} vacío")
        elif has_residue(text, target_lang):
            problems.append(f"Párrafo {item.id} con restos del idioma original")
        elif text == item.text.strip() and len(text) >= MIN_UNCHANGED_LENGTH:
            problems.append(f"Párrafo {item.id} sin traducir")
    return problems
