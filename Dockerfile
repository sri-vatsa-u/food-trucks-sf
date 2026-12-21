# Stage 1: build the front-end. Only the static output is carried into the final image.
FROM node:22-alpine AS web

WORKDIR /web

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web/ ./
RUN npm run build


# Stage 2: the Python API, which also serves the built front-end at /.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install .

COPY config/ ./config/
COPY --from=web /web/dist ./web/dist

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

# Shell form so ${PORT} (set by the hosting platform) is expanded at runtime.
# One worker: the catalog and readiness state live in process memory.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
