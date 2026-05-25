#!/bin/bash
set -e

if [[ -z "${DB_URL}" ]]; then
    source .dev.env
    DB_URL=${DB_URL:-"postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME"}
fi

echo "Starting alembic migration"
alembic upgrade head

echo $DB_URL
echo "Generate sqlalchemy model"
sqlacodegen "$DB_URL" --outfile squeak_api/models.py

echo "done"