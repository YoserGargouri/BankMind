"""Propose une ligne de manifeste pour chaque PDF de ``data/raw/`` absent de ``data/manifest.csv``.

Les métadonnées (numéro, date, objet) sont lues sur la première page. Relire les lignes
ajoutées avant de lancer l'ingestion : l'URL source, en particulier, est à compléter.

    python scripts/build_manifest.py            # ajoute les nouveaux fichiers
    python scripts/build_manifest.py --dry-run  # affiche sans écrire
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ingestion.extract import tesseract_available  # noqa: E402
from app.ingestion.manifest import (  # noqa: E402
    ManifestRow,
    read_manifest,
    sha256_of,
    write_manifest,
)
from app.ingestion.metadata import (  # noqa: E402
    parse_ar_date,
    parse_ar_number,
    parse_fr_date,
    parse_number,
    parse_objet,
)
from app.ingestion.normalize import arabic_ratio, fix_arabic_ocr  # noqa: E402

FILENAME = re.compile(r"Cir_(\d{4})_(\d{1,2})_(fr|ar)\.pdf$", re.I)


def first_page_text(path: Path, ocr: bool) -> str:
    import pymupdf

    with pymupdf.open(path) as doc:
        page = doc[0]
        if ocr and tesseract_available():
            tp = page.get_textpage_ocr(language="ara+fra", dpi=300, full=True)
            return fix_arabic_ocr(unicodedata.normalize("NFKC", page.get_text("text", textpage=tp)))
        return unicodedata.normalize("NFKC", page.get_text("text"))


def propose(path: Path, rel: str) -> ManifestRow:
    m = FILENAME.search(path.name)
    lang_hint = m.group(3).lower() if m else None
    text = first_page_text(path, ocr=lang_hint == "ar")
    lang = lang_hint or ("ar" if arabic_ratio(text) > 0.5 else "fr")
    if lang == "ar" and not (lang_hint and tesseract_available()):
        text = first_page_text(path, ocr=True)

    if lang == "ar":
        number = parse_ar_number(text)
        date = parse_ar_date(text)
        label = "منشور البنك المركزي التونسي"
    else:
        number = parse_number(text)
        date = parse_fr_date(text)
        label = "Circulaire BCT"
    if m:  # le nom de fichier BCT est plus fiable que l'en-tête (« N° 9102-08 »)
        number = f"{m.group(1)}-{int(m.group(2)):02d}"
    objet = parse_objet(text) or path.stem
    doc_id = f"bct-circ-{number}-{lang}" if number else f"bct-{path.stem.lower()}"
    doc_id = re.sub(r"[^a-z0-9._-]+", "-", doc_id.lower())
    if lang == "ar" and number:  # « عدد 7 لسنة 2020 » : l'ordre naturel, lisible en RTL
        year, num = number.split("-")
        source = f"{label} عدد {int(num)} لسنة {year}"
    else:
        source = f"{label} n° {number}"
    return ManifestRow(
        doc_id=doc_id,
        title=objet,
        source=source if number else path.stem,
        category="circulaire",
        lang=lang,  # type: ignore[arg-type]
        date=date,
        number=number,
        extraction="ocr" if lang == "ar" else "auto",
        file=rel,
        sha256=sha256_of(path),
        notes="à relire : ligne proposée automatiquement",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--manifest", type=Path, default=ROOT / "data" / "manifest.csv")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = read_manifest(args.manifest) if args.manifest.exists() else []
    known = {r.file for r in rows}
    added = []
    for path in sorted(args.raw.glob("*.pdf")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in known:
            continue
        row = propose(path, rel)
        added.append(row)
        print(f"+ {row.doc_id:28} {row.date or '?':10} {row.title[:70]}")
    if not added:
        print("Aucun nouveau fichier.")
        return
    if not args.dry_run:
        write_manifest(args.manifest, rows + added)
        print(f"{len(added)} ligne(s) ajoutée(s) à {args.manifest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
