-- Proyecto 2 · Robotín · Base de Citas · calendarios.sql
-- Sustituye los REEMPLAZAR_calendario_N@group.calendar.google.com de
-- agenda.horario_atencion por los ids reales de los 4 calendarios de Google.
--
-- Los ids NO se escriben en este archivo: llegan por variables de psql desde el .env local
-- (así el repositorio no cambia cuando cambian los calendarios). Se ejecuta como postgres:
--
--   psql -U postgres -d citas \
--     -v cal1="<id calendario sucursal 1>" -v cal2="<id sucursal 2>" \
--     -v cal3="<id sucursal 3>" -v cal4="<id sucursal 4>" -f calendarios.sql
--
-- El id está en Google Calendar > Configuración del calendario > "Integrar el calendario"
-- > "ID de calendario" (termina en @group.calendar.google.com). Se puede repetir sin problema.

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

\if :{?cal1}
\else
  \echo 'Faltan los ids: pase -v cal1=... -v cal2=... -v cal3=... -v cal4=...'
  \quit
\endif
\if :{?cal2}
\else
  \echo 'Falta cal2'
  \quit
\endif
\if :{?cal3}
\else
  \echo 'Falta cal3'
  \quit
\endif
\if :{?cal4}
\else
  \echo 'Falta cal4'
  \quit
\endif

BEGIN;
UPDATE agenda.horario_atencion SET calendario_google = :'cal1' WHERE sucursal_id = 1;
UPDATE agenda.horario_atencion SET calendario_google = :'cal2' WHERE sucursal_id = 2;
UPDATE agenda.horario_atencion SET calendario_google = :'cal3' WHERE sucursal_id = 3;
UPDATE agenda.horario_atencion SET calendario_google = :'cal4' WHERE sucursal_id = 4;

-- Los 4 ids deben ser distintos y ninguno puede seguir siendo un marcador.
DO $$
BEGIN
  IF (SELECT count(DISTINCT calendario_google) FROM agenda.horario_atencion) <> 4 THEN
    RAISE EXCEPTION 'Los 4 calendarios deben ser distintos (uno por sucursal)';
  END IF;
  IF EXISTS (SELECT 1 FROM agenda.horario_atencion WHERE calendario_google LIKE 'REEMPLAZAR%') THEN
    RAISE EXCEPTION 'Quedan marcadores REEMPLAZAR_calendario_N sin sustituir';
  END IF;
END $$;
COMMIT;

SELECT sucursal_id, sucursal_nombre, calendario_google, count(*) AS horarios
FROM agenda.horario_atencion GROUP BY 1, 2, 3 ORDER BY 1;
