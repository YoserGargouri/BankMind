from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ingestion.clean import clean_pages, reflow, remove_repeated_lines, strip_page_numbers
from app.ingestion.compendium import split_compendium
from app.ingestion.manifest import ManifestRow, read_manifest, sha256_of, write_manifest
from app.ingestion.metadata import (
    parse_ar_date,
    parse_ar_number,
    parse_fr_date,
    parse_kind,
    parse_number,
    parse_objet,
    slug,
)
from app.ingestion.models import ChunkRecord
from tests.conftest import meta

# --- nettoyage ------------------------------------------------------------------------


def test_remove_repeated_lines_keeps_article_headings() -> None:
    pages = [f"Banque Centrale de Tunisie\nArticle {i}\ntexte {i}\nPage {i}" for i in range(1, 5)]
    cleaned = remove_repeated_lines(pages)
    assert all("Banque Centrale" not in p for p in cleaned)
    assert all(f"Article {i}" in p for i, p in enumerate(cleaned, start=1))
    assert remove_repeated_lines(["a", "a"]) == ["a", "a"]  # trop peu de pages


def test_strip_page_numbers() -> None:
    assert strip_page_numbers("texte\n- 3 -\nPage 2 sur 16\n12\n4/7\nsuite") == "texte\nsuite"


def test_reflow_joins_wrapped_lines_but_keeps_structure() -> None:
    text = "Les banques doivent\nrespecter le ratio.\n- premier point\nsuite du point\nArticle 2\nLe texte"
    assert (
        reflow(text)
        == "Les banques doivent respecter le ratio.\n- premier point suite du point\nArticle 2\nLe texte"
    )


def test_clean_pages_pipeline() -> None:
    pages = clean_pages(["En-tête\nLigne\ncoupée.", "En-tête\nAutre", "En-tête\nFin"])
    assert pages[0] == "Ligne coupée."


# --- métadonnées ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Tunis, le 24 février 2023", "2023-02-24"),
        ("DU 17 DECEMBRE 1991", "1991-12-17"),
        ("du 1er février 2017", "2017-02-01"),
        ("sans date", None),
    ],
)
def test_parse_fr_date(text: str, expected: str | None) -> None:
    assert parse_fr_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("مؤرخ في 19 مارس 2020", "2020-03-19"), ("المؤرخ في غرة نوفمبر 2018", "2018-11-01"), ("نص", None)],
)
def test_parse_ar_date(text: str, expected: str | None) -> None:
    assert parse_ar_date(text) == expected


def test_parse_numbers_kind_objet_slug() -> None:
    assert parse_number("CIRCULAIRE N° 2018 -16 DU") == "2018-16"
    assert parse_number("CIRCULAIRE N°2024- 3") == "2024-03"
    assert parse_number("circulaire n°87-47") == "87-47"
    assert parse_number("aucun numéro") is None
    assert parse_ar_number("منشور عدد 6 لسنة 2020") == "2020-06"
    assert parse_ar_number("نص") is None
    assert parse_kind("DÉCRET GOUVERNEMENTAL N°2017-189") == ("decret", "Décret")
    assert parse_kind("Rien") is None
    assert parse_objet("Objet : Ratio de liquidité.\nLe Gouverneur") == "Ratio de liquidité"
    assert parse_objet("الموضوع : إجراءات استثنائية.") == "إجراءات استثنائية"
    assert (
        parse_objet("N°2014-14 RELATIVE AU RATIO DE LIQUIDITE\n\nLe Gouverneur")
        == "Relative au ratio de liquidite"
    )
    assert parse_objet("rien ici") is None
    assert slug("Réglementation Bancaire !") == "reglementation-bancaire"


# --- recueil --------------------------------------------------------------------------


def test_split_compendium() -> None:
    pages = [
        (1, "SOMMAIRE\nLoi n°2016-48 du 11 juillet 2016\nCirculaire n°91-24 du 17 décembre 1991"),
        (2, "LOI N°2016-48 DU 11 JUILLET 2016, RELATIVE AUX BANQUES\n\nArticle 1er : objet."),
        (3, "suite de la loi\nArticle 2 : champ."),
        (
            4,
            "CIRCULAIRE AUX BANQUES N°91-24 DU 17 DECEMBRE 1991\nOBJET : Division des risques.\n\nArticle premier : texte",
        ),
        (5, "CIRCULAIRE N°91-24 DU 17 DECEMBRE 1991 ANNEXE I\ntableau"),
        (
            6,
            "CIRCULAIRE AUX BANQUES N°2006-06 DU 24 JUILLET 2006 ABROGEE PAR LA CIRCULAIRE N°2021-05\n\nArticle 1 : x",
        ),
        (
            7,
            "CIRCULAIRE AUX BANQUES N°2014-14 DU 10 NOVEMBRE 2014\nOBJET : Ratio de liquidité.\n\nArticle 1 : y",
        ),
    ]
    docs = split_compendium(meta("bct-recueil", category="recueil"), pages, skip={("circulaire", "2014-14")})
    ids = [d.meta.doc_id for d in docs]
    assert ids == [
        "bct-recueil--loi-2016-48",
        "bct-recueil--circulaire-91-24",
        "bct-recueil--circulaire-2006-06",
    ]
    loi, circ, abroge = docs
    assert [n for n, _ in loi.pages] == [2, 3]
    assert loi.meta.date == "2016-07-11"
    assert loi.meta.title.lower().startswith("relative aux banques")
    assert [n for n, _ in circ.pages] == [4, 5]  # l'annexe reste dans la circulaire
    assert circ.meta.title == "Division des risques"
    assert abroge.meta.status == "abroge"


# --- manifeste et modèles -------------------------------------------------------------


def test_manifest_roundtrip_and_validation(tmp_path: Path) -> None:
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    row = ManifestRow(
        doc_id="bct-circ-2014-14-fr",
        title="Ratio",
        source="Circ",
        category="circulaire",
        lang="fr",
        file="a.pdf",
        sha256=sha256_of(pdf),
    )
    path = tmp_path / "manifest.csv"
    write_manifest(path, [row])
    back = read_manifest(path)
    assert back[0].doc_id == row.doc_id
    assert back[0].url is None  # cellule vide → None
    assert back[0].to_meta().lang == "fr"
    write_manifest(path, [row, row])
    with pytest.raises(ValueError, match="doc_id en double"):
        read_manifest(path)
    with pytest.raises(ValidationError):
        ManifestRow(doc_id="Bad ID", title="x", source="x", category="x", lang="fr", file="x")


def test_chunk_record_rejects_bad_values(sample_chunks: list[ChunkRecord]) -> None:
    good = sample_chunks[0].model_dump()
    with pytest.raises(ValidationError):
        ChunkRecord.model_validate({**good, "status": "vigueur"})
    with pytest.raises(ValidationError):
        ChunkRecord.model_validate({**good, "date": "24/02/2023"})
    with pytest.raises(ValidationError):
        ChunkRecord.model_validate({**good, "lang": "en"})
