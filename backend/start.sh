#!/bin/sh
# Start WorkHub on Render (10 Dec 2026). Runs on every start/restart.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
# First start only: leave types, courses, holidays and the first Admin (skipped once an Admin exists).
if [ -n "$FIRST_ADMIN_EMAIL" ] && [ -n "$FIRST_ADMIN_NAME" ]; then
  python manage.py setup_fresh_start --admin-name "$FIRST_ADMIN_NAME" --admin-email "$FIRST_ADMIN_EMAIL" || true
fi
# 2 workers x 4 threads fits Render's free 512 MB memory and serves many people at once.
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" \
  --workers "${WEB_CONCURRENCY:-2}" --threads 4 --timeout 60 --access-logfile - --error-logfile -
