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
| Conexión a los servidores MCP y estado en línea/caído | Pendiente |
| Agente con herramientas, panel de recursos, menú de prompts, confirmación de acciones, bitácora | Pendiente |

## Cómo ejecutarlo

Desde esta carpeta (`Proyecto_2/robotin`), con Python 3.10 o superior:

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
| `AUTH_MODO` | `bd` (por defecto) o `demo` |
| `AUTH_DEMO_CLAVE` | Solo con `AUTH_MODO=demo`: contraseña de las cuentas de práctica |

### Modo demo (sin base de datos)

Mientras la base de la farmacia no esté lista, se puede desarrollar con `AUTH_MODO=demo` y `AUTH_DEMO_CLAVE=<una contraseña tuya>` en el `.env`. Las cuentas de práctica son `cliente15`, `cliente27`, `farm.zona1`, `farm.zona10` y `gerente`, todas con esa contraseña. **No es seguro para la calificación**: en la demostración se usa `AUTH_MODO=bd`.

## Pruebas

```bash
pytest -q
```

No necesitan base de datos, red ni claves: usan cuentas simuladas, modelos simulados y el motor de pruebas de Streamlit.
