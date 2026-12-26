# Évaluation de référence, hors ligne (sans bge-m3 ni reranker)

> Mesurée dans un environnement sans accès à Hugging Face : l'encodeur « dense » est un encodeur
> lexical par hachage, sans reranker. Elle sert de point de comparaison : les questions
> translingues (FR→AR, AR→FR) ne peuvent pas être résolues sans bge-m3. Les vrais chiffres
> sont dans `fiche_evaluation_ia.md` une fois `python scripts/evaluate.py` lancé avec bge-m3.

Golden set : 40 questions (`data/benchmark_golden.json`). Générée par `scripts/evaluate.py`.

| Réglage | Valeur |
| --- | --- |
| Encodeur | hash |
| Reranker | none |
| Candidats par liste (top_n) | 20 |
| k de la fusion RRF | 60 |
| Filtres | statut et niveau d'accès ignorés (toutes les sources) |

## Ablations (toutes les questions)

| Mode | recall@5 | recall@10 | mrr@10 | ndcg@10 | hit@1 | article_recall@5 | latence p50 (ms) | latence p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bm25 | 0.613 | 0.688 | 0.540 | 0.565 | 0.450 | 0.613 | 3 | 4 |
| dense | 0.475 | 0.525 | 0.378 | 0.410 | 0.275 | 0.487 | 30 | 31 |
| hybrid | 0.588 | 0.613 | 0.520 | 0.543 | 0.450 | 0.600 | 34 | 40 |
| hybrid_rerank | 0.588 | 0.613 | 0.520 | 0.543 | 0.450 | 0.600 | 34 | 41 |

## Par sous-ensemble de langues (Recall@5)

| Mode | ar->ar (n=9) | ar->fr (n=7) | fr->ar (n=4) | fr->fr (n=20) |
| --- | --- | --- | --- | --- |
| bm25 | 1.000 | 0.000 | 0.000 | 0.775 |
| dense | 0.889 | 0.000 | 0.000 | 0.550 |
| hybrid | 1.000 | 0.000 | 0.000 | 0.725 |
| hybrid_rerank | 1.000 | 0.000 | 0.000 | 0.725 |

## Latence par étape (dernier mode)

| Étape | p50 (ms) | p95 (ms) |
| --- | --- | --- |
| total | 33.9 | 41.1 |
| embed | 1.4 | 4.4 |
| dense | 31.5 | 38.0 |
| bm25 | 33.0 | 36.3 |
| fusion | 0.1 | 0.3 |
