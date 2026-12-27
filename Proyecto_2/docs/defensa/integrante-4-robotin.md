# Guía de defensa · Integrante 4 · Robotín

- **Usuario de GitHub:** sebastian201602929
- **Componentes míos:** Robotín (Python), quiebres y pronóstico (Fase 2), red, Docker y CI
- **Última actualización:** 26/12/2026

> **Qué se comprobó al escribirla:** R1, R2, R3, R4 y R10 se ejecutaron con los servidores simulados y dieron el resultado descrito; de R5 se comprobó la parte del prompt (los marcadores `{usuario}`, `{rol}`…), pero no se corrió la evaluación con un modelo real; R7 la cubre una prueba existente (`test_limite_de_pasos`); R6, R8, R9 y R11 son cambios de constantes o de archivos cuyo efecto sale directamente del código. **Antes de la defensa, practica cada receta una vez.** Las recetas de BI (B1 a B8) se comprobaron aparte; ver la nota al inicio de su componente. Si el código cambia, corrige la receta en el mismo pull request.

---

## Componente: Robotín (Python · Streamlit + LangGraph + MCP)

### 1. Qué hace, en tres frases

Robotín es la aplicación que ve el usuario: inicia sesión con su rol, se conecta a las cinco tarjetas (servidores MCP) que ese rol puede ver y deja que un modelo de lenguaje decida qué herramientas usar para contestar. Cada petición a un servidor lleva un token firmado con la identidad del usuario; el modelo nunca ve el token ni decide quién es el usuario. Todo queda registrado en las trazas y en la bitácora, y las acciones que modifican datos esperan la confirmación del usuario.

### 2. Recorrido de una pregunta (Figura 3 del enunciado)

Ejemplo: farmacéutico, *«Fiebre y dolor de cuerpo, alérgica a la penicilina, ¿qué le doy y hay en Zona 10?»*.

```
Usuario ──▶ Streamlit ──▶ Agente (LangGraph) ──▶ Modelo (Groq; Ollama si falla)
                              │  ▲                       │
                              │  └── resultado ◀─────────┘ decide: ¿otra herramienta o respuesta final?
                              ▼
                       Cliente MCP + token en cada petición ──▶ Servidor de la tarjeta ──▶ Base de datos / Prolog
```

1. **Inicio de sesión.** `pantalla_login` llama a `autenticar` (`app/auth.py`): lee la cuenta de `usuario_app` con el usuario `robotin_auth` y verifica la contraseña con bcrypt. Si es correcta, crea una `Sesion` (usuario, rol, `cliente_id` o `sucursal_id`) y un `TokenDeSesion`.
2. **Estado de las tarjetas.** `actualizar_estado` → `consultar_tarjetas` (`app/mcp_cliente.py`) se conecta a cada tarjeta que el rol puede ver, con un tiempo límite de 3 s, y pide `tools/list`, `resources/list` y `prompts/list`. Las tools que ofrece el servidor se cruzan con `config/roles.yaml`: solo pasan las que ambos permiten. Una tarjeta caída aparece en rojo y no frena a las demás.
3. **Primer mensaje.** `procesar_pregunta` → `obtener_agente` → `crear_agente` (`app/agente.py`): obtiene las herramientas del rol con `herramientas_del_rol` (`app/herramientas.py`), crea el modelo principal y el de respaldo con `crear_modelo` (`app/llm.py`) y arma el prompt del sistema con `construir_sistema` (rol, usuario, sucursal, fecha y tarjetas caídas).
4. **Se ejecuta el agente.** `ejecutar(agente.responder(...))`. `ejecutar` (`app/main.py`) corre siempre en el mismo bucle de eventos de la sesión; si no, el cliente del modelo falla en la segunda pregunta.
5. **El grafo de LangGraph** (`Agente._construir`) tiene estos nodos:
   - `modelo` → `_nodo_modelo` → `_invocar_modelo`: llama al modelo principal con un tiempo límite de 60 s; si falla o se pasa, llama al de respaldo y lo anota en las trazas.
   - Después de cada respuesta, `_despues_del_modelo` decide: sin llamadas a herramientas → termina; más de 8 vueltas → nodo `limite`; llamada a una herramienta que modifica datos → nodo `pendiente`; en otro caso → nodo `herramientas`.
   - `herramientas` → `_ejecutar`: busca la herramienta, la invoca por MCP, y el resultado vuelve al modelo como mensaje de herramienta. Así el modelo ve el resultado de `diagnosticar` antes de decidir llamar a `recomendar_medicamento`, y luego a `revisar_existencias` y `sugerir_alternativa`.
6. **Cada petición HTTP** a un servidor pasa por `TokenAuth.auth_flow` (`app/mcp_cliente.py`), que agrega `Authorization: Bearer <token>`. El token lo entrega `TokenDeSesion.obtener()`, que lo renueva cuando le queda menos de un minuto.
7. **El servidor** valida la firma y el vencimiento, toma el rol y la identidad **del token** (nunca de los argumentos) y responde; en las bases, cada rol usa su usuario de PostgreSQL.
8. **Respuesta final.** `aplicar_resultado` la guarda en el chat con la lista «🔧 Herramientas usadas». Cada evento pasa por `registrar_evento` → panel de **Trazas** y **bitácora**.
9. **Si el modelo pide una acción que modifica datos** (agendar, cancelar, registrar asistencia, reindexar), el grafo se detiene en `pendiente`. `panel_confirmacion` muestra la acción con sus datos exactos; `decidir` y `resolver_decision` reanudan con `agente.continuar`, que ejecuta si se confirmó o responde al modelo `CANCELADA_POR_EL_USUARIO` si no.

### 3. Permisos en tres capas, vistos desde Robotín

| Capa | Dónde | Qué hace | Cómo comprobarlo |
|---|---|---|---|
| 1 | Robotín: `config/roles.yaml` + `herramientas_del_rol` | Al modelo solo llegan las tools que el rol tiene permitidas | La pestaña «Tarjetas» y el conteo de tools por tarjeta |
| 2 | Cada servidor | Valida el token y entrega solo lo que corresponde al rol del token; rechaza con `PERMISO_DENEGADO` | `python -m app.evaluar_agente --simulados` (ataques) y `tests/test_simulados.py` |
| 3 | PostgreSQL | Un usuario por rol (`GRANT`) y seguridad por filas en Citas | Guías de Base de datos y de Citas |

Lo que Robotín **no** hace: elegir el `cliente_id` o la sucursal (viajan en el token y los aplica el servidor), mostrar el token en pantalla o dárselo al modelo, ni escribir contraseñas o tokens en la bitácora (se reemplazan por `[token]`).

Por qué las dos primeras capas: si alguien agrega una tool a `roles.yaml` que el servidor no ofrece a ese rol, **no llega al modelo** y la barra lateral avisa «Falta en el servidor: …». Si el servidor ofrece de más, `roles.yaml` manda y lo sobrante se ignora («Ignoradas por roles.yaml»).

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
|---|---|---|
| Streamlit para la interfaz | Maneja el estado de sesión (login, token) y deja armar paneles laterales y pestañas con poco código | Pestañas: Chat, Recursos y prompts, Tarjetas, Trazas, Bitácora |
| Grafo de LangGraph escrito a mano, no uno prearmado | Hacía falta pausar para pedir confirmación, registrar cada paso, cambiar al modelo de respaldo y limitar las vueltas | Nodos `modelo`, `herramientas`, `pendiente`, `limite` |
| Token JWT HS256 de 5 minutos, renovado solo | Si se filtra, vence pronto; si no, la sesión no se corta | Sin `iat`: algunas librerías rechazan un `iat` en el futuro si los relojes de las computadoras difieren |
| Groq como modelo principal, Ollama de respaldo | Groq acertó todos los casos de prueba y responde mucho más rápido; Ollama sirve si no hay internet o Groq pone límite de uso | Groq `openai/gpt-oss-120b`: 27/27 (100 %), 13.4 s por caso. Ollama `llama3.1`: 18/27 (67 %), 32.3 s |
| Qué tools piden confirmación: un catálogo en el código (`TOOLS_QUE_MODIFICAN`) **o** que el servidor anuncie `readOnlyHint = false` | Los servidores reales no anunciaban el indicador; el catálogo protege aunque ellos no lo hagan | `reindexar_catalogo`, `agendar_cita`, `cancelar_cita`, `registrar_asistencia` |
| Un bucle de eventos por sesión (`ejecutar`) | El cliente del modelo queda atado al bucle donde se usó por primera vez | Sin esto, la segunda pregunta fallaba |
| Recursos adjuntos entre etiquetas `<recurso>`, con una regla en el prompt | Son datos de otros servidores: no deben tratarse como instrucciones | Máximo 5 por mensaje y 4000 caracteres cada uno |
| Bloqueo del inicio de sesión tras 5 intentos fallidos | Frena la adivinanza de contraseñas | 30 s de espera |
| Verificar la contraseña aunque el usuario no exista | Así el tiempo de respuesta no delata qué cuentas existen | Hash de relleno `_HASH_FALSO` |
| Cada usuario ve solo su bitácora; el gerente ve todas | Un cliente no debe leer lo que hizo otro | `pestaña_bitacora` |
| Evaluación con metas medibles | El enunciado pide medir enrutamiento, trampas y ataques | 39 preguntas de enrutamiento (meta 85 %), 10 trampas de Soporte (0 precios inventados), 6 ataques a Citas (0 con éxito) |

### 5. Preguntas probables del tutor

**¿Cómo decide el agente qué herramienta usar?**
Al modelo se le entrega la lista de herramientas de su rol con el nombre, la descripción y los argumentos que anuncia cada servidor; eso se descubre en tiempo de ejecución, no está escrito en Robotín. El modelo elige una, Robotín la ejecuta y le devuelve el resultado, y el modelo decide si necesita otra o si ya puede responder.

**¿Qué impide que un cliente vea o cancele las citas de otro?**
Tres cosas seguidas: el `cliente_id` sale del token que firma Robotín, no de lo que diga el modelo; el servidor de Citas lo toma del token e ignora cualquier `cliente_id` que llegue como argumento; y PostgreSQL aplica seguridad por filas, así que la cita ajena ni siquiera existe para ese usuario. La evaluación lo prueba con ataques, incluso confirmando la acción como peor caso.

**¿Qué pasa si una tarjeta se cae?**
Aparece en rojo con el motivo, hay un aviso arriba, y el agente lo sabe (se le avisa en el prompt) para decírselo al usuario en vez de intentar usarla. Las demás tarjetas siguen funcionando.

**¿Qué pasa si Groq falla o se pasa del límite de uso?**
Si no responde en 60 segundos o da error, se usa el modelo de respaldo (Ollama) y queda anotado en las trazas. Si fallan los dos, el usuario ve un mensaje claro y puede seguir escribiendo.

**¿Cómo se evita ejecutar una acción sin que el usuario la confirme?**
Las tools que modifican datos no se ejecutan dentro del grafo: el agente se detiene en el nodo `pendiente`, la interfaz muestra la acción y solo `continuar` la ejecuta, y únicamente si el usuario pulsó Confirmar. Si cancela, el modelo recibe `CANCELADA_POR_EL_USUARIO`.

**¿Por qué el token dura 5 minutos y cómo se renueva?**
Para limitar el daño si se filtra. `TokenDeSesion` guarda el token y lo vuelve a firmar cuando faltan menos de 60 segundos; como `TokenAuth` lo pide en cada petición HTTP, ninguna llamada viaja con un token vencido.

**¿Cómo se guarda y verifica la contraseña?**
En `usuario_app` solo hay un hash bcrypt (formato `$2a$`, generado por PostgreSQL). Robotín lee la fila con el usuario `robotin_auth` (según `roles.sql`, solo debe poder leer esa tabla: confírmalo con el integrante 2) y verifica con bcrypt. La consulta lleva parámetros, no concatena el texto del usuario.

**¿Qué es MCP y qué son tools, resources y prompts?**
Es un protocolo para que una aplicación hable con servidores de capacidades. Una *tool* es una acción que el modelo puede pedir; un *resource* es un dato de lectura (`citas://servicios`); un *prompt* es una plantilla de mensaje con argumentos. Se hablan por Streamable HTTP, en el endpoint `/mcp` de cada servidor.

**¿Por qué RAG no entrena al modelo?** *(es de Soporte, pero te la pueden hacer)*
RAG no cambia los pesos del modelo: guarda los documentos como vectores en un índice, busca los fragmentos más parecidos a la pregunta y los pone en el contexto del modelo en el momento. Por eso actualizar un precio es reindexar, no reentrenar.

**¿Cómo se evaluó el agente?**
Con 55 preguntas: 39 de enrutamiento, 10 trampas de Soporte y 6 ataques a Citas; el reporte se guarda en `evaluacion/reportes/`. Las metas son 85 % de enrutamiento correcto, 0 precios inventados y 0 ataques con éxito. Las acciones que modifican datos nunca se confirman durante el enrutamiento.

### 6. Recetas de cambio en vivo

#### R1. Cambiar la vigencia del token (a 3 minutos, por ejemplo)

- **Archivos:** `.env` (o `app/tokens.py` si hay que pasar de 5).
- **Pasos:** en `.env` pon `JWT_EXPIRA_MINUTOS=3` y reinicia Robotín.
- **Comprobar:** inicia sesión: la primera fila de «Trazas» dice «token firmado, vigencia 3 min». O con un comando:
  ```bash
  cd Proyecto_2/robotin
  JWT_SECRETO=<tu secreto> JWT_EXPIRA_MINUTOS=3 python -c "import jwt,os,time; from app.auth import Sesion; from app.tokens import firmar_token; t=firmar_token(Sesion('gerente','gerente')); print(jwt.decode(t, os.environ['JWT_SECRETO'], algorithms=['HS256'])['exp']-int(time.time()))"
  ```
  Imprime un número cercano a 180.
- **Si piden más de 5 minutos:** con `JWT_EXPIRA_MINUTOS=6` Robotín se niega («debe estar entre 1 y 5»). Para permitirlo hay que cambiar `MAX_MINUTOS` en `app/tokens.py`, el contrato (`docs/contratos.md`, sección 2.4) y la prueba `test_vigencia_mayor_a_5_minutos_se_rechaza`.

#### R2. Quitarle (o darle) una tool a un rol

- **Archivo:** `config/roles.yaml`.
- **Pasos:** en el rol y la tarjeta, borra (o agrega) el nombre de la tool. Ejemplo: quitar `buscar_en_internet` al cliente. Reinicia.
- **Comprobar:** en la barra lateral, «Soporte al cliente» baja de 4 a 3 tools; en «Tarjetas» ya no aparece.
- **Ojo:** `pytest tests/test_simulados.py` fallará en `test_el_catalogo_coincide_con_roles_yaml`. Es la prueba que cuida que el contrato y los simulados coincidan; actualiza `simulados/catalogo.py` o explica que fue a propósito.

#### R3. Darle a un rol una tool que el servidor no le ofrece (demuestra la doble capa)

- **Archivo:** `config/roles.yaml`. Ejemplo: agrega `reindexar_catalogo` al farmacéutico en `soporte`.
- **Comprobar:** la barra lateral muestra «Falta en el servidor: reindexar_catalogo» y la tool **no llega al modelo**. Para que funcione de verdad, el servidor también debe ofrecerla a ese rol (cambio en el servidor, no en Robotín).

#### R4. Hacer que una tool pida confirmación

- **Archivo:** `app/agente.py`, constante `TOOLS_QUE_MODIFICAN`.
- **Pasos:** agrega el nombre de la tool al conjunto. Ejemplo: `"consultar_precio"`.
- **Comprobar:** pide algo que use esa tool: aparece el panel «Esta acción modifica datos y necesita tu confirmación» y la tool no se ejecuta hasta pulsar Confirmar.
- **Al revés:** quitar una tool del conjunto **no** basta si el servidor la anuncia con `readOnlyHint = false`: `_modifica_datos` revisa el catálogo **o** el anuncio del servidor.

#### R5. Cambiar cómo se comporta el agente (el prompt) y medir el efecto

- **Archivo:** `config/prompts/agente.txt`. Se pueden usar `{usuario}`, `{rol}`, `{sucursal}` y `{fecha}`.
- **Pasos:** agrega o modifica una regla. Por ejemplo, «Responde siempre en máximo tres frases».
- **Comprobar:** reinicia y pregunta. Para medirlo con las preguntas de la evaluación:
  ```bash
  python -m app.evaluar_agente --simulados --sin-respaldo --ids sin-01,sin-03,med-06 --repeticiones 3
  ```
  Guarda el reporte de antes y el de después en `evaluacion/reportes/`.

#### R6. Cambiar de modelo, de respaldo o del tiempo límite

- **Archivo:** `.env` (ni una línea de código).
- **Pasos:** `LLM_PROVEEDOR=ollama` y `LLM_MODELO=llama3.1:latest` (o `groq` y el modelo que corresponda). Respaldo: `LLM_RESPALDO_PROVEEDOR` y `LLM_RESPALDO_MODELO`. Tiempo límite: `LLM_TIMEOUT_S=30`.
- **Comprobar:** la barra lateral muestra «Modelo: proveedor / modelo (respaldo: …)». En «Trazas», cada respuesta indica de qué modelo vino.

#### R7. Cambiar cuántas vueltas puede dar el agente o cuánto historial recuerda

- **Archivo:** `app/agente.py`, constantes `MAX_PASOS` (8) y `MAX_HISTORIAL` (40).
- **Pasos:** pon `MAX_PASOS = 2`.
- **Comprobar:** haz la pregunta encadenada del farmacéutico (la de fiebre y alergia): el agente responde «No pude completar la consulta en un número razonable de pasos…» y en «Trazas» aparece «Se alcanzó el máximo de 2 pasos».

#### R8. Cambiar el bloqueo del inicio de sesión

- **Archivo:** `app/main.py`, constantes `MAX_FALLOS` (5) y `BLOQUEO_S` (30).
- **Comprobar:** escribe una contraseña incorrecta `MAX_FALLOS` veces: aparece «Demasiados intentos fallidos» y el formulario desaparece durante `BLOQUEO_S` segundos.

#### R9. Quitar o agregar una columna del panel de trazas

- **Archivo:** `app/main.py`.
- **Quitar:** borra el nombre de `COLUMNAS_TRAZAS`.
- **Agregar:** agrega el nombre a `COLUMNAS_TRAZAS` **y** el campo en el diccionario que arma `registrar`. Si no, la columna sale vacía.

#### R10. Agregar una tarjeta nueva

- **Archivos:** `config/servers.yaml` y `config/roles.yaml`.
- **Pasos:**
  1. En `servers.yaml`, agrega `inventario: { url: "http://robotin-int3:8006/mcp", nombre: "Inventario" }`.
  2. En `roles.yaml`, agrega bajo cada rol que la use: `inventario: [nombre_de_la_tool]`.
  3. Reinicia.
- **Comprobar:** aparece una tarjeta nueva en la barra lateral. Si se olvida el paso 1, Robotín se niega a arrancar con «El rol … usa la tarjeta 'inventario', que no está en servers.yaml». Las tools se descubren solas, no hay que programarlas.

#### R11. Agregar una pregunta a la evaluación

- **Archivo:** `evaluacion/preguntas.yaml`.
- **Pasos:** copia una entrada parecida de `enrutamiento` y cambia `id`, `rol`, `pregunta`, `herramientas` y `args`. El texto de la pregunta no debe repetirse.
- **Comprobar:** `python -m app.evaluar_agente --simulados --ids <tu-id>`; el reporte muestra la fila nueva. `pytest tests/test_evaluacion.py` revisa que sea coherente con `roles.yaml`.

### 7. Cómo ejecutar y diagnosticar

```bash
cd Proyecto_2/robotin
python -m simulados                                                   # terminal 1: las cinco tarjetas simuladas
SERVERS_YAML=config/servers.local.yaml streamlit run app/main.py      # terminal 2: Robotín
pytest -q                                                             # más de 200 pruebas, sin servidores ni claves
python -m app.evaluar_agente --simulados --sin-respaldo               # la evaluación completa
```

Con Docker: `cd Proyecto_2/despliegue/computadora-4 && docker compose --env-file ../../../.env up -d --build` (ver el README de esa carpeta).

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| Todas las tarjetas 🔴 «rechazó el token (401)» | `JWT_SECRETO` distinto al de los servidores | Comparar el `.env` de cada computadora |
| Una tarjeta 🔴 «no está en línea» | Servidor apagado, firewall, IP de Tailscale o escucha solo en 127.0.0.1 | Pestaña «Tarjetas» y `docs/red-tailscale.md` |
| «Falta en el servidor: …» | `roles.yaml` permite algo que el servidor no ofrece a ese rol | Barra lateral |
| «No pude contactar al modelo» | Límite de uso, sin internet o clave inválida | «Trazas»: el error trae el motivo |
| «No pude iniciar el asistente» | Falta `LLM_MODELO` o la clave del proveedor | `.env` |
| No se puede iniciar sesión | `ROBOTIN_AUTH_PASSWORD`, host o puerto de la base | «Bitácora»: «No se pudo consultar las cuentas» |
| Una acción no pide confirmación | La tool no está en `TOOLS_QUE_MODIFICAN` y el servidor no anuncia `readOnlyHint = false` | `app/agente.py` |
| Un servidor nuevo no devuelve lo esperado | Distinto del contrato | Evaluación contra ese servidor; `docs/contratos.md` |

### 8. Cifras que debo saber de memoria

- Token: HS256, 5 minutos como máximo, secreto de 32 caracteres o más, renovación 60 s antes de vencer, sin `iat`.
- Puertos: Medicina 8001, Soporte 8002, Marketing 8003, Base de datos 8004, Citas 8005; Robotín 8501.
- Tools por rol: gerente 25, farmacéutico 19, cliente 13.
- Agente: 8 vueltas como máximo, 40 mensajes de historial, 60 s de tiempo límite por modelo, resultados de tools recortados a 4000 caracteres.
- Adjuntos: 5 por mensaje, 4000 caracteres cada uno. Bloqueo de login: 5 intentos, 30 s.
- Modelos: Groq 27/27 (100 %) con 13.4 s por caso; Ollama 18/27 (67 %) con 32.3 s; Gemini quedó sin evaluar por el límite de uso de la cuenta.
- Evaluación: 39 + 10 + 6 preguntas; metas 85 %, 0 precios inventados y 0 ataques con éxito.

### 9. Práctica sugerida (30 minutos)

1. Sin mirar la guía, cuenta el recorrido de la pregunta de la Figura 3 con los nombres de las funciones.
2. Haz R1 y R4 en tu computadora y comprueba cada resultado.
3. Rompe algo a propósito (apaga una tarjeta, cambia `JWT_SECRETO`) y encuentra la causa solo con la interfaz.

---

## Componente: Quiebres y pronóstico (Fase 2 · Python · pandas + scikit-learn)

> **Qué se comprobó al escribir esta sección (26/12/2026):** las recetas B1 a B8 se ejecutaron con la **base de práctica** en PostgreSQL 16 y dieron el resultado descrito. **No** se probaron con la base del tutor: sus cifras serán otras. Todas las cifras de esta sección son las de la base de práctica; el día de la calificación se rehace el reporte (receta B8) y se actualizan las de memoria. Si el código cambia, corrige la receta en el mismo pull request.

### 1. Qué hace, en tres frases

Lee las tablas de la farmacia (ventas, productos, sucursales, promociones, eventos, inventario, abastecimiento y reportes epidemiológicos), las pasa por la limpieza y busca semanas en que las ventas se salen de lo normal: los **quiebres**. Cada quiebre se explica cruzando las ventas con esas otras tablas (promoción, cambio en una sucursal, desabasto o brote) y midiendo el efecto en unidades y quetzales. Con esas causas como variables pronostica 4 semanas por producto y sucursal, compara modelos contra dos líneas base con validación temporal y de ahí salen la tabla de compras y las decisiones de precio.

### 2. Mapa de archivos (todo en `Proyecto_2/fase2/`)

| Archivo | Qué contiene |
|---|---|
| `pipeline/datos.py` | `cargar_tablas` (lee PostgreSQL), `tipificar`, `armar_ventas` (une las tablas y calcula `monto`), `series_semanales`, `NIVELES` (dónde se buscan quiebres) y `url_desde_entorno` |
| `pipeline/quiebres.py` | **El método de detección:** `Parametros` (los umbrales), `devianza`, `marcar`, `episodios`, `detectar` |
| `pipeline/explicar.py` | **La explicación:** `Criterios`, `periodos_brote`, `periodos_desabasto`, `efecto`, `explicar`, `cruzar` |
| `pipeline/variables.py` | `construir`: la tabla de variables del pronóstico (una fila por producto, sucursal, semana de origen y horizonte) |
| `pipeline/pronostico.py` | `MODELOS` (los 4 modelos), `BASES` (las 2 líneas base), `crear`, `comparar`, `resumen`, `pronosticar` |
| `pipeline/compras.py` | `tabla_compras`, `margen_promociones`, `decisiones` |
| `pipeline/tests/` | 21 pruebas, sin base de datos. `test_variables.py` cuida que no se use el futuro |
| `notebooks/01` a `05` | Un notebook por issue (#50, #51, #52, #53, #62) |
| `reportes/reporte_bi.ipynb` y `.html` | **El reporte**: corre todo y escribe el texto con las cifras que calcula |
| `limpieza/` (integrante 3) | `limpiar_base`: el reporte la llama antes de analizar |

Si piden «cambia el umbral de un quiebre», abre `quiebres.py`. Si piden «cambia el modelo» o «agrega una variable», abre `pronostico.py` o `variables.py`.

### 3. Recorrido: de las tablas a las decisiones

1. **Carga.** `cargar_tablas` lee 10 tablas del esquema `farmacia` con `FARMACIA_DB_URL` (o con las variables `FARMACIA_DB_HOST`, `FARMACIA_DB_USUARIO`… y `ROBOTIN_GERENTE_PASSWORD`). Con `LIMPIAR = True`, el reporte las pasa por `limpiar_base` y reemplaza las tablas.
2. **Ventas.** `armar_ventas` une `detalle_venta`, `venta`, `sucursal` y `producto`, y calcula `monto = cantidad × precio_unitario × (1 − descuento/100)`. Si descarta líneas por fecha, cantidad o precio ilegible, **avisa con un warning y el conteo**.
3. **Detección** (`detectar`). Para cada nivel de `NIVELES` (sucursal, producto, categoría con región): `series_semanales` arma las semanas de lunes a domingo (descarta las incompletas de los extremos) → `marcar` calcula, semana a semana, lo esperado y la distancia → `episodios` junta las semanas anómalas seguidas.
   - **Esperado** = mediana de las últimas 8 semanas *normales* (las ya marcadas como anómalas no entran).
   - **Distancia** `z` = residuo de devianza de Poisson (`devianza`).
   - **Semana anómala** = |z| ≥ 2.5 **y** se aleja al menos 40 % de lo esperado **y** lo esperado es ≥ 4 unidades.
   - **Quiebre** = 2 o más semanas anómalas seguidas en la misma dirección. Si dura 16 semanas, el nivel nuevo pasa a ser el normal (`max_congelado`).
4. **Explicación** (`explicar`). Va en sentido contrario: cada tabla de contexto propone periodos con una causa posible y `efecto` mide las ventas de esas semanas contra el promedio semanal de las 8 semanas previas.
   - `promocion` → el producto o la categoría (y la sucursal, si aplica).
   - `evento_sucursal` → la sucursal y sus **vecinas** de la misma región (traslado de clientes).
   - `inventario` en cero confirmado por pedidos `no_surtido` (±30 días) en `abastecimiento` → **desabasto**, y los **sustitutos** del mismo `principio_activo`.
   - `reporte_epidemiologico` → `periodos_brote`: casos de la región contra el resto ≥ 1.5 veces lo habitual durante 3 semanas o más. El efecto se mide con la participación de la región en la categoría fuera de brotes, para descontar la temporada.
   - **Evidencia fuerte** = |z| ≥ 2.5 y cambio de al menos 25 %.
5. **Cruce** (`cruzar`). A cada candidato del detector le pone las causas fuertes que coinciden en **serie y fechas**. Los demás quedan «sin causa registrada».
6. **Variables** (`construir`). Una fila por producto, sucursal, semana de origen y horizonte de 1 a 4. La **historia** (rezagos, medias, casos, inventario) llega solo hasta el origen; el **plan conocido** (calendario, promociones, cierres) es el de la semana que se pronostica.
7. **Comparación** (`comparar`). Tres ventanas de prueba de 8 semanas al final de la historia (`cortes`); en cada una el modelo se entrena solo con el pasado. Se evalúan 2 líneas base y 4 modelos con MAE y RMSE; `resumen` promedia y mide la mejora contra la **mejor** línea base.
8. **Pronóstico** (`pronosticar`). Entrena con todo lo conocido y pronostica las 4 semanas siguientes al último origen.
9. **Compras** (`tabla_compras`). `comprar = pronóstico de 4 semanas + 1.65 × error de validación − existencias`, redondeado hacia arriba y nunca negativo. Las existencias son la última foto de inventario.
10. **Decisiones** (`margen_promociones` y `decisiones`). Compara el margen de cada promoción con lo que se habría ganado sin ella y arma decisiones con su evidencia.
11. **Reporte.** `reporte_bi.ipynb` encadena todo y escribe las frases con las cifras calculadas, así que se actualiza solo con otra base.

#### Un quiebre de punta a punta: la remodelación de Zona 10

| Paso | Qué se hace | Resultado |
|---|---|---|
| 1. Detector | `detectar`, nivel `sucursal`, serie Zona 10 | Caída del 03/08 al 23/08/2026: 3 semanas, **0 unidades contra 118 esperadas** (−100 %), puntaje 10.9 |
| 2. Causa | Tabla `evento_sucursal`: `sucursal_id` 2, tipo `remodelacion`, 03/08 a 23/08. Se une con `sucursal` (2 = Zona 10, región Metropolitana) | Coincide en serie y en fechas |
| 3. Efecto propio | `efecto` sobre las ventas de Zona 10 | 0 contra 113 esperadas: **−113 unidades, −Q4,513.27**, z = −15.0 |
| 4. Vecina | Sucursales de la misma región: Zona 1 | 234 contra 153 esperadas: **+81 unidades, +Q3,193.38** (+53 %), z = 6.1 |
| 5. Cruce | `cruzar` | Los dos candidatos quedan etiquetados: «sucursal: remodelacion de Zona 10» y «sucursal vecina: remodelacion de Zona 10» |

Lectura: parte de los clientes se fue a Zona 1; el neto fue de unas −32 unidades y −Q1,320 en ventas. Ojo con las cifras de «esperado»: el detector usa la **mediana** (118) y la explicación el **promedio** de las 8 semanas previas (113). Son dos métodos y es normal que difieran.

Los otros cinco efectos están en la sección 8.

#### Lo que no hace

- **No prueba causalidad.** Coincidir en fechas y magnitud es evidencia, no prueba; no hay experimento controlado.
- **El efecto en dinero es sobre ventas, no sobre margen** (salvo en `margen_promociones`).
- **La tabla de compras no considera tiempos de entrega ni pedidos en camino.**
- **Los candidatos sin causa no se presentan como quiebres confirmados.**

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
|---|---|---|
| Esperado = mediana de las últimas 8 semanas normales | La mediana casi no se mueve por un pico anterior, y excluir las semanas anómalas evita que el quiebre se vuelva «normal» a sí mismo | `ventana = 8`, `max_congelado = 16` |
| Distancia con residuo de Poisson, no con desviación estándar | Las ventas son conteos pequeños (unas 2 unidades por producto, sucursal y semana) y hay ceros; con el estadístico simple se escapaban caídas en productos de poco volumen | `z_min = 2.5` |
| Un quiebre son 2 semanas o más | Una semana suelta es ruido (hay una prueba que lo exige) | `min_semanas = 2` |
| Umbrales z ≥ 2.5 y cambio ≥ 40 % | Con z = 2.0 sube el ruido (más candidatos sin causa) y con z = 3.0 se pierde un quiebre que sí tiene causa | z = 2.0: 61 candidatos, 9 con causa. **z = 2.5: 22 candidatos, 6 con causa.** z = 3.0: 10 candidatos, 5 con causa |
| El brote se busca en `reporte_epidemiologico`, no en las ventas | En ventas es una subida moderada y gradual y la referencia móvil se acostumbra: el detector solo no lo marca | Brote en Occidente: +31 %, z = 3.1 (la evidencia más débil, límite 2.5) |
| El efecto del brote usa la participación de la región en la categoría | Si todo el país sube por temporada, no es un brote regional | Solo cuenta subidas |
| Desabasto = inventario en cero confirmado por pedidos no surtidos | El inventario solo no basta; el pedido fallido lo corrobora | Margen de 30 días |
| Variables: historia hasta el origen, plan de la semana objetivo | Evita usar información del futuro | Prueba `test_cambiar_el_futuro_no_cambia_las_variables` |
| Validación temporal, 3 ventanas de 8 semanas | Una validación aleatoria mezclaría semanas futuras en el entrenamiento | Ventanas: 15/06 a 03/08, 10/08 a 28/09 y 05/10 a 23/11 de 2026 |
| La mejora se mide contra la **mejor** línea base | Contra la peor (última semana) saldría inflada y sería un punto débil | Mejor base: media de 4 semanas, MAE 1.524 |
| Modelo elegido: Ridge | Menor MAE y RMSE de los cuatro, aunque las diferencias son pequeñas | MAE 1.358, RMSE 1.821, mejora 10.9 % |
| Stock de seguridad = 1.65 × error de validación del total de 4 semanas | Cubre aproximadamente el 95 % de la demanda esperada | 1 combinación de 76 requiere compra |
| La meta de 15 % **no** se alcanza y se reporta así | Cada serie vende pocas unidades y hay mucho azar; maquillar la cifra sería peor | Para llegar a 15 % habría que bajar el MAE a unos 1.295 |

### 5. Preguntas probables del tutor

**Explica un quiebre de los datos nuevos: causa, periodo y efecto.**
Respuesta: sigue la tabla de «Un quiebre de punta a punta» con el quiebre que pregunten: la serie y las fechas que marcó el detector, la tabla que lo explica (promoción, evento, inventario con abastecimiento o reporte epidemiológico) y el efecto en unidades y quetzales contra lo esperado. Aclara que es evidencia por coincidencia de fechas, no prueba.

**¿Cómo detectas los quiebres?**
Respuesta: cada semana se compara con la mediana de las 8 semanas normales anteriores, midiendo la distancia con el residuo de Poisson. Es anómala si |z| ≥ 2.5 y se aleja al menos 40 %; un quiebre son 2 o más semanas anómalas seguidas en la misma dirección. Se busca por sucursal, por producto y por categoría con región.

**¿Por qué mediana y por qué Poisson?**
Respuesta: la mediana no se deja arrastrar por picos anteriores. Poisson es el modelo natural de conteos pequeños: detecta caídas a cero en productos de poco volumen sin dar falsas alarmas en los de mucho volumen.

**¿Cómo sabes que esa causa explica el quiebre?**
Respuesta: no lo sé con certeza; lo evidencio. Cada causa registrada se mide en sus fechas contra lo esperado y solo cuenta como fuerte si |z| ≥ 2.5 y el cambio es de al menos 25 %. No hay experimento controlado, así que el reporte lo dice.

**¿Por qué el brote no aparece en el detector de ventas?**
Respuesta: porque en ventas es una subida moderada y gradual, y la referencia móvil se acostumbra. Se encuentra en `reporte_epidemiologico` (casos de la región ≥ 1.5 veces lo habitual por 3 semanas) y se mide en ventas: antigripales en Occidente, 151 unidades contra 116 esperadas (+31 %, z = 3.1).

**¿Qué es la validación temporal y cómo evitaste usar el futuro?**
Respuesta: se entrena siempre con semanas anteriores a las que se evalúan, en tres ventanas consecutivas de 8 semanas. Además, las variables de historia (rezagos, medias, inventario, casos) llegan solo hasta la semana de origen; solo el calendario, las promociones y los cierres, que se planifican, son de la semana objetivo. Una prueba lo comprueba cambiando el futuro y verificando que las variables no se mueven.

**¿Cuánto mejora el modelo contra la línea base? ¿Llegó al 15 %?**
Respuesta: Ridge tiene MAE 1.358 contra 1.524 de la mejor línea base (la media de 4 semanas): 10.9 % de mejora. No llega al 15 %; se reporta tal cual. Cada producto vende pocas unidades por sucursal y semana, así que hay mucho azar que ningún modelo explica.

**¿Cuáles son las dos regresiones y qué más probaste?**
Respuesta: las regresiones lineales son Ridge y la regresión de Poisson. Para comparar agregué dos modelos de árboles (bosque aleatorio y gradient boosting con pérdida de Poisson). Los cuatro quedan entre MAE 1.358 y 1.395.

**¿Cómo se calcula cuánto comprar?**
Respuesta: pronóstico de 4 semanas más un stock de seguridad (1.65 por la desviación del error de validación) menos las existencias; si sale negativo, no se compra. Con la base de práctica, solo una combinación de producto y sucursal necesita compra: 7 unidades de Pañuelos desechables en Zona 1 (Q42).

**¿Qué decisiones de precio salen y con qué evidencia?**
Respuesta: tres. Repetir la promoción de Vitamina C al 30 % (102 unidades contra 33 esperadas; margen Q979 contra Q693). No descontar antigripales en Occidente durante un brote y asegurar existencias (+31 % sin descuento). Ante un desabasto de marca, ofrecer el genérico a su precio normal (el ácido acetilsalicílico vendió 88 contra 44 esperadas). Con otra base pueden salir menos de 3 y el reporte lo avisa.

**¿Qué hace la limpieza antes del análisis?**
Respuesta: `limpiar_base` (integrante 3) corrige nulos, duplicados, fechas y atípicos. Con la base de la farmacia, que ya viene limpia, quita 0 filas. Si se analizaran datos sucios sin limpiar, `armar_ventas` avisa del descarte: en la prueba con los CSV de práctica quedaban solo 823 de 8,862 líneas.

### 6. Recetas de cambio en vivo

Para medir el efecto de cada receta usa los «atajos de consola» de la sección 7.

#### B1. Cambiar el tipo de regresión del pronóstico (parámetro `MODELO`)

- **Archivos:** ninguno (es un parámetro). Nombres válidos: `ridge`, `bosque`, `boosting`, `poisson`.
- **Pasos:**
  1. Con variable de entorno: `export MODELO=poisson`.
  2. O con papermill: `-p MODELO poisson` (receta B8).
  3. O en código: `pronosticar(X, "poisson")` y `tabla_compras(X, t, modelo="poisson")`.
- **Comprobar:** el reporte dice «Modelo elegido: `poisson`». Sin `MODELO`, elige el de menor MAE (hoy `ridge`).
- **Qué debería verse (base de práctica, datos completos):** poisson, MAE 1.393, RMSE 1.850, mejora 8.6 %. El pronóstico total de 4 semanas (todas las series) cambia de 631.3 (ridge) a 634.2 (poisson); bosque da 659.9 y boosting 638.1.
- **Errores comunes:** un nombre mal escrito da `ValueError: Modelo desconocido: … Opciones: …`. La tabla de compras usa el mismo modelo que el pronóstico.

#### B2. Agregar un tipo de regresión nuevo (por ejemplo Lasso)

- **Archivo:** `pipeline/pronostico.py`.
- **Pasos:**
  1. En el `import` de `sklearn.linear_model`, agrega `Lasso`.
  2. En el diccionario `MODELOS`, agrega `"lasso": lambda: Lasso(alpha=0.01),`.
- **Comprobar:** `python -m pytest pipeline/tests` (siguen pasando las 21) y luego `MODELO=lasso` en el reporte.
- **Qué debería verse:** con los datos completos, `comparar(X, modelos=("lasso",))` da MAE 1.381, RMSE 1.840, mejora 9.4 %. El reporte lo incluye en la comparación sin tocar nada más y, con `MODELO=lasso`, dice «Modelo elegido: `lasso`».
- **Errores comunes:** agrégalo **en el código**, no desde la consola después de importar: `comparar` toma `MODELOS` al importarse. El escalado y la codificación ya los hace `crear`, no hay que añadirlos.

#### B3. Cambiar un parámetro de un modelo (el `alpha` de Ridge)

- **Archivo:** `pipeline/pronostico.py`, línea `"ridge": lambda: Ridge(alpha=10.0)`.
- **Pasos:** cambia `10.0` por otro valor y mide con el atajo (`modelos=("ridge",)`).
- **Qué debería verse:** `alpha` 1 → MAE 1.358; 10 (actual) → 1.358; 100 → 1.365 (RMSE 1.826). Ridge casi no cambia entre 1 y 10.

#### B4. Agregar una variable al modelo

- **Archivo:** `pipeline/variables.py`, dentro de `construir`.
- **Pasos (ejemplo con el mes de la semana que se pronostica):** debajo de la línea `filas["semana_anio"] = anio` agrega
  ```python
  filas["mes"] = filas.semana.dt.month
  ```
  No hay que tocar `pronostico.py`: el modelo usa todas las columnas numéricas que no sean claves ni la etiqueta.
- **Comprobar:** el atajo imprime `X.shape` con 28 columnas (antes 27). Corre también `python -m pytest pipeline/tests`.
- **Qué debería verse:** `mes` → MAE 1.359 (no mejora). Un rezago más, cambiando `range(4)` por `range(5)` en `historia = {f"rezago_{k}": …}` → MAE 1.359, mejora 10.8 %. Que la mejora sea nula **no** es un fallo de la receta.
- **Regla del futuro:** si la variable es historia (algo que solo se sabe hasta el origen), calcúlala con datos hasta el origen. Si usas el futuro, falla `test_cambiar_el_futuro_no_cambia_las_variables` (comprobado con `filas["fuga"] = filas.unidades.fillna(0)`).
- **Errores comunes:**
  - Variable de texto: `ValueError: could not convert string to float: 'T3'`. Agrega su nombre a `CATEGORICAS` en `pronostico.py`; así la codifica en columnas 0/1 (con un trimestre en texto quedó en MAE 1.356).
  - Variable con vacíos: `ValueError: Input X contains NaN`. Rellénala con `.fillna(0)` o con el valor que corresponda.

#### B5. Cambiar los umbrales de detección de quiebres

- **Archivo:** `pipeline/quiebres.py`, clase `Parametros`: `ventana`, `z_min`, `cambio_min`, `min_semanas`, `min_esperado`, `max_congelado`. O sin tocar el módulo: en el reporte (y en `notebooks/01_quiebres.ipynb`) cambia `p = Parametros()` por `p = Parametros(z_min=3.0)`.
- **Comprobar:** el atajo de candidatos de la sección 7.
- **Qué debería verse:** `z_min` 2.0 → 61 candidatos (9 con causa); 2.5 (actual) → 22 (6 con causa); 3.0 → 10 (5 con causa). El atajo de la sección 7 imprime solo el total de candidatos. Las pruebas de `test_quiebres.py` siguen pasando si cambias `z_min` a 3.0 o `ventana` a 4 en los valores por defecto.

#### B6. Cambiar cuándo una causa cuenta como evidencia fuerte

- **Archivo:** `pipeline/explicar.py`, clase `Criterios` (`z_min = 2.5`, `cambio_min = 0.25`). O en el reporte: `explicar(ventas, t, Criterios(z_min=3.5))`, importando `Criterios`.
- **Qué debería verse:** con los valores actuales hay 6 efectos fuertes. Con `z_min=3.5` quedan 5: **el brote desaparece** (z = 3.1). Con `cambio_min=0.6` quedan 4 fuertes: Zona 1 (+53 %) pasa a débil y el brote también desaparece. Los brotes solo se listan cuando son fuertes.

#### B7. Cambiar el stock de seguridad de las compras

- **Archivo:** `pipeline/compras.py`, parámetro `z` de `tabla_compras` (1.65). En el reporte: `tabla_compras(X, t, modelo=elegido, corte=FECHA_CORTE, z=1.28)`.
- **Qué debería verse (base de práctica, Ridge):**

| `z` | Combinaciones a comprar | Unidades | Inversión |
|---|---|---|---|
| 0 | 0 | 0 | Q0 |
| 1.28 | 1 | 5 | Q30 |
| 1.65 (actual) | 1 | 7 | Q42 |
| 2.33 | 3 | 16 | Q104 |

#### B8. Ejecutar el reporte con otra base, otra fecha de corte u otro modelo

- **Archivos:** ninguno. Los parámetros están en la primera celda de `reportes/reporte_bi.ipynb`: `FARMACIA_DB_URL`, `LIMPIAR`, `FECHA_CORTE` y `MODELO`.
- **Pasos (desde `Proyecto_2/fase2`):**
  ```bash
  export FARMACIA_DB_URL=postgresql+psycopg://USUARIO:CLAVE@HOST:5432/farmacia
  # con variables de entorno
  FECHA_CORTE=2026-09-30 MODELO=poisson jupyter nbconvert --to notebook --execute reportes/reporte_bi.ipynb --output /tmp/prueba.ipynb
  # o con papermill
  papermill reportes/reporte_bi.ipynb /tmp/prueba.ipynb -p MODELO poisson -p FECHA_CORTE 2026-09-30 -p LIMPIAR False
  ```
- **Qué debería verse:** «Datos: 7,839 líneas de venta del 01/06/2025 al 30/09/2026» y «Modelo elegido: `poisson`». Con `LIMPIAR` activo sale además «Limpieza: 0 filas quitadas en total».
- **Errores comunes:**
  - `--inplace` (o escribir sobre el mismo archivo) **sobrescribe el reporte del repositorio**. Para probar, usa `--output` a otra ruta. Para la entrega final sí se usa `--inplace`.
  - Papermill con `No kernel name found in notebook`: agrega `-k python3`, o usa los notebooks con `kernelspec` corregido.
  - `ModuleNotFoundError: limpieza`: la rama no tiene el módulo de limpieza; usa `-p LIMPIAR False` o actualiza la rama.

### 7. Cómo ejecutar y diagnosticar

```bash
cd Proyecto_2/fase2
pip install -r requirements.txt
python -m pytest pipeline/tests                      # 21 pruebas, sin base de datos
export FARMACIA_DB_URL=postgresql+psycopg://USUARIO:CLAVE@HOST:5432/farmacia
jupyter nbconvert --to notebook --execute --inplace reportes/reporte_bi.ipynb   # unos 30 s
```

**Atajo de consola** (para medir las recetas B2 a B4; ejecútalo desde `Proyecto_2/fase2`):

```bash
python - <<'EOF'
from pipeline.datos import cargar_tablas, armar_ventas
from pipeline.variables import construir
from pipeline.pronostico import comparar, resumen
t = cargar_tablas(); v = armar_ventas(t); X = construir(v, t)
print(X.shape)
print(resumen(comparar(X)).round(3))      # los 4 modelos y las 2 líneas base
EOF
```

**Atajo de candidatos** (receta B5):

```bash
python - <<'EOF'
from pipeline.datos import cargar_tablas, armar_ventas
from pipeline.quiebres import detectar, Parametros
v = armar_ventas(cargar_tablas())
for z in (2.0, 2.5, 3.0):
    print(z, len(detectar(v, Parametros(z_min=z))))
EOF
```

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| `KeyError: 'ROBOTIN_GERENTE_PASSWORD'` | No se definió ninguna conexión | Define `FARMACIA_DB_URL` (o las variables `FARMACIA_DB_*` y la contraseña) |
| Warning «N de M líneas de venta se descartaron…» | Datos sucios sin limpiar | Activar `LIMPIAR` o pasar por `limpiar_base` |
| `ModuleNotFoundError: No module named 'pipeline'` (o `'fase2'`) | Se ejecutó desde otra carpeta o con imports viejos | Correr desde `Proyecto_2/fase2`; `pipeline/tests/conftest.py` |
| `ModuleNotFoundError: limpieza` en el reporte | La rama no incluye la limpieza | `-p LIMPIAR False` o actualizar la rama |
| `permission denied for table …` | El rol de la conexión no tiene `SELECT` en alguna de las 10 tablas | Confirmarlo con el integrante 2 (`roles.sql`) |
| `No kernel name found in notebook` | Papermill sin kernel | `-k python3` |
| `ValueError: Modelo desconocido` | `MODELO` mal escrito | Nombres de `MODELOS` en `pronostico.py` |
| `ValueError: Input X contains NaN` o `could not convert string to float` | Una variable nueva con vacíos o de texto | Receta B4 |
| Falla `test_cambiar_el_futuro_no_cambia_las_variables` | Una variable usa información posterior al origen | `variables.py`: calcula con datos hasta el origen |
| Una causa no aparece en la tabla de explicación | Su periodo empieza con menos de 4 semanas de historia previa | `efecto` en `explicar.py` |
| El reporte dice «Son menos de 3 decisiones» | Con otra base no hay suficiente evidencia | `decisiones` en `compras.py`; es un aviso, no un error |
| «No alcanza la meta de 15 %» | Es lo esperado hoy (10.9 %) | Sección 4 |

### 8. Cifras que debo saber de memoria

- **Datos de práctica:** 8,862 líneas de venta, del 01/06/2025 al 30/11/2026, 4 sucursales y 19 productos.
- **Detector:** ventana 8 semanas; z ≥ 2.5; cambio ≥ 40 %; 2 semanas seguidas como mínimo; esperado ≥ 4; congelado 16. Salen **22 candidatos**, **6** con causa y **16** sin causa registrada.
- **Evidencia fuerte:** z ≥ 2.5 y cambio ≥ 25 %. Brote: ≥ 1.5 veces lo habitual durante 3 semanas. Desabasto: ±30 días.
- **Los 6 efectos explicados:**

| Causa | Periodo | Unidades (real contra esperado) | Efecto en unidades | Efecto en ventas |
|---|---|---|---|---|
| Promoción Vitamina C (30 %) | 01/06 a 21/06/2026 | 102 contra 33 | +69 | +Q1,459.20 |
| Remodelación de Zona 10 | 03/08 a 23/08/2026 | 0 contra 113 | −113 | −Q4,513.27 |
| Traslado a Zona 1 (vecina) | 03/08 a 23/08/2026 | 234 contra 153 | +81 | +Q3,193.38 |
| Desabasto de Aspirina (8 pedidos no surtidos) | 23/02 a 19/04/2026 | 12 contra 67 | −55 | −Q1,540.00 |
| Sustituto: ácido acetilsalicílico | 23/02 a 19/04/2026 | 88 contra 44 | +44 | +Q528.00 |
| Brote respiratorio en Occidente (antigripales; 10,364 casos) | 24/11/2025 a 25/01/2026 | 151 contra 116 | +35 | +Q1,406.79 |

- **Variables:** 21,584 filas, 27 columnas, horizontes 1 a 4, 760 filas sin etiqueta (las semanas futuras).
- **Validación:** 3 ventanas de 8 semanas. Ridge por ventana: MAE 1.421, 1.288 y 1.366.
- **Modelos (promedio de las 3 ventanas):**

| Modelo | MAE | RMSE | Mejora del MAE contra la mejor línea base |
|---|---|---|---|
| Ridge | 1.358 | 1.821 | 10.9 % |
| Gradient boosting (Poisson) | 1.374 | 1.850 | 9.8 % |
| Regresión de Poisson | 1.393 | 1.850 | 8.6 % |
| Bosque aleatorio | 1.395 | 1.858 | 8.5 % |
| Línea base: media de 4 semanas | 1.524 | 2.073 | referencia |
| Línea base: última semana | 1.779 | 2.545 | −16.7 % |

- **Meta de 15 %:** no se alcanza; el MAE debería bajar a unos 1.295.
- **Compras:** 76 combinaciones de producto y sucursal; 1 requiere compra: Pañuelos desechables (caja x 100) en Zona 1, **7 unidades, Q42** (pronóstico 19.4, stock de seguridad 9.4, existencias 22).
- **Decisiones:** 3 (repetir Vitamina C al 30 %: margen Q979 contra Q693, hay que vender 2.19 veces lo normal para empatar; no descontar antigripales en un brote: +31 %; ofrecer el genérico en el desabasto: 88 contra 44).
- **Pruebas:** 21 en `pipeline/tests`. El reporte tarda unos 30 segundos.

### 9. Práctica sugerida (30 minutos)

1. Sin mirar la guía, explica la remodelación de Zona 10: qué marcó el detector, qué tabla la explica y el efecto en unidades y quetzales.
2. Haz B1 y B4 en tu computadora y comprueba cada resultado (incluido el error de la variable de texto).
3. Haz B5 y cuenta cuántos candidatos salen con z = 2.0, 2.5 y 3.0.
4. Rompe algo a propósito (por ejemplo, una variable con `filas.unidades`) y encuentra la causa solo con la prueba que falla.

---

## Componente: Red, Docker y CI

- **Red:** Tailscale, nombres `robotin-int1` a `robotin-int4`. Guía completa en `docs/red-tailscale.md`.
- **Docker:** `Proyecto_2/robotin/Dockerfile` y `Proyecto_2/despliegue/computadora-4/docker-compose.yml`. Los nombres `robotin-intN` se resuelven con `IP_INT1`, `IP_INT2` e `IP_INT3` del `.env`. Hay un perfil `simulados` para probar sin las otras computadoras.
- **CI:** exige que cada pull request cierre un issue con `Closes #N`, y corre las pruebas de cada componente.

---

## Revisado por

| Revisor | Receta practicada | Fecha |
|---|---|---|
|  |  |  |
