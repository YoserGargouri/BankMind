from __future__ import annotations

import pytest

from app.ingestion.normalize import (
    arabic_ratio,
    detect_lang,
    display_clean,
    fix_arabic_ocr,
    normalize_arabic,
    search_normalize,
    unreverse_line,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("الْبُنُوكُ", "البنوك"),  # diacritiques
        ("المـــالية", "الماليه"),  # tatweel + ta marbuta
        ("إدارة", "اداره"),  # alef hamza en dessous
        ("أحكام آخر", "احكام اخر"),  # alef hamza au-dessus, alef madda
        ("على مستوى", "علي مستوي"),  # alef maqsura
        ("الفصل ٣", "الفصل 3"),  # chiffres arabo-indiens
        ("القانون عدد ۴۸", "القانون عدد 48"),  # chiffres persans
        ("Réglementation", "réglementation"),  # accents gardés, minuscules
        ("l’article", "l'article"),  # apostrophe typographique
    ],
)
def test_search_normalize(raw: str, expected: str) -> None:
    assert search_normalize(raw) == expected


@pytest.mark.parametrize("text", ["الْمُؤَسَّسَاتُ الماليّة", "Article premier : Les banques…", "عدد ٤٨ لسنة ٢٠١٦"])
def test_search_normalize_is_idempotent(text: str) -> None:
    once = search_normalize(text)
    assert search_normalize(once) == once


def test_normalize_arabic_keeps_original_letters_count_reasonable() -> None:
    assert normalize_arabic("مؤسّسة") == "مؤسسه"


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Quel est le ratio de liquidité ?", "fr"),
        ("ما هي نسبة السيولة؟", "ar"),
        ("Circulaire 2014-14 نسبة السيولة الدنيا للبنوك التونسية", "ar"),
        ("2016-48", "fr"),
    ],
)
def test_detect_lang(text: str, lang: str) -> None:
    assert detect_lang(text) == lang


def test_arabic_ratio() -> None:
    assert arabic_ratio("abc") == 0.0
    assert arabic_ratio("") == 0.0
    assert arabic_ratio("بنك") == 1.0


def test_display_clean_joins_french_hyphenation_and_spaces() -> None:
    assert display_clean("réglemen-\ntation  bancaire\u00a0 ") == "réglementation bancaire"
    assert display_clean("a\u200bb") == "ab"
    assert display_clean("l1\n\n\n\nl2") == "l1\n\nl2"


def test_display_clean_does_not_join_arabic_heading_dash() -> None:
    assert display_clean("الفصل الأول-\nعلى البنوك") == "الفصل الأول-\nعلى البنوك"


def test_unreverse_line_keeps_numbers_in_place() -> None:
    reversed_line = "ددع يسنوتلا يزكرملا كنبلا روشنم ىلعو47ةنسل1987"
    assert unreverse_line(reversed_line) == "وعلى منشور البنك المركزي التونسي عدد 47 لسنة 1987"


def test_fix_arabic_ocr() -> None:
    assert fix_arabic_ocr("البنك ا ل م ر ك ز ي") == "البنك المركزي"
    assert fix_arabic_ocr("المؤرّ خ") == "المؤرّخ"
    assert fix_arabic_ocr("عدد47لسنة1987") == "عدد 47 لسنة 1987"
    # une ligne à l'endroit n'est pas touchée
    assert fix_arabic_ocr("على البنوك تأجيل سداد أقساط القروض") == "على البنوك تأجيل سداد أقساط القروض"
