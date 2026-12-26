# BankMind — recherche réglementaire bancaire FR / AR

BankMind retrouve, pour une question posée en **français ou en arabe**, les 5 passages de la
réglementation bancaire tunisienne qui y répondent, avec leur source exacte (texte, article, page,
date). C'est un *retriever* : il n'y a pas de LLM ni de génération de réponse.

Projet fédérateur AI-BD/BI · équipe de 4 · rôles A (données), B (moteur), C (API, qualité),
D (interface, déploiement).

## Architecture

```
            ┌──────── ingestion (A) — une fois par lot ─────────┐
PDF / MD ──▶ extraction PyMuPDF (+ OCR Tesseract ara pour l'arabe)
            ──▶ nettoyage ──▶ découpage par article ──▶ chunks.jsonl
                                    │                     │
                             bge-m3 (1024 d)              │
                                    ▼                     ▼
                                 Qdrant              BM25 FR / AR
                                    │                     │
question ──▶ API FastAPI (C) ──▶ retriever (B) : dense ‖ BM25 ‖ référence exacte
                                 ──▶ fusion RRF (k = 60) ──▶ bge-reranker-v2-m3 (top 20 → 5)
                                 ──▶ SSE : status → sources → done ──▶ interface Next.js (D)
                                 ──▶ journal d'audit PostgreSQL
```

Détails : [`docs/architecture.md`](docs/architecture.md).

## Démarrage rapide (développement)

Prérequis : Python 3.11+, Docker, Node 22 (interface), Tesseract avec les langues `ara` et `fra`
(seulement pour ré-extraire les PDF arabes).

```bash
cp .env.example .env                       # puis changer POSTGRES_PASSWORD
docker compose up -d                       # Qdrant (localhost:6333/dashboard) + PostgreSQL
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev,ml]"                 # ml = sentence-transformers (bge-m3, reranker)

python scripts/ingest.py                   # extraction → chunks → bge-m3 → Qdrant (≈ 2 650 chunks)
python scripts/search_test.py "Quel est le ratio de liquidité minimum ?"
uvicorn app.main:app --reload              # API : http://localhost:8000/docs

cd frontend && cp .env.local.example .env.local && npm install && npm run dev   # http://localhost:3000
```

Le premier lancement télécharge bge-m3 (≈ 2,3 Go) et le reranker (≈ 2,2 Go) dans `HF_HOME`.
Sans GPU, encoder les 2 650 chunks est long : compter plus d'une heure sur un portable.

Sans télécharger les modèles (démo hors ligne, CI) : `EMBEDDING_BACKEND=hash RERANKER_BACKEND=none`.
La recherche fonctionne, mais sans recherche translingue ni reranking.

## Pile complète en conteneurs

```bash
docker compose -f docker-compose.prod.yml up --build -d
docker compose -f docker-compose.prod.yml run --rm ingest     # remplit Qdrant
```

Kubernetes (option) : manifestes dans [`k8s/`](k8s/) (Deployment, Service, Ingress, HPA).

## Le corpus

| | |
| --- | --- |
| Fichiers sources | 33 PDF de la BCT dans `data/raw/` + 2 documents internes fictifs (`data/raw/synthetic/`) |
| Textes indexés | 108, dont 74 extraits du recueil « Réglementation bancaire » (lois 2016-35 et 2016-48, décrets, circulaires) ; 10 textes du recueil déjà fournis en fichier séparé sont ignorés |
| Chunks | 2 650 (FR 2 624, AR 26), comptés avec le tokenizer de bge-m3 |
| Manifeste | [`data/manifest.csv`](data/manifest.csv) : une ligne par fichier, avec empreinte SHA-256 |
| Volumétrie | [`docs/fiche_volumetrie.md`](docs/fiche_volumetrie.md), régénérée à chaque ingestion |

Ajouter un document : déposer le PDF dans `data/raw/`, lancer `python scripts/build_manifest.py`,
relire la ligne ajoutée (titre, date, URL), puis `python scripts/ingest.py`.

## Évaluation

40 questions dans [`data/benchmark_golden.json`](data/benchmark_golden.json) (FR→FR, AR→AR, FR→AR,
AR→FR, dont des cas pièges : numéro d'article, paraphrase, réponse seulement en arabe).
`python scripts/evaluate.py` mesure Recall@5/10, MRR@10, NDCG@10, Hit@1 et les latences pour les
quatre modes (BM25 seul, dense seul, hybride, hybride + reranker) et écrit
[`docs/fiche_evaluation_ia.md`](docs/fiche_evaluation_ia.md).

## API

| Route | Rôle |
| --- | --- |
| `POST /api/v1/search` | Top-k en JSON |
| `POST /api/v1/search/stream` | Même recherche en SSE : `status` → `sources` → `done` (ou `error`) |
| `GET /api/v1/chunks/{chunk_id}` | Texte complet d'un passage (SourceDrawer) |
| `GET /api/v1/history?session_id=` | Journal des recherches (PostgreSQL) |
| `GET /health` | État de Qdrant, de PostgreSQL et des modèles |

```bash
curl -N -X POST http://localhost:8000/api/v1/search/stream \
  -H "Content-Type: application/json" \
  -d '{"query": "ما هو تعريف المرابحة؟", "top_k": 5}'
```

## Qualité

```bash
ruff check . && ruff format --check . && mypy app
pytest                                     # tests unitaires (≈ 3 s), couverture ≥ 80 %
pytest -m slow                             # vérification des métriques contre ranx
pytest -m integration                      # sur le vrai corpus (OCR : ≈ 1 min)
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

La CI GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) lance tout cela, plus
une recherche de secrets avec gitleaks. Ne jamais commiter `.env` (−3 points par secret).

## Pourquoi Qdrant

- Filtres sur le payload (langue, statut, niveau d'accès, type de texte) appliqués **pendant** la
  recherche HNSW, avec index de payload : pas de post-filtrage qui viderait le top-k.
- Identifiants de points stables (UUID v5) et `upsert` : ré-ingérer ne crée pas de doublons.
- Une seule image Docker, un tableau de bord intégré, un client Python asynchrone et un mode en
  mémoire pour les tests.
- Alternatives écartées : pgvector (filtres et réglages HNSW plus limités, mélange avec le journal
  d'audit), Chroma (moins adapté au filtrage et à la production), FAISS (bibliothèque sans
  serveur, filtres et persistance à construire soi-même).

## Arborescence

```
app/
  ingestion/   extraction, OCR, nettoyage, découpage, manifeste, indexation (A)
  services/    embeddings, BM25, références, retriever, reranker, évaluation (B)
  api/ core/ models/ schemas/   routes FastAPI, configuration, tables, DTO (C)
data/          raw/ (PDF), manifest.csv, benchmark_golden.json ; interim/ et processed/ générés
scripts/       ingest, build_manifest, search_test, evaluate, golden_draft
tests/         unit/ (rapides), integration/ (vrai corpus)
frontend/      Next.js + TypeScript + Tailwind (D)
k8s/  docs/  Dockerfile  docker-compose.yml  docker-compose.prod.yml
```
