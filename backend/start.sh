#!/bin/sh
# API container start command (docs/spec.md, Hosting and deploy → Containers).
# Any step failing stops the container.
set -eu

alembic upgrade head
python -m course_import load
python -m app.rules_store seed
python -m app.demo seed

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
