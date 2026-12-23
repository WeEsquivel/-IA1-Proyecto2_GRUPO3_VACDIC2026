#!/bin/sh
(
  set -eu
  psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    -v auth_pw="$ROBOTIN_AUTH_PASSWORD" \
    -v cliente_pw="$ROBOTIN_CLIENTE_PASSWORD" \
    -v farmaceutico_pw="$ROBOTIN_FARMACEUTICO_PASSWORD" \
    -v gerente_pw="$ROBOTIN_GERENTE_PASSWORD" \
    -f /scripts/roles.sql
)
