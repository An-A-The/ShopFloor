#!/bin/bash
# Shared entrypoint for all FactoryPulse application services.
# Runs Alembic migrations to head, then executes whatever is in CMD / docker-compose command.
set -e

echo "==> Running database migrations..."
alembic upgrade head

echo "==> Starting service..."
exec "$@"
