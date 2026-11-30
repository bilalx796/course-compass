#!/bin/sh
# API container start command (docs/spec.md, Hosting and deploy → Containers).
# Any step failing stops the container. Steps still to come, in this order, after migrations:
#   python -m course_import load
#   python -m app.rules_store seed
#   user seeds (demo students)
set -eu

alembic upgrade head

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
