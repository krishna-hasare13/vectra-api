#!/usr/bin/env bash
set -e

echo "=== VECTRA Production Startup ==="

# 1. Apply database migrations
echo "Applying database schema migrations..."
python manage.py migrate --noinput

# 2. Collect static assets for WhiteNoise
echo "Collecting static assets..."
python manage.py collectstatic --noinput

# 3. Optional idempotent demo data seeding
# Enabled by setting SEED_DEMO_ON_STARTUP=true with EVAL_* credentials in Render environment
if [ "${SEED_DEMO_ON_STARTUP,,}" = "true" ] || [ "$SEED_DEMO_ON_STARTUP" = "1" ]; then
    echo "Running idempotent demo seeding..."
    python manage.py seed_demo
else
    echo "Skipping demo seeding (SEED_DEMO_ON_STARTUP is not set to true)."
fi

# 4. Start Gunicorn WSGI server
PORT="${PORT:-8000}"
echo "Starting Gunicorn on 0.0.0.0:${PORT} with 2 workers..."
exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --workers 2 --timeout 120
