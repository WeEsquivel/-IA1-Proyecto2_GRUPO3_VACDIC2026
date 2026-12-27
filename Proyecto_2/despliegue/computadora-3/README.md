# Computadora del integrante 3

**Responsable:** Integrante 3

Levanta la base de Citas (`citas-db`, PostgreSQL 16) y el servidor MCP de Citas (`citas`, puerto `8005`).

La base se crea sola la primera vez que arranca, con los scripts de [`bases/citas/`](../../bases/citas/) en este orden:
`01_esquema.sql`, `02_datos_ejemplo.sql`, `citas.sql` (usuario `robotin_citas`, restricción contra citas
traslapadas y seguridad por filas) y, si el `.env` trae los cuatro ids de calendario, `calendarios.sql`.

## Variables del `.env` de la raíz del repositorio

| Variable | Para qué | Obligatoria |
|---|---|---|
| `JWT_SECRETO` | Firma de los tokens (mínimo 32 caracteres, el mismo del grupo) | Sí |
| `CITAS_POSTGRES_PASSWORD` | Contraseña del superusuario `postgres` de la base de Citas | Sí |
| `ROBOTIN_CITAS_PASSWORD` | Contraseña del usuario `robotin_citas`, con el que se conecta el servidor | Sí |
| `CITAS_DB_NOMBRE` | Nombre de la base (por defecto `citas`) | No |
| `CITAS_DB_PUERTO` | Puerto de la base en esta computadora (por defecto `5433`) | No |
| `GOOGLE_CALENDARIO_SUCURSAL_1` a `_4` | Ids de los calendarios de Google, uno por sucursal | Para Google real |
| `GOOGLE_CREDENCIALES_RUTA` | Ruta del JSON de la cuenta de servicio, fuera del repositorio | Para Google real |
| `ORIGENES_PERMITIDOS` | Orígenes web permitidos, separados por coma | No |

El puerto de la base solo queda abierto en esta computadora (`127.0.0.1`): quien habla con ella es el servidor de Citas, por la red interna de Docker.

## Uso

Desde esta carpeta:

```bash
docker compose --env-file ../../../.env up -d --build
```

Con Google Calendar real, sumando el archivo que monta las credenciales:

```bash
docker compose --env-file ../../../.env -f docker-compose.yml -f docker-compose.google.yml up -d --build
```

Sin credenciales de Google el servidor funciona, pero `consultar_disponibilidad` y `agendar_cita` responden `DEPENDENCIA_CAIDA`.
`listar_servicios`, `mis_citas`, los resources y los prompts no dependen de Google.

Comandos del día a día:

```bash
docker compose --env-file ../../../.env ps          # estado de los dos contenedores
docker compose --env-file ../../../.env logs -f citas
docker compose --env-file ../../../.env down        # apaga y conserva los datos
docker compose --env-file ../../../.env down -v     # apaga y borra la base
```

Los scripts de inicio solo corren cuando la base está vacía. Si cambias `ROBOTIN_CITAS_PASSWORD`, los ids de calendario o los scripts de `bases/citas/`, hay que usar `down -v` y volver a levantar, o aplicar el cambio con `psql` dentro del contenedor:

```bash
docker compose --env-file ../../../.env exec citas-db psql -U postgres -d citas -f /scripts/calendarios.sql -v cal1=... -v cal2=... -v cal3=... -v cal4=...
```

## Red del grupo

Robotín llega al servidor por `http://<esta-computadora>:8005/mcp` a través de Tailscale. En Windows hay que abrir el puerto, solo para la red de Tailscale (PowerShell como administrador):

```powershell
New-NetFirewallRule -DisplayName "Robotin Citas 8005 (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8005 -RemoteAddress 100.64.0.0/10 -Action Allow
```

La guía completa está en [`docs/red_tailscale.md`](../../docs/red_tailscale.md).

## Pruebas del servidor

Las pruebas de `servidores/citas/tests` usan un calendario simulado y se conectan a la misma base. Contra la base de este compose:

```bash
cd ../../servidores/citas
ROBOTIN_CITAS_PASSWORD=<la del .env> CITAS_DB_PUERTO=5433 python -m pytest -q
```
