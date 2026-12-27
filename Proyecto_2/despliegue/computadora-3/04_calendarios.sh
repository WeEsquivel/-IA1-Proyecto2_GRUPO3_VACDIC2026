#!/bin/sh
# Pone los ids reales de los 4 calendarios de Google si el .env los trae todos.
# Sin ellos la base queda con los marcadores REEMPLAZAR_calendario_N y Citas funciona,
# pero consultar disponibilidad y agendar responden DEPENDENCIA_CAIDA.
(
  set -eu
  if [ -n "${GOOGLE_CALENDARIO_SUCURSAL_1:-}" ] && [ -n "${GOOGLE_CALENDARIO_SUCURSAL_2:-}" ] \
     && [ -n "${GOOGLE_CALENDARIO_SUCURSAL_3:-}" ] && [ -n "${GOOGLE_CALENDARIO_SUCURSAL_4:-}" ]; then
    psql -v ON_ERROR_STOP=1 \
      --username "$POSTGRES_USER" \
      --dbname "$POSTGRES_DB" \
      -v cal1="$GOOGLE_CALENDARIO_SUCURSAL_1" \
      -v cal2="$GOOGLE_CALENDARIO_SUCURSAL_2" \
      -v cal3="$GOOGLE_CALENDARIO_SUCURSAL_3" \
      -v cal4="$GOOGLE_CALENDARIO_SUCURSAL_4" \
      -f /scripts/calendarios.sql
  else
    echo "Calendarios de Google: faltan ids en el .env, se dejan los marcadores."
  fi
)
