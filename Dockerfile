# The coach as one image, for a copy that runs on a server for someone else (deploy/README.md).
# On your own computer you don't need this: ./start.sh runs it as it is.

# The page, built once.
FROM node:22-slim AS page
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit --loglevel=error
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
# The engine is Debian's own Stockfish. (No voice model: the browser reads the comments aloud itself.)
RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "chess>=2.0" numpy
ENV STOCKFISH_PATH=/usr/games/stockfish \
    COACH_PROGRESS_DIR=/data \
    COACH_VOICE=off \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /coach
COPY backend/app backend/app
COPY backend/data backend/data
COPY --from=page /build/dist frontend/dist
# Not as root, and the student's files in a folder of their own, which the server keeps (a volume).
RUN useradd --system --uid 10001 --no-create-home coach && mkdir /data && chown coach /data
USER coach
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
# Behind the https proxy (deploy/docker-compose.yml), which is the only thing that can reach this port: so its word
# on where a request came from, and that it came over https, is taken.
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
