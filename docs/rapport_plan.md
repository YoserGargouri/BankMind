# Rapport final : plan et état d'avancement

Chaque membre rédige 2 à 3 pages sur son module ; D assemble. Les chiffres cités viennent de
`docs/fiche_volumetrie.md` et `docs/fiche_evaluation_ia.md` (règle « anti-vibe-check »).

## Plan du rapport

1. **Problème et périmètre** — retrouver le bon article dans la réglementation bancaire tunisienne,
   en français et en arabe ; pas de LLM (validé par l'enseignant).
2. **Données (A)** — sources, manifeste, extraction, OCR arabe, découpage du recueil, découpage par
   article, volumétrie, limites.
3. **Moteur et évaluation (B)** — bge-m3, BM25 par langue, références exactes, RRF, reranker ;
   golden set ; tableau des ablations ; latences ; analyse des échecs.
4. **API et qualité (C)** — routes, SSE, journal d'audit, gestion d'erreurs, tests, couverture, CI.
5. **Interface et déploiement (D)** — écrans FR/AR, SourceDrawer, Docker multi-stage, Compose,
   Kubernetes.
6. **Bilan** — résultats par rapport au critère (Recall@5 ≥ 0,80), limites, suites possibles.

## Ce qui est fait dans le dépôt

| Module | Livré | Reste à faire par l'équipe |
| --- | --- | --- |
| A | 33 PDF + 2 documents internes, manifeste, extraction avec cache, OCR arabe réparé, découpage du recueil (74 textes), 2 650 chunks, `ingest.py` idempotent, volumétrie | compléter les URL du manifeste ; ajouter des textes arabes (loi 2016-48 AR, circulaires AR) ; contrôler l'OCR arabe |
| B | encodeurs, BM25 FR/AR, références exactes, fusion RRF pondérée, reranker, `search_test.py`, `evaluate.py` (vérifié contre ranx), 40 questions | relire et valider les 40 questions (`validated_by`), en ajouter 20 ; corriger FR→AR ; réduire la latence |
| C | API FastAPI (5 routes), SSE, PostgreSQL, erreurs 422/500/503 au même format, 120 tests rapides réussis (1 ignoré), couverture 97 %, CI | brancher la CI sur le dépôt GitHub ; vérifier `curl -N` sur la vraie pile |
| D | interface Next.js (recherche, filtres, Stop, résultats RTL, drawer, métriques), Dockerfiles, Compose prod, manifestes k8s | captures FR/AR pour le README ; test de la pile prod complète ; slides |

## Chiffres mesurés (40 questions **non validées**, à refaire après validation)

| Mesure | Valeur | Source |
| --- | --- | --- |
| Recall@5 hybride + reranker (40 questions) | 0,800 (hybride seul : 0,838) | `fiche_evaluation_ia.md` |
| Recall@5 par sous-ensemble FR→FR / AR→AR / FR→AR / AR→FR | 0,93 / 1,00 / 0,00 / 0,64 | idem |
| Latence p50 / p95 | 42,7 / 46,3 s (hybride : 0,45 / 0,48 s) | idem |
| Référence hors ligne (BM25 seul) | Recall@5 = 0,613 ; MRR@10 = 0,540 | `fiche_evaluation_ia_baseline_hors_ligne.md` |
