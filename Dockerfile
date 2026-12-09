# NEXUS API — deploys the whole repo so services/ai-engine stays importable
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY . .

# Install the API package (deps included). The app package is imported from
# the source tree at runtime (cwd = apps/api) so repo-relative paths in
# services/ resolve correctly.
RUN pip install ./apps/api

WORKDIR /app/apps/api
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
