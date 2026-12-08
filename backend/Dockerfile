# Prepared for the deferred container phase. Build and execution are untested.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 refyn && useradd --uid 10001 --gid refyn --create-home refyn
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY alembic.ini .
COPY benchmarks/results/raw.json benchmarks/results/raw.json
COPY benchmarks/results/multilanguage-static.json benchmarks/results/multilanguage-static.json
RUN mkdir -p /workspace && chown refyn:refyn /workspace
USER refyn
CMD ["python", "-m", "uvicorn", "backend.refyn.api:create_app", "--factory", "--host", "0.0.0.0"]
