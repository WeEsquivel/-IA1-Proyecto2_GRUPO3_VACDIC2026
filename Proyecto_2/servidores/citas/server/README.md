# Código del servidor de Citas

**Responsable:** Integrante 3

Servidor MCP en Python (FastMCP, Streamable HTTP en `/mcp`, puerto 8005) con PostgreSQL y Google Calendar.

| Archivo | Qué hace |
|---|---|
| `app.py` | Crea el servidor, filtra tools/resources/prompts por rol y traduce errores al contrato. |
| `autenticacion.py` | Valida el JWT (HS256, `exp` obligatorio, máximo 5 min) y el `Origin`; deja la identidad en un `contextvar`. |
| `permisos.py` | Qué puede usar cada rol (cliente, farmacéutico, gerente). |
| `base.py` | Conexión como `robotin_citas`; cada transacción empieza con `SET LOCAL` de rol, cliente y sucursal. |
| `calendario.py` | Cliente de Google Calendar (cuenta de servicio) y calendario simulado para pruebas. |
| `consultas.py` | Servicios, sucursales y espacios libres. |
| `operaciones.py` | Agendar, cancelar, agenda y asistencia, cada una en una sola transacción. |
| `herramientas.py` | Registro de las 7 tools, 3 resources y 2 prompts. |

## Variables de entorno

`JWT_SECRETO` (32 caracteres o más), `ROBOTIN_CITAS_PASSWORD`, `CITAS_DB_HOST`, `CITAS_DB_PUERTO`,
`CITAS_DB_NOMBRE`, `GOOGLE_CREDENCIALES_RUTA`, `ORIGENES_PERMITIDOS`, `PUERTO` (8005 por defecto).
Los valores van en `.env`, nunca en el repositorio.

## Arranque

```
pip install -r requirements.txt
python -m server
```

## Decisiones de diseño

- Un candado de PostgreSQL por sucursal (`pg_advisory_xact_lock`) hace que dos reservas simultáneas se
  turnen; la perdedora recibe `CONFLICTO` en lugar de un interbloqueo.
- La disponibilidad junta tres fuentes: el horario de atención, `freebusy` de Google y las citas que la
  seguridad por filas deja ver al rol. La restricción de exclusión de la base es la que garantiza que no
  haya dos citas traslapadas aunque una no se vea.
- `NO_ENCONTRADO` se usa también cuando la cita existe pero es de otro cliente, para no confirmar que existe.
