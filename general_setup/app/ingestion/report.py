"""Fiche de volumétrie du corpus (``docs/fiche_volumetrie.md``), régénérée à chaque ingestion."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date

from app.ingestion.models import ChunkRecord
from app.ingestion.pipeline import DocStats


def render_volumetrie(
    stats: list[DocStats], chunks: list[ChunkRecord], seconds: float, sizes: list[int] | None = None
) -> str:
    by_lang = Counter(c.lang for c in chunks)
    docs_by_lang = Counter(s.lang for s in stats)
    by_cat = Counter(s.category for s in stats)
    by_status = Counter(s.status for s in stats)
    parents: dict[str, list[DocStats]] = defaultdict(list)
    for s in stats:
        parents[s.parent].append(s)
    tokens = sizes or [round(s.avg_tokens) for s in stats for _ in range(s.chunks)]
    pages = sum(s.pages for s in stats)
    ocr = sum(s.ocr_pages for s in stats)
    tables = sum(s.tables for s in stats)

    lines = [
        "# Fiche de volumétrie du corpus",
        "",
        f"Générée par `scripts/ingest.py` le {date.today().isoformat()}.",
        "",
        "## Vue d'ensemble",
        "",
        "| Mesure | Valeur |",
        "| --- | --- |",
        f"| Fichiers sources (manifeste) | {len(parents)} |",
        f"| Textes indexés (après découpage du recueil) | {len(stats)} |",
        f"| Textes en français / en arabe | {docs_by_lang.get('fr', 0)} / {docs_by_lang.get('ar', 0)} |",
        f"| Pages traitées | {pages} (dont {ocr} lues par OCR) |",
        f"| Tableaux détectés | {tables} |",
        f"| Chunks | {len(chunks)} (FR {by_lang.get('fr', 0)}, AR {by_lang.get('ar', 0)}) |",
        f"| Tokens par chunk (moyenne / médiane / max) | {statistics.mean(tokens):.0f} / {statistics.median(tokens):.0f} / {max(tokens)} |"
        if tokens
        else "| Tokens par chunk | — |",
        f"| Textes abrogés | {by_status.get('abroge', 0)} |",
        f"| Durée de l'extraction et du découpage | {seconds:.0f} s |",
        "",
        "## Par catégorie",
        "",
        "| Catégorie | Textes |",
        "| --- | --- |",
        *[f"| {cat} | {n} |" for cat, n in by_cat.most_common()],
        "",
        "## Par fichier source",
        "",
        "| Fichier (doc_id) | Langue | Textes | Pages | Chunks |",
        "| --- | --- | --- | --- | --- |",
    ]
    for parent, items in sorted(parents.items()):
        lines.append(
            f"| `{parent}` | {items[0].lang} | {len(items)} | {sum(i.pages for i in items)} | {sum(i.chunks for i in items)} |"
        )
    lines += [
        "",
        "## Limites connues",
        "",
        "- Les PDF arabes de la BCT ont une couche texte inutilisable (polices mal encodées) : ils sont lus par OCR "
        "Tesseract `ara+fra`, puis réparés (lignes inversées, lettres séparées). Quelques mots restent collés.",
        "- Le recueil « Réglementation bancaire » est découpé en textes d'après les intitulés en tête de page ; "
        "les textes déjà fournis en fichier séparé ne sont pas repris.",
        "- Le nombre de tokens est mesuré avec le tokenizer de bge-m3 quand il est installé, sinon estimé (≈ 3 caractères par token).",
        "",
    ]
    return "\n".join(lines)
