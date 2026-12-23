-- Base de Citas · citas.sql
-- Lo escribe el grupo; se ejecuta DESPUÉS de los scripts 00 a 02 del auxiliar:
--   psql -U postgres -f 00_crear_base.sql
--   psql -U postgres -d citas -f 01_esquema.sql
--   psql -U postgres -d citas -f 02_datos_ejemplo.sql
--   psql -U postgres -d citas -v citas_pw="<contraseña de robotin_citas>" -f citas.sql
--   psql -U postgres -d citas -f 03_verificar.sql
--
-- La contraseña NO va en este archivo: llega por la variable de psql citas_pw
-- (en el CI se genera en cada ejecución). Se puede volver a ejecutar.
--
-- Qué hace:
--   1. Crea el usuario robotin_citas (sin superusuario, sin BYPASSRLS, sin ser dueño de las tablas).
--   2. Impide dos citas activas traslapadas en la misma sucursal (EXCLUDE USING gist).
--   3. Activa la seguridad por filas en agenda.cita:
--        cliente      ve, crea y cancela solo SUS citas;
--        farmacéutico ve, crea, cancela y marca asistencia en las de SU sucursal;
--        gerente      ve todas, solo lectura.
--   4. Da a robotin_citas solo los permisos mínimos.
--
-- Cómo lo usa el servidor de Citas: se conecta como robotin_citas y, al inicio de CADA
-- transacción, fija el contexto que viene del token firmado (nunca de un argumento del modelo):
--   BEGIN;
--   SET LOCAL app.rol = 'cliente';        -- cliente | farmaceutico | gerente
--   SET LOCAL app.cliente_id = '15';      -- id del cliente (rol cliente)
--   SET LOCAL app.sucursal_id = '2';      -- sucursal del farmacéutico
--   ... consultas ...
--   COMMIT;
-- (con parámetros: SELECT set_config('app.rol', %s, true), que equivale a SET LOCAL).
-- Sin contexto, o con un rol desconocido, las políticas no devuelven ninguna fila.

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

\if :{?citas_pw}
\else
  \echo 'Falta la contraseña de robotin_citas. Ejecute: psql -d citas -v citas_pw="..." -f citas.sql'
  \quit
\endif

-- 1. Usuario de la aplicación ---------------------------------------------------------
SELECT format('CREATE ROLE robotin_citas LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', :'citas_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'robotin_citas') \gexec
SELECT format('ALTER ROLE robotin_citas LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', :'citas_pw')
WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'robotin_citas') \gexec

-- Solo robotin_citas (y los superusuarios) pueden conectarse a esta base.
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO robotin_citas', current_database()) \gexec

CREATE EXTENSION IF NOT EXISTS btree_gist;

BEGIN;
SET search_path = agenda, public;

-- 2. Sin citas activas traslapadas en la misma sucursal -------------------------------
-- El rango es [inicio, fin): una cita puede empezar justo cuando termina la anterior.
-- Las citas canceladas no bloquean el espacio.
ALTER TABLE cita DROP CONSTRAINT IF EXISTS cita_sin_traslape;
ALTER TABLE cita ADD CONSTRAINT cita_sin_traslape
  EXCLUDE USING gist (sucursal_id WITH =, tstzrange(inicio, fin, '[)') WITH &&)
  WHERE (estado = 'activa');

-- 3. Contexto de la transacción (lo fija el servidor con SET LOCAL) -------------------
CREATE OR REPLACE FUNCTION ctx_rol() RETURNS text
  LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.rol', true), '') $$;
CREATE OR REPLACE FUNCTION ctx_cliente() RETURNS int
  LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.cliente_id', true), '')::int $$;
CREATE OR REPLACE FUNCTION ctx_sucursal() RETURNS int
  LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.sucursal_id', true), '')::int $$;

-- Seguridad por filas -------------------------------------------------------------------
ALTER TABLE cita ENABLE ROW LEVEL SECURITY;
ALTER TABLE cita FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS cita_ver_cliente        ON cita;
DROP POLICY IF EXISTS cita_ver_farmaceutico   ON cita;
DROP POLICY IF EXISTS cita_ver_gerente        ON cita;
DROP POLICY IF EXISTS cita_crear_cliente      ON cita;
DROP POLICY IF EXISTS cita_crear_farmaceutico ON cita;
DROP POLICY IF EXISTS cita_cambiar_cliente    ON cita;
DROP POLICY IF EXISTS cita_cambiar_farmaceutico ON cita;

-- Ver
CREATE POLICY cita_ver_cliente ON cita FOR SELECT TO robotin_citas
  USING (ctx_rol() = 'cliente' AND cliente_id = ctx_cliente());
CREATE POLICY cita_ver_farmaceutico ON cita FOR SELECT TO robotin_citas
  USING (ctx_rol() = 'farmaceutico' AND sucursal_id = ctx_sucursal());
CREATE POLICY cita_ver_gerente ON cita FOR SELECT TO robotin_citas
  USING (ctx_rol() = 'gerente');

-- Crear (el gerente es de solo lectura: no tiene política de INSERT)
CREATE POLICY cita_crear_cliente ON cita FOR INSERT TO robotin_citas
  WITH CHECK (ctx_rol() = 'cliente' AND cliente_id = ctx_cliente() AND creada_por = 'cliente');
CREATE POLICY cita_crear_farmaceutico ON cita FOR INSERT TO robotin_citas
  WITH CHECK (ctx_rol() = 'farmaceutico' AND sucursal_id = ctx_sucursal() AND creada_por = 'farmaceutico');

-- Cambiar: cancelar y marcar asistencia (el gerente no tiene política de UPDATE).
CREATE POLICY cita_cambiar_cliente ON cita FOR UPDATE TO robotin_citas
  USING      (ctx_rol() = 'cliente' AND cliente_id = ctx_cliente())
  WITH CHECK (ctx_rol() = 'cliente' AND cliente_id = ctx_cliente());
CREATE POLICY cita_cambiar_farmaceutico ON cita FOR UPDATE TO robotin_citas
  USING      (ctx_rol() = 'farmaceutico' AND sucursal_id = ctx_sucursal())
  WITH CHECK (ctx_rol() = 'farmaceutico' AND sucursal_id = ctx_sucursal());
-- No hay política de DELETE: una cita nunca se borra, se cancela.

-- Qué se puede cambiar de una cita (las políticas dicen QUÉ FILAS, no QUÉ COLUMNAS):
--   estado           solo de 'activa' a 'cancelada';
--   asistio          solo el farmacéutico;
--   google_event_id  solo se puede fijar una vez (el servidor lo guarda al crear el evento).
CREATE OR REPLACE FUNCTION cita_validar_cambio() RETURNS trigger
  LANGUAGE plpgsql SET search_path = agenda, pg_temp AS $f$
BEGIN
  IF NEW.estado IS DISTINCT FROM OLD.estado
     AND NOT (OLD.estado = 'activa' AND NEW.estado = 'cancelada') THEN
    RAISE EXCEPTION 'Una cita solo puede pasar de activa a cancelada' USING ERRCODE = '42501';
  END IF;
  IF NEW.asistio IS DISTINCT FROM OLD.asistio AND agenda.ctx_rol() IS DISTINCT FROM 'farmaceutico' THEN
    RAISE EXCEPTION 'Solo el farmacéutico registra la asistencia' USING ERRCODE = '42501';
  END IF;
  IF NEW.google_event_id IS DISTINCT FROM OLD.google_event_id AND OLD.google_event_id IS NOT NULL THEN
    RAISE EXCEPTION 'El evento de Google de la cita ya está fijado' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$f$;
DROP TRIGGER IF EXISTS cita_validar_cambio ON cita;
CREATE TRIGGER cita_validar_cambio BEFORE UPDATE ON cita
  FOR EACH ROW EXECUTE FUNCTION cita_validar_cambio();

-- 4. Permisos mínimos ---------------------------------------------------------------------
REVOKE ALL ON ALL TABLES    IN SCHEMA agenda FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA agenda FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA agenda FROM PUBLIC;
REVOKE ALL ON SCHEMA agenda FROM PUBLIC;

GRANT USAGE ON SCHEMA agenda TO robotin_citas;
GRANT SELECT ON servicio, horario_atencion TO robotin_citas;
GRANT SELECT, INSERT ON cita TO robotin_citas;
GRANT UPDATE (estado, asistio, google_event_id) ON cita TO robotin_citas;
GRANT USAGE ON SEQUENCE cita_cita_id_seq TO robotin_citas;
GRANT EXECUTE ON FUNCTION ctx_rol(), ctx_cliente(), ctx_sucursal() TO robotin_citas;
COMMIT;

-- Resumen: robotin_citas debe salir sin superusuario, sin BYPASSRLS y sin ser dueño de cita.
SELECT r.rolname AS usuario, r.rolsuper AS superusuario, r.rolbypassrls AS bypass_rls,
       (SELECT pg_get_userbyid(c.relowner) FROM pg_class c WHERE c.oid = 'agenda.cita'::regclass) AS dueno_de_cita
FROM pg_roles r WHERE r.rolname = 'robotin_citas';
