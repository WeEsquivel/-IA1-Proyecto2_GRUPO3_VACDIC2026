# Robotín (cliente MCP y agente)

Python. Aplicación Streamlit con inicio de sesión por rol, agente LangChain/LangGraph, token JWT por sesión, panel de trazas, bitácora, panel de recursos, menú de prompts y confirmación de acciones.

Subcarpetas:
- `app/`: código de Robotín.
- `config/`: `roles.yaml` (tarjetas y tools por rol) y `servers.yaml` (direcciones de los servidores; nunca en el código).
- `tests/`: pruebas (pytest).
- `Dockerfile`: imagen de Robotín.

## Estado

| Pieza | Estado |
|---|---|
| Inicio de sesión por rol (bcrypt contra `usuario_app`) | Hecho |
| Token JWT de sesión con renovación automática | Hecho |
| `roles.yaml` y `servers.yaml` con validación | Hecho |
| Pantalla principal: rol, modelo en uso, tarjetas por rol, chat con el modelo, trazas | Hecho (las tarjetas aún no se conectan) |
| Conexión a los servidores MCP (Streamable HTTP, token en `Authorization`) y estado en línea/caído de cada tarjeta | Hecho |
| Descubrimiento de tools, resources y prompts por rol | Hecho (se muestra en la pestaña "Tarjetas") |
| Filtro de tools por rol según `roles.yaml` y prefijo de tarjeta si hay nombres repetidos (`app/herramientas.py`) | Hecho |
| Servidores MCP simulados para desarrollar y probar sin depender de los demás | Hecho (`simulados/`) |
| Agente con herramientas, panel de recursos, menú de prompts, confirmación de acciones, bitácora | Pendiente |

## Cómo ejecutarlo

Desde esta carpeta (`Proyecto_2/robotin`), con Python 3.11 o superior:

```bash
python -m venv .venv
source .venv/Scripts/activate        # Git Bash en Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
cp ../../.env.example ../../.env     # y completa los valores (ver abajo)
streamlit run app/main.py
```

### Variables de entorno que usa

| Variable | Para qué |
|---|---|
| `JWT_SECRETO` | Firma de tokens: 32 caracteres o más, el mismo en Robotín y los servidores |
| `JWT_EXPIRA_MINUTOS` | Vigencia del token, de 1 a 5 (por defecto 5) |
| `FARMACIA_DB_HOST`, `FARMACIA_DB_PUERTO`, `FARMACIA_DB_NOMBRE`, `ROBOTIN_AUTH_PASSWORD` | Base de la farmacia, con el usuario `robotin_auth`, solo para el inicio de sesión |
| `LLM_PROVEEDOR`, `LLM_MODELO` y la clave del proveedor | Modelo de lenguaje (ver `docs/modelos-llm.md`) |
| `SERVERS_YAML` | Opcional: otro archivo de direcciones (por defecto `config/servers.yaml`) |
| `AUTH_MODO` | `bd` (por defecto) o `demo` |
| `AUTH_DEMO_CLAVE` | Solo con `AUTH_MODO=demo`: contraseña de las cuentas de práctica |

### Modo demo (sin base de datos)

Mientras la base de la farmacia no esté lista, se puede desarrollar con `AUTH_MODO=demo` y `AUTH_DEMO_CLAVE=<una contraseña tuya>` en el `.env`. Las cuentas de práctica son `cliente15`, `cliente27`, `farm.zona1`, `farm.zona10` y `gerente`, todas con esa contraseña. **No es seguro para la calificación**: en la demostración se usa `AUTH_MODO=bd`.

## Desarrollar sin los servidores de los demás

`simulados/` contiene cinco servidores MCP falsos (uno por tarjeta) con **exactamente** las tools, resources y prompts del contrato (`docs/contratos.md`, sección 4) y datos fijos. Se comportan como los reales: validan el token (401 si falla), validan el `Origin`, entregan solo lo que corresponde al rol del token y rechazan con `PERMISO_DENEGADO` lo que el rol no puede usar.

```bash
# terminal 1 (desde Proyecto_2/robotin, con JWT_SECRETO en el .env)
python -m simulados

# terminal 2
SERVERS_YAML=config/servers.local.yaml streamlit run app/main.py
```

Cuando los servidores reales estén listos, basta quitar `SERVERS_YAML` y usar `config/servers.yaml` (nombres `robotin-intN` de la red Tailscale). Una prueba comprueba que el catálogo simulado coincide con `roles.yaml`, así que si el contrato cambia, hay que cambiar ambos.

## Pruebas

```bash
pytest -q
```

No necesitan base de datos, internet ni claves: usan cuentas simuladas, modelos simulados, los servidores simulados en `localhost` (puertos libres) y el motor de pruebas de Streamlit.
