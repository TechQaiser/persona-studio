# Persona Studio in a container: the dashboard on 8787, and the browsers it
# launches on a virtual screen you can watch at 6080 (noVNC).
#     docker compose up
FROM node:20-slim AS dashboard
WORKDIR /src
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PERSONA_NO_BROWSER=1 \
    DISPLAY=:99

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tini libatomic1 xvfb x11vnc fluxbox novnc websockify \
      fonts-liberation fonts-noto-core fonts-noto-color-emoji \
 && rm -rf /var/lib/apt/lists/*

COPY engine/ /app/engine/
COPY --from=dashboard /src/dist /app/engine/persona/dashboard
RUN pip install --no-cache-dir "/app/engine[studio]" patchright \
 && playwright install --with-deps chromium \
 && patchright install chromium \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 persona \
 && mkdir /data && chown persona:persona /data
COPY docker/entrypoint.sh /usr/local/bin/persona-entrypoint
RUN sed -i 's/\r$//' /usr/local/bin/persona-entrypoint && chmod +x /usr/local/bin/persona-entrypoint

USER persona
WORKDIR /home/persona
VOLUME /data
EXPOSE 8787 6080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8787/api/health', timeout=4)"
ENTRYPOINT ["tini", "-g", "--", "persona-entrypoint"]
