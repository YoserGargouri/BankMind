# Fiche d'évaluation du moteur de recherche

Golden set : 40 questions (`data/benchmark_golden.json`). Générée par `scripts/evaluate.py`.

**Attention : aucune des 40 questions n'est validée (brouillon). Chiffres provisoires.**

| Réglage | Valeur |
| --- | --- |
| Encodeur | BAAI/bge-m3 |
| Reranker | BAAI/bge-reranker-v2-m3 |
| Candidats par liste (top_n) | 20 |
| k de la fusion RRF | 60 |
| Filtres | statut et niveau d'accès ignorés (toutes les sources) |

## Ablations (toutes les questions)

| Mode | recall@5 | recall@10 | mrr@10 | ndcg@10 | hit@1 | article_recall@5 | latence p50 (ms) | latence p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bm25 | 0.625 | 0.700 | 0.532 | 0.563 | 0.425 | 0.637 | 4 | 7 |
| dense | 0.838 | 0.938 | 0.755 | 0.783 | 0.675 | 0.912 | 455 | 497 |
| hybrid | 0.838 | 0.850 | 0.783 | 0.785 | 0.725 | 0.863 | 446 | 476 |
| hybrid_rerank | 0.800 | 0.863 | 0.757 | 0.770 | 0.700 | 0.812 | 42687 | 46330 |

## Par sous-ensemble de langues (Recall@5)

| Mode | ar->ar (n=9) | ar->fr (n=7) | fr->ar (n=4) | fr->fr (n=20) |
| --- | --- | --- | --- | --- |
| bm25 | 1.000 | 0.000 | 0.000 | 0.800 |
| dense | 1.000 | 0.786 | 0.000 | 0.950 |
| hybrid | 1.000 | 0.786 | 0.000 | 0.950 |
| hybrid_rerank | 1.000 | 0.643 | 0.000 | 0.925 |

## Latence par étape (dernier mode)

| Étape | p50 (ms) | p95 (ms) |
| --- | --- | --- |
| total | 42687.2 | 46330.3 |
| bm25 | 14.2 | 29.1 |
| embed | 212.4 | 283.9 |
| dense | 281.6 | 293.7 |
| fusion | 0.3 | 0.6 |
| rerank | 42190.2 | 45760.5 |
