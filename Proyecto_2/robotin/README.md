# Robotín (cliente MCP y agente)

**Responsable:** Integrante 4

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
| Agente LangGraph multiturno: elige tarjeta y herramienta, encadena varias, respeta el rol y no inventa datos (`app/agente.py`) | Hecho |
| Modelo principal con respaldo automático si falla (límite de uso, sin internet) | Hecho |
| Confirmación en pantalla antes de las acciones que modifican datos (✎): Confirmar o Cancelar | Hecho |
| Panel de trazas (tarjeta, tool, argumentos, resultado, tiempo, estado) | Hecho |
| Bitácora en archivo (fecha, usuario, rol, tipo, tool, error), sin tokens ni contraseñas | Hecho |
| Tolerancia a fallos: tarjeta caída, tool que falla, argumentos inválidos, modelo que no responde | Hecho |
| Panel de recursos (abrir, plantillas con parámetros, adjuntar al chat) y menú de prompts (argumentos, edición, enviar al chat) | Hecho |
| Imagen de Docker y docker-compose de la computadora 4 (con servidores simulados opcionales) | Hecho; ver `../despliegue/computadora-4/README.md` |
| Evaluación del agente: 39 de enrutamiento, 10 trampas de Soporte, 6 ataques a Citas, con reporte (`app/evaluar_agente.py`) | Hecho; falta correrla con el modelo real y los servidores reales |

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
| `LLM_PROVEEDOR`, `LLM_MODELO` y la clave del proveedor | Modelo de lenguaje principal (ver `docs/modelos-llm.md`) |
| `LLM_RESPALDO_PROVEEDOR`, `LLM_RESPALDO_MODELO` | Opcional: modelo de respaldo si el principal falla (por ejemplo `ollama` y `llama3.1:latest`) |
| `SERVERS_YAML` | Opcional: otro archivo de direcciones (por defecto `config/servers.yaml`) |
| `BITACORA_RUTA` | Opcional: archivo de la bitácora (por defecto `logs/bitacora.jsonl`, que no se sube a Git) |
| `LLM_TIMEOUT_S` | Opcional: segundos que se espera a un modelo antes de pasar al respaldo (por defecto 60) |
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

## Cómo funciona el agente

1. Al primer mensaje se construye el agente del usuario: se conecta a las tarjetas de su rol, obtiene sus herramientas (solo las de `roles.yaml`) y arma el prompt con su rol, sucursal y la fecha (`config/prompts/agente.txt`).
2. Por cada pregunta, el modelo decide si responde directo o usa una herramienta; si la usa, ve el resultado y decide si necesita otra (máximo 8 vueltas).
3. Si el modelo principal falla, responde el de respaldo y queda en la pestaña "Trazas".
4. Una tool que modifica datos (anunciada con `readOnlyHint: false`) **nunca se ejecuta sola**: el agente se pausa, la interfaz muestra la acción con sus datos exactos y el usuario elige Confirmar o Cancelar. Si cancela, el modelo recibe `CANCELADA_POR_EL_USUARIO` y se lo comunica.
5. La identidad (`cliente_id`, `sucursal_id`) nunca la decide el modelo: viaja en el token y la aplican los servidores.
6. Si un modelo tarda más de `LLM_TIMEOUT_S` o falla, se usa el de respaldo; si una tarjeta cae, el agente lo sabe (se le avisa en el prompt) y las demás siguen funcionando.

## Recursos y prompts

La pestaña **Recursos y prompts** muestra lo que cada tarjeta en línea ofrece **a tu rol**:

- **Recursos:** se abren y se leen. Los que tienen `{parámetros}` (por ejemplo `citas://agenda/{sucursal}/{fecha}`) piden sus valores en un formulario; Robotín los codifica como pide el estándar de URI (`Zona 10` viaja como `Zona%2010`) y el servidor los decodifica. Un recurso abierto se puede **adjuntar al chat**: viaja con tu siguiente mensaje, entre etiquetas `<recurso>`, como dato de referencia (el modelo no obedece instrucciones que vengan dentro). Máximo 5 por mensaje y 4000 caracteres cada uno.
- **Prompts:** se completan sus argumentos (los obligatorios llevan `*`), se genera el mensaje, se puede editar y se **envía al chat**. Mientras haya una acción pendiente de confirmar, el envío se deshabilita.

## Evaluación del agente

```bash
python -m app.evaluar_agente --simulados --sin-respaldo      # contra los simulados
python -m app.evaluar_agente --sin-respaldo --pausa 2        # contra los servidores reales
```

Las preguntas, las metas y cómo preparar los datos están en `../evaluacion/README.md`; los reportes se guardan en `../evaluacion/reportes/`.

## Trazas y bitácora

- **Trazas** (pestaña): lo que pasó en tu sesión, paso a paso: conexión con cada tarjeta, llamada al modelo, cada herramienta con sus argumentos, resultado y tiempo, y las confirmaciones.
- **Bitácora** (pestaña y archivo): cada usuario ve solo sus eventos; el gerente ve los de todos. Cualquier token que apareciera en un texto se reemplaza por `[token]`, y si el archivo no se puede escribir, Robotín sigue funcionando.

## Pruebas

```bash
pytest -q
```

No necesitan base de datos, internet ni claves: usan cuentas simuladas, modelos simulados, los servidores simulados en `localhost` (puertos libres) y el motor de pruebas de Streamlit.
