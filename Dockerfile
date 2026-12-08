FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8765
WORKDIR /srv/fx
COPY requirements-app.txt ./requirements-app.txt
RUN pip install --no-cache-dir -r requirements-app.txt
COPY . .
RUN useradd --system --uid 10001 --create-home fxapp \
 && mkdir -p /data \
 && chown -R fxapp:fxapp /srv/fx /data
# Railway mounts persistent volumes after image creation. The mounted /data
# directory can hide build-time ownership, so cloud_start.py fixes ownership
# at runtime and drops to the unprivileged fxapp UID before starting Uvicorn.
ENV FX_APP_DB_PATH=/data/fx_app_history.sqlite3
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
 CMD python -c "import os,urllib.request; p=os.environ.get('PORT','8765'); urllib.request.urlopen(f'http://127.0.0.1:{p}/healthz', timeout=3).read()" || exit 1
CMD ["bash", "scripts/cloud_start.sh"]
