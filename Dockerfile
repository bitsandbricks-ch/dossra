# Dossra server image: API, web UI, job workers, scheduler and search index in one container.
# The database runs in a second container (see docker-compose.yml).
#
# Build:  docker build -t ghcr.io/bitsandbricks-ch/dossra:latest .

# --- Stage 0: uv binary (declared as FROM so Dependabot can track updates) -----------------------------------------
FROM ghcr.io/astral-sh/uv:0.11 AS uv

# --- Stage 1: build the web UI (web/ -> web/dist) ---------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /src
COPY . .
# Until the web app is on main, web/ may be missing: then the image ships the API only.
RUN if [ -f web/package.json ]; then \
        cd web && npm ci --no-audit --no-fund && npm run build; \
    else \
        echo "web/package.json not found, skipping web build" && mkdir -p web/dist; \
    fi

# --- Stage 2: the server -----------------------------------------------------------------------------------------
FROM python:3.13-slim

# OCR tools: Tesseract with German, French, Italian and English, Ghostscript and helpers for OCRmyPDF.
# libmagic1: file type from the content, as the Linux "file" command does (extract/filetype.py).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-osd tesseract-ocr-deu tesseract-ocr-fra tesseract-ocr-ita tesseract-ocr-eng \
        ghostscript unpaper pngquant tini libmagic1 \
    && rm -rf /var/lib/apt/lists/*

# Video metadata: ffprobe (part of the ffmpeg package) reads duration, resolution, codecs, date and GPS.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# File preview: LibreOffice (no GUI) turns Word, Excel and PowerPoint files into a PDF for the in-app viewer.
# Carlito and Caladea have the same metrics as Calibri and Cambria, so Word layouts keep their page breaks.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
        fonts-crosextra-carlito fonts-crosextra-caladea fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    DOSSRA_DATA_DIR=/var/lib/dossra \
    DOSSRA_WEB_DIR=/app/web

WORKDIR /app
# Dependencies first, so code changes do not reinstall them.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev --no-editable

COPY --from=web /src/web/dist /app/web

# Run as an unprivileged user. Index, OCR cache and the secret key live in the data volume.
RUN useradd --system --uid 1000 --home-dir /var/lib/dossra dossra \
    && mkdir -p /var/lib/dossra \
    && chown dossra:dossra /var/lib/dossra
USER dossra
VOLUME ["/var/lib/dossra"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"

# bootstrap is idempotent: tables, schedules, first admin and the norm register. Then start the server.
ENTRYPOINT ["tini", "--"]
CMD ["sh", "-c", "dossra bootstrap && exec dossra serve --host 0.0.0.0 --port 8000"]
