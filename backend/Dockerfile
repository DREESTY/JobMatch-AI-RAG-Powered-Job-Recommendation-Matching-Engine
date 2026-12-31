FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=60 \
    PIP_RETRIES=10 \
    PIP_RESUME_RETRIES=20 \
    HF_HOME=/opt/models \
    STORAGE_DIR=/data

WORKDIR /app

COPY requirements.txt requirements-hosted.txt ./
# The CPU build of torch is several times smaller than the default CUDA build. The cache
# mount keeps downloads between builds without adding them to the image, and a current
# pip resumes interrupted downloads.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade "pip>=25.3" \
    && pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# Bake the model into the image, so that containers start without network access.
ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"

COPY alembic ./alembic
COPY data ./data
COPY app ./app

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data \
    && chown -R app:app /data /opt/models
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=180s --retries=5 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/api/health\", timeout=4)"]

# One worker: the vector index lives in process memory. Render and Railway set PORT.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
