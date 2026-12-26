from __future__ import annotations

import pytest

from app.ingestion.chunk import _split_long, chunk_document, estimate_tokens, find_sections, make_chunk_id
from tests.conftest import AR_COVID, FR_LIQ, meta


@pytest.mark.parametrize(
    ("heading", "article"),
    [
        ("Article premier : La présente circulaire", "1"),
        ("Article 1er - Les banques", "1"),
        ("Article 1er", "1"),
        ("Art. 12 - Les établissements", "12"),
        ("ARTICLE 4: Les banques", "4"),
        ("Article 3 bis - Les banques", "3bis"),
    ],
)
def test_french_headings(heading: str, article: str) -> None:
    sections = find_sections(f"Vu la loi…\n{heading}\ntexte.\n", "fr")
    assert [s.article for s in sections] == ["preambule", article]


@pytest.mark.parametrize(
    ("heading", "article"),
    [
        ("الفصل الأول : تنطبق", "1"),
        ("الفصل الأول-على البنوك", "1"),
        ("الفصل 7 :", "7"),
        ("الفصل 2", "2"),
        ("الفصل الحادي عشر : تنطبق", "11"),
        ("الفصل 4 مكرر : تنطبق", "4bis"),
    ],
)
def test_arabic_headings(heading: str, article: str) -> None:
    sections = find_sections(f"الديباجة\n{heading}\nنص.\n", "ar")
    assert sections[-1].article == article


def test_references_and_quoted_new_articles_do_not_split() -> None:
    text = (
        "Article premier : Les dispositions de l'article 10 bis sont remplacées.\n"
        "Article 10 bis (nouveau): Les banques constituent des provisions.\n"
        "Article 2 - Entrée en vigueur.\n"
        "Article 1er de la loi susvisée est cité ici :\n"
    )
    assert [s.article for s in find_sections(text, "fr")] == ["1", "2"]


def test_annex_after_last_article() -> None:
    text = "Article premier : texte.\nArticle 2 : fin.\nANNEXE 1 : tableau\nlignes"
    assert [s.article for s in find_sections(text, "fr")] == ["1", "2", "annexe-1"]


def test_chunk_document_fr() -> None:
    chunks = chunk_document(meta("bct-circ-2014-14-fr"), [(1, FR_LIQ)])
    assert [c.article for c in chunks] == ["preambule", "1", "2", "3"]
    first = chunks[1]
    assert first.article_label == "Article 1"
    assert first.parent_id == "bct-circ-2014-14-fr#art1"
    assert first.header.startswith("Source bct-circ-2014-14-fr — Article 1")
    assert "ratio de liquidité" in first.content
    assert first.text_to_embed.startswith(first.header)
    assert "content_search" not in first.payload()


def test_chunk_document_ar() -> None:
    chunks = chunk_document(meta("bct-circ-2020-07-ar", lang="ar"), [(1, AR_COVID)])
    assert [c.article_label for c in chunks] == ["الديباجة", "الفصل 1", "الفصل 2"]
    assert "تاجيل" in chunks[2].content_search  # normalisé pour BM25 (أ → ا)
    assert "تأجيل" in chunks[2].content  # original pour l'affichage


def test_chunk_ids_are_stable() -> None:
    a = chunk_document(meta("doc-x"), [(1, FR_LIQ)])
    b = chunk_document(meta("doc-x"), [(1, FR_LIQ)])
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
    assert a[1].chunk_id == make_chunk_id("doc-x", "1", 0)
    assert len({c.chunk_id for c in a}) == len(a)


def test_long_article_is_split_with_overlap_and_parent() -> None:
    paragraph = "Les banques doivent respecter les règles prudentielles fixées par la présente circulaire. "
    body = "Article premier : " + "\n".join(paragraph * 3 for _ in range(30))
    chunks = chunk_document(
        meta("doc-long"),
        [(1, body[: len(body) // 2]), (2, body[len(body) // 2 :])],
        max_tokens=200,
        overlap_tokens=30,
    )
    assert len(chunks) > 3
    assert {c.parent_id for c in chunks} == {"doc-long#art1"}
    assert [c.part for c in chunks] == list(range(len(chunks)))
    assert all(c.n_parts == len(chunks) for c in chunks)
    assert chunks[0].page == 1 and chunks[-1].page_end == 2
    assert all(estimate_tokens(c.content) <= 200 + 30 for c in chunks)
    # recouvrement : la fin d'un morceau ouvre le suivant
    tail = chunks[0].content.split()[-3:]
    assert " ".join(tail) in chunks[1].content


def test_split_long_cuts_giant_sentence_by_words() -> None:
    parts = _split_long(" ".join(["mot"] * 600), max_tokens=100, overlap_tokens=10, count=estimate_tokens)
    assert len(parts) > 1
    assert all(estimate_tokens(p) <= 110 for p in parts)


def test_repeated_article_numbers_get_unique_ids() -> None:
    text = "Article premier : texte.\nArticle 2 : texte.\nAnnexe : règlement\nArticle premier : autre texte."
    chunks = chunk_document(meta("doc-rep"), [(1, text)])
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_empty_document_gives_no_chunk() -> None:
    assert chunk_document(meta("doc-empty"), [(1, "   ")]) == []
