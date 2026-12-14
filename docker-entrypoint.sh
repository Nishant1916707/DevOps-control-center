#!/bin/sh
# Runs on every container start: apply DB migrations, create first admin, then start the server.
set -e

echo "Applying database migrations..."
i=0
until flask db upgrade; do
  i=$((i+1))
  if [ "$i" -ge 15 ]; then echo "Database not reachable, giving up."; exit 1; fi
  echo "Database not ready yet (attempt $i/15). Retrying in 3s..."
  sleep 3
done

flask bootstrap
exec "$@"
