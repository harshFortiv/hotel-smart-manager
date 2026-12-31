#!/bin/sh
set -eu

while true; do
    backup="/backups/voiceai-$(date -u +%Y%m%dT%H%M%SZ).dump"
    if ! PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
        --host="${DB_HOST:-db}" \
        --username="${POSTGRES_USER:-voiceai}" \
        --dbname="${POSTGRES_DB:-voiceai}" \
        --format=custom --file="$backup"; then
        echo "Database backup failed." >&2
        exit 1
    fi
    find /backups -type f -name 'voiceai-*.dump' -mtime +14 -delete
    sleep 86400
done
