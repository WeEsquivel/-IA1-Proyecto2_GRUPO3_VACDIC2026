# Guía de defensa · Integrante 1 · César

- **Usuario de GitHub:** CessarFr
- **Componentes míos:** servidor de Medicina, servidor de Soporte y reglas de asociación
- **Última actualización:** 26 de diciembre de 2026

---

## Antes de empezar

### Qué instalar

| Programa | Para qué |
|---|---|
| Docker Desktop | Levantar Medicina y Soporte |
| Ollama | Embeddings de Soporte. Después de instalar, `ollama pull nomic-embed-text` |
| Tailscale | Que las otras computadoras lleguen a los servidores |
| Python 3.12 y SWI-Prolog | Solo para correr las pruebas de Medicina y las reglas |
| Go 1.25 | Solo para correr las pruebas de Soporte |

### Preparar y levantar

1. Copia `.env.example` a `.env` en la raíz del repositorio y llena estas dos variables.

   ```
   JWT_SECRETO=<el mismo en todas las computadoras, mínimo 32 caracteres>
   BD_MCP_URL=http://robotin-int2:8004/mcp
   ```

2. Del archivo de datos del tutor, copia todo lo de `soporte_documentos/` a `Proyecto_2/servidores/soporte/catalogo/`. Son `catalogo.csv` y seis documentos `.md`. El CSV no está en el repositorio.
3. Abre Docker Desktop y Ollama, y levanta los dos servidores.

   ```bash
   cd Proyecto_2/despliegue/computadora-1
   docker compose --env-file ../../../.env up -d --build
   docker compose --env-file ../../../.env ps
   ```

4. Para que otra computadora pueda entrar, abre los puertos una sola vez desde PowerShell como administrador.

   ```powershell
   New-NetFirewallRule -DisplayName "Robotin MCP" -Direction Inbound -Protocol TCP -LocalPort 8001,8002 -Action Allow
   ```

### Sin la computadora de la base de datos

Se puede levantar la base con datos de ejemplo en la misma máquina. Agrega al `.env` las cinco contraseñas de base de datos que pide `.env.example` (`POSTGRES_PASSWORD` y las cuatro `ROBOTIN_..._PASSWORD`, sin la de Citas), cambia `BD_MCP_URL` a `http://host.docker.internal:8004/mcp` y ejecuta esto.

```bash
cd Proyecto_2/despliegue/computadora-2
docker compose --env-file ../../../.env up -d --build farmacia-db base-datos
```

### Probar con MCP Inspector

Desde la raíz del repositorio, genera un token de prueba. Dura menos de 5 minutos. Requiere `pip install PyJWT`.

```bash
python -c "import jwt,time;s=[l.split('=',1)[1].strip() for l in open('.env') if l.startswith('JWT_SECRETO=')][0];t=int(time.time());print(jwt.encode({'sub':'usuario:demo','rol':'gerente','iat':t,'exp':t+290},s,algorithm='HS256'))"
```

Luego corre `npx @modelcontextprotocol/inspector`, elige Streamable HTTP, escribe `http://localhost:8001/mcp` o `http://localhost:8002/mcp` y agrega la cabecera `Authorization` con `Bearer <token>`. Más detalle en [mcp-inspector.md](../mcp-inspector.md).

---

## Componente: Medicina (Python y Prolog)

### 1. Qué hace, en tres frases

Es un servidor MCP que orienta sobre síntomas y medicamentos con las reglas escritas en Prolog. Recibe los datos del paciente y devuelve diagnósticos compatibles, medicamentos seguros, los descartados con su motivo y las existencias por sucursal. Solo lo usan el farmacéutico y el gerente, y las existencias las pide al servidor de Base de datos.

### 2. Mapa de archivos

Todo está en `Proyecto_2/servidores/medicina/`.

| Archivo | Qué contiene |
|---|---|
| `server/app.py` | Las 5 tools, los 3 resources y los 2 prompts |
| `server/autenticacion.py` | Verificación del token y roles permitidos |
| `server/validacion.py` | Revisión de los argumentos |
| `server/motor.py` | Puente entre Python y Prolog con `janus` |
| `server/existencias.py` | Arma el SELECT y llama a `consultar` en Base de datos |
| `server/errores.py` | Errores con `codigo` y `mensaje` |
| `prolog/medicina.pl` | Enfermedades, signos de alarma, medicamentos, contraindicaciones e interacciones |
| `tests/` y `prolog/pruebas.pl` | Pruebas del servidor y de las reglas |

### 3. Recorrido

1. Llega un POST a `/mcp` y `ProteccionToken` revisa firma HS256, vigencia y rol. Sin token responde 401 y con rol cliente responde 403.
2. FastMCP llama a la tool. `validacion.py` normaliza el texto y rechaza edades, pesos o listas inválidas.
3. `motor.py` ejecuta la consulta en Prolog, por ejemplo `p_diagnosticar` o `p_recomendar`.
4. Si la tool necesita inventario, `construir_sql` arma el SELECT sobre `v_inventario_actual` unida a `v_catalogo`.
5. `ClienteBaseDatos.consultar` firma un token de servicio con rol farmacéutico y llama a la tool `consultar` del puerto 8004.
6. Se devuelven solo las filas con existencias mayores que cero.

| Tool | Qué devuelve |
|---|---|
| `diagnosticar` | Enfermedades compatibles, descartadas, alarmas y a dónde referir |
| `recomendar_medicamento` | Medicamentos seguros con dosis y los descartados con motivo |
| `verificar_interacciones` | Pares que interactúan y su gravedad |
| `revisar_existencias` | Unidades por sucursal |
| `sugerir_alternativa` | Opciones seguras que sí tienen existencias |

Resources: `medicina://enfermedades`, `medicina://signos-alarma` y `medicina://medicamentos/{principio_activo}`. Prompts: `consulta_paciente` y `revisar_tratamiento`.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
|---|---|---|
| Las reglas están en Prolog | Cada respuesta se puede explicar con la regla que la produjo | 15 enfermedades y 17 medicamentos |
| Con signo de alarma no se recomienda nada | Primero se refiere a médico o emergencias | 17 signos fijos y 2 según edad o embarazo |
| Las enfermedades graves tampoco reciben medicamento | Requieren valoración médica | `requiere_valoracion` |
| Dosis solo de adulto | No se inventan dosis pediátricas | Fuentes MedlinePlus y DailyMed |
| Los datos de la farmacia se piden por MCP | Medicina no tiene credenciales de la base | Solo conoce `BD_MCP_URL` |

### 5. Preguntas probables del tutor

**¿Cómo decide que un diagnóstico es compatible?**
Cada enfermedad tiene criterios, un mínimo, criterios obligatorios y exclusiones. La probabilidad es alta si cumple el 75 % de los criterios, media desde el 50 % y baja en otro caso.

**¿Por qué descarta un medicamento?**
Por alergia, embarazo, edad, porque el paciente ya lo toma, por una interacción grave o por un síntoma que lo prohíbe. Una interacción moderada solo agrega una advertencia.

**¿Cómo evitas una inyección SQL?**
El término solo admite letras, números, espacio, `+`, punto y guion. Además Base de datos solo acepta consultas SELECT y entra con un rol de solo lectura.

**¿Qué pasa si Base de datos está apagada?**
Las tools de inventario responden `DEPENDENCIA_CAIDA`. El diagnóstico y las interacciones siguen funcionando.

### 6. Recetas de cambio en vivo

Después de cualquier cambio en Medicina, reconstruye así.

```bash
cd Proyecto_2/despliegue/computadora-1
docker compose --env-file ../../../.env up -d --build medicina
```

#### Receta: agregar una tool

- **Archivos que se tocan:** `server/app.py`, `tests/test_servidor.py` y `Proyecto_2/robotin/config/roles.yaml`
- **Pasos:**
  1. En `server/app.py`, antes del primer `@mcp.resource`, pega esto.

     ```python
     @mcp.tool(annotations=LECTURA)
     @con_errores
     async def listar_signos_alarma(destino: str | None = None) -> dict[str, Any]:
         """Signos de alarma y a dónde referir"""
         filtro = v.texto(destino, "destino", obligatorio=False)
         signos = motor.signos_alarma()
         if filtro:
             signos = [s for s in signos if s["destino"] == v.normalizar(filtro)]
         return {"signos": signos}
     ```

  2. En `roles.yaml`, agrega `listar_signos_alarma` a la lista `medicina` del farmacéutico y del gerente. Sin esto Robotín no la usa.
  3. En `test_lista_las_cinco_tools` agrega el nombre nuevo al conjunto.
- **Cómo comprobar que funcionó:** en Inspector, List Tools y llamar con `destino` igual a `emergencias`.
- **Qué debería verse:** 9 signos de emergencias.
- **Errores comunes:** olvidar `@con_errores` o no reconstruir la imagen.

#### Receta: agregar un signo de alarma, una enfermedad o una contraindicación

- **Archivos que se tocan:** `prolog/medicina.pl`
- **Pasos:**
  1. Junto a los otros `signo_alarma`, agrega `signo_alarma(vision_borrosa, medico, "Visión borrosa").`
  2. Para una enfermedad se agregan `enfermedad`, sus `criterio`, su `minimo` y sus `indicado`.
  3. Para una contraindicación, `contra_embarazo(med).` o `contra_edad(med, años).`
- **Cómo comprobar que funcionó:** llamar `diagnosticar` con `sintomas` igual a `["vision borrosa"]`.
- **Qué debería verse:** la alarma nueva y `"referir": "medico"`.
- **Errores comunes:** olvidar el punto final o escribir el átomo con tildes o espacios.

#### Receta: cambiar qué rol puede usar Medicina

- **Archivos que se tocan:** `server/autenticacion.py`, `tests/test_autenticacion.py` y `roles.yaml`
- **Pasos:**
  1. Cambia `ROLES_MEDICINA`, por ejemplo a `{"cliente", "farmaceutico", "gerente"}`.
  2. En `roles.yaml` agrega la línea `medicina` al rol nuevo.
  3. Ajusta `test_cliente_no_usa_medicina`, que espera el rechazo.
- **Cómo comprobar que funcionó:** generar el token con `'rol':'cliente'` y conectar en Inspector.
- **Qué debería verse:** la conexión entra en vez de responder 403.
- **Errores comunes:** cambiar solo el servidor. Robotín filtra además con `roles.yaml`.

#### Receta: hacer que una tool pida confirmación

- **Archivos que se tocan:** `server/app.py` y `tests/test_servidor.py`
- **Pasos:**
  1. En la tool elegida cambia `annotations=LECTURA` por `annotations=ToolAnnotations(readOnlyHint=False)`.
  2. Ajusta `test_las_tools_solo_leen`, que exige que todas las tools sean de solo lectura.
- **Cómo comprobar que funcionó:** en List Tools la tool muestra `readOnlyHint` en falso y Robotín pide confirmar antes de llamarla.
- **Qué debería verse:** los botones de confirmar y cancelar en el chat.
- **Errores comunes:** probar en Robotín sin haber reconstruido la imagen o sin reiniciarlo.

#### Receta: cambiar la vigencia máxima del token

- **Archivos que se tocan:** `server/autenticacion.py`, `Proyecto_2/servidores/soporte/internal/autenticacion/token.go` y `Proyecto_2/robotin/app/tokens.py`
- **Pasos:**
  1. Cambia `DURACION_MAXIMA` en Medicina, `DuracionMaxima` en Soporte y `MAX_MINUTOS` en Robotín.
  2. La vigencia que firma Robotín se ajusta con `JWT_EXPIRA_MINUTOS` en el `.env`.
- **Cómo comprobar que funcionó:** un token con vigencia mayor a la permitida responde 401.
- **Qué debería verse:** `Token inválido`.
- **Errores comunes:** el contrato pide 5 minutos. Los otros tres servidores también tienen ese límite.

### 7. Cómo ejecutar y diagnosticar

```bash
# pruebas del servidor
cd Proyecto_2/servidores/medicina
pip install -r requirements.txt
python -m pytest -q

# pruebas de las reglas en Prolog
cd prolog
swipl -q -g run_tests -t halt pruebas.pl

# bitácora del contenedor
cd ../../../despliegue/computadora-1
docker compose --env-file ../../../.env logs -f medicina
```

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| 401 en todas las llamadas | `JWT_SECRETO` distinto o token vencido | `.env` de las dos computadoras |
| 403 | El rol es cliente | `ROLES_MEDICINA` |
| `DEPENDENCIA_CAIDA` | Base de datos apagada o `BD_MCP_URL` mal escrita | Logs de `base-datos` |
| El contenedor no inicia | Falta una variable en el `.env` | Mensaje de `docker compose` |

---

## Componente: Soporte al cliente con RAG (Go)

### 1. Qué hace, en tres frases

Es un servidor MCP que responde sobre productos, precios y políticas de la farmacia. Busca en un índice vectorial hecho con el catálogo y los documentos, y cita la fila o la sección de donde salió cada dato. Si el dato no está, contesta que no lo sabe.

### 2. Mapa de archivos

Todo está en `Proyecto_2/servidores/soporte/`.

| Archivo | Qué contiene |
|---|---|
| `cmd/soporte/main.go` | Variables de entorno, arranque y comando `reindexar` |
| `internal/servidor/servidor.go` | Las tools y sus límites |
| `internal/servidor/recursos.go` y `prompts.go` | Resources y prompts |
| `internal/catalogo/catalogo.go` | Lectura del CSV, partición de políticas y búsqueda de precio |
| `internal/indice/indice.go` | Embeddings con Ollama e índice con `chromem-go` |
| `internal/autenticacion/token.go` | Verificación del token |
| `catalogo/` | Documentos que se indexan |
| `tests/` | Pruebas, con un embedder simulado |

### 3. Recorrido

1. Al arrancar, `catalogo.Cargar` lee el CSV y los `.md` y calcula una huella de su contenido.
2. Si no hay índice o la huella cambió, `Reindexar` pide a Ollama un vector por cada producto y por cada fragmento de política.
3. Llega un POST a `/mcp`, se valida el token y se entrega al rol su lista de tools.
4. `buscar_producto` junta coincidencias por palabra con las más parecidas por vector que pasen el umbral.
5. `consultar_precio` no usa vectores. Busca el nombre exacto con `BuscarPrecio`.
6. `consultar_politica` trae hasta 3 fragmentos que pasen su umbral.

| Tool | Quién la ve |
|---|---|
| `buscar_producto`, `consultar_precio`, `consultar_politica` | Los tres roles |
| `reindexar_catalogo` | Solo gerente, y exige `confirmar` en verdadero |

Resources: `soporte://indice`, `soporte://documentos` y `soporte://documentos/{id}`. Prompts: `atencion_cliente` y `comparar_productos`.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
|---|---|---|
| Un fragmento por producto y políticas partidas por encabezado | Cada cita apunta a una sola fuente | 19 productos y 6 fragmentos |
| El precio no entra en el vector y exige nombre exacto | Nunca se da un precio parecido | `consultar_precio` con Viagra responde que no lo sabe |
| Dos umbrales | Los productos y las políticas tienen similitudes distintas | 0.6 y 0.66 |
| `nomic-embed-text` en Ollama | Corre local y sin costo | Productos válidos 0.60 a 0.77, temas ajenos 0.53 a 0.60 |

### 5. Preguntas probables del tutor

**¿Por qué RAG no entrena al modelo?**
El modelo de embeddings no cambia. Solo convierte texto en vectores que se guardan en el índice, y en cada pregunta se busca lo más parecido.

**¿Qué se guarda y qué se consulta?**
Se guarda el vector, el texto y la fuente de cada fragmento en `indice_vectorial`. Al consultar se vectoriza la pregunta y se compara con esos vectores.

**¿Cómo evitas que invente?**
Las tools solo devuelven texto de los documentos. Si nada pasa el umbral responden que no lo saben.

**¿Qué pasa si cambian el catálogo?**
La huella ya no coincide y el índice se rehace al reiniciar. El gerente también puede usar `reindexar_catalogo`.

### 6. Recetas de cambio en vivo

Después de un cambio de código, reconstruye así.

```bash
cd Proyecto_2/despliegue/computadora-1
docker compose --env-file ../../../.env up -d --build soporte
```

#### Receta: agregar un producto al catálogo

- **Archivos que se tocan:** `catalogo/catalogo.csv`
- **Pasos:**
  1. Agrega una fila con `producto,presentacion,categoria,laboratorio,precio_q,requiere_receta`.
  2. Ejecuta `docker compose --env-file ../../../.env restart soporte`.
- **Cómo comprobar que funcionó:** `consultar_precio` con el nombre nuevo.
- **Qué debería verse:** `"encontrado": true` con la fila nueva.
- **Errores comunes:** poner coma decimal sin comillas, que parte el precio en dos columnas.

#### Receta: agregar una tool

- **Archivos que se tocan:** `internal/servidor/servidor.go`, `tests/servidor_test.go` y `robotin/config/roles.yaml`
- **Pasos:**
  1. En `servidor.go`, antes de `if rol == "gerente"`, pega esto.

     ```go
     mcp.AddTool(srv, &mcp.Tool{
     	Name:        "listar_categorias",
     	Description: "Categorías del catálogo y cuántos productos tiene cada una.",
     	Annotations: lectura,
     }, func(_ context.Context, req *mcp.CallToolRequest, _ struct{}) (*mcp.CallToolResult, any, error) {
     	bitacora(req, "listar_categorias")
     	conteo := map[string]int{}
     	for _, p := range s.Indice.Contenido().Productos {
     		conteo[p.Categoria]++
     	}
     	return exito(map[string]any{"categorias": conteo}), nil, nil
     })
     ```

  2. En `roles.yaml` agrega `listar_categorias` a la lista `soporte` de cada rol.
  3. En `TestCadaRolVeSusTools` cambia `len(nombres) != 4` por `5`.
- **Cómo comprobar que funcionó:** List Tools y llamar la tool sin argumentos.
- **Qué debería verse:** cada categoría con su cantidad.
- **Errores comunes:** pegarla dentro del bloque del gerente, que la oculta a los demás.

#### Receta: cambiar quién puede usar una tool

- **Archivos que se tocan:** `internal/servidor/servidor.go` y `roles.yaml`
- **Pasos:**
  1. Encierra el `mcp.AddTool` en una condición, por ejemplo `if rol != "cliente" { ... }`.
  2. Quita la tool de la lista del cliente en `roles.yaml`.
  3. Ajusta las pruebas que la llaman con el rol cliente.
- **Cómo comprobar que funcionó:** List Tools con un token de cliente.
- **Qué debería verse:** la tool ya no aparece.
- **Errores comunes:** cambiar solo `roles.yaml`, que no protege al servidor.

#### Receta: cambiar un umbral

- **Archivos que se tocan:** `.env`
- **Pasos:**
  1. Cambia `UMBRAL_SIMILITUD` o `UMBRAL_POLITICAS`, un número entre 0 y 1.
  2. Ejecuta `docker compose --env-file ../../../.env up -d soporte`.
- **Cómo comprobar que funcionó:** leer el resource `soporte://indice`.
- **Qué debería verse:** el umbral nuevo. Más alto significa menos respuestas.
- **Errores comunes:** usar `restart`, que no vuelve a leer el `.env`.

### 7. Cómo ejecutar y diagnosticar

```bash
# pruebas
cd Proyecto_2/servidores/soporte
go test ./...

# bitácora del contenedor
cd ../../despliegue/computadora-1
docker compose --env-file ../../../.env logs -f soporte
```

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| `DEPENDENCIA_CAIDA` | Ollama cerrado | `http://localhost:11434` |
| El contenedor se reinicia | Falta `catalogo.csv` | Carpeta `catalogo/` |
| La primera respuesta tarda mucho | Ollama está cargando el modelo | Esperar hasta 3 minutos |
| 401 | Secreto distinto o token vencido | `.env` |

---

## Componente: reglas de asociación (Python)

### 1. Qué hace, en tres frases

Busca qué productos se compran juntos en las ventas de la farmacia. Con eso genera reglas, propone 3 combos y los guarda en `models/reglas`. El servidor de Marketing carga esos archivos para sugerir productos relacionados.

### 2. Mapa de archivos

| Archivo | Qué contiene |
|---|---|
| `fase2/reglas/__main__.py` | Orden de ejecución y parámetros |
| `fase2/reglas/datos.py` | Consultas a la base |
| `fase2/reglas/canastas.py` | Una canasta por venta |
| `fase2/reglas/minado.py` | FP-Growth o Apriori y filtro de reglas |
| `fase2/reglas/evaluacion.py` | Corte por fecha y comparación con los más vendidos |
| `fase2/reglas/negocio.py` | Filtros por rol, receta y existencias |
| `fase2/reglas/combos.py` | Elección de los combos |
| `models/reglas/reglas.json` y `metrics.json` | Resultado |

### 3. Recorrido

1. `datos.cargar` lee ventas, detalle, productos e inventario.
2. `construir_canastas` agrupa los productos distintos de cada venta.
3. `dividir_por_fecha` deja las últimas 4 semanas para prueba.
4. `minar_reglas` saca los conjuntos frecuentes y se queda con las reglas de lift mayor que 1.
5. `evaluar` mide cuántas veces un producto recomendado estaba en la canasta real.
6. Se vuelve a minar con todas las ventas, se arman los combos y `exportar` escribe los dos archivos.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
|---|---|---|
| Soporte mínimo 0.005 y confianza mínima 0.2 | Dan reglas con ventas suficientes | 8 reglas con 6100 canastas |
| Corte por fecha y no al azar | Simula predecir ventas futuras | 5781 canastas de entrenamiento y 319 de prueba |
| Se compara con los más vendidos | Es la línea base | Reglas 65.9 %, más vendidos 74.5 % |
| Completar con los más vendidos | Las reglas solas no alcanzan para 5 sugerencias | 80.1 % |
| Al cliente no se le sugiere nada con receta | Seguridad | `negocio.py` |

Con los datos de ejemplo las reglas solas no superan a los más vendidos, porque son 19 productos y pocos concentran las ventas. Solo la mezcla de ambos los supera.

### 5. Preguntas probables del tutor

**Explica una regla con soporte, confianza y lift.**
Pañuelos desechables lleva a Antigripal. El 12.8 % de las ventas tiene ambos, el 94.6 % de quienes llevan pañuelos llevan antigripal y el lift de 4.26 dice que es 4 veces más probable que en una venta cualquiera.

**¿Qué combos propones y cómo se eligieron?**
Vibranium-C con Vitamina C, Multiversina con Suero oral y Jarabe para la tos con Antigripal. Se ordenan por lift multiplicado por el margen de los dos productos.

**¿Por qué FP-Growth?**
Da las mismas reglas que Apriori sin generar todos los candidatos, así que es más rápido. Se puede cambiar con `--algoritmo apriori`.

**¿Las reglas sirven si cambian los datos?**
No se reutilizan. Se vuelven a minar con el mismo comando sobre la base nueva.

### 6. Recetas de cambio en vivo

#### Receta: volver a minar con otros parámetros

- **Archivos que se tocan:** ninguno, son parámetros del comando
- **Pasos:**
  1. Instala con `pip install -r Proyecto_2/fase2/reglas/requirements.txt`.
  2. Define la contraseña del gerente. En PowerShell es `$env:ROBOTIN_GERENTE_PASSWORD="..."`. Si la base está en otra computadora, define también `FARMACIA_DB_HOST`.
  3. Desde `Proyecto_2/fase2` ejecuta esto.

     ```bash
     python -m reglas --soporte-min 0.02 --confianza-min 0.5
     ```

  4. Si Marketing corre en otra computadora, copia allí `models/reglas/`. Luego, desde `despliegue/computadora-2`, ejecuta `docker compose --env-file ../../../.env restart marketing`.
- **Cómo comprobar que funcionó:** la última salida dice cuántas reglas guardó.
- **Qué debería verse:** con los datos de ejemplo, 5 reglas en lugar de 8.
- **Errores comunes:** ejecutar fuera de `fase2` o sin la base encendida.

| Parámetro | Valores | Efecto con los datos de ejemplo |
|---|---|---|
| `--soporte-min` | entre 0 y 1 | Más alto deja menos reglas |
| `--confianza-min` | entre 0 y 1 | Más alto deja solo las reglas más seguras |
| `--nivel` | `producto`, `principio_activo`, `categoria` | Por categoría salen 6 reglas |
| `--orden` | `confianza`, `lift` | Cambia cuál se recomienda primero |
| `--k` | número | Cuántas sugerencias se evalúan |
| `--semanas-prueba` | número | Cuántas semanas se apartan para evaluar |

### 7. Cómo ejecutar y diagnosticar

```bash
cd Proyecto_2/fase2
python -m reglas
python -m pytest reglas -q
```

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| `Falta ROBOTIN_GERENTE_PASSWORD` | No se definió la variable | Terminal actual |
| Error de conexión | Base apagada o puerto distinto | `FARMACIA_DB_HOST` y `FARMACIA_DB_PUERTO` |
| `No module named reglas` | Carpeta equivocada | Ejecutar desde `Proyecto_2/fase2` |
| Marketing muestra reglas viejas | No se reinició | Reiniciar `marketing` |

---

## Cifras que debo saber de memoria

- Puertos 8001 Medicina, 8002 Soporte y 8004 Base de datos.
- Tokens HS256 de 5 minutos como máximo, con 30 segundos de tolerancia.
- Medicina tiene 5 tools, 3 resources y 2 prompts. 15 enfermedades y 17 medicamentos.
- Soporte tiene 4 tools, 3 resources y 2 prompts. 19 productos y 6 fragmentos de políticas.
- Umbrales 0.6 para productos y 0.66 para políticas.
- Búsqueda de producto 5 resultados por defecto y 10 como máximo. Consultas de hasta 200 caracteres.
- 6100 canastas, soporte 0.005, confianza 0.2 y 8 reglas.
- Acierto en 5 sugerencias: reglas 65.9 %, más vendidos 74.5 %, mezcla 80.1 %.

---

## Revisado por

| Revisor | Receta practicada | Fecha |
|---|---|---|
|  |  |  |
