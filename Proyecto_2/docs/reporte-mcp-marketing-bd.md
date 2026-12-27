# Reporte de verificación en MCP Inspector — Marketing y Base de datos

* **Fecha de verificación:** 2026-12-27
* **Herramienta utilizada:** MCP Inspector `v2.21.0` (transporte `Streamable HTTP`, autenticación `Authorization: Bearer <JWT HS256>`)
* **Nodo evaluado:** Computadora 2 (`farmacia-db` PostgreSQL 16 + `base-datos` Go `:8004` + `marketing` Node/TS `:8003`)
* **Estado de los datos:** Reales desde `farmacia-db` (`datos_simulados: false`)
* **Issue relacionado:** `#72` (`[Docs] Capturas de MCP Inspector (Marketing y Base de datos)`)
* **Rama:** `docs/72-capturas-mcp-inspector`
* **Nota de seguridad:** Ninguna captura expone `JWT_SECRETO`, contenido de `.env` ni el encabezado `Authorization`.

---

## 1. Resumen de verificación

| Servidor MCP | URL | Versión protocolo | Estado en Inspector | Resultado verificado |
| :--- | :--- | :--- | :--- | :--- |
| **`robotin-marketing`** | `http://127.0.0.1:8003/mcp` | `MCP 2025-11-25` | `Connected` (`139ms`) | **8 tools** (rol `gerente`), **4 resources** + **1 template**, **3 prompts**, inferencia ONNX en vivo y manejo de errores estructurados. |
| **`robotin-base-de-datos`** | `http://127.0.0.1:8004/mcp` | `MCP 2025-11-25` | `Connected` (`80ms` / `98ms`) | **3 tools** visibles con rol `cliente` (`consultar`, `describir_vista`, `listar_vistas`), confirmando el filtrado por rol sin `explicar_consulta`. |

---

## 2. Servidor `robotin-marketing` (`http://127.0.0.1:8003/mcp`)

### 2.1 Conexión por Streamable HTTP

![Conexión a Marketing en MCP Inspector](./img/conectando%20marketing.png)

* La tarjeta **Marketing** aparece conectada a `http://127.0.0.1:8003/mcp` con transporte `Streamable HTTP` y protocolo `MCP 2025-11-25` (`Connected (139ms)`).
* En el panel de protocolo se confirman en verde (`OK`) las solicitudes iniciales: `NOTIFICATIONS/INITIALIZED`, `RESOURCES/LIST` (`52ms`), `TOOLS/LIST` (`53ms`), `PROMPTS/LIST` (`55ms`) y `RESOURCES/TEMPLATES/LIST` (`55ms`).

### 2.2 Listado de herramientas (`Tools (8)`) — Rol `gerente`

![Listado de 8 herramientas de Marketing](./img/marketing_tools.png)

Con token de rol `gerente` se exponen las **8 herramientas** esperadas:

1. `clientes_en_riesgo` — Clientes en riesgo de abandono
2. `describir_segmento` — Describir segmento
3. `evaluar_k` — Evaluar K (K-means)
4. `productos_relacionados` — Productos relacionados
5. `proponer_campana` — Proponer campaña
6. `riesgo_abandono` — Riesgo de abandono
7. `segmentar_clientes` — Segmentar clientes (K-means)
8. `segmento_de_cliente` — Segmento de cliente

### 2.3 Ejecución real de `clientes_en_riesgo`

![Ejecución real de clientes_en_riesgo](./img/marketing_llamada_riesgo.png)

* **Argumentos enviados:** `limite = 5`, `fecha_corte = "2026-10-01"`.
* **Respuesta (`150 ms`, `OK`):**
  * `"datos_simulados": false`
  * `"fecha_referencia": "2026-10-01"`
  * `"fecha_corte": "2026-10-01"`
  * `"fecha_corte_modelo": "2026-10-01"`
  * `"modelo": "gradient_boosting"`, `"umbral": 0.28`
  * `"total_evaluados": 120`, `"total_en_riesgo": 38`
  * `"variables_usadas"`: las **13 variables** (`recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `unidades_totales`, `categorias_distintas`, `pct_receta`, `antiguedad_dias`, `afiliado_lealtad`, `tendencia_compras_90d`, `pct_uso_promocion`, `sucursal_habitual_id`, `segmento_kmeans`).
  * Primer cliente retornado: `cliente_id: 91`, `"Ana López"`, municipio `"Mixco"`, `probabilidad: 0.9631`, `"nivel_riesgo": "alto"`, `recencia_dias: 271`, `frecuencia: 29`, `monto_total: 2329`, `segmento_id: 1` (`"Ocasionales de bajo gasto"`).

### 2.4 Manejo de error estructurado (`riesgo_abandono`)

![Error controlado en riesgo_abandono](./img/marketing_tool_invalida.png)

* **Argumentos enviados:** `cliente_id = 99999` (inexistente).
* **Respuesta (`74 ms`, `Tool Error` controlado):**

  ```json
  {"codigo":"NO_ENCONTRADO","mensaje":"No se encontró el cliente 99999 con historial de compras."}
  ```
* Confirma que el servidor no devuelve excepciones sin controlar y responde con el formato estándar de error (`codigo` + `mensaje`).

### 2.5 Recursos y plantillas (`Resources`: 4 URIs + 1 template)

#### `marketing://modelos-abandono`

![Lectura de marketing://modelos-abandono](./img/marketing_resource.png)

* En el panel izquierdo se listan las **4 URIs** (`Variables de segmentación y abandono`, `Segmentación actual`, `Modelo de abandono`, `Reglas de asociación`) y **1 template** (`Detalle de segmento`).
* La lectura de `marketing://modelos-abandono` (`35ms`, `OK`, `application/json`) devuelve:
  * `"disponible": true`
  * `"modelo": "gradient_boosting"`
  * `"fecha_corte": "2026-10-01"`
  * `"umbral": 0.28`
  * Las **13 variables** del modelo y su bloque de `"metricas"` (`"generado": "2026-12-27T05:08:11Z"`).

#### `marketing://variables`

![Lectura de marketing://variables](./img/marketing_resources.png)

* La lectura de `marketing://variables` (`16ms`, `OK`, `application/json`) expone `segmentacion.variables_por_defecto` (`recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `categorias_distintas`, `pct_receta`) y el catálogo descriptivo con unidades (`días`, `compras`, `GTQ`, `unidades`, `categorías`, `proporción`).

### 2.6 Prompts (`Prompts (3)`)

Se verifican los **3 prompts** publicados: `Plan de campañas`, `Explicar segmentación` y `Plan de retención`.

#### `explicar_segmentacion`

![Ejecución del prompt explicar_segmentacion](./img/marketing_prompt.png)

* Ejecución `PROMPTS/GET explicar_segmentacion` (`31ms`, `OK`): devuelve las instrucciones para consultar `marketing://variables` y `marketing://segmentacion/actual`, usar `describir_segmento` y reportar inercia, silueta, variables y fecha de referencia.

#### `plan_de_retencion`

![Ejecución del prompt plan_de_retencion](./img/marketing_prompts.png)

* Ejecución `PROMPTS/GET plan_de_retencion` (`18ms`, `OK`): devuelve las instrucciones para revisar `marketing://modelos-abandono`, llamar a `clientes_en_riesgo`, cruzar con `describir_segmento` / `segmento_de_cliente` y respaldar acciones con `proponer_campana`.

---

## 3. Servidor `robotin-base-de-datos` (`http://127.0.0.1:8004/mcp`)

### 3.1 Conexión por Streamable HTTP

![Conexión a Base de datos en MCP Inspector](./img/conectando%20base%20datos.png)

* La tarjeta **base-de-datos** aparece conectada a `http://127.0.0.1:8004/mcp` con transporte `Streamable HTTP` y protocolo `MCP 2025-11-25` (`Connected (80ms)`).

### 3.2 Filtrado por rol en `Tools (3)` — Rol `cliente`

![Herramientas de Base de datos para rol cliente](./img/bd_cliente_tools.png)

Con token de rol `cliente`, `robotin-base-de-datos` expone únicamente **3 herramientas**:

1. `consultar`
2. `describir_vista`
3. `listar_vistas`

La herramienta administrativa `explicar_consulta` queda oculta para el rol `cliente`, evidenciando el control de acceso por rol en el servidor MCP.

### 2.3 Herramientas disponibles (`Tools`) — Rol `gerente`
Con el rol `gerente` se exponen las **4 herramientas** esperadas (`consultar`, `describir_vista`, `explicar_consulta` y `listar_vistas`).

![Listado de 4 herramientas de Base de datos para rol gerente](./img/bd_tools.png)

### 2.4 Esquema de parámetros (`describir_vista`)
Revisión del esquema de entrada de la herramienta seleccionada en MCP Inspector (`[pendiente de captura real]`).

![Esquema de herramienta en Base de datos](./img/bd_tool_esquema.png)

### 2.5 Ejecución de `listar_vistas`
Llamada a `listar_vistas` devolviendo las vistas disponibles de `farmacia-db` (`[pendiente de captura real]`).

![Ejecución de listar_vistas en Base de datos](./img/bd_llamada_listar_vistas.png)

### 2.6 Manejo de errores / consulta inválida
Ejecución con consulta SQL no permitida o inválida para verificar el rechazo estructurado (`[pendiente de captura real]`).

![Error estructurado en Base de datos](./img/bd_tool_invalida.png)
