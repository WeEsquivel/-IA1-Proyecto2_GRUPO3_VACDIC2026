# Guía de defensa · Integrante 2 · Angel Alvarado

* **Usuario de GitHub:** alvarado-angel
* **Componentes míos:** Servidor MCP de Marketing (`marketing`, TypeScript), Servidor MCP de Base de datos (`base-datos`, Go), modelo de abandono regenerado (60 días, 13 variables, ONNX), CI/CD (`.github/workflows/ci.yml`) y despliegue Docker de Computadora 2 (`farmacia-db`, `base-datos`, `marketing`).
* **Última actualización:** 2026-12-27

---

## Componente: Servidor MCP Marketing y Modelo de Abandono (TypeScript / Python + ONNX)

### 1. Qué hace, en tres frases

Expone herramientas, recursos y prompts MCP por Streamable HTTP (puerto `8003`) para recomendaciones de productos, segmentación K-means, predicción de riesgo de abandono y propuestas de campaña. Recibe peticiones autenticadas con JWT HS256 (sin `iat` obligatorio), consulta el perfil histórico de clientes al servidor `base-datos` (`:8004`) y ejecuta inferencia local con `modelo.onnx`. Devuelve respuestas filtradas estrictamente por rol: `cliente` y `farmaceutico` solo ven `productos_relacionados`, mientras que `gerente` accede a las 8 herramientas y al recurso `marketing://modelos-abandono`.

### 2. Mapa de archivos

| Archivo | Qué contiene |
| --- | --- |
| `Proyecto_2/servidores/marketing/src/clienteBd.ts` | Cliente MCP hacia `base-datos` (`:8004`) y función `construirConsultaClientes` que arma el SQL de las 13 variables paginado. |
| `Proyecto_2/servidores/marketing/tests/clienteBd_sql.test.ts` | Prueba de regresión en `vitest` que asegura que el SQL no supere los `4000` caracteres ni duplique `ref` o el `SELECT` final. |
| `Proyecto_2/models/abandono/modelo.onnx` | Modelo Gradient Boosting exportado a ONNX (`26,497` bytes) con `zipmap = false`, entrada `float_input` y salidas `label`/`probabilities`. |
| `Proyecto_2/models/abandono/metrics.json` | Metadatos del modelo (`gradient_boosting`, `fecha_corte: 2026-10-01`, `umbral: 0.28`, lista de 13 variables). |
| `Proyecto_2/fase2/abandono/requirements-export.txt` | Dependencias (`skl2onnx`, `onnx`, `onnxruntime`) para ejecutar las pruebas de exportación y paridad ONNX. |
| `decisiones_retencion_combos.md` | Entregable documental con las 13 variables, `umbral = 0.28`, `K = 3`, `modelo.onnx` y paridad `8e-08`. |

### 3. Recorrido

1. Llega una petición `POST /mcp` al puerto `8003` con cabecera `Authorization: Bearer <JWT>`.
2. El servidor valida firma HS256 con `JWT_SECRETO`, expiración (máximo `5` minutos, tolerancia `30` s) y el claim `rol` (`cliente`, `farmaceutico` o `gerente`).
3. Para herramientas de riesgo o segmentación (`clientes_en_riesgo`, `riesgo_abandono`, `evaluar_k`, `segmentar_clientes`), `crearClienteBdMcp` firma un token interno de servicio (`sub: "servicio:marketing"`, `rol: "gerente"`) y llama a `consultar` en `base-datos` (`:8004`).
4. `construirConsultaClientes` genera una única sentencia `WITH` con las CTEs `ref`, `ventas_cli`, `tend_cli`, `suc_cli` y `detalle_cli` (paginada con `LIMIT 200 OFFSET N` y longitud `<= 4000` caracteres).
5. `base-datos` valida la consulta contra `maxLongitudSQL = 4000`, la ejecuta en `farmacia-db` (PostgreSQL 16) y devuelve el JSON con las 13 variables por cliente (`120` clientes reales).
6. Marketing ejecuta inferencia con `onnxruntime-node` sobre `/app/models/abandono/modelo.onnx`, aplica `umbral = 0.28` y devuelve el resultado en JSON (sin datos simulados).

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| Eliminar cola SQL duplicada en `clienteBd.ts` | Había un resto del query anterior pegado tras `CROSS JOIN ref` que superaba `maxLongitudSQL = 4000` de `base-datos` y causaba `ARGUMENTO_INVALIDO` en 4 tools. | SQL bajó a `3438` chars (sin corte) y `3428` chars (con `2026-10-01`). |
| Quitar `FROM farmacia.venta` en CTE `ref` con `fecha_corte` | Con `fecha_corte` fijo, `SELECT CAST('...' AS date) FROM farmacia.venta` devolvía una fila por venta y duplicaba clientes en el `CROSS JOIN ref`. | `clientes_en_riesgo (2026-10-01)` devolvió `120` evaluados y `38` en riesgo (paridad exacta con Python: `TP=37 + FP=1 = 38`). |
| Omitir `iat` obligatorio en los JWT | Evitar rechazos por desfase de reloj entre las computadoras del equipo (`robotin/app/tokens.py` y `token.go` ya lo omiten). | Tokens sin `iat` devuelven `HTTP 200` en `initialize`. |
| Modelo Gradient Boosting en ONNX | Ejecución ligera en Node sin depender de un servicio Python en tiempo de inferencia. | `26,497` bytes, `13` variables, horizonte `60` días, `umbral = 0.28`, paridad `8e-08`. |

### 5. Preguntas probables del tutor

**¿Por qué `clientes_en_riesgo` fallaba en vivo si los tests unitarios de `vitest` pasaban?** Respuesta: Porque los tests unitarios simulaban la respuesta de `base-datos` y no pasaban por la validación real `maxLongitudSQL = 4000` de `servidor.go`. Al probar en vivo contra el contenedor de `base-datos`, apareció un bloque SQL duplicado en `clienteBd.ts` que rompía el límite de `4000` caracteres.

**¿Cómo garantizas que `cliente` no acceda a datos sensibles ni a modelos de abandono?** Respuesta: Cada servidor valida el `rol` dentro del JWT HS256 antes de exponer herramientas y recursos. En `marketing`, `cliente` únicamente ve `productos_relacionados` (`1` tool), mientras que `gerente` ve las `8` tools y `marketing://modelos-abandono`.

### 6. Recetas de cambio en vivo

#### Receta: Verificar y proteger el límite SQL de `construirConsultaClientes`

* **Archivos que se tocan:** `Proyecto_2/servidores/marketing/src/clienteBd.ts`, `Proyecto_2/servidores/marketing/tests/clienteBd_sql.test.ts`
* **Pasos:**
  1. Editar la consulta dentro de `construirConsultaClientes` cuidando que `ref` use `FROM farmacia.venta` **solo** cuando no se recibe `fecha_corte`.
  2. Ejecutar `npm run build` y `npm test` dentro de `Proyecto_2/servidores/marketing`.
* **Cómo comprobar que funcionó:**

  ```powershell
  cd Proyecto_2\servidores\marketing
  npm run build
  node --input-type=module -e "import { construirConsultaClientes } from './dist/clienteBd.js'; for (const fc of [undefined, '2026-10-01']) { console.log(fc ?? 'sin-corte', 'len=', construirConsultaClientes(200, 0, fc).length); }"
  npm test
  ```
* **Qué debería verse:** `sin-corte len= 3438`, `2026-10-01 len= 3428` y `vitest run` en verde (`6` archivos, `60` tests contando `clienteBd_sql.test.ts`).
* **Errores comunes:** Superar los `4000` caracteres (`ARGUMENTO_INVALIDO` desde `base-datos`) o volver a duplicar filas en `CROSS JOIN ref`.

### 7. Cómo ejecutar y diagnosticar

```powershell
# Levantar toda la Computadora 2
cd C:\Users\alvar\proyectos\p2_ia1\Proyecto_2\despliegue\computadora-2
docker compose --env-file ../../../.env up -d --build

# Ver estado y logs en vivo
docker compose --env-file ../../../.env ps
docker compose --env-file ../../../.env logs -f --tail 20 base-datos marketing

# Confirmar modelo montado en marketing
docker compose --env-file ../../../.env exec marketing ls -la /app/models/abandono
```

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| `ARGUMENTO_INVALIDO: máximo 4000 caracteres` | La consulta SQL de `clienteBd.ts` creció o se duplicó. | `clienteBd.ts` (`construirConsultaClientes`) y `base-datos/servidor.go:27`. |
| `401` incluso con token válido | `JWT_SECRETO` distinto entre `.env` de Robotín y Comp 2, o desfase de reloj `> 30` s. | `.env` (`JWT_SECRETO`) y sincronización de hora en Windows. |
| Timeout desde PC de Robotín | Alguno no está en la misma tailnet o Firewall bloquea puerto. | `tailscale status` y reglas `Robotin MCP 8003/8004 (Tailscale)`. |

---

## Componente: CI/CD (`.github/workflows/ci.yml`)

### 1. Qué hace, en tres frases

Ejecuta automáticamente en cada PR hacia `main` las validaciones de Python (`pytest` y `limpieza`), Go (`go-test`), TypeScript (`vitest`), permisos y referencia al issue (`referencia-issue`). Antes del ajuste de #65, `limpieza` saltaba la prueba de exportación ONNX y `vitest` no ejecutaba `tsc`. Con el cambio mínimo en `ci.yml`, ahora se valida tanto la compilación TypeScript como la paridad ONNX sin alterar `node-version: "20"`.

### 2. Mapa de archivos

| Archivo | Qué contiene |
| --- | --- |
| `.github/workflows/ci.yml` | Pipeline completo de CI; jobs modificados: `vitest` y `limpieza`. |
| `Proyecto_2/fase2/abandono/requirements-export.txt` | Dependencias ONNX instaladas solo en el job `limpieza` para no engordar `fase2/requirements.txt`. |

### 3. Recorrido

1. Se abre o actualiza un PR contra `main` con `Closes #N` en la descripción (`referencia-issue`).
2. El job `vitest` corre `npm ci`, `npm run build` (`tsc`) y `npm test` (`vitest run`) en `servidores/marketing`.
3. El job `limpieza` instala `requirements.txt`, `abandono/requirements-export.txt` y `pytest`, y ejecuta toda la suite de Fase 2 sin saltar `test_abandono_exportacion.py`.
4. Si `pytest`, `go-test`, `vitest`, `limpieza`, `permisos` y `referencia-issue` pasan, `ci-ok` queda en verde.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| Instalar `abandono/requirements-export.txt` solo en `ci.yml` | Evita que `test_abandono_exportacion.py` se salte por `importorskip` sin engordar `fase2/requirements.txt`. | Pasó de `208 passed, 1 skipped` a `209 passed, 22 warnings` (`0 skipped`) en `30.61s`. |
| Agregar `npm run build` antes de `npm test` en `vitest` | `vitest run` no sustituye al compilador `tsc`; así se detectan errores de tipos antes del `Dockerfile`. | `58/58` tests + `tsc` limpio en `node:20-bookworm` (`v20.20.2`). |
| Mantener `node-version: "20"` | Evita desalinear el entorno del grupo cuando `onnxruntime-node` ya funciona en Node 20 y 22. | Validado en `node:20-bookworm` (`vitest`) y `node:22-slim` (Docker). |

### 5. Preguntas probables del tutor

**¿Por qué no corregiste los `22` `Pandas4Warning` en el PR #65?** Respuesta: Porque esos avisos (`Series.dt.weekday`) están en `pipeline/explicar.py` y `pipeline/datos.py`, fuera del alcance de `marketing`, `abandono` y `ci.yml`. Mantener el PR enfocado evita mezclar cambios no relacionados.

### 6. Recetas de cambio en vivo

#### Receta: Probar el job `limpieza` con ONNX en Docker (igual que en CI)

* **Archivos que se tocan:** ninguno (solo verificación).
* **Pasos:**
  1. Ejecutar el contenedor `python:3.12-slim` montando el repo en modo lectura (`/repo:ro`).
  2. Instalar `requirements.txt`, `abandono/requirements-export.txt` y `pytest`, y correr `pytest -q`.
* **Cómo comprobar que funcionó:**

  ```powershell
  $raiz = "C:\Users\alvar\proyectos\p2_ia1"
  docker run --rm -v "${raiz}:/repo:ro" -w /repo/Proyecto_2/fase2 -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim bash -lc '
    set -e
    python -m pip install -q --root-user-action=ignore --upgrade pip
    [ -f requirements.txt ] && pip install -q --root-user-action=ignore -r requirements.txt
    [ -f abandono/requirements-export.txt ] && pip install -q --root-user-action=ignore -r abandono/requirements-export.txt
    pip install -q --root-user-action=ignore pytest
    pytest -q -o cache_dir=/tmp/pytest_cache
  '
  ```
* **Qué debería verse:** `209 passed, 22 warnings` sin ningún `skipped`.
* **Errores comunes:** Olvidar `requirements-export.txt`, lo cual vuelve a mostrar `208 passed, 1 skipped`.

### 7. Cómo ejecutar y diagnosticar

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| `referencia-issue` falla | Falta `Closes #N` en la descripción del PR. | Descripción del PR en GitHub. |
| `1 skipped` en `limpieza` | No se instaló `abandono/requirements-export.txt`. | Job `limpieza` en `.github/workflows/ci.yml`. |

---

## Componente: Despliegue Computadora 2 y Red Tailscale (Docker Compose)

### 1. Qué hace, en tres frases

Levanta los tres servicios del nodo del Integrante 2: `farmacia-db` (PostgreSQL 16 en `:5432`), `base-datos` (Go en `:8004`) y `marketing` (TypeScript en `:8003`). Expone únicamente `8003` y `8004` hacia la red Tailscale (`100.64.0.0/255.192.0.0`) mediante reglas del Firewall de Windows, manteniendo PostgreSQL (`5432`) aislado para uso interno. Permite que Robotín consuma ambos servidores MCP de forma remota y autenticada con JWT HS256.

### 2. Mapa de archivos

| Archivo | Qué contiene |
| --- | --- |
| `Proyecto_2/despliegue/computadora-2/docker-compose.yml` | Definición de `farmacia-db`, `base-datos` y `marketing` y montaje de `/app/models`. |
| `.env` (fuera de Git) | `JWT_SECRETO` (64 caracteres) y contraseñas de roles de PostgreSQL. |

### 3. Recorrido

1. `docker compose --env-file ../../../.env up -d --build` construye y arranca los 3 contenedores.
2. `farmacia-db` y `base-datos` pasan a estado `healthy`; `marketing` monta `/app/models/abandono/modelo.onnx`.
3. Robotín se conecta por Tailscale a `http://100.67.6.62:8003/mcp` y `http://100.67.6.62:8004/mcp`.
4. Sin token ambos responden `401`; con JWT válido HS256 (`<= 5` min) se abre la sesión MCP y se ejecutan herramientas según el `rol`.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| No abrir el puerto `5432` en el Firewall | Solo `base-datos` y `marketing` deben acceder a PostgreSQL; Robotín consume únicamente MCP. | Reglas activas: solo `Robotin MCP 8003 (Tailscale)` y `8004`. |
| Restringir `RemoteAddress` a `100.64.0.0/255.192.0.0` | Limitar el acceso entrante exclusivamente a la red privada Tailscale (`100.64.0.0/10`). | IP Tailscale verificada: `100.67.6.62`. |

### 5. Preguntas probables del tutor

**¿Cómo comprueban rápido que la Computadora 2 está viva sin pasar secretos?** Respuesta: Con `curl.exe -s -o NUL -w "%{http_code}" -X POST http://100.67.6.62:8003/mcp -H "Content-Type: application/json" -d "{}"` (y lo mismo en `:8004`). Si ambos devuelven `401`, confirman red Tailscale, Firewall abierto y puerta JWT activa.

### 6. Recetas de cambio en vivo

#### Receta: Probar conectividad remota desde la PC de Robotín

* **Archivos que se tocan:** `.env` de Robotín (fuera de Git).
* **Pasos:**
  1. Enviar `http://100.67.6.62:8003/mcp`, `http://100.67.6.62:8004/mcp` y el `JWT_SECRETO` (por canal seguro).
  2. Desde la PC de Robotín ejecutar `tailscale ping 100.67.6.62` y los `curl.exe` sin token a `:8003` y `:8004`.
  3. Hacer una consulta con rol `cliente` y otra con rol `gerente` desde Robotín.
* **Cómo comprobar que funcionó:** Ambos `curl.exe` devuelven `401`, y en la ventana de `logs -f base-datos marketing` de la Computadora 2 aparecen `POST /mcp sub=<usuario> rol=cliente` y `rol=gerente`.
* **Qué debería verse:** Respuestas con datos reales (`120` clientes evaluados, `cliente_id=90` → `Jane Foster`, `probabilidad: 0.9142`, `alto`).
* **Errores comunes:** `000`/timeout (Tailscale desconectado o distinta tailnet) o `401` con token (secreto mal copiado o reloj desfasado `> 30` s).

### 7. Cómo ejecutar y diagnosticar

```powershell
# Validar compose sin mostrar secretos y levantar servicios
cd C:\Users\alvar\proyectos\p2_ia1\Proyecto_2\despliegue\computadora-2
docker compose --env-file ../../../.env config --quiet
docker compose --env-file ../../../.env up -d --build

# Detener conservando datos (NO usar -v salvo que quieras borrar farmacia-db)
docker compose --env-file ../../../.env down
```

---

## Cifras que debo saber de memoria

* **Puertos Computadora 2:** `marketing` en `:8003`, `base-datos` en `:8004`, `farmacia-db` en `:5432` (solo interno).
* **IP Tailscale Computadora 2:** `100.67.6.62` (rango permitido en Firewall: `100.64.0.0/255.192.0.0`).
* **Seguridad JWT (HS256):** `JWT_SECRETO` de `64` caracteres (mínimo `32`), vigencia máxima `5` min, tolerancia de reloj `30` s.
* **Límite SQL en `base-datos`:** `4000` caracteres (`servidor.go:27`). Largo actual en `clienteBd.ts`: `3438` (sin corte) y `3428` (con `2026-10-01`).
* **Modelo de Abandono:** `gradient_boosting`, `13` variables, horizonte `60` días, `umbral = 0.28`, `fecha_corte = 2026-10-01`, `modelo.onnx` de `26,497` bytes, paridad `8e-08`.
* **Resultados en vivo (`farmacia-db`, `120` clientes):** `43` en riesgo sin corte (`2026-11-30`), `38` en riesgo con corte `2026-10-01`; `evaluar_k` (`k=2`: inercia `491.0312`, silueta `0.3266`); `segmentar_clientes` (`k=3`, `semilla=42`: inercia `396.4949`, silueta `0.3171`); `cliente_id=90` (`Jane Foster`, `probabilidad: 0.9142`, nivel `alto`).
* **Tools por rol:** `base-datos` (`cliente`: `3`, `gerente`: `4`); `marketing` (`cliente`: `1`, `gerente`: `8`).
* **Pruebas CI:** `limpieza` `209 passed, 22 warnings` (`0 skipped`) en `30.61s`; `vitest` `58/58` en `5` archivos + `clienteBd_sql.test.ts` (PR #150).
