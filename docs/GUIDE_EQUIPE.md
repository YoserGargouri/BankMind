# BankMind : guide de l'équipe

Ce guide explique ce que fait le projet, comment le lancer et qui s'occupe de quoi.
Sources : le code du dépôt et le « Plan de projet et répartition de l'équipe (4 personnes) ».

## 1. Le projet en bref

BankMind est un **moteur de recherche** sur la réglementation bancaire tunisienne. On pose une
question en français ou en arabe, il renvoie les 5 passages les plus pertinents avec leur source
(texte, article, page, date). Il n'y a **ni LLM ni génération de réponse**.

Objectif : **Recall@5 ≥ 80 % après reranking**, mesuré aussi par sous-ensemble (FR→FR, AR→AR,
FR→AR, AR→FR).

## 2. Comment ça marche

### 2.1 Ingestion (une fois par lot de documents)

```
data/manifest.csv → extraction (PyMuPDF, OCR pour l'arabe) → nettoyage → découpage par article
                  → data/processed/chunks.jsonl → bge-m3 → Qdrant
```

- Le manifeste liste les 35 fichiers ; le recueil BCT est redécoupé en 74 textes (108 textes au total).
- Un chunk = un article. Au-delà de 512 tokens, il est coupé avec 64 tokens de recouvrement.
- `chunk_id` est stable (UUID v5) : relancer l'ingestion ne crée pas de doublons.
- Le corpus donne **2 650 chunks** avec le tokenizer de bge-m3. Sans lui, `ingest.py` estime
  3 caractères par token et produit 2 999 chunks (plus petits, même texte). Vérifié : mêmes 108
  textes, et aucun mot du texte nettoyé n'est perdu dans les deux cas.
- Sur les 680 pages du recueil, ne sont pas reprises : les pages 1 à 9 et les copies de 10
  circulaires fournies en fichier séparé. La page 578 (formulaire vierge, image) n'a pas de texte.
- `data/interim/` garde le texte extrait : Tesseract n'est utile que si un PDF arabe change.

### 2.2 Recherche (à chaque question)

```
question → détection FR/AR
         ├─ dense : bge-m3 → Qdrant (toutes langues, top 20)
         ├─ BM25  : index de la langue de la question (top 20)
         └─ référence exacte (« article 2 de la loi 2016-48 », poids 3)
         → fusion RRF (k = 60) → reranker bge-reranker-v2-m3 → top 5
         → API FastAPI (SSE) → interface Next.js, journal d'audit en base
```

Par défaut, seuls les textes `en_vigueur` et `public` sont cherchés. L'index BM25 est reconstruit
en mémoire à partir de `chunks.jsonl` au démarrage de l'API.

### 2.3 Contrats entre modules

Toute modification d'un contrat passe par une Pull Request relue par les deux personnes concernées.

| Contrat | De → vers | Fichier |
| --- | --- | --- |
| Chunk (payload Qdrant) | A → B | `app/ingestion/models.py` (`ChunkRecord`) |
| `search(query, top_k, filters)` → `SearchResult` | B → C | `app/services/retriever.py`, `app/schemas/search.py` |
| Requête et événements SSE | C ↔ D | `app/api/routes/search.py`, `frontend/lib/types.ts` |
| Golden set | tous → B | `data/benchmark_golden.json` |

Événements SSE : `status` → `sources` → `done`, ou `error`.

| Route | Rôle |
| --- | --- |
| `POST /api/v1/search` | résultats en JSON |
| `POST /api/v1/search/stream` | la même recherche en SSE |
| `GET /api/v1/chunks/{chunk_id}` | texte complet d'un passage |
| `GET /api/v1/history` | historique des recherches |
| `GET /health` | état de Qdrant, de la base et des modèles |

## 3. Lancer le projet

Il faut **Python 3.11 ou plus** et Node 22 ou plus. Avec Docker, suivre le [README](../README.md).

### Démo en une commande (Windows, projet déjà installé et indexé)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_demo.ps1
```

Elle démarre Qdrant, l'API et l'interface dans des fenêtres réduites, puis ouvre
http://localhost:3000.

**Moteur** : sans GPU, le reranker prend environ 43 s par recherche (p50 mesuré sur 8 cœurs logiques).
Pour la démo, `frontend/.env.local` contient `NEXT_PUBLIC_DEFAULT_MODE=hybrid` (environ 1 s).

| Question testée (mode Hybride) | Premier résultat | Montre |
| --- | --- | --- |
| Que doivent faire les banques dont le ratio crédits sur dépôts dépasse 120 % ? | Circulaire 2018-10, article 2 | question en français |
| Une banque doit-elle délivrer un accusé de réception pour chaque réclamation d'un client ? | Circulaire 2022-08, article 8 | question précise |
| article 2 de la loi 2016-48 | Loi 2016-48, article 2 | référence exacte |
| تأجيل أقساط القروض للأفراد | منشور عدد 7 لسنة 2020، الفصل 2 | arabe vers arabe, droite à gauche |
| ما هو تعريف المرابحة؟ | Loi 2016-48, article 12 | question arabe, texte français |

Le bouton Stop n'est visible que pendant une recherche : choisir « Hybride + reranker » pour le
montrer. Le serveur termine quand même le reranking en cours.

### Sans Docker (Windows, PowerShell)

1. Télécharger `qdrant-x86_64-pc-windows-msvc.zip` (version 1.14.0) sur la page des releases de
   `qdrant/qdrant`, puis le décompresser hors du dépôt.
2. Lancer `.\qdrant.exe` depuis son dossier (tableau de bord : http://localhost:6333/dashboard).
3. À la racine du dépôt :

```powershell
copy .env.example .env
# dans .env : DATABASE_URL=sqlite+aiosqlite:///./bankmind.db   (évite d'installer PostgreSQL)
python -m venv .venv            # avec Python 3.11+
.venv\Scripts\Activate.ps1
pip install -e ".[dev,ml]"
$env:PYTHONUTF8 = "1"           # affichage de l'arabe dans la console
python scripts\ingest.py        # télécharge bge-m3, puis remplit Qdrant
uvicorn app.main:app            # http://localhost:8000/docs
```

4. Dans un second terminal :

```powershell
cd frontend
copy .env.local.example .env.local
npm ci
npm run dev                     # http://localhost:3000
```

`HF_HOME` écrit dans `.env` n'est pas pris en compte en local : les modèles vont dans
`%USERPROFILE%\.cache\huggingface`.

### Vérifications avant chaque Pull Request

```powershell
ruff check . ; ruff format --check . ; mypy app
pytest --cov=app
cd frontend ; npm run lint ; npm run typecheck ; npm test ; npm run build
```

## 4. Résultats mesurés (26 décembre 2026)

**Les 40 questions sont un brouillon que personne n'a validé** : ces chiffres sont provisoires.
Mesures sur ce poste (CPU, sans GPU), 2 650 chunks, `bge-m3` et `bge-reranker-v2-m3`, sans filtre
de statut ni de niveau d'accès.

| Mode | Recall@5 | MRR@10 | NDCG@10 | Latence p50 / p95 |
| --- | --- | --- | --- | --- |
| BM25 | 0,625 | 0,532 | 0,563 | 4 / 7 ms |
| Dense | 0,838 | 0,755 | 0,783 | 455 / 497 ms |
| Hybride | 0,838 | 0,783 | 0,785 | 446 / 476 ms |
| Hybride + reranker | 0,800 | 0,757 | 0,770 | 42,7 / 46,3 s |

| Recall@5 / MRR@10 / NDCG@10 | FR→FR (20) | AR→AR (9) | AR→FR (7) | FR→AR (4) |
| --- | --- | --- | --- | --- |
| BM25 | 0,80 / 0,71 / 0,76 | 1,00 / 0,78 / 0,82 | 0 / 0 / 0 | 0 / 0 / 0 |
| Dense | 0,95 / 0,78 / 0,81 | 1,00 / 0,92 / 0,94 | 0,79 / 0,86 / 0,83 | 0 / 0,09 / 0,23 |
| Hybride | 0,95 / 0,84 / 0,86 | 1,00 / 1,00 / 1,00 | 0,79 / 0,79 / 0,75 | 0 / 0 / 0 |
| Hybride + reranker | 0,93 / 0,84 / 0,86 | 1,00 / 1,00 / 1,00 | 0,64 / 0,62 / 0,62 | 0 / 0,03 / 0,07 |

- **Objectif Recall@5 ≥ 0,80 après reranking** : atteint tout juste (0,800), sur un brouillon.
- **Latence cible < 3,5 s** : non atteinte avec le reranker (42 s, presque tout dans le reranking).
  Le mode hybride la respecte et fait ici au moins aussi bien.

### Principaux échecs (Hybride + reranker, 9 questions sur 40 sous 100 % de Recall@5)

| Questions | Constat |
| --- | --- |
| x001 à x004 (FR→AR) | Les 4 échouent dans tous les modes. Les circulaires 2020-06 et 2020-07 n'existent qu'en arabe ; des passages français passent devant, surtout les annexes de la circulaire 2005-10, qui occupent parfois les 5 places. |
| y006 (AR→FR) | Accusé de réception d'une réclamation : introuvable en arabe, alors que la version française de la question de démo fonctionne. |
| q014, y007 | Le bon article est trouvé en hybride puis écarté par le reranker. |
| y002, q015 | Retrouvés à moitié : un des deux textes attendus (y002), une partie des passages de l’article (q015). |

### Test de la troncature du reranker (rappel et MRR au niveau article)

| Réglage | Recall@5 | MRR@10 | Latence p50 / p95 | Paires tronquées |
| --- | --- | --- | --- | --- |
| Actuel (chunks 512, `max_length` 512) | 0,8125 | 0,7586 | 42,3 / 45,6 s | 72 / 800 |
| `max_length` 1024 | 0,8125 | 0,7586 | 43,0 / 52,2 s | 0 / 800 |
| Chunks de 448 tokens (2 814 chunks) | 0,8125 | 0,7711 | 38,2 / 43,4 s | 9 / 800 |

**Décision : aucun changement.** Supprimer la troncature ne change aucune question. Les chunks de
448 n'améliorent le rang que d'une question (q012), ce qui est dans le bruit, et demandent une
réindexation. Les latences varient d'un essai à l'autre selon la charge du poste.

Pour relancer l'évaluation (Qdrant démarré, environ 30 minutes à cause du reranker) :

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"
python scripts\golden_draft.py --resolve   # recalcule les chunk_id du golden set
python scripts\evaluate.py                 # écrit data\eval\results.json et docs\fiche_evaluation_ia.md
```

## 5. Répartition entre les 4 développeurs

Le dépôt contient déjà une première version des quatre modules. Chacun doit donc **comprendre,
vérifier, compléter et défendre** son module, avec ses tests, ses 2 à 3 pages de rapport et sa
minute de flash-audit.

| | A : données | B : moteur et évaluation | C : API et qualité | D : interface et déploiement |
| --- | --- | --- | --- | --- |
| Nom | | | | |
| Relit | B | C | D | A |
| Mène le flash-audit | S2 | S3 | S4 et S6 | S5 |

En S7, toute l'équipe présente.

### A : données et ingestion

**Fichiers** : `app/ingestion/`, `scripts/ingest.py`, `scripts/build_manifest.py`, `data/raw/`,
`data/manifest.csv`, `docker-compose.yml`, `tests/unit/test_{chunk,normalize,ingestion_misc,extract_pipeline}.py`,
`tests/integration/`.

**À faire**

- [ ] Ajouter des textes arabes : 3 aujourd'hui (2 circulaires et la politique fictive), 10 visés.
- [ ] Compléter les URL sources du manifeste (4 lignes sur 35 en ont une).
- [ ] Contrôler l'OCR arabe (mots collés, lignes inversées).
- [ ] Vérifier que les passages attendus du golden set répondent bien aux questions.
- [ ] Comparer les 10 circulaires ignorées du recueil avec leur fichier séparé (recouvrement
      mesuré : 83 à 99 %) : la version du recueil peut contenir des modifications plus récentes.
- [ ] Découpage du recueil : les pages de la circulaire 2020-01 sont rattachées à la 2017-06
      (sans effet ici, les deux étant ignorées).

### B : moteur de recherche et évaluation

**Fichiers** : `app/services/` (sauf `audit.py`), `scripts/evaluate.py`, `scripts/search_test.py`,
`scripts/golden_draft.py`, `tests/unit/test_{search_engine,evaluation_core}.py`.

**À faire**

- [ ] Corriger FR→AR (0 sur 4) : par exemple limiter le nombre de passages d'un même article dans
      le top 5, puis traiter les annexes de la circulaire 2005-10.
- [ ] Porter le golden set de 40 à 60 questions, puis relancer l'évaluation.
- [ ] Ramener la latence sous 3,5 s : mode hybride par défaut, GPU, ou reranker sur moins de
      candidats (à mesurer).
- [ ] Préparer les trois cas pièges : numéro d'article, paraphrase, question translingue.

### C : API et qualité

**Fichiers** : `app/main.py`, `app/api/`, `app/core/`, `app/schemas/`, `app/models/`,
`app/services/audit.py`, `tests/conftest.py`, `tests/unit/test_api.py`, `.github/workflows/ci.yml`,
`pyproject.toml`.

**À faire**

- [ ] Remplacer la clé partagée `INTERNAL_API_KEY` par une vraie authentification par rôle.
- [ ] Créer le dépôt GitHub, protéger `main`, obtenir une CI verte.
- [ ] Vérifier `curl -N` et l'écriture dans PostgreSQL sur la pile Docker.
- [ ] Surveiller la durée des tests (cible < 3 s).

### D : interface, déploiement et coordination

**Fichiers** : `frontend/`, `Dockerfile`, `frontend/Dockerfile`, `docker-compose.prod.yml`, `k8s/`,
`docs/`, `README.md`.

**À faire**

- [ ] Tester le bouton Stop, le sens droite-à-gauche et le drawer en FR et en AR.
- [ ] Ajouter les captures FR/AR au README.
- [ ] Lancer la pile de production : tous les services doivent être `healthy`.
- [ ] Tableau GitHub Projects, slides, assemblage du rapport.

### Tâche commune : le golden set

Les 40 questions actuelles sont un brouillon (`author: "brouillon"`, `validated_by` vide). Proposition :
chacun en relit 10 et en écrit 5, soit 15 par personne et 60 au total, dont au moins 5 en arabe et
3 translingues par personne.

### Ce qui marche et comment le montrer

| | Vérifié sur ce poste | Démonstration |
| --- | --- | --- |
| A | ingestion de 35 fichiers → 2 650 points (90 min sur CPU) ; aucun mot perdu au découpage | tableau de bord Qdrant http://localhost:6333/dashboard, `docs/fiche_volumetrie.md` |
| B | recherche FR, AR, AR→FR, référence d'article ; évaluation des 4 modes (section 4) | `python scripts\search_test.py "article 2 de la loi 2016-48" --mode hybrid` |
| C | 120 tests, 1 ignoré, couverture 97 % ; ruff et mypy sans erreur ; SSE `status → sources → done` ; documents internes masqués sans clé ; historique par session | http://localhost:8000/docs, `pytest --cov=app` |
| D | recherche, résultats RTL, drawer, Stop (corrigé) ; build, lint et 8 tests | http://localhost:3000 |

Non testé ici : Docker, PostgreSQL (l'audit utilise SQLite), Kubernetes, la CI GitHub.

**Accès aux documents internes** : définir `INTERNAL_API_KEY` dans `.env`, puis envoyer l'en-tête
`X-API-Key`. L'interface web ne porte pas de clé : elle ne montre que les documents publics.
`GET /api/v1/history` exige `session_id`.

## 6. Travailler à quatre

- Le dossier n'est pas encore un dépôt Git : l'initialiser et le pousser sur GitHub en premier.
- Branches `feat/<module>-<sujet>` à partir de `main` ; pas de branche `develop`.
- Une Pull Request = une tâche, moins de 400 lignes, au moins un relecteur d'un autre module.
- Commits : `feat:`, `fix:`, `test:`, `docs:`, `chore:`.
- Ne jamais commiter `.env` (−3 points par secret).
- Toute affirmation de progrès cite un chiffre du golden set.

## 7. À confirmer avec l'enseignant

- Le flux SSE sans tokens (`status`, `sources`, `done`) est-il accepté ?
- Recall@k, MRR et NDCG remplacent-ils Ragas ?
- Frontend, tests, CI et Docker sont-ils notés comme prévu (S5 à S7) ?
- `bge-reranker-v2-m3` peut-il remplacer le `bge-reranker-base` du modèle de départ ?
