# Architecture et choix techniques

## Deux chemins

**Ingestion** (`scripts/ingest.py`, une fois par lot de documents) :

1. `data/manifest.csv` liste chaque fichier : identifiant, titre, langue, date, statut, niveau
   d'accès, mode d'extraction, empreinte SHA-256.
2. **Extraction** (`app/ingestion/extract.py`) page par page avec PyMuPDF. Les tableaux sont
   réécrits en lignes `a | b | c`. Résultat mis en cache dans `data/interim/<doc_id>.pages.jsonl`.
3. **PDF arabes** : leur couche texte est inutilisable (polices mal encodées : « وعلى منشور »
   devient « وعلىى شنرىور », « 2016 » devient « 6112 »). Ils sont lus par OCR Tesseract `ara+fra`
   à 300 dpi, puis réparés par `fix_arabic_ocr` : lignes rendues à l'envers, lettres isolées,
   chiffres collés aux mots.
4. **Recueil BCT** (680 pages) : découpé en 74 textes d'après les intitulés en tête de page
   (`app/ingestion/compendium.py`). Les textes déjà fournis en fichier séparé sont ignorés ; ceux
   marqués « ABROGEE » reçoivent `status = abroge`.
5. **Nettoyage** (`clean.py`) : en-têtes et pieds répétés, numéros de page, lignes recollées en
   paragraphes, césures françaises.
6. **Découpage par article** (`chunk.py`) : « Article … » en français, « الفصل … » en arabe
   (chiffres ou ordinaux). Un titre n'est accepté que si son numéro ne recule pas (les renvois
   « article 5 de la loi » ne coupent pas le texte) ; les articles cités par un texte modificatif
   (« Article 10 bis (nouveau) ») restent dans l'article qui les cite. Le préambule (« Vu… ») et
   les annexes forment leurs propres chunks. Un article de plus de 512 tokens est coupé par
   paragraphes avec 64 tokens de recouvrement, avec un `parent_id` commun.
7. **Identifiant stable** : `chunk_id = uuid5(doc_id # article # partie)`. Ré-ingérer fait un
   `upsert` et supprime les anciens points du même document qui n'existent plus.
8. **Encodage** de `en-tête + contenu` (« Circulaire BCT n° 2014-14 — Article 1 — Ratio de
   liquidité \n … ») avec bge-m3, puis upsert dans Qdrant par lots de 64. Les index de payload sont
   créés avant l'upload.

**Recherche** (`app/services/retriever.py`, à chaque question) :

| Étape | Détail |
| --- | --- |
| Langue | plus de 50 % de lettres arabes → `ar` |
| Dense | bge-m3 normalisé, Qdrant cosinus, HNSW m = 16, filtres de payload, top 20, toutes langues |
| BM25 | `rank_bm25`, un index par langue ; FR : mots vides + Snowball ; AR : normalisation + racinisation légère ; top 20 |
| Référence exacte | « article 2 de la loi 2016-48 », « الفصل 3 من المنشور عدد 7 لسنة 2020 » : l'article visé forme une 3ᵉ liste |
| Fusion | RRF, score = Σ wᵢ / (60 + rang) ; poids 1, 1 et 3 pour la référence exacte |
| Reranking | bge-reranker-v2-m3 sur les 20 candidats → 5 ; score passé par une sigmoïde (0–1) |
| Filtres | `status = en_vigueur` et `access_level = public` par défaut ; langue, type, document en option |

Les calculs de modèles tournent dans `asyncio.to_thread` : la boucle d'événements n'est jamais
bloquée. `candidates()` et `rerank()` sont séparés pour que la route SSE annonce chaque étape.

## Normalisation de l'arabe

Appliquée au texte indexé par BM25 **et** aux questions (`search_normalize`) ; le texte affiché
reste l'original.

| Règle | Exemple |
| --- | --- |
| NFKC (formes de présentation) | ﻻ → لا |
| Diacritiques U+064B–U+065F, alef suscrit, tatweel | الْبُنُوكُ → البنوك, المـــالية → المالية |
| أ إ آ ٱ → ا | إدارة → ادارة |
| ى → ي, ة → ه | مستوى → مستوي, الإدارة → الاداره |
| Chiffres arabo-indiens et persans → 0–9 | ٢٠١٦ → 2016 |

## Choix et alternatives

| Choix | Pourquoi | Écarté |
| --- | --- | --- |
| bge-m3 | multilingue FR/AR, translingue, 8 192 tokens | e5-large (moins bon en arabe), modèles anglais |
| bge-reranker-v2-m3 | couvre l'arabe | bge-reranker-base du template (anglais/chinois) |
| Découpage par article | unité citée par les juristes, réponse complète | taille fixe (coupe les articles) |
| BM25 par langue | stemming adapté à chaque langue | un seul index mélangé |
| Qdrant | filtres pendant HNSW, upsert idempotent, mode mémoire pour les tests | pgvector, Chroma, FAISS |
| OCR pour l'arabe | seule lecture fiable de ces PDF | pdfplumber (même couche texte cassée) |

## Limites connues

- Corpus arabe réduit : 2 circulaires BCT + la politique interne fictive. Ajouter la version arabe
  de la loi 2016-48 (site du CMF) et d'autres circulaires arabes améliorerait les tests AR.
- OCR arabe : quelques mots restent collés et quelques lignes courtes restent inversées.
- Le recueil date de sa dernière mise à jour : un texte modifié depuis peut y figurer dans une
  version ancienne (le statut vient seulement de la mention « ABROGEE »).
- Les URL sources de la plupart des circulaires sont à compléter dans le manifeste.
