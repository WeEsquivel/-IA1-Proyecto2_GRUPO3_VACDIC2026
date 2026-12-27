# Guía de defensa · Integrante 4 · Robotín

- **Usuario de GitHub:** sebastian201602929
- **Componentes míos:** Robotín (Python), quiebres y pronóstico (Fase 2), red, Docker y CI
- **Última actualización:** 22/12/2026

> **Qué se comprobó al escribirla:** R1, R2, R3, R4 y R10 se ejecutaron con los servidores simulados y dieron el resultado descrito; de R5 se comprobó la parte del prompt (los marcadores `{usuario}`, `{rol}`…), pero no se corrió la evaluación con un modelo real; R7 la cubre una prueba existente (`test_limite_de_pasos`); R6, R8, R9 y R11 son cambios de constantes o de archivos cuyo efecto sale directamente del código. **Antes de la defensa, practica cada receta una vez.** Si el código cambia, corrige la receta en el mismo pull request.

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

## Componente: Quiebres y pronóstico (Fase 2)

> _Pendiente de llenar con la plantilla (`_plantilla.md`). El tutor puede pedir explicar un quiebre de los datos nuevos y cambiar en vivo el tipo de regresión._

Lo mínimo que debe quedar escrito aquí:

- **El método de detección de quiebres**, por qué se eligió y con qué parámetros.
- **Un quiebre explicado de punta a punta:** serie, fecha, causa (brote, desabasto, promoción o cambio en una sucursal), tablas cruzadas y efecto en unidades y dinero.
- **El pronóstico:** línea base, las dos regresiones, validación temporal y por qué se eligió el modelo. Con los valores de MAE y RMSE.
- **Receta de cambio en vivo:** cambiar el tipo de regresión (es un parámetro del pipeline) y agregar una variable al modelo.
- Las cifras de memoria: MAE y RMSE de cada modelo contra la línea base.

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
