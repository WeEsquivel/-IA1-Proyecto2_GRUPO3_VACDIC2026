#!/bin/sh
# Crea el usuario robotin_citas, la restricción contra citas traslapadas y la seguridad por filas.
# La contraseña llega por variable de entorno del contenedor, nunca escrita en el archivo.
(
  set -eu
  psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    -v citas_pw="$ROBOTIN_CITAS_PASSWORD" \
    -f /scripts/citas.sql
)
