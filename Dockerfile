FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DATA_DIR=/data \
    TZ=Europe/Paris

WORKDIR /app

# Chromium et ses dépendances système (polices, libs graphiques) : l'étape la plus longue, mise en cache.
COPY requirements.txt .
# libatomic1 : requis par le Node embarqué de Playwright, absent de l'image slim.
# tini : processus n°1 du conteneur, il ramasse les processus de Chromium qui se terminent (sinon zombies).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 tini \
 && pip install -r requirements.txt \
 && playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

COPY bot.py .

# /data doit être un volume persistant (Coolify : Persistent Storage) : session X, posts déjà envoyés, logs.
# Pas de port : c'est un worker qui tourne en boucle.
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "bot.py"]
