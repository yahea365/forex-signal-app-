FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3
WORKDIR /app
COPY workspace_agent /app/workspace_agent
RUN useradd --system --uid 10001 --create-home agent && mkdir -p /data && chown -R agent:agent /app /data
USER agent
CMD ["python", "-m", "workspace_agent.cli", "run"]
