"""Brouillon du golden set (40 questions), à relire et compléter par l'équipe.

Chaque question cite le ou les articles qui y répondent. Le script écrit
``data/benchmark_golden.json`` avec les ``relevant_chunk_ids`` résolus d'après
``data/processed/chunks.jsonl`` (relancer après chaque ingestion qui change le découpage) :

    python scripts/golden_draft.py              # écrit le brouillon (écrase le fichier)
    python scripts/golden_draft.py --resolve    # ne fait que recalculer les chunk_ids
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.ingestion.pipeline import read_chunks  # noqa: E402
from app.services.evaluation import (  # noqa: E402
    GoldenItem,
    RelevantRef,
    load_golden,
    resolve_golden,
    save_golden,
)

L = "bct-recueil--"
DRAFT: list[tuple[str, str, str, list[tuple[str, str]], list[str]]] = [
    # (id, sous-ensemble, question, [(doc_id, article)], étiquettes)
    # --- FR → FR
    (
        "q001",
        "fr->fr",
        "Quel est le niveau minimum du ratio de liquidité que les banques doivent respecter depuis 2019 ?",
        [("bct-circ-2014-14-fr", "1")],
        [],
    ),
    (
        "q002",
        "fr->fr",
        "Quels actifs composent les actifs liquides pour le calcul du ratio de liquidité ?",
        [("bct-circ-2014-14-fr", "2")],
        [],
    ),
    (
        "q003",
        "fr->fr",
        "Que doivent faire les banques dont le ratio crédits sur dépôts dépasse 120 % ?",
        [("bct-circ-2018-10-fr", "2")],
        [],
    ),
    (
        "q004",
        "fr->fr",
        "Une banque doit-elle délivrer un accusé de réception pour chaque réclamation d'un client ?",
        [("bct-circ-2022-08-fr", "8")],
        [],
    ),
    ("q005", "fr->fr", "Qu'est-ce qu'un financement Mourabaha ?", [("bct-circ-2019-08-fr", "4")], []),
    (
        "q006",
        "fr->fr",
        "Quelles formes peuvent prendre les opérations bancaires islamiques ?",
        [("bct-circ-2019-08-fr", "2"), (L + "loi-2016-48", "11")],
        [],
    ),
    (
        "q007",
        "fr->fr",
        "Quelle part du bénéfice de l'exercice 2025 les banques peuvent-elles distribuer en dividendes ?",
        [("bct-circ-2026-03-fr", "1")],
        [],
    ),
    (
        "q008",
        "fr->fr",
        "Dans quels cas l'accord préalable de la Banque Centrale est-il requis pour distribuer des dividendes ?",
        [("bct-circ-2026-03-fr", "2")],
        [],
    ),
    (
        "q009",
        "fr->fr",
        "Comment sont définies les créances non performantes ?",
        [("bct-circ-2022-01-fr", "2")],
        [],
    ),
    (
        "q010",
        "fr->fr",
        "Quelle circulaire a remplacé la circulaire 2007-18 relative aux chèques ?",
        [("bct-circ-2024-14-fr", "2")],
        [],
    ),
    (
        "q011",
        "fr->fr",
        "Comment déposer à distance une demande d'autorisation d'opération de change ?",
        [("bct-circ-2025-12-fr", "2")],
        [],
    ),
    (
        "q012",
        "fr->fr",
        "Quel est l'objectif principal de la Banque Centrale de Tunisie ?",
        [(L + "loi-2016-35", "7")],
        [],
    ),
    ("q013", "fr->fr", "Qu'est-ce qu'une opération de leasing ?", [(L + "loi-94-89", "1")], []),
    (
        "q014",
        "fr->fr",
        "Quand un prêt est-il considéré comme consenti à un taux d'intérêt excessif ?",
        [(L + "loi-99-64", "1")],
        [],
    ),
    (
        "q015",
        "fr->fr",
        "Quels services un établissement de paiement est-il autorisé à fournir à ses clients ?",
        [("bct-circ-2026-10-fr", "1")],
        [],
    ),
    ("q016", "fr->fr", "article 2 de la loi 2016-48", [(L + "loi-2016-48", "2")], ["reference"]),
    (
        "q017",
        "fr->fr",
        "Est-ce que ma banque peut me faire payer le traitement de ma plainte ?",
        [("bct-circ-2022-08-fr", "1")],
        ["paraphrase"],
    ),
    (
        "q018",
        "fr->fr",
        "Quel est le taux d'endettement maximum accepté pour un crédit aux particuliers ?",
        [("synth-politique-credit-fr", "3")],
        ["interne"],
    ),
    (
        "q019",
        "fr->fr",
        "Qui peut décider d'un crédit de 150 000 dinars ?",
        [("synth-politique-credit-fr", "6")],
        ["interne"],
    ),
    (
        "q020",
        "fr->fr",
        "Quelles provisions collectives les banques doivent-elles constituer ?",
        [("bct-circ-2023-02-fr", "1")],
        [],
    ),
    # --- AR → AR
    (
        "a001",
        "ar->ar",
        "ما هي إجراءات تأجيل أقساط القروض الممنوحة للأفراد بسبب أزمة الكورونا؟",
        [("bct-circ-2020-07-ar", "2")],
        [],
    ),
    (
        "a002",
        "ar->ar",
        "هل يمكن تأجيل خلاص أقساط قروض المؤسسات والمهنيين خلال أزمة الكورونا؟",
        [("bct-circ-2020-06-ar", "2")],
        [],
    ),
    (
        "a003",
        "ar->ar",
        "ما هو الحد الأقصى لنسبة التداين عند إسناد قرض لفرد؟",
        [("synth-politique-credit-ar", "3")],
        ["interne"],
    ),
    ("a004", "ar->ar", "ما هي المدة القصوى لقروض السكن؟", [("synth-politique-credit-ar", "4")], ["interne"]),
    (
        "a005",
        "ar->ar",
        "ما هي الضمانات المطلوبة لقرض السكن؟",
        [("synth-politique-credit-ar", "5")],
        ["interne"],
    ),
    (
        "a006",
        "ar->ar",
        "في أي حدود يمكن لمدير الفرع أن يقرر إسناد قرض؟",
        [("synth-politique-credit-ar", "6")],
        ["interne"],
    ),
    (
        "a007",
        "ar->ar",
        "متى يصنف القرض ضمن الديون غير المنتجة؟",
        [("synth-politique-credit-ar", "7")],
        ["interne"],
    ),
    ("a008", "ar->ar", "الفصل 3 من المنشور عدد 7 لسنة 2020", [("bct-circ-2020-07-ar", "3")], ["reference"]),
    (
        "a009",
        "ar->ar",
        "ما هو الإجراء الاستثنائي المتعلق بمؤشر القروض على الودائع سنة 2020؟",
        [("bct-circ-2020-06-ar", "4"), ("bct-circ-2020-07-ar", "4")],
        [],
    ),
    # --- FR → AR (la réponse n'existe qu'en arabe)
    (
        "x001",
        "fr->ar",
        "Report des échéances des crédits aux particuliers pendant la crise du Covid-19",
        [("bct-circ-2020-07-ar", "2")],
        ["translingue"],
    ),
    (
        "x002",
        "fr->ar",
        "Report des échéances des crédits aux entreprises et aux professionnels face au coronavirus",
        [("bct-circ-2020-06-ar", "2")],
        ["translingue"],
    ),
    (
        "x003",
        "fr->ar",
        "Les banques peuvent-elles accorder le report d'échéances aux particuliers classés 2 et 3 ?",
        [("bct-circ-2020-07-ar", "3")],
        ["translingue"],
    ),
    (
        "x004",
        "fr->ar",
        "Suspension temporaire des règles du ratio crédits/dépôts pendant la crise sanitaire de 2020",
        [("bct-circ-2020-06-ar", "4"), ("bct-circ-2020-07-ar", "4")],
        ["translingue"],
    ),
    # --- AR → FR (la réponse n'existe qu'en français)
    (
        "y001",
        "ar->fr",
        "ما هي النسبة الدنيا لمؤشر السيولة التي يجب على البنوك احترامها؟",
        [("bct-circ-2014-14-fr", "1")],
        ["translingue"],
    ),
    (
        "y002",
        "ar->fr",
        "ما هي العمليات البنكية الإسلامية حسب القانون عدد 48 لسنة 2016؟",
        [(L + "loi-2016-48", "11"), ("bct-circ-2019-08-fr", "2")],
        ["translingue"],
    ),
    ("y003", "ar->fr", "ما هو تعريف التمويل بالمرابحة؟", [("bct-circ-2019-08-fr", "4")], ["translingue"]),
    (
        "y004",
        "ar->fr",
        "ما هي النسبة القصوى لتوزيع الأرباح بعنوان سنة 2025؟",
        [("bct-circ-2026-03-fr", "1")],
        ["translingue"],
    ),
    (
        "y005",
        "ar->fr",
        "ما هو الهدف الرئيسي للبنك المركزي التونسي؟",
        [(L + "loi-2016-35", "7")],
        ["translingue"],
    ),
    (
        "y006",
        "ar->fr",
        "هل يجب على البنك تسليم إشعار بالاستلام عند كل تشكي من الحريف؟",
        [("bct-circ-2022-08-fr", "8")],
        ["translingue"],
    ),
    ("y007", "ar->fr", "ما هو الإيجار المالي (الليزينغ)؟", [(L + "loi-94-89", "1")], ["translingue"]),
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "benchmark_golden.json")
    parser.add_argument("--resolve", action="store_true", help="recalcule seulement les chunk_ids")
    args = parser.parse_args()

    if args.resolve:
        items = load_golden(args.out)
    else:
        items = [
            GoldenItem(
                id=qid,
                question=q,
                lang="ar" if subset.startswith("ar") else "fr",
                subset=subset,  # type: ignore[arg-type]
                relevant=[RelevantRef(doc_id=d, article=a) for d, a in refs],
                tags=tags,
                author="brouillon",
                validated_by="",
            )
            for qid, subset, q, refs, tags in DRAFT
        ]
    items, missing = resolve_golden(items, read_chunks(get_settings().chunks_path))
    for m in missing:
        print("introuvable :", m)
    save_golden(args.out, items)
    print(f"{len(items)} questions écrites dans {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
