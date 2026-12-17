FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3
WORKDIR /app
COPY workspace_agent /app/workspace_agent
RUN mkdir -p /data /app && chmod 0755 /app
# Railway mounts persistent volumes after image creation; their root-owned
# mount permissions hide image-layer ownership. This isolated worker therefore
# runs as container root so SQLite can create its database/WAL files on /data.
# It has no public listener, broker credentials, or order-placement code.
USER root
CMD ["python", "-m", "workspace_agent.cli", "run"]
