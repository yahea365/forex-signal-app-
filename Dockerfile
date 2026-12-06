FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/fx
COPY requirements-app.txt ./requirements-app.txt
RUN pip install --no-cache-dir -r requirements-app.txt
COPY . .
RUN useradd --system --uid 10001 --create-home fxapp \
 && mkdir -p /var/lib/fxapp \
 && chown -R fxapp:fxapp /srv/fx /var/lib/fxapp
USER fxapp
ENV FX_APP_DB_PATH=/var/lib/fxapp/fx_app_history.sqlite3
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3).read()" || exit 1
CMD ["uvicorn", "app.api_server:app", "--host", "0.0.0.0", "--port", "8765", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
