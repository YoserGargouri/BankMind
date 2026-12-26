# Installation sous Windows

## 1. Outils

| Outil | Installation |
| --- | --- |
| Python 3.11 ou 3.12 | python.org, cocher « Add python.exe to PATH » |
| Docker Desktop | docker.com ; activer WSL 2 |
| Node.js 22 LTS | nodejs.org |
| Tesseract (seulement pour ré-extraire les PDF arabes) | installeur « UB Mannheim » (github.com/UB-Mannheim/tesseract/wiki), cocher les langues **Arabic** et **French** |

Pour Tesseract, ajouter `C:\Program Files\Tesseract-OCR` au `PATH`, puis :

```powershell
setx TESSDATA_PREFIX "C:\Program Files\Tesseract-OCR\tessdata"
tesseract --list-langs    # doit afficher ara et fra
```

Le cache d'extraction `data/interim/` évite de relancer l'OCR : ce n'est nécessaire que si un PDF
arabe change ou si l'on ajoute de nouveaux PDF arabes.

## 2. Projet (PowerShell, à la racine du dépôt)

```powershell
copy .env.example .env          # puis changer POSTGRES_PASSWORD dans .env
docker compose up -d
docker compose ps               # qdrant et postgres « healthy »

python -m venv .venv
.venv\Scripts\Activate.ps1      # si bloqué : Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -e ".[dev,ml]"

python scripts\ingest.py --dry-run    # contrôle : chunks.jsonl + docs\fiche_volumetrie.md
python scripts\ingest.py              # encodage bge-m3 + Qdrant (téléchargement ≈ 4,5 Go la 1re fois)
python scripts\search_test.py "Quel est le ratio de liquidité minimum ?"
uvicorn app.main:app --reload
```

Puis l'interface :

```powershell
cd frontend
copy .env.local.example .env.local
npm install
npm run dev                     # http://localhost:3000
```

## 3. Problèmes fréquents

| Symptôme | Cause et solution |
| --- | --- |
| `Tesseract n'est pas installé` | `tesseract` absent du PATH ; ou utiliser le cache `data/interim/` fourni |
| `la collection … a des vecteurs de taille …` | modèle changé depuis la dernière ingestion : `python scripts\ingest.py --recreate` |
| `/health` renvoie `degraded` | Qdrant ou PostgreSQL arrêté (`docker compose ps`) ou collection vide (lancer l'ingestion) |
| Mémoire insuffisante | bge-m3 + reranker ≈ 4 à 5 Go de RAM ; fermer d'autres applications, ou `RERANKER_BACKEND=none` |
| Le dossier OneDrive synchronise `.venv` et `node_modules` | exclure ces dossiers de la synchronisation, ou cloner le dépôt hors de OneDrive |
