FROM python:3.12-slim

RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY packages/fp-events /tmp/fp-events
RUN pip install --no-cache-dir /tmp/fp-events && rm -rf /tmp/fp-events

COPY packages/fp-auth /tmp/fp-auth
RUN pip install --no-cache-dir /tmp/fp-auth && rm -rf /tmp/fp-auth

COPY services/incident-corrective-action-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scripts/docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

COPY --chown=appuser:appgroup services/incident-corrective-action-service/. .
USER appuser
ENV PORT=8004
EXPOSE 8004
ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]
