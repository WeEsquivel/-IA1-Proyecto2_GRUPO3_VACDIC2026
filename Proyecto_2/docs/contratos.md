# Contratos entre componentes · Proyecto 2 · Robotín
 
**Estado:** BORRADOR para aprobación de los 4 integrantes (16/12/2026).
**Dónde vive:** `docs/contratos.md`. Un cambio se propone con un pull request y lo aprueban los 4; así nadie programa contra un contrato que ya cambió.
**Fuentes:** enunciado del proyecto (figuras 2, 5 y 6) y el ejemplo `ejemplo_mcp_base_datos` del auxiliar.
 
Las decisiones marcadas con **(D#)** son propuestas nuestras que el enunciado no fija; están listas al final, en la sección 10.
 
---
 
## 1. Componentes, puertos y direcciones
 
| Componente | Lenguaje | Responsable | Computadora | Puerto | Endpoint |
|---|---|---|---|---|---|
| Robotín (cliente MCP + agente) | Python | Integrante 4 | 4 | 8501 (interfaz) | — |
| Servidor 1 · Medicina | Python + janus | Integrante 1 | 1 | 8001 | `/mcp` |
| Servidor 2 · Soporte | Go | Integrante 1 | 1 | 8002 | `/mcp` |
| Servidor 3 · Marketing | TypeScript | Integrante 2 | 2 | 8003 | `/mcp` |
| Servidor 4 · Base de datos | Go | Integrante 2 | 2 | 8004 | `/mcp` |
| Servidor 5 · Citas | Python | Integrante 3 | 3 | 8005 | `/mcp` |
 
- Las direcciones de cada servidor (IP o nombre dentro de la red del grupo) viven **solo en `servers.yaml`** de Robotín, nunca en el código.
- Los puertos son fijos. Si alguien necesita cambiar uno, se cambia aquí primero.
- **PostgreSQL de la farmacia** (computadora 2): Robotín lo lee directamente solo para el inicio de sesión, con el usuario `robotin_auth`. Los demás usuarios (`robotin_cliente`, `robotin_farmaceutico`, `robotin_gerente`) solo se conectan desde la propia computadora 2, a través del servidor de Base de datos.
- **PostgreSQL de Citas** (computadora 3): solo se usa desde el servidor de Citas, sin exponerlo a la red del grupo.
- Los servidores usan **Streamable HTTP** en `/mcp`. No se permite stdio.
 
## 2. Autenticación: token firmado (JWT)
 
Robotín envía en cada solicitud `Authorization: Bearer <token>`. El modelo de lenguaje nunca ve ni genera el token.
 
### 2.1 Formato
 
- Algoritmo **HS256**, con un secreto compartido entre Robotín y los 5 servidores.
- Se rechaza cualquier otro algoritmo, incluido `none`.
 
### 2.2 Claims
 
| Claim | Tipo | Obligatorio | Contenido |
|---|---|---|---|
| `sub` | texto | Sí | Usuario de la sesión (`cliente15`, `farm.zona1`, `gerente`) o `servicio:<tarjeta>` |
| `rol` | texto | Sí | Exactamente `cliente`, `farmaceutico` o `gerente` (minúsculas, **sin tilde**) |
| `cliente_id` | entero | Solo si `rol = cliente` en tokens de sesión | Id del cliente en la base de la farmacia |
| `sucursal_id` | entero | Solo si `rol = farmaceutico` en tokens de sesión | Id de la sucursal (1 Zona 1, 2 Zona 10, 3 Quetzaltenango, 4 Escuintla) |
| `exp` | fecha numérica | Sí | Vencimiento. Un token sin `exp` se rechaza |
| `iat` | fecha numérica | No | Momento de emisión |
 
Ejemplos:
 
```json
{ "sub": "cliente15",  "rol": "cliente",      "cliente_id": 15,  "exp": 1766000000 }
{ "sub": "farm.zona1", "rol": "farmaceutico", "sucursal_id": 1,   "exp": 1766000000 }
{ "sub": "gerente",    "rol": "gerente",                          "exp": 1766000000 }
{ "sub": "servicio:medicina",  "rol": "farmaceutico",             "exp": 1766000000 }
{ "sub": "servicio:marketing", "rol": "gerente",                  "exp": 1766000000 }
```
 
### 2.3 Dos tipos de token
 
- **De sesión:** lo firma Robotín al iniciar sesión, con la identidad del usuario autenticado.
- **De servicio:** lo firman Medicina (rol `farmaceutico`) y Marketing (rol `gerente`) para pedir datos de la farmacia al servidor de Base de datos. Medicina, Soporte y Marketing no tienen base propia: todo lo que necesitan de la farmacia lo piden por MCP a Base de datos.
 
### 2.4 Expiración
 
- Cada token vence en **5 minutos como máximo**.
- Robotín renueva el token de la sesión antes de que venza, así que ninguna llamada viaja con un token vencido.
- Los servidores aceptan una tolerancia de reloj de 30 segundos.
 
### 2.5 Qué valida cada servidor, sin excepciones
 
1. Sin token, token alterado, vencido, con otro algoritmo o con `rol` desconocido: responde **401**, con encabezado `WWW-Authenticate: Bearer`.
2. Valida el encabezado `Origin`.
3. El rol, el `cliente_id` y la `sucursal_id` salen **solo del token**, jamás de un argumento de una tool.
4. Nunca escribe el token en bitácoras ni en errores; registra solo `sub` y `rol`.
 
Cada servidor incluye en su CI estas pruebas de rechazo: sin token, token alterado, token vencido, algoritmo `none` y rol desconocido.
 
### 2.6 El secreto
 
- Variable de entorno `JWT_SECRETO`, de 32 caracteres o más, igual en las 4 computadoras.
- Se reparte por un canal privado del grupo, **nunca** por el repositorio ni por issues.
- `.env.example` solo trae el nombre de la variable, sin valor.
 
## 3. Roles y las tres capas de permisos
 
1. **Capa 1 · Robotín:** carga solo las tarjetas del rol y entrega al modelo solo las tools de `roles.yaml`.
2. **Capa 2 · Servidores:** validan el token y toman la identidad de él. Cada servidor entrega en `tools/list`, `resources/list` y `prompts/list` solo lo que corresponde al rol del token.
3. **Capa 3 · Bases de datos:** un usuario de PostgreSQL por rol en la farmacia (`roles.sql`) y seguridad por filas en Citas (`citas.sql`).
 
| Rol | Tarjetas que ve |
|---|---|
| Cliente | Soporte, Base de datos, Citas, Marketing (solo `productos_relacionados`). Sin Medicina |
| Farmacéutico | Medicina, Soporte, Base de datos, Citas, Marketing (solo `productos_relacionados`) |
| Gerente | Las cinco, completas |
 
## 4. Catálogo de capacidades por tarjeta
 
Roles: **C** cliente, **F** farmacéutico, **G** gerente. **✎** modifica datos: Robotín pide confirmación al usuario antes de ejecutarla.
 
### Tarjeta 1 · Medicina (Python + janus)
 
| Tipo | Nombre | Roles |
|---|---|---|
| Tool | `diagnosticar` | F G |
| Tool | `recomendar_medicamento` | F G |
| Tool | `verificar_interacciones` | F G |
| Tool | `revisar_existencias` | F G |
| Tool | `sugerir_alternativa` | F G |
| Resource | `medicina://enfermedades` | F G |
| Resource | `medicina://medicamentos/{principio_activo}` | F G |
| Resource | `medicina://signos-alarma` | F G |
| Prompt | `consulta_paciente` | F G |
| Prompt | `revisar_tratamiento` | F G |
 
### Tarjeta 2 · Soporte al cliente (Go + RAG)
 
| Tipo | Nombre | Roles |
|---|---|---|
| Tool | `buscar_producto` | C F G |
| Tool | `consultar_precio` | C F G |
| Tool | `consultar_politica` | C F G |
| Tool | ✎ `reindexar_catalogo` | G |
| Tool | `buscar_en_internet` (opcional) | C F G |
| Resource | `soporte://indice` | C F G |
| Resource | `soporte://documentos` | C F G |
| Resource | `soporte://documentos/{id}` | C F G |
| Prompt | `atencion_cliente` | C F G |
| Prompt | `comparar_productos` | C F G |
 
### Tarjeta 3 · Marketing (TypeScript + ONNX y JSON)
 
| Tipo | Nombre | Roles |
|---|---|---|
| Tool | `evaluar_k` | G |
| Tool | `segmentar_clientes` | G |
| Tool | `describir_segmento` | G |
| Tool | `segmento_de_cliente` | G |
| Tool | `riesgo_abandono` | G |
| Tool | `clientes_en_riesgo` | G |
| Tool | `productos_relacionados` | C F G |
| Tool | `proponer_campana` | G |
| Resource | `marketing://variables` | G |
| Resource | `marketing://segmentacion/actual` | G |
| Resource | `marketing://segmentos/{id}` | G |
| Resource | `marketing://modelos-abandono` | G |
| Resource | `marketing://reglas-asociacion` | G |
| Prompt | `plan_de_campanas` | G |
| Prompt | `explicar_segmentacion` | G |
| Prompt | `plan_de_retencion` | G |
 
### Tarjeta 4 · Base de datos (Go + pgx)
 
| Tipo | Nombre | Roles |
|---|---|---|
| Tool | `listar_vistas` | C F G |
| Tool | `describir_vista` | C F G |
| Tool | `consultar` (solo SELECT) | C F G |
| Tool | `explicar_consulta` | G |
| Resource | `bd://vistas` | C F G |
| Resource | `bd://vistas/{nombre}` | C F G |
| Prompt | `pregunta_a_sql` | C F G |
 
### Tarjeta 5 · Citas (Python + Google Calendar)
 
| Tipo | Nombre | Roles |
|---|---|---|
| Tool | `listar_servicios` | C F G |
| Tool | `consultar_disponibilidad` | C F G |
| Tool | ✎ `agendar_cita` | C F |
| Tool | `mis_citas` | C |
| Tool | ✎ `cancelar_cita` | C F |
| Tool | `agenda_sucursal` | F G |
| Tool | ✎ `registrar_asistencia` | F |
| Resource | `citas://servicios` | C F G |
| Resource | `citas://politica-cancelacion` | C F G |
| Resource | `citas://agenda/{sucursal}/{fecha}` | F G |
| Prompt | `agendar_guiado` | C F |
| Prompt | `resumen_agenda` | F G |
 
Reglas propias de Citas:
 
- Para el rol cliente, el cliente es siempre el del token; `agendar_cita` ignora cualquier `cliente_id` que llegue como argumento.
- El argumento `cliente_id` de `agendar_cita` solo lo usa el farmacéutico.
 
### Nombres
 
- Los nombres de este catálogo son exactos y no se cambian sin pull request a este documento.
- Si dos tarjetas tienen una tool con el mismo nombre, Robotín antepone el nombre de la tarjeta; los servidores nunca prefijan.
 
## 5. `servers.yaml` (Robotín) · formato propuesto
 
```yaml
servidores:
  medicina:   { url: "http://<host-1>:8001/mcp", nombre: "Medicina" }
  soporte:    { url: "http://<host-1>:8002/mcp", nombre: "Soporte al cliente" }
  marketing:  { url: "http://<host-2>:8003/mcp", nombre: "Marketing" }
  base_datos: { url: "http://<host-2>:8004/mcp", nombre: "Base de datos" }
  citas:      { url: "http://<host-3>:8005/mcp", nombre: "Citas" }
tiempos:
  conexion_s: 3      # para decidir "en línea" o "caído"
  llamada_s: 30
```
 
## 6. `roles.yaml` (Robotín) · contenido según la Figura 5
 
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
 
Una tool que no aparece para el rol en `roles.yaml` nunca llega al modelo. Las tools marcadas ✎ en la sección 4 llevan confirmación del usuario; Robotín lo decide a partir de ese catálogo.
 
## 7. Errores
 
- **Autenticación:** HTTP 401, como en la sección 2.5.
- **Error de una tool:** resultado MCP con `isError: true` y un texto JSON en español, sin trazas internas ni secretos:
 
```json
{ "codigo": "ARGUMENTO_INVALIDO", "mensaje": "La fecha de la cita ya pasó." }
```
 
| Código | Cuándo |
|---|---|
| `ARGUMENTO_INVALIDO` | Un argumento falta, está fuera de rango o mal formado |
| `NO_ENCONTRADO` | No existe el producto, la cita, la vista, etc. |
| `PERMISO_DENEGADO` | El rol del token no puede hacer esto, o la base de datos lo negó |
| `NO_DISPONIBLE` | Sin existencias o sin horario libre |
| `CONFLICTO` | Doble reserva o la cita ya fue cancelada |
| `DEPENDENCIA_CAIDA` | Falló Google Calendar, la base u otro servidor |
| `ERROR_INTERNO` | Cualquier otro fallo; el detalle va a la bitácora del servidor |
 
## 8. Variables de entorno (nombres comunes)
 
| Variable | Quién la usa | Para qué |
|---|---|---|
| `JWT_SECRETO` | Robotín y los 5 servidores | Firma y verificación de tokens |
| `PUERTO` | Cada servidor | Puerto de escucha (sección 1) |
| `BD_HOST`, `BD_PUERTO`, `BD_NOMBRE` | Base de datos | Conexión a PostgreSQL |
| `BD_CLAVE_CLIENTE`, `BD_CLAVE_FARMACEUTICO`, `BD_CLAVE_GERENTE` | Base de datos | Contraseñas de los usuarios de BD |
| `BD_MCP_URL` | Medicina y Marketing | Dirección del servidor de Base de datos |
| `GOOGLE_CREDENCIALES` | Citas | Ruta al archivo de la cuenta de servicio (fuera del repo) |
| `LLM_PROVEEDOR`, `LLM_MODELO` | Robotín | Ollama, Groq o Gemini, sin tocar código |
 
Cada repositorio trae `.env.example` con los nombres y sin valores reales.
 
## 9. Lo que ningún componente hace
 
- Confiar en un `rol`, `cliente_id` o `sucursal_id` que venga como argumento de una tool.
- Conectarse a PostgreSQL como `postgres`, o con un usuario con más permisos que el del rol.
- Guardar contraseñas, el secreto del JWT o credenciales de Google en el repositorio.
- Ejecutar más de una sentencia SQL por llamada o escribir en la base de la farmacia desde Base de datos.
- Devolver a Robotín errores con la cadena de conexión, el token o rutas internas.
