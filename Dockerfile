# API BankMind : image multi-stage, utilisateur non-root.
# Les poids des modèles (≈ 4,5 Go) ne sont PAS dans l'image : ils sont téléchargés au premier
# démarrage dans le volume monté sur /models (HF_HOME).

# ---------- builder : dépendances dans un venv ----------
FROM python:3.11-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
ENV PATH=/venv/bin:$PATH
WORKDIR /build
# torch en version CPU : évite ≈ 2 Go de bibliothèques CUDA inutiles
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install ".[ml]"

# ---------- runtime ----------
FROM python:3.11-slim AS runtime
# OCR des PDF arabes, nécessaire seulement pour l'ingestion (docker compose run ingest)
ARG INSTALL_OCR=true
RUN if [ "$INSTALL_OCR" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-ara tesseract-ocr-fra \
      && rm -rf /var/lib/apt/lists/*; \
    fi \
    && useradd --create-home --uid 10001 bankmind \
    && mkdir -p /models /app/data && chown -R bankmind /models /app
COPY --from=builder /venv /venv
ENV PATH=/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/models \
    CHUNKS_PATH=/app/data/processed/chunks.jsonl
WORKDIR /app
COPY --chown=bankmind app ./app
COPY --chown=bankmind scripts ./scripts
COPY --chown=bankmind pyproject.toml ./
USER bankmind
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=600s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
