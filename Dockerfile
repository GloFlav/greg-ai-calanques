# Dockerfile multi-stage pour Greg AI prototype.
# Build : docker build -t greg-ai .
# Run   : docker run -p 8765:8765 --env-file .env greg-ai

FROM python:3.13-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --user -r requirements.txt


FROM python:3.13-slim AS runtime

RUN groupadd --system --gid 10001 greg \
    && useradd --system --uid 10001 --gid greg --no-create-home greg

RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo \
    libpng16-16 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder --chown=greg:greg /root/.local /home/greg/.local
ENV PATH=/home/greg/.local/bin:$PATH \
    PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --chown=greg:greg . .

RUN mkdir -p /app/output /app/test_data \
    && chown -R greg:greg /app/output /app/test_data

USER greg

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=4)"

CMD ["python", "app.py"]
