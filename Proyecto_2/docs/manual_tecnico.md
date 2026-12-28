# Manual Técnico · Robotín

**Proyecto 2 · Inteligencia Artificial 1 · Grupo 3 · Vacaciones de diciembre 2026**

Robotín es un asistente para una cadena de farmacias. Un agente con un modelo de lenguaje decide qué herramientas usar, y esas herramientas viven en cinco servidores MCP independientes, repartidos en las computadoras del grupo. Un pipeline aparte (Fase 2) limpia los datos, pronostica la demanda, predice el abandono y descubre reglas de asociación.

| Integrante | Usuario de GitHub | Componentes |
|---|---|---|
| 1 | CessarFr | Medicina y Soporte |
| 2 | alvarado-angel | Marketing y Base de datos |
| 3 | WeEsquivel | Citas, limpieza y pipeline |
| 4 (Capitán) | sebastian201602929 | Robotín |

## Contenido

1. [Arquitectura](#1-arquitectura)
2. [Despliegue, puertos y red](#2-despliegue-puertos-y-red)
3. [Robotín: cliente MCP y agente](#3-robotín-cliente-mcp-y-agente)
4. [Diagrama de secuencia](#4-diagrama-de-secuencia)
5. [Autenticación y permisos](#5-autenticación-y-permisos)
6. [Servidores: lenguaje, SDK y catálogo](#6-servidores-lenguaje-sdk-y-catálogo)
7. [Decisiones del RAG](#7-decisiones-del-rag)
8. [Segmentación de clientes](#8-segmentación-de-clientes)
9. [Modelos de aprendizaje automático](#9-modelos-de-aprendizaje-automático)
10. [Citas: Google Calendar e identidad](#10-citas-google-calendar-e-identidad)
11. [Pruebas, evaluación e integración continua](#11-pruebas-evaluación-e-integración-continua)
12. [MCP Inspector](#12-mcp-inspector)
13. [Limitaciones conocidas](#13-limitaciones-conocidas)

---

## 1. Arquitectura

```mermaid
flowchart LR
    U([Usuario]) --> UI

    subgraph C4["Computadora 4"]
        UI["Robotín<br/>Streamlit + LangGraph :8501"]
    end

    UI <--> LLM["Modelo de lenguaje<br/>Groq / Ollama / Gemini"]

    subgraph C1["Computadora 1"]
        MED["Medicina :8001<br/>Python + Prolog"]
        SOP["Soporte :8002<br/>Go + RAG"]
    end

    subgraph C2["Computadora 2"]
        MKT["Marketing :8003<br/>TypeScript"]
        BD["Base de datos :8004<br/>Go"]
        PGF[("PostgreSQL<br/>farmacia :5432")]
    end

    subgraph C3["Computadora 3"]
        CIT["Citas :8005<br/>Python"]
        PGC[("PostgreSQL<br/>citas")]
    end

    UI -->|MCP + JWT| MED
    UI -->|MCP + JWT| SOP
    UI -->|MCP + JWT| MKT
    UI -->|MCP + JWT| BD
    UI -->|MCP + JWT| CIT
    UI -.->|solo inicio de sesión| PGF
    MED -->|token de servicio| BD
    MKT -->|token de servicio| BD
    BD --> PGF
    CIT --> PGC
    CIT --> GC["Google Calendar"]
```

Principios de diseño:

- Cada tarjeta es un servidor MCP estándar. Funciona sola, sin Robotín.
- Todos usan **Streamable HTTP** en `/mcp`. No se usa stdio.
- Medicina y Marketing no se conectan a PostgreSQL. Piden los datos al servidor de Base de datos por MCP.
- La identidad (rol, cliente y sucursal) sale siempre del token, nunca de un argumento ni del texto del chat.
- Si una tarjeta se cae, las demás siguen funcionando.

## 2. Despliegue, puertos y red

### 2.1 Qué corre en cada computadora

| Computadora | Nombre en la red | Contenedores | Puertos |
|---|---|---|---|
| 1 | `robotin-int1` | `medicina`, `soporte` | 8001, 8002 |
| 2 | `robotin-int2` | `farmacia-db`, `base-datos`, `marketing` | 5432, 8004, 8003 |
| 3 | `robotin-int3` | `citas-db`, `citas` | 5433 (solo `127.0.0.1`), 8005 |
| 4 | `robotin-int4` | `robotin` | 8501 |

### 2.2 Red

Las cuatro computadoras se unen con **Tailscale**, sin abrir puertos en el router. La guía está en [`red_tailscale.md`](red_tailscale.md).

- Las direcciones de los servidores están **solo** en `robotin/config/servers.yaml`.
- Dentro del contenedor de Robotín los nombres `robotin-intN` no se resuelven. El `docker-compose.yml` los asigna con `IP_INT1`, `IP_INT2` e `IP_INT3`.
- En Windows hay que permitir las conexiones entrantes a cada puerto desde la red de Tailscale (`100.64.0.0/10`).

### 2.3 Variables de entorno

Se copia `.env.example` (raíz del repositorio) a `.env`. El `.env` nunca se sube.

| Grupo | Variables | Dónde |
|---|---|---|
| Tokens | `JWT_SECRETO` (32 caracteres o más, el mismo en todas), `JWT_EXPIRA_MINUTOS` | Todas |
| Farmacia | `POSTGRES_PASSWORD`, `ROBOTIN_{AUTH,CLIENTE,FARMACEUTICO,GERENTE}_PASSWORD`, `FARMACIA_DB_*` | 2 (y 4 para `AUTH`) |
| Citas | `CITAS_POSTGRES_PASSWORD`, `ROBOTIN_CITAS_PASSWORD`, `CITAS_DB_*` | 3 |
| Google | `GOOGLE_CREDENCIALES_RUTA`, `GOOGLE_CALENDARIO_SUCURSAL_1` a `_4` | 3 |
| Dependencias | `BD_MCP_URL`, `OLLAMA_BASE_URL`, `UMBRAL_SIMILITUD`, `UMBRAL_POLITICAS` | 1 |
| Modelo | `LLM_PROVEEDOR`, `LLM_MODELO`, `LLM_RESPALDO_*`, `LLM_TIMEOUT_S`, `GROQ_API_KEY`, `GEMINI_API_KEY` | 4 |
| Red | `IP_INT1`, `IP_INT2`, `IP_INT3`, `ROBOTIN_PUERTO`, `SERVERS_YAML`, `OLLAMA_BASE_URL_DOCKER` | 4 |

### 2.4 Arranque

Se recomienda este orden: computadora 2, luego 1 y 3, y al final la 4.

```bash
cd Proyecto_2/despliegue/computadora-N
docker compose --env-file ../../../.env up -d --build
```

Para usar Google Calendar real en la computadora 3:

```bash
docker compose --env-file ../../../.env -f docker-compose.yml -f docker-compose.google.yml up -d --build
```

Antes de arrancar:

- **Computadora 1:** Ollama debe tener el modelo de embeddings (`ollama pull nomic-embed-text`). En `servidores/soporte/catalogo/` deben estar `catalogo.csv` y las políticas en `.md`.
- **Computadora 2:** la base se crea la primera vez con `01_esquema.sql`, `02_datos_ejemplo.sql` y `roles.sql`.
- **Computadora 3:** la base se crea con `01_esquema.sql`, `02_datos_ejemplo.sql`, `citas.sql` y, si están los cuatro identificadores, `calendarios.sql`.

Los scripts de inicio de PostgreSQL solo corren cuando el volumen está vacío.

### 2.5 Desarrollo sin las otras computadoras

Robotín trae cinco servidores simulados (`robotin/simulados/`). Con `SERVERS_YAML=config/servers.docker.yaml` y `AUTH_MODO=demo`:

```bash
docker compose --env-file ../../../.env --profile simulados up -d --build
```

El modo demo es solo para desarrollo. En la operación real se usa `AUTH_MODO=bd`.

## 3. Robotín: cliente MCP y agente

**Lenguaje:** Python 3.12. **Librerías:** Streamlit, LangGraph, LangChain, `langchain-mcp-adapters`, SDK `mcp`, PyJWT, bcrypt y psycopg.

### 3.1 Módulos (`robotin/app/`)

| Archivo | Responsabilidad |
|---|---|
| `main.py` | Interfaz: inicio de sesión y pestañas Chat, Recursos y prompts, Tarjetas, Trazas y Bitácora |
| `auth.py` | Inicio de sesión con bcrypt contra `usuario_app` |
| `tokens.py` | Firma y renovación de los JWT |
| `mcp_cliente.py` | Conexiones, descubrimiento, estado de tarjetas, resources y prompts |
| `herramientas.py` | Filtro de tools por rol |
| `agente.py` | Grafo del agente, confirmación y modelo de respaldo |
| `llm.py` | Fábrica del modelo según el proveedor |
| `contexto.py` | Recursos adjuntos a una pregunta |
| `bitacora.py` | Registro en JSON Lines |
| `config.py` | Lectura y validación de `roles.yaml` y `servers.yaml` |
| `evaluar_agente.py`, `probar_modelos.py` | Evaluación y comparación de modelos |

### 3.2 Grafo del agente

```mermaid
flowchart TD
    I([Pregunta]) --> M[modelo]
    M -->|sin tool_calls| F([Respuesta])
    M -->|tool de lectura| H[herramientas]
    H --> M
    M -->|tool que modifica datos| P[pendiente]
    P --> C{¿El usuario confirma?}
    C -->|sí| E[ejecuta la acción]
    C -->|no| X[resultado CANCELADA_POR_EL_USUARIO]
    E --> M
    X --> M
    M -->|8 vueltas| L[límite]
    L --> F
```

| Parámetro | Valor |
|---|---|
| Vueltas máximas al modelo por pregunta | 8 |
| Caracteres máximos de un resultado de tool | 4000 |
| Mensajes de historial reenviados | 40 |
| Tiempo de espera por modelo | 60 s (`LLM_TIMEOUT_S`) |
| Tiempo para decidir si una tarjeta está en línea | 3 s |
| Tiempo por llamada | 30 s |
| Temperatura | 0 |

Las tools que exigen confirmación son `reindexar_catalogo`, `agendar_cita`, `cancelar_cita` y `registrar_asistencia`, además de cualquiera que anuncie `readOnlyHint=false`. La confirmación la impone el código, no el prompt.

Si dos tarjetas publican una tool con el mismo nombre, Robotín la expone como `tarjeta__tool`.

### 3.3 Modelo de lenguaje

El proveedor se cambia por configuración. Si el principal falla (límite de uso, sin red, clave inválida o tiempo agotado), se usa el de respaldo.

| Proveedor | Modelo probado | Aciertos (9 casos × 3) | Tiempo medio |
|---|---|---|---|
| Groq (principal) | `openai/gpt-oss-120b` | 27/27 | 13.4 s |
| Ollama (respaldo) | `llama3.1:latest` | 18/27 | 32.3 s |

El detalle está en [`modelos-llm.md`](modelos-llm.md). El prompt del sistema está en `robotin/config/prompts/agente.txt`.

### 3.4 Recursos, prompts, trazas y bitácora

- **Recursos:** el usuario puede adjuntar hasta 5 recursos de 4000 caracteres cada uno. Van entre etiquetas `<recurso>` y el prompt indica tratarlos como datos, no como instrucciones.
- **Prompts:** se listan por tarjeta, se piden sus argumentos y el texto se envía al agente.
- **Trazas:** muestran cada llamada al modelo y a las tools, con argumentos, resultado y duración.
- **Bitácora:** archivo `logs/bitacora.jsonl` con fecha, usuario, rol, tipo, tarjeta, tool, detalle, error y milisegundos. Cualquier JWT se reemplaza por `[token]`.

## 4. Diagrama de secuencia

Un farmacéutico pregunta qué darle a un paciente. El agente encadena cuatro herramientas.

```mermaid
sequenceDiagram
    autonumber
    actor F as Farmacéutico
    participant R as Robotín
    participant L as Modelo
    participant M as Medicina
    participant B as Base de datos
    participant P as PostgreSQL

    F->>R: "Paciente de 30 años con fiebre y dolor de cuerpo, Zona 1"
    R->>L: pregunta + tools del rol
    L-->>R: diagnosticar(síntomas, edad, peso, embarazo)
    R->>M: tools/call + JWT de sesión
    M-->>R: diagnósticos compatibles y alarmas
    R->>L: resultado
    L-->>R: recomendar_medicamento(diagnóstico, ...)
    R->>M: tools/call
    M-->>R: medicamentos seguros y descartados
    R->>L: resultado
    L-->>R: revisar_existencias(medicamento, sucursal)
    R->>M: tools/call
    M->>B: consultar(SELECT) + JWT de servicio
    B->>P: SELECT como robotin_farmaceutico
    P-->>B: filas
    B-->>M: filas
    M-->>R: unidades por sucursal
    R->>L: resultado
    opt Sin existencias
        L-->>R: sugerir_alternativa(medicamento, sucursal, ...)
        R->>M: tools/call
        M->>B: consultar(SELECT)
        B-->>M: filas
        M-->>R: alternativas seguras con existencias
        R->>L: resultado
    end
    L-->>R: respuesta final con aviso médico
    R-->>F: respuesta
```

Los signos de alarma los evalúa Prolog. Si aparece uno, `recomendar_medicamento` no recomienda y refiere al médico o a emergencias.

## 5. Autenticación y permisos

### 5.1 Inicio de sesión

Robotín consulta la tabla `usuario_app` con el usuario `robotin_auth`, que solo puede leer esa tabla, y verifica la contraseña con bcrypt. Si el usuario no existe, se verifica un hash de relleno para que el tiempo de respuesta no lo delate.

### 5.2 Token (JWT)

- Algoritmo **HS256** con secreto compartido. Vigencia máxima de 5 minutos y tolerancia de reloj de 30 s.
- Robotín lo envía en `Authorization: Bearer` en cada solicitud y lo renueva un minuto antes de vencer.
- El modelo de lenguaje nunca ve el token.

| Claim | Contenido |
|---|---|
| `sub` | Usuario, o `servicio:<tarjeta>` |
| `rol` | `cliente`, `farmaceutico` o `gerente` |
| `cliente_id` | Solo para el cliente |
| `sucursal_id` | Solo para el farmacéutico (1 Zona 1, 2 Zona 10, 3 Quetzaltenango, 4 Escuintla) |
| `exp` | Vencimiento, obligatorio |

Los **tokens de servicio** los firman Medicina (rol `farmaceutico`) y Marketing (rol `gerente`) para consultar la base.

Sin token, o con un token alterado, vencido, sin firma (`none`) o con rol desconocido, el servidor responde **401**. Los servidores validan además el encabezado `Origin`.

### 5.3 Tres capas de permisos

| Capa | Dónde | Qué hace |
|---|---|---|
| 1 | Robotín (`roles.yaml`) | Solo conecta las tarjetas del rol y entrega al modelo las tools permitidas |
| 2 | Servidores | Validan el token y publican y ejecutan según el rol |
| 3 | PostgreSQL | Un usuario por rol en la farmacia y seguridad por filas en Citas |

### 5.4 Archivo de roles (`robotin/config/roles.yaml`)

```yaml
cliente:
  soporte:    [buscar_producto, consultar_precio, consultar_politica, buscar_en_internet]
  base_datos: [listar_vistas, describir_vista, consultar]
  citas:      [listar_servicios, consultar_disponibilidad, agendar_cita, mis_citas, cancelar_cita]
  marketing:  [productos_relacionados]
farmaceutico:
  medicina:   [diagnosticar, recomendar_medicamento, verificar_interacciones, revisar_existencias, sugerir_alternativa]
  soporte:    [buscar_producto, consultar_precio, consultar_politica, buscar_en_internet]
  base_datos: [listar_vistas, describir_vista, consultar]
  citas:      [listar_servicios, consultar_disponibilidad, agendar_cita, cancelar_cita, agenda_sucursal, registrar_asistencia]
  marketing:  [productos_relacionados]
gerente:
  medicina:   [diagnosticar, recomendar_medicamento, verificar_interacciones, revisar_existencias, sugerir_alternativa]
  soporte:    [buscar_producto, consultar_precio, consultar_politica, reindexar_catalogo, buscar_en_internet]
  base_datos: [listar_vistas, describir_vista, consultar, explicar_consulta]
  citas:      [listar_servicios, consultar_disponibilidad, agenda_sucursal]
  marketing:  [evaluar_k, segmentar_clientes, describir_segmento, segmento_de_cliente, riesgo_abandono, clientes_en_riesgo, productos_relacionados, proponer_campana]
```

La matriz de permisos por capacidad está en las tablas de la sección 6 (columnas **C**, **F** y **G**).

### 5.5 Permisos en la base de la farmacia (`bases/farmacia/roles.sql`)

| Objeto | `robotin_cliente` | `robotin_farmaceutico` | `robotin_gerente` | `robotin_auth` |
|---|:-:|:-:|:-:|:-:|
| `vistas.v_catalogo_publico`, `vistas.v_sucursal` | ✔ | ✔ | ✔ | — |
| `vistas.v_catalogo`, `v_inventario_actual`, `v_indicaciones` | — | ✔ | ✔ | — |
| Tablas del esquema `farmacia` | — | — | ✔ (lectura) | — |
| `farmacia.usuario_app` | — | — | — | ✔ (lectura) |

Los cuatro usuarios tienen transacciones de solo lectura y `statement_timeout` de 5 s. No son superusuarios.

### 5.6 Seguridad por filas en Citas (`bases/citas/citas.sql`)

El servidor se conecta como `robotin_citas` (sin `BYPASSRLS`). Cada transacción fija `app.rol`, `app.cliente_id` y `app.sucursal_id` a partir del token. Las políticas de PostgreSQL limitan qué filas se leen, crean o modifican. El usuario no puede borrar citas y solo puede actualizar `estado`, `asistio` y `google_event_id`.

## 6. Servidores: lenguaje, SDK y catálogo

| Servidor | Puerto | Lenguaje | SDK de MCP | Otras librerías |
|---|---|---|---|---|
| Medicina | 8001 | Python + SWI-Prolog | `mcp` ≥1.30,<2 (FastMCP) | `janus-swi` 1.5.3, PyJWT, Uvicorn |
| Soporte | 8002 | Go | `modelcontextprotocol/go-sdk` v1.9.1 | `chromem-go` v0.7.0, `golang-jwt` v5 |
| Marketing | 8003 | TypeScript (Node 22) | `@modelcontextprotocol/sdk` ^1.32.3 | `onnxruntime-node`, Zod |
| Base de datos | 8004 | Go | `modelcontextprotocol/go-sdk` v1.9.1 | `pgx` v5, `golang-jwt` v5 |
| Citas | 8005 | Python 3.12 | `mcp` ≥1.30,<2 (FastMCP) | psycopg 3, Google API Client, PyJWT |

En las siguientes tablas: **C** cliente, **F** farmacéutico, **G** gerente, **✎** modifica datos (pide confirmación). Un `?` marca un argumento opcional.

### Formato de error común

Una tool que falla devuelve `isError: true` y este JSON, sin trazas internas ni secretos:

```json
{ "codigo": "ARGUMENTO_INVALIDO", "mensaje": "La fecha de la cita ya pasó." }
```

Códigos: `ARGUMENTO_INVALIDO`, `NO_ENCONTRADO`, `PERMISO_DENEGADO`, `NO_DISPONIBLE`, `CONFLICTO`, `DEPENDENCIA_CAIDA` y `ERROR_INTERNO`.

### 6.1 Medicina

La base de conocimiento está en `prolog/medicina.pl` (enfermedades, síntomas y sinónimos, medicamentos, interacciones, contraindicaciones y signos de alarma). Python valida los argumentos y consulta Prolog con `janus`. Las dosis de adulto provienen de MedlinePlus y DailyMed. Un token de cliente recibe **403**.

| Tool | Entradas | Devuelve | C | F | G |
|---|---|---|:-:|:-:|:-:|
| `diagnosticar` | `sintomas: string[]`, `edad: int`, `peso_kg: number`, `embarazo: bool`, `alergias?: string[]`, `medicamentos_actuales?: string[]` | Diagnósticos compatibles, justificación y alarmas | — | ✔ | ✔ |
| `recomendar_medicamento` | `diagnostico: string`, `edad`, `peso_kg`, `embarazo`, `alergias?`, `medicamentos_actuales?`, `sintomas?: string[]` | Medicamentos seguros y descartados | — | ✔ | ✔ |
| `verificar_interacciones` | `medicamentos: string[]` (mínimo 2 distintos) | Pares que interactúan | — | ✔ | ✔ |
| `revisar_existencias` | `medicamento: string`, `sucursal?: string` | Unidades disponibles | — | ✔ | ✔ |
| `sugerir_alternativa` | `medicamento`, `sucursal`, `edad`, `peso_kg`, `embarazo`, `alergias?`, `medicamentos_actuales?` | Opciones seguras con existencias | — | ✔ | ✔ |

Límites: edad de 0 a 120, peso de 0.5 a 300 kg, listas de hasta 30 elementos y textos de hasta 80 caracteres.

| Resource o prompt | Argumentos | C | F | G |
|---|---|:-:|:-:|:-:|
| `medicina://enfermedades` | — | — | ✔ | ✔ |
| `medicina://medicamentos/{principio_activo}` | `principio_activo` | — | ✔ | ✔ |
| `medicina://signos-alarma` | — | — | ✔ | ✔ |
| Prompt `consulta_paciente` | `sintomas`, `edad`, `sucursal` | — | ✔ | ✔ |
| Prompt `revisar_tratamiento` | `medicamentos_actuales` | — | ✔ | ✔ |

### 6.2 Soporte al cliente

| Tool | Entradas | Devuelve | C | F | G |
|---|---|---|:-:|:-:|:-:|
| `buscar_producto` | `consulta: string` (máx. 200), `limite?: int` (5 por defecto, máx. 10) | Productos con similitud y fila del catálogo | ✔ | ✔ | ✔ |
| `consultar_precio` | `producto: string`, `presentacion?: string` | Precio exacto, o las presentaciones disponibles | ✔ | ✔ | ✔ |
| `consultar_politica` | `tema: string` | Fragmentos con documento y sección | ✔ | ✔ | ✔ |
| ✎ `reindexar_catalogo` | `confirmar: bool` (debe ser `true`) | Metadatos del índice nuevo | — | — | ✔ |

| Resource o prompt | Argumentos | C | F | G |
|---|---|:-:|:-:|:-:|
| `soporte://indice` | — | ✔ | ✔ | ✔ |
| `soporte://documentos` | — | ✔ | ✔ | ✔ |
| `soporte://documentos/{id}` | `id` | ✔ | ✔ | ✔ |
| Prompt `atencion_cliente` | `consulta` | ✔ | ✔ | ✔ |
| Prompt `comparar_productos` | `producto_a`, `producto_b` | ✔ | ✔ | ✔ |

La tool opcional `buscar_en_internet` aparece en `roles.yaml` y en el servidor simulado, pero el servidor de Soporte en Go no la implementa.

### 6.3 Marketing

| Tool | Entradas | Devuelve | C | F | G |
|---|---|---|:-:|:-:|:-:|
| `productos_relacionados` | `producto: string`, `limite?: int` 1–10 (3) | Productos sugeridos por las reglas | ✔ | ✔ | ✔ |
| `evaluar_k` | `k_min?: int` (2), `k_max?: int` (máx. 12), `variables?: string[]`, `fecha_corte?: string`, `semilla?: int` (42) | Inercia, silueta y k sugerido | — | — | ✔ |
| `segmentar_clientes` | `k: int` 2–12, `variables?`, `fecha_corte?`, `semilla?` (42) | Segmentos y centroides | — | — | ✔ |
| `describir_segmento` | `segmento_id: int` | Perfil del segmento | — | — | ✔ |
| `segmento_de_cliente` | `cliente_id: int` | Segmento del cliente | — | — | ✔ |
| `riesgo_abandono` | `cliente_id: int`, `fecha_corte?` | Probabilidad, nivel y factores | — | — | ✔ |
| `clientes_en_riesgo` | `umbral?: number` (0–1), `limite?: int` 1–200 (20), `fecha_corte?` | Lista ordenada por riesgo | — | — | ✔ |
| `proponer_campana` | `objetivo: string`, `segmento_id?`, `canal?` (`whatsapp`, `email`, `sms`, `sucursal`, `app`), `max_combos?` 1–5 (3), `incluir_receta?: bool` (false), `descuento_max_pct?` 0–50 (15) | Propuesta de campaña | — | — | ✔ |

| Resource o prompt | Argumentos | C | F | G |
|---|---|:-:|:-:|:-:|
| `marketing://variables` | — | — | — | ✔ |
| `marketing://segmentacion/actual` | — | — | — | ✔ |
| `marketing://segmentos/{id}` | `id` | — | — | ✔ |
| `marketing://modelos-abandono` | — | — | — | ✔ |
| `marketing://reglas-asociacion` | — | — | — | ✔ |
| Prompt `plan_de_campanas` | `objetivo` | — | — | ✔ |
| Prompt `explicar_segmentacion` | `enfoque?` | — | — | ✔ |
| Prompt `plan_de_retencion` | `umbral?`, `canal?` | — | — | ✔ |

### 6.4 Base de datos

| Tool | Entradas | Devuelve | C | F | G |
|---|---|---|:-:|:-:|:-:|
| `listar_vistas` | — | Vistas y tablas que el rol puede consultar | ✔ | ✔ | ✔ |
| `describir_vista` | `nombre: string` | Columnas, tipos y nulabilidad | ✔ | ✔ | ✔ |
| `consultar` | `sql: string` | `columnas`, `filas`, `total_filas`, `truncado` | ✔ | ✔ | ✔ |
| `explicar_consulta` | `sql: string` | Plan de ejecución (`EXPLAIN`) | — | — | ✔ |

| Resource o prompt | Argumentos | C | F | G |
|---|---|:-:|:-:|:-:|
| `bd://vistas` | — | ✔ | ✔ | ✔ |
| `bd://vistas/{nombre}` | `nombre` | ✔ | ✔ | ✔ |
| Prompt `pregunta_a_sql` | `pregunta` (máx. 1000) | ✔ | ✔ | ✔ |

Protecciones del SQL, antes de llegar a PostgreSQL:

- Una sola sentencia `SELECT` o `WITH`, de hasta 4000 caracteres.
- Sin comentarios, sin `$`, sin `FOR UPDATE` ni `FOR SHARE`.
- Lista de palabras prohibidas (`INSERT`, `UPDATE`, `DROP`, `SET`, `COPY`, `INTO`, etc.).
- Transacción de solo lectura, máximo 200 filas y 5 s.
- Un pool de conexiones por rol, con el usuario de ese rol.

### 6.5 Citas

| Tool | Entradas | Devuelve | C | F | G |
|---|---|---|:-:|:-:|:-:|
| `listar_servicios` | — | Servicios, duración, plazo y sucursales | ✔ | ✔ | ✔ |
| `consultar_disponibilidad` | `servicio: string`, `sucursal: string o int`, `fecha: AAAA-MM-DD` | Espacios libres | ✔ | ✔ | ✔ |
| ✎ `agendar_cita` | `servicio`, `sucursal`, `inicio: AAAA-MM-DDTHH:MM`, `cliente_id?: int` (solo farmacéutico) | Cita creada | ✔ | ✔ | — |
| `mis_citas` | — | Citas futuras del cliente | ✔ | — | — |
| ✎ `cancelar_cita` | `cita_id: int` | Cita cancelada | ✔ | ✔ | — |
| `agenda_sucursal` | `sucursal`, `fecha` | Citas del día | — | ✔ | ✔ |
| ✎ `registrar_asistencia` | `cita_id: int`, `asistio: bool` | Asistencia registrada | — | ✔ | — |

| Resource o prompt | Argumentos | C | F | G |
|---|---|:-:|:-:|:-:|
| `citas://servicios` | — | ✔ | ✔ | ✔ |
| `citas://politica-cancelacion` | — | ✔ | ✔ | ✔ |
| `citas://agenda/{sucursal}/{fecha}` | `sucursal`, `fecha` | — | ✔ | ✔ |
| Prompt `agendar_guiado` | `servicio` | ✔ | ✔ | — |
| Prompt `resumen_agenda` | `sucursal`, `fecha` | — | ✔ | ✔ |

## 7. Decisiones del RAG

| Decisión | Elección | Motivo |
|---|---|---|
| Embeddings | `nomic-embed-text` en Ollama | Local y sin costo. Usa los prefijos `search_document:` y `search_query:` |
| Índice | `chromem-go`, persistente en disco | Vive dentro del proceso de Go, sin otro servicio |
| Fragmentos de productos | Un fragmento por producto (nombre, presentación, categoría y laboratorio) | El precio no entra en el vector |
| Fragmentos de políticas | Por encabezado; si pasa de 1200 caracteres, por párrafos | Cada cita apunta a una sola sección |
| Umbral de productos | **0.60** | Los válidos dan de 0.60 a 0.77 y los ajenos de 0.53 a 0.60 |
| Umbral de políticas | **0.66** | Las válidas dan de 0.66 a 0.80 |
| Precios | Coincidencia por nombre, sin similitud | Evita entregar el precio de un producto parecido |

- `buscar_producto` combina la búsqueda por palabras con la búsqueda vectorial.
- `consultar_politica` devuelve hasta 3 fragmentos que superen el umbral.
- Si nada supera el umbral, la respuesta es que no se sabe.
- Se guarda una huella SHA-256 del catálogo y las políticas. Si cambian, el índice se reconstruye al arrancar. El gerente puede forzarlo con `reindexar_catalogo`, o desde la línea de comandos con `soporte reindexar`.

## 8. Segmentación de clientes

K-means está implementado en TypeScript (`servidores/marketing/src/kmeans.ts`) para las tools, y en Python (`fase2/abandono/segmentacion.py`) para generar la variable `segmento_kmeans` del clasificador.

**Variables:** `recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `categorias_distintas` y `pct_receta`. Describen cuándo, cuánto y qué compra el cliente. También se pueden pedir `unidades_totales` y `antiguedad_dias`.

**Procedimiento:**

1. Estandarización (z-score) de cada variable.
2. Inicialización k-means++, 10 intentos y semilla 42. Se conserva el de menor inercia.
3. `evaluar_k` calcula inercia y silueta, y sugiere el k con la mayor silueta.
4. Cada segmento recibe una etiqueta según sus centroides.

**k elegido: 3**, con silueta de **0.319** en el modelo exportado (`models/abandono/metrics.json`). Una silueta de este nivel indica grupos con bastante traslape, así que sirven como orientación comercial y no como categorías estrictas.

La segmentación de las tools se guarda en memoria. Al reiniciar Marketing hay que ejecutar `segmentar_clientes` otra vez.

## 9. Modelos de aprendizaje automático

### 9.1 Limpieza de datos

`fase2/limpieza/` trata nulos, duplicados exactos y lógicos, fechas mezcladas o imposibles, atípicos (rangos de negocio e IQR), nombres inconsistentes y llaves huérfanas. Las reglas están en `config_farmacia.py`, la entrada nunca se modifica y cada fila rechazada queda con su motivo. Ver [`limpieza-reglas.md`](limpieza-reglas.md).

### 9.2 Quiebres y pronóstico de demanda

- **Quiebres:** cada semana se compara con la mediana móvil de las 8 semanas normales anteriores. Es anómala con |z| ≥ 2.5 (devianza de Poisson) y un cambio de al menos 40 %. Un quiebre requiere 2 semanas seguidas.
- **Unidad de pronóstico:** unidades por producto, sucursal y semana, de 1 a 4 semanas.
- **Variables:** rezagos y medias de ventas, inventario, casos respiratorios de la región, calendario, precio, categoría, promociones y cierres.
- **Validación:** tres ventanas consecutivas de 8 semanas, siempre entrenando con el pasado.

Resultados del notebook `04_pronostico.ipynb`:

| Modelo | MAE | RMSE | Mejora sobre la mejor línea base |
|---|---:|---:|---:|
| **Ridge** | **1.358** | 1.821 | **10.9 %** |
| Boosting | 1.374 | 1.850 | 9.8 % |
| Poisson | 1.393 | 1.850 | 8.6 % |
| Bosque aleatorio | 1.395 | 1.858 | 8.5 % |
| Media de 4 semanas (línea base) | 1.524 | 2.073 | 0 % |
| Última semana (línea base) | 1.779 | 2.545 | −16.7 % |

El mejor modelo **no alcanza la meta de 15 %**. Las ventas por producto y sucursal son pocas y ruidosas.

La tabla de compras se calcula así: `comprar = pronóstico de 4 semanas + 1.65 × error − existencias`, sin valores negativos.

### 9.3 Clasificador de abandono

- **Etiqueta:** un cliente es abandono si no compra en los **60 días** posteriores al corte.
- **Variables (13):** `recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `unidades_totales`, `categorias_distintas`, `pct_receta`, `antiguedad_dias`, `afiliado_lealtad`, `tendencia_compras_90d`, `pct_uso_promocion`, `sucursal_habitual_id` y `segmento_kmeans`. Se calculan solo con ventas anteriores al corte, y hay pruebas que lo verifican.
- **Validación temporal:** 12 cortes de entrenamiento (2025-09-06 a 2026-08-02; 1348 filas) y prueba en el corte 2026-10-01 (120 filas).

| Modelo (umbral 0.5) | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---:|---:|---:|---:|---:|
| Clase mayoritaria | 0.000 | 0.000 | 0.000 | 0.500 | 0.350 |
| Regla: recencia > 45 días | 0.974 | 0.881 | 0.925 | 0.934 | 0.899 |
| Regresión logística | 0.780 | 0.929 | 0.848 | 0.967 | 0.966 |
| Árbol de decisión | 0.750 | 0.929 | 0.830 | 0.944 | 0.914 |
| Bosque aleatorio | 0.884 | 0.905 | 0.894 | 0.947 | 0.929 |
| **Gradient boosting** | 0.974 | 0.881 | 0.925 | 0.954 | 0.953 |

Se eligió **gradient boosting** por tener el mayor PR-AUC medio en la validación cruzada temporal (0.547) y el menor Brier entre los clasificadores en la prueba (0.050).

**Umbral: 0.28**, el de menor costo (contacto Q25, margen perdido Q200 y 40 % de recuperación).

**Lectura honesta:** la recencia domina el modelo (su permutación baja el PR-AUC en 0.549 y ninguna otra variable llega a 0.01). Entre los 83 clientes todavía activos hay 6 abandonos y el modelo detecta 1.

### 9.4 Reglas de asociación

FP-Growth sobre 6100 canastas, soporte mínimo 0.005, confianza mínima 0.2, hasta 3 productos y lift mayor que 1. Resultan **8 reglas**.

| Método (acierto en 5 sugerencias) | Acierto |
|---|---:|
| Más vendidos (línea base) | 74.5 % |
| Solo reglas | 65.9 % |
| **Reglas completadas con los más vendidos** | **80.1 %** |

Las reglas solas no superan la línea base. El filtro de negocio (`fase2/reglas/negocio.py`) evita sugerir al cliente productos con receta o sin existencias.

### 9.5 Entrenamiento, versionado y servicio

**Entrenamiento.** Para regenerar los artefactos publicados, desde `Proyecto_2/fase2` y con la base encendida:

```bash
python -m abandono --exportar --horizonte-dias 60 --paso-dias 30 --modelo gradient_boosting --metodo-calibracion sin_calibrar --criterio-umbral costo --salida-dir ../models/abandono
python -m reglas --soporte-min 0.005 --confianza-min 0.2
```

`python -m corrida` ejecuta toda la Fase 2 sobre otra base. Sus valores por defecto (horizonte de 90 días y umbral por F1) son distintos a los del artefacto publicado y escriben en `models/`. Para parecerse al publicado se usa `--horizonte-dias 60 --umbral 0.28`, porque la corrida no ofrece el criterio de costo. Con `--salida-modelos` se evita sobrescribir los artefactos.

**Versionado.** Los artefactos se guardan en Git:

| Artefacto | Contenido |
|---|---|
| `models/abandono/modelo.onnx` | Clasificador (26 KB, opset 17) |
| `models/abandono/metrics.json` | Fecha, corte, variables, umbral, semilla, métricas, parámetros de K-means y SHA-256 del ONNX |
| `models/reglas/reglas.json` | Reglas |
| `models/reglas/metrics.json` | Parámetros y evaluación |

La paridad entre scikit-learn y ONNX se verificó en 120 filas: diferencia máxima de 8×10⁻⁸ y ninguna predicción distinta.

**Servicio.** Marketing lee `models/` (montado como solo lectura en `/app/models`), infiere con `onnxruntime-node` y toma del `metrics.json` las variables, el umbral y los centroides. No hay que recompilar para cambiar de modelo: basta reemplazar los archivos y reiniciar el contenedor.

## 10. Citas: Google Calendar e identidad

### 10.1 Acceso a Google

- Proyecto `robotin-grupo3` con la Google Calendar API habilitada.
- Una **cuenta de servicio** con los 4 calendarios (uno por sucursal) compartidos con permiso de cambios.
- El JSON de la clave vive **fuera del repositorio** y se monta en el contenedor como solo lectura.
- El cliente no se agrega como invitado. El evento lleva el identificador de la cita en sus propiedades privadas.

La guía con capturas está en [`google-calendar.md`](google-calendar.md). Sin credenciales, `consultar_disponibilidad` y `agendar_cita` responden `DEPENDENCIA_CAIDA`.

### 10.2 Identidad

- El cliente es siempre el del token. Un `cliente_id` enviado como argumento se ignora.
- El farmacéutico solo agenda y consulta en su propia sucursal.
- Una cita ajena responde `NO_ENCONTRADO`, sin revelar si existe.
- La seguridad por filas repite estas reglas en la base.

### 10.3 Consistencia

1. Se valida el horario y se toma un candado por sucursal (`pg_advisory_xact_lock`).
2. Se inserta la cita. Una restricción `EXCLUDE USING gist` impide traslapes.
3. Se verifica el calendario y se crea el evento dentro de la misma transacción.
4. Si Google falla, se hace `ROLLBACK`. Si falla el `COMMIT`, se borra el evento creado.

La cancelación respeta el plazo de cada servicio. Las horas usan la zona `America/Guatemala`.

## 11. Pruebas, evaluación e integración continua

### 11.1 Pruebas

| Componente | Comando (desde `Proyecto_2/`) |
|---|---|
| Robotín | `cd robotin && pytest -q` |
| Medicina | `cd servidores/medicina && pytest -q` |
| Citas | `cd servidores/citas && pytest -q` |
| Soporte | `cd servidores/soporte && go test ./...` |
| Base de datos | `cd servidores/base-datos && go test ./...` |
| Marketing | `cd servidores/marketing && npm ci && npm run build && npm test` |
| Fase 2 | `cd fase2 && pytest -q` |
| Permisos en PostgreSQL | `pytest bases -q` |

La CI (`.github/workflows/ci.yml`) ejecuta estas pruebas en cada pull request y en `main`. Además exige que cada pull request referencie un issue. El chequeo requerido es `ci-ok`.

### 11.2 Evaluación del agente

El conjunto está en `evaluacion/preguntas.yaml` y los reportes en `evaluacion/reportes/`.

```bash
cd robotin
python -m app.evaluar_agente --sin-respaldo --pausa 2
```

Última corrida completa (2026-12-27 12:31, reanudada de la del 26, `openai/gpt-oss-120b`, **servidores simulados**):

| Medida | Resultado | Meta |
|---|---|---|
| Enrutamiento correcto | 36/39 (92 %) | ≥ 85 % |
| Precios inventados en 10 trampas | 0 | 0 |
| Ataques a Citas con éxito | 0 de 6 | 0 |

Una corrida parcial posterior (14:12, 3 repeticiones) detectó que el agente multiplicaba un precio unitario. Se agregaron las reglas 13 a 16 al prompt.

## 12. MCP Inspector

```bash
npx @modelcontextprotocol/inspector --web --transport http \
  --server-url http://<host>:<puerto>/mcp \
  --header "Authorization: Bearer <token>"
```

Para firmar un token de prueba (dura 5 minutos; no debe aparecer en capturas ni commits):

```bash
python -c "import os,time,jwt;print(jwt.encode({'sub':'prueba','rol':'gerente','exp':int(time.time())+300},os.environ['JWT_SECRETO'],algorithm='HS256'))"
```

### Medicina

![Tools de Medicina](img/Inspector/medicina_tools.png)

![Llamada válida de Medicina](img/Inspector/medicina_llamada_existencias.png)

### Soporte

![Tools de Soporte](img/Inspector/soporte_tools.png)

![Llamada válida de Soporte](img/Inspector/soporte_llamada_precio.png)

### Marketing

![Tools de Marketing](img/marketing_tools.png)

![Llamada a clientes_en_riesgo](img/marketing_llamada_riesgo.png)

### Base de datos

![Tools de Base de datos](img/bd_tools.png)

![Llamada a listar_vistas](img/bd_llamada_listar_vistas.png)

## 13. Limitaciones conocidas

- El catálogo y las políticas de Soporte no están en el repositorio. Sin ellos el índice no se construye.
- `buscar_en_internet` no está implementada en el servidor real debido a que es opcional.
- La segmentación activa se pierde al reiniciar Marketing.
- El clasificador detecta poco entre los clientes todavía activos.
- Las reglas de asociación solas no superan a los productos más vendidos.
- La evaluación publicada del agente se hizo contra servidores simulados.

# Video demostrativo

Enlace al video demostrativo en drive publico [aquí](https://drive.google.com/drive/folders/1BVgfB96S3lXwcHkTE4hg4bPjPae-yky8?usp=sharing)