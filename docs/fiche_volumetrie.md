# Fiche de volumétrie du corpus

Générée par `scripts/ingest.py` le 2026-12-25.

## Vue d'ensemble

| Mesure | Valeur |
| --- | --- |
| Fichiers sources (manifeste) | 35 |
| Textes indexés (après découpage du recueil) | 108 |
| Textes en français / en arabe | 105 / 3 |
| Pages traitées | 953 (dont 14 lues par OCR) |
| Tableaux détectés | 186 |
| Chunks | 2650 (FR 2624, AR 26) |
| Tokens par chunk (moyenne / médiane / max) | 250 / 202 / 575 |
| Textes abrogés | 2 |
| Durée de l'extraction et du découpage | 40 s |

## Par catégorie

| Catégorie | Textes |
| --- | --- |
| circulaire | 71 |
| decret | 12 |
| loi | 9 |
| note | 6 |
| arrete | 6 |
| decision | 2 |
| politique_interne | 2 |

## Par fichier source

| Fichier (doc_id) | Langue | Textes | Pages | Chunks |
| --- | --- | --- | --- | --- |
| `bct-circ-2006-19-fr` | fr | 1 | 27 | 64 |
| `bct-circ-2014-14-fr` | fr | 1 | 14 | 28 |
| `bct-circ-2016-06-fr` | fr | 1 | 10 | 17 |
| `bct-circ-2017-02-fr` | fr | 1 | 72 | 139 |
| `bct-circ-2017-06-fr` | fr | 1 | 16 | 32 |
| `bct-circ-2018-06-fr` | fr | 1 | 41 | 88 |
| `bct-circ-2018-10-fr` | fr | 1 | 5 | 9 |
| `bct-circ-2018-12-fr` | fr | 1 | 9 | 23 |
| `bct-circ-2019-08-fr` | fr | 1 | 6 | 21 |
| `bct-circ-2019-09-fr` | fr | 1 | 7 | 13 |
| `bct-circ-2019-12-fr` | fr | 1 | 4 | 6 |
| `bct-circ-2020-01-fr` | fr | 1 | 3 | 8 |
| `bct-circ-2020-06-ar` | ar | 1 | 7 | 7 |
| `bct-circ-2020-07-ar` | ar | 1 | 5 | 8 |
| `bct-circ-2020-10-fr` | fr | 1 | 2 | 3 |
| `bct-circ-2020-11-fr` | fr | 1 | 18 | 50 |
| `bct-circ-2021-01-fr` | fr | 1 | 6 | 10 |
| `bct-circ-2021-05-fr` | fr | 1 | 37 | 84 |
| `bct-circ-2022-01-fr` | fr | 1 | 11 | 25 |
| `bct-circ-2022-08-fr` | fr | 1 | 8 | 18 |
| `bct-circ-2023-02-fr` | fr | 1 | 6 | 8 |
| `bct-circ-2024-03-fr` | fr | 1 | 2 | 3 |
| `bct-circ-2024-14-fr` | fr | 1 | 33 | 44 |
| `bct-circ-2025-01-fr` | fr | 1 | 7 | 13 |
| `bct-circ-2025-12-fr` | fr | 1 | 4 | 10 |
| `bct-circ-2025-13-fr` | fr | 1 | 3 | 4 |
| `bct-circ-2025-17-fr` | fr | 1 | 8 | 15 |
| `bct-circ-2026-02-fr` | fr | 1 | 14 | 27 |
| `bct-circ-2026-03-fr` | fr | 1 | 2 | 6 |
| `bct-circ-2026-05-fr` | fr | 1 | 2 | 3 |
| `bct-circ-2026-07-fr` | fr | 1 | 2 | 3 |
| `bct-circ-2026-10-fr` | fr | 1 | 46 | 70 |
| `bct-recueil` | fr | 74 | 514 | 1769 |
| `synth-politique-credit-ar` | ar | 1 | 1 | 11 |
| `synth-politique-credit-fr` | fr | 1 | 1 | 11 |

## Limites connues

- Les PDF arabes de la BCT ont une couche texte inutilisable (polices mal encodées) : ils sont lus par OCR Tesseract `ara+fra`, puis réparés (lignes inversées, lettres séparées). Quelques mots restent collés.
- Le recueil « Réglementation bancaire » est découpé en textes d'après les intitulés en tête de page ; les textes déjà fournis en fichier séparé ne sont pas repris.
- Le nombre de tokens est mesuré avec le tokenizer de bge-m3 quand il est installé, sinon estimé (≈ 3 caractères par token).
