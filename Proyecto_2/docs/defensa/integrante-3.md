# Guía de defensa · Integrante 3 · Wylson Enrique Esquivel Cuy

* **Usuario de GitHub:** WeEsquivel
* **Componentes míos:** Servidor MCP de Citas (`citas`, Python) con su base de datos (`bases/citas`), módulo de limpieza de datos (`fase2/limpieza`, Python), corrida parametrizada de la Fase 2 (`fase2/corrida`, Python) y despliegue Docker de la Computadora 3 (`despliegue/computadora-3`).
* **Última actualización:** 2026-12-27

---

## Componente: Servidor MCP de Citas (Python)

### 1. Qué hace, en tres frases

Es un servidor MCP (FastMCP, Streamable HTTP en `/mcp`, puerto `8005`) que lista servicios, calcula espacios libres, agenda y cancela citas en PostgreSQL y crea el evento en Google Calendar. Recibe un JWT HS256 en cada petición; el rol, el cliente y la sucursal salen **solo del token**, nunca de un argumento. Devuelve JSON, o un error `{"codigo","mensaje"}` con `isError` cuando algo falla.

### 2. Mapa de archivos

Carpeta `Proyecto_2/servidores/citas/server/`.

| Archivo | Qué contiene |
| --- | --- |
| `app.py` | Crea el servidor. `ServidorCitas` filtra tools, resources y prompts por rol y traduce los errores al contrato. |
| `autenticacion.py` | Valida el JWT (firma, `exp` obligatorio, vigencia máxima) y el `Origin`. Deja la identidad en un `contextvar`. |
| `permisos.py` | Diccionarios `TOOLS`, `RESOURCES` y `PROMPTS`: qué rol usa qué. |
| `herramientas.py` | Registra las 7 tools, 3 resources y 2 prompts (`@mcp.tool()`, `@mcp.resource()`, `@mcp.prompt()`). |
| `base.py` | Conexión como `robotin_citas`. Cada transacción empieza con `SET LOCAL` del rol, cliente y sucursal. |
| `consultas.py` | Servicios, sucursales y espacios libres. |
| `operaciones.py` | Agendar, cancelar, agenda y asistencia, cada una en una sola transacción. |
| `calendario.py` | Cliente de Google Calendar (cuenta de servicio) y calendario simulado para las pruebas. |
| `validacion.py` | Valida fechas y horas de entrada (`AAAA-MM-DD`, `AAAA-MM-DDTHH:MM`). |
| `errores.py` | `ErrorTool` y `resultado_error`: los códigos del contrato. |
| `../../bases/citas/citas.sql` | Usuario `robotin_citas`, restricción contra citas traslapadas y seguridad por filas. |

### 3. Recorrido

Ejemplo: un cliente agenda una cita (`agendar_cita`).

1. Llega `POST /mcp` con `Authorization: Bearer <JWT>`. El middleware de `autenticacion.py` valida la firma con `JWT_SECRETO`, el `exp` y el rol. Si algo falla responde `401`; un `Origin` ajeno responde `403`.
2. `identidad_desde_claims` arma la `Identidad` (sub, rol, cliente_id, sucursal_id) y la deja en el `contextvar`.
3. `app.py` revisa en `permisos.py` si el rol puede usar la tool. Si no, responde `PERMISO_DENEGADO`, aunque el cliente conozca el nombre.
4. `herramientas.agendar_cita` valida la entrada con `validacion.inicio_cita` y abre `base.transaccion(ident)`. Esa transacción hace `SET LOCAL` del rol, del `cliente_id` y de la sucursal. Desde ahí la seguridad por filas de PostgreSQL decide qué filas ve.
5. `operaciones.agendar` toma un candado por sucursal (`pg_advisory_xact_lock`), vuelve a verificar la disponibilidad, inserta la cita y crea el evento en Google Calendar. `cliente_efectivo` fija el cliente: para el rol cliente siempre es el del token.
6. Si algo falla después de crear el evento, `operaciones.compensar` lo borra de Google. Si dos reservas chocan, la perdedora recibe `CONFLICTO`.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| Rol, cliente y sucursal salen del token y se fijan con `SET LOCAL` | Una tool no puede recibir «soy el cliente 7» como argumento de confianza. La base aplica la seguridad por filas aunque el código se equivoque. | `test_rechazos.py`: la base no entrega citas ajenas ni con SQL directo. |
| Un candado de PostgreSQL por sucursal en `agendar` | Dos reservas simultáneas chocaban en la restricción de exclusión y se interbloqueaban. | La perdedora recibe `CONFLICTO`; hay una prueba de reservas concurrentes. |
| La restricción `cita_sin_traslape` (gist EXCLUDE) vive en la base | Garantiza que no haya dos citas traslapadas aunque una no se vea por la seguridad por filas. | Es la última barrera; el código solo la anticipa. |
| `NO_ENCONTRADO` cuando la cita existe pero es de otro cliente | No confirmar que existe: una cita ajena se ve igual que una inexistente. | Pasa en `cancelar_cita` y `registrar_asistencia`; lo cubre `test_rechazos.py`. |
| Vigencia máxima del token de 5 minutos (+30 s de tolerancia) | Lo fija el contrato de los 5 servidores. | `DURACION_MAXIMA = 300`, `TOLERANCIA = 30` en `autenticacion.py`. |
| Calendario simulado en las pruebas, Google real en producción | Las pruebas no dependen de credenciales ni de internet. | Sin credenciales, `consultar_disponibilidad` y `agendar_cita` responden `DEPENDENCIA_CAIDA`. |

### 5. Preguntas probables del tutor

**¿Cómo valida Citas la identidad? ¿Qué impide ver o cancelar citas ajenas?**
Respuesta: El token HS256 se valida en `autenticacion.py` (firma, `exp` obligatorio, máximo 5 minutos). El rol y el `cliente_id` salen solo del token y se fijan con `SET LOCAL` al empezar cada transacción; la seguridad por filas de PostgreSQL deja ver únicamente las citas de ese cliente. Si una cita es de otro, la respuesta es `NO_ENCONTRADO`, igual que si no existiera.

**¿Qué ve cada rol?**
Respuesta: Cliente: `listar_servicios`, `consultar_disponibilidad`, `agendar_cita`, `mis_citas` y `cancelar_cita`. Farmacéutico: las del cliente salvo `mis_citas`, más `agenda_sucursal` y `registrar_asistencia`. Gerente: solo lectura (`listar_servicios`, `consultar_disponibilidad` y `agenda_sucursal`).

**¿Qué pasa si dos personas reservan el mismo espacio a la vez?**
Respuesta: Un candado por sucursal las pone en fila; la que llega segunda recibe `CONFLICTO`. Aunque el candado fallara, la restricción de exclusión de la base impide guardar dos citas traslapadas.

**¿Qué pasa si Google Calendar falla?**
Respuesta: `consultar_disponibilidad` y `agendar_cita` responden `DEPENDENCIA_CAIDA`. Si falla después de crear el evento, `compensar` lo borra para no dejar eventos huérfanos. `listar_servicios`, `mis_citas`, los resources y los prompts no dependen de Google.

### 6. Recetas de cambio en vivo

Las probé en una copia del servidor contra una base de Citas local.

#### Receta: agregar una tool nueva (por ejemplo `ping_citas`, solo gerente)

* **Archivos que se tocan:** `server/permisos.py`, `server/herramientas.py`, y las pruebas que cuentan el catálogo.
* **Pasos:**
  1. En `permisos.py`, dentro de `TOOLS`, agregar `"ping_citas": {"gerente"},`.
  2. En `herramientas.py`, dentro de `registrar`, junto a las otras tools:

     ```python
     @mcp.tool()
     async def ping_citas() -> dict:
         """Responde que el servidor de Citas está vivo (solo gerente)."""
         return {"ok": True}
     ```
  3. Actualizar las pruebas que fijan el catálogo (ver «Qué debería verse»).
* **Cómo comprobar que funcionó:** `cd Proyecto_2/servidores/citas` y `python -m pytest tests -q`. O con el MCP Inspector y un token de gerente: `tools/list` debe mostrar `ping_citas`; con un token de cliente no.
* **Qué debería verse:** con un token de gerente la tool responde `{"ok": true}`; con un token de cliente responde `PERMISO_DENEGADO`. Dos pruebas fallan hasta que se actualizan, porque fijan el catálogo: `test_el_catalogo_completo_tiene_7_tools_3_resources_y_2_prompts` y `test_gerente_es_solo_lectura` (ambas en `tests/test_recursos_y_prompts.py`).
* **Errores comunes:** olvidar `permisos.py` (la tool existe pero nadie la ve); un nombre distinto entre `permisos.py` y la función.

#### Receta: cambiar quién puede usar una tool (por ejemplo, que el farmacéutico use `mis_citas`)

* **Archivos que se tocan:** `server/permisos.py`.
* **Pasos:** en `TOOLS`, cambiar `"mis_citas": {"cliente"}` por `"mis_citas": {"cliente", "farmaceutico"}`.
* **Cómo comprobar que funcionó:** `python -m pytest tests -q`, o `tools/list` con un token de farmacéutico.
* **Qué debería verse:** `mis_citas` aparece en la lista del farmacéutico. Fallan dos pruebas que fijaban lo contrario: `test_mis_citas_es_solo_del_cliente[farmaceutico-extra0]` y `test_farmaceutico_ve_agenda_y_asistencia_pero_no_mis_citas`. Hay que actualizarlas o revertir el cambio.
* **Errores comunes:** que `mis_citas` use el `cliente_id` del token y un farmacéutico no tenga ninguno. Revisar qué devuelve en ese caso. Además, `docs/contratos.md` (roles.yaml) debe actualizarse con un PR que aprueben los 4.

#### Receta: cambiar la vigencia máxima del token

* **Archivos que se tocan:** `server/autenticacion.py` (`DURACION_MAXIMA`).
* **Pasos:** cambiar `DURACION_MAXIMA = 300` al valor en segundos que se pida (por ejemplo `600`).
* **Cómo comprobar que funcionó:** firmar un token con `exp` a 8 minutos y llamar a `/mcp`: antes daba `401` por vigencia excesiva; después ya no. `python -m pytest tests/test_autenticacion.py -q`.
* **Qué debería verse:** la suite sigue pasando, porque `test_vigencia_mayor_a_cinco_minutos_es_401` usa un token de 60 minutos. Si piden un valor mayor a 60 minutos, esa prueba se ajusta.
* **Errores comunes:** olvidar que la vigencia es un acuerdo de los 5 servidores (`docs/contratos.md`): si solo cambia Citas, los demás servidores siguen rechazando.

### 7. Cómo ejecutar y diagnosticar

```powershell
# Servidor directo (necesita la base de Citas y JWT_SECRETO de 32 caracteres o más en el entorno)
cd Proyecto_2\servidores\citas
pip install -r requirements.txt
python -m server

# Pruebas (calendario simulado, misma base)
$env:ROBOTIN_CITAS_PASSWORD = "<la del .env>"
python -m pytest tests -q
```

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| `401` con un token que parece bueno | `JWT_SECRETO` distinto al del que firmó, `exp` ausente o vigencia mayor a 5 minutos | `autenticacion.py` (`verificar`) |
| `PERMISO_DENEGADO` en una tool que sí existe | El rol del token no está en `permisos.TOOLS` | `permisos.py` |
| `DEPENDENCIA_CAIDA` al agendar o consultar | Sin credenciales de Google o sin conexión | `GOOGLE_CREDENCIALES_RUTA` y `calendario.py` |
| `connection failed ... Connection refused` | La base no está arriba, o el puerto no coincide (`CITAS_DB_PUERTO`) | `docker compose ps`, `.env` |
| `python -m server` dice que `server` es un paquete | Falta el código: otra rama | `git checkout main` |

---

## Componente: Módulo de limpieza de datos (Python)

### 1. Qué hace, en tres frases

Limpia las tablas de la farmacia con reglas declaradas en una configuración: nulos, duplicados, fechas, atípicos, nombres inconsistentes y llaves huérfanas. Recibe un diccionario de DataFrames (de PostgreSQL o de CSV) y devuelve las tablas limpias más un reporte antes y después, y los rechazados con su motivo. Nada del código conoce la farmacia: las tablas y las decisiones viven en `config_farmacia.py`.

### 2. Mapa de archivos

Carpeta `Proyecto_2/fase2/limpieza/`.

| Archivo | Qué contiene |
| --- | --- |
| `config_farmacia.py` | **Las reglas por tabla** (`obligatorias`, `imputar`, `rangos`, `iqr`, `nombres`, `referencias`). Casi todo cambio se hace aquí. |
| `config.py` | Las clases `Config`, `Tabla`, `Rango`, `Iqr`, `Nombre`. |
| `pipeline.py` | `limpiar_base`: el orden de las reglas y la reasignación de llaves de filas fusionadas. |
| `tipos.py`, `nulos.py`, `recalculo.py` | Tipos, nulos (también «N/A», «-»), y recálculo del total de una venta desde sus líneas. |
| `duplicados.py` | Exactos, misma llave, clave única y duplicados lógicos. |
| `fechas.py` | Formatos mezclados a fecha real; imposibles se vacían. |
| `atipicos.py` | Rangos de negocio, IQR por grupo y contraste del precio del catálogo con las ventas. |
| `nombres.py` | «Bayer», «BAYER S.A.», «bayer » → un solo nombre. |
| `integridad.py` | Filas que apuntan a algo que ya no existe. |
| `reporte.py` | Reporte `.md` y `.json` antes y después. |
| `__main__.py` | `python -m limpieza` (con `--entrada` de CSV o `--bd`). |
| `tests/` | Una prueba por regla, con datos sintéticos de `datos_sucios.py`. |

### 3. Recorrido

1. `python -m limpieza --bd` (o `--entrada <carpeta>`) carga las tablas y llama a `limpiar_base(tablas, CONFIG_FARMACIA)`.
2. `pipeline.py` aplica, por tabla y en orden: tipos y texto, fechas, nulos, duplicados, atípicos, nombres y llaves huérfanas.
3. Cada regla anota lo que hizo en el reporte. Lo que se quita va a `rechazados/<tabla>.csv` con su motivo.
4. Se recalculan los totales de venta que quedaron vacíos y se reasignan las llaves de las filas fusionadas (las tablas hijas apuntan a la fila que queda).
5. `reporte.guardar` escribe `reporte_limpieza.md` y `reporte_limpieza.json`. La entrada nunca se modifica.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| Reglas en `config_farmacia.py`, no en el código | Si el tutor cambia una columna o el grupo cambia una decisión, se edita ahí. | Las decisiones están justificadas en `docs/limpieza-reglas.md`. |
| Cantidad, descuento, existencias y total inválidos: **excluir** | No se puede saber el valor real. | `Rango(..., decision="excluir")`. |
| Precio en cero: **corregir** con el típico del mismo producto | Es un error de captura; el precio típico sí se conoce. | Mediana de `precio_unitario` por `producto_id`. |
| IQR con `k = 10` en cantidad y `k = 3` en precio | Con `k = 10`, un 999 entre compras de 1 a 3 se detecta y una compra grande normal no. | Prueba `test_iqr_detecta_el_999_y_respeta_las_compras_grandes`. |
| Nombres: se unen variantes por forma y por similitud ≥ 0.88 | «Bayer» y «BAYER S.A.» son el mismo laboratorio. | Tabla de equivalencias en el reporte. |
| Fecha ambigua `05/01/2026` se lee día/mes | Es la convención local. | `Config.dia_primero`; `--mes-primero` la invierte. |
| Los nulos legítimos no se «arreglan» | Significan algo (venta sin cliente, pedido no surtido, promoción general). | `venta.cliente_id` ≈ 38 % vacío en los datos limpios. |
| Datos ya limpios pasan sin cambios | Con los datos nuevos no se debe dañar lo válido. | 0 diferencias en las 11 tablas del zip. |

### 5. Preguntas probables del tutor

**¿Qué hace el módulo con un descuento de 150 %?**
Respuesta: La regla `Rango("descuento", minimo=0, maximo=100)` lo marca como imposible y la decisión es `excluir`: la fila va a `rechazados/detalle_venta.csv` con su motivo, porque no se sabe cuál era el descuento real.

**¿Qué pasa con un precio de cero?**
Respuesta: Se corrige con el precio típico (la mediana) del mismo producto. El precio del catálogo también se contrasta con la mediana de lo cobrado en las ventas, y se corrige si es ≤ 0 o se aparta más de 10 veces.

**¿Cómo sabes que no daña datos válidos?**
Respuesta: Una prueba corre el módulo sobre datos ya limpios, con otra configuración, y comprueba que las tablas salen iguales y el reporte sin cambios. Con el zip del tutor dio 0 diferencias en las 11 tablas.

**¿Cómo lo usarías con otra base de datos?**
Respuesta: Se declara una `Tabla` por cada tabla en una `Config` (columnas, llave, obligatorias, imputación) y se llama a `limpiar_base`. No hay nada de la farmacia en el código. La prueba `test_otra_base.py` lo demuestra.

### 6. Recetas de cambio en vivo

#### Receta: cambiar la decisión de una regla (por ejemplo, conservar los descuentos fuera de rango)

* **Archivos que se tocan:** `fase2/limpieza/config_farmacia.py`.
* **Pasos:**
  1. Buscar la tabla `detalle_venta` y la regla `Rango("descuento", minimo=0, maximo=100, decision="excluir", ...)`.
  2. Cambiar `decision="excluir"` por `decision="conservar"`. Las opciones son `excluir`, `corregir` y `conservar`. `corregir` usa el valor típico de su `grupo` (por ejemplo, `producto_id`).
  3. Ajustar el `motivo` para que el reporte diga por qué.
* **Cómo comprobar que funcionó:** `cd Proyecto_2/fase2` y `python -m pytest limpieza -q`. Para verlo en datos: `python -m limpieza --entrada <carpeta de CSV> --salida salida` y revisar `reporte_limpieza.md` y `rechazados/`.
* **Qué debería verse:** una fila de detalle con descuento 150 deja de rechazarse (en una prueba con 3 líneas de detalle, pasé de 2 filas a 3). Falla una prueba, `test_pipeline.py::test_detalle`, que esperaba el descuento excluido. Hay que actualizarla o revertir el cambio.
* **Errores comunes:** escribir mal la decisión (hay una prueba que exige una decisión válida); no explicar el motivo (otra prueba lo exige).

#### Receta: agregar una regla de rango nueva

* **Archivos que se tocan:** `fase2/limpieza/config_farmacia.py` y una prueba en `limpieza/tests/test_reglas_de_atipicos.py`.
* **Pasos:** dentro de `rangos=(...)` de la tabla, agregar `Rango("columna", minimo=..., maximo=..., decision="excluir", motivo="...")`.
* **Cómo comprobar que funcionó:** `python -m pytest limpieza -q`; las pruebas exigen que toda regla tenga decisión válida y motivo.
* **Qué debería verse:** la regla aparece en «Decisiones y justificación» del reporte, y el contador de atípicos tratados cambia.
* **Errores comunes:** que la columna no exista en los datos (el reporte lo avisa como advertencia, no falla).

### 7. Cómo ejecutar y diagnosticar

```powershell
cd Proyecto_2\fase2
pip install -r requirements.txt
python -m pytest limpieza -q
python -m limpieza --entrada C:\ruta\datos_practica --salida salida
$env:ROBOTIN_GERENTE_PASSWORD = Read-Host "Contraseña"
python -m limpieza --bd --salida salida
```

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| «La tabla X de la configuración no vino en los datos» | El CSV o la tabla no existe; se salta | Advertencias generales del reporte |
| Se quitó una fila válida | Una regla de rango o IQR muy estricta | `rechazados/<tabla>.csv` y `config_farmacia.py` |
| Una fecha quedó vacía | Era imposible (31/02, mes 13) | Advertencias de la tabla en el reporte |
| `password authentication failed` con `--bd` | La clave de `robotin_gerente` no coincide con la de la base | `ROBOTIN_GERENTE_PASSWORD` |

---

## Componente: Corrida parametrizada de la Fase 2 (Python)

### 1. Qué hace, en tres frases

Un solo comando, `python -m corrida`, corre toda la Fase 2: compara los modelos de pronóstico, entrena y exporta el clasificador de abandono, mina las reglas de asociación y ejecuta el reporte de BI. Solo cambian la conexión y las fechas de corte; la regresión, el clasificador y el umbral también son parámetros. Deja la carpeta `models/`, el reporte ejecutado (`.ipynb` y `.html`) y un `corrida.json` con lo que pasó.

### 2. Mapa de archivos

Carpeta `Proyecto_2/fase2/corrida/`.

| Archivo | Qué contiene |
| --- | --- |
| `parametros.py` | Todos los parámetros y su prioridad: valores por defecto, archivo JSON (`--config`), variables `PIPELINE_*` y argumentos. Valida cada valor. |
| `pasos.py` | Los cuatro pasos: `paso_pronostico`, `paso_abandono`, `paso_reglas`, `paso_reporte`. |
| `__main__.py` | `ejecutar`: corre los pasos en orden, registra el estado y escribe `models/corrida.json`. Códigos de salida 0, 1 y 2. |
| `corrida.ejemplo.json` | Todos los parámetros con sus valores por defecto. |
| `README.md` | Tabla de parámetros, salidas y ejemplos. |
| `tests/` | Pruebas sin base de datos (`test_parametros.py`, `test_pasos.py`). |

### 3. Recorrido

1. `main` llama a `cargar_parametros`, que junta archivo, entorno y argumentos y valida. La clave de la base solo se acepta de `ROBOTIN_GERENTE_PASSWORD` (o dentro de `FARMACIA_DB_URL`); en el archivo se rechaza.
2. `ejecutar` deja la conexión en el entorno del proceso y corre los pasos pedidos en este orden: `pronostico`, `abandono`, `reglas`, `reporte`.
3. `pronostico` carga y limpia las tablas, recorta por `fecha_corte`, compara las líneas base y los 4 modelos de regresión y guarda `models/pronostico/`. El modelo elegido (o el indicado en `--regresion`) pasa al reporte.
4. `abandono` arma la partición temporal, compara los clasificadores en el holdout (`comparacion_clasificadores.csv`) y exporta `modelo.onnx` y `metrics.json`. Con `--umbral`, ese valor manda y `umbral_ajustado` conserva el calculado por el criterio.
5. `reglas` mina y exporta a `models/reglas/`. `reporte` ejecuta `reporte_bi.ipynb` con papermill; la conexión **no** va como parámetro del notebook, el kernel la hereda del entorno.
6. Se escribe `models/corrida.json` con los parámetros (sin clave), el estado y la duración de cada paso. Si un paso falla, se detiene y termina con código 1; un parámetro inválido termina con código 2.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| La clave solo viaja por el entorno | Ninguna clave puede entrar al historial de git ni a un notebook. | Se revisó que no aparezca en `corrida.json`, el `.ipynb` ni el `.html`. |
| La conexión no se pasa como parámetro de papermill | Los parámetros quedan escritos en el notebook ejecutado. | El kernel hereda las variables del proceso. |
| `fecha_corte` recorta las ventas en los cuatro pasos | Una fecha distinta debe dar un análisis coherente en todo. | `recortar` en `pasos.py`. |
| `MODELO` y `FECHA_CORTE` van como parámetro y como variable de entorno | Algunas versiones de papermill no leen la línea `MODELO` del notebook. | Apareció `Passed unknown parameter: MODELO`; el notebook ya leía esas variables. |
| La regresión se elige por el menor MAE si no se indica | La meta es mejorar 15 % a la mejor línea base. | `mejora_MAE_pct` y `cumple_meta` en `models/pronostico/metrics.json`. |
| Un paso fallido deja el error en `corrida.json` y detiene la corrida | Quien llegue después ve qué falló sin repetir. | Código de salida 1. |

### 5. Preguntas probables del tutor

**¿Cómo se usa la corrida con otra base o con otro corte?**
Respuesta: Se cambian solo la conexión y las fechas, por argumentos, variables o archivo JSON. Por ejemplo: `python -m corrida --host <ip> --fecha-corte 2026-09-30`. La clave va en `ROBOTIN_GERENTE_PASSWORD`.

**¿Cómo se eligió el umbral del modelo de abandono?**
Respuesta: Por defecto lo ajusta un criterio (`f1`, `f2`, `youden` o `costo`) sobre predicciones fuera de muestra, sin mirar el holdout. Con `--umbral 0.4` se fija a mano: `metrics.json` guarda `criterio_umbral: "manual"`, el umbral ajustado y las métricas del holdout con el valor manual.

**¿Qué produce la corrida?**
Respuesta: `models/pronostico` (comparación de la regresión), `models/abandono` (comparación de clasificadores, `modelo.onnx` y `metrics.json`), `models/reglas`, `models/corrida.json` y el reporte `reporte_bi.ipynb` y `.html`.

### 6. Recetas de cambio en vivo

#### Receta: cambiar el clasificador, el umbral y la fecha de corte sin tocar código

* **Archivos que se tocan:** ninguno.
* **Pasos:** desde `Proyecto_2/fase2`:

  ```powershell
  python -m corrida --pasos abandono --clasificador bosque_aleatorio --umbral 0.4 --fecha-corte 2026-10-15 --salida-modelos $env:TEMP\models
  ```
* **Cómo comprobar que funcionó:** abrir `$env:TEMP\models\abandono\metrics.json`.
* **Qué debería verse:** `"modelo": "bosque_aleatorio"`, `"umbral": 0.4`, `"criterio_umbral": "manual"`, y `umbral_ajustado` con el valor que habría calculado el criterio.
* **Errores comunes:** olvidar `--salida-modelos` y sobrescribir los modelos que están en el repositorio; `corte_test` posterior a `fecha_corte` (la corrida lo rechaza con código 2).

#### Receta: agregar una regresión de pronóstico nueva

* **Archivos que se tocan:** `fase2/pipeline/pronostico.py` (el diccionario `MODELOS`).
* **Pasos:** agregar una entrada, por ejemplo `"gamma": lambda: GammaRegressor(...)`, e importar la clase de scikit-learn.
* **Cómo comprobar que funcionó:** `python -m corrida --pasos pronostico --regresion gamma --salida-modelos $env:TEMP\models`.
* **Qué debería verse:** `models/pronostico/comparacion_regresion.csv` trae una fila `gamma`, y la opción `--regresion gamma` ya es válida porque la lista sale de `MODELOS`.
* **Errores comunes:** un modelo que no acepta valores en cero o negativos.

### 7. Cómo ejecutar y diagnosticar

```powershell
cd Proyecto_2\fase2
pip install -r corrida\requirements.txt
python -m ipykernel install --user --name python3       # una vez
$env:ROBOTIN_GERENTE_PASSWORD = "<la clave del rol robotin_gerente>"
$env:FARMACIA_DB_HOST = "127.0.0.1"
python -m corrida --salida-modelos $env:TEMP\models --salida-reportes $env:TEMP\reportes
python -m pytest corrida -q
```

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| `la autentificación password falló para el usuario robotin_gerente` | La clave del `.env` no es la del rol en esa base | `models/corrida.json`; `ALTER ROLE` |
| `no existe la base de datos «farmacia»` | La base no está cargada | `Proyecto_2/bases/farmacia` (`01_esquema.sql`, `02_datos_ejemplo.sql`, `roles.sql`) |
| `No kernel name found` o error de kernel | Falta registrar el kernel | `python -m ipykernel install --user --name python3` |
| Código de salida 2 | Un parámetro inválido | Mensaje «Parámetros inválidos: …» |

---

## Componente: Despliegue Docker de la Computadora 3 (Docker Compose)

### 1. Qué hace, en tres frases

Levanta con un comando la base de Citas (`citas-db`, PostgreSQL 16) y el servidor MCP de Citas (`citas`, puerto `8005`). La base se crea sola la primera vez con `01_esquema.sql`, `02_datos_ejemplo.sql` y `citas.sql`. Las claves salen del `.env` de la raíz; el compose se niega a arrancar si falta una obligatoria.

### 2. Mapa de archivos

| Archivo | Qué contiene |
| --- | --- |
| `Proyecto_2/despliegue/computadora-3/docker-compose.yml` | Los dos servicios, el volumen `citas_datos`, los healthchecks y las variables (`${VAR:?mensaje}` en las obligatorias). |
| `.../03_citas.sh`, `04_calendarios.sh` | Scripts de inicio: aplican `citas.sql` con la clave de `robotin_citas` y, solo si hay cuatro ids, los calendarios. |
| `.../docker-compose.google.yml` | Capa opcional que monta el JSON de la cuenta de servicio. |
| `Proyecto_2/servidores/citas/Dockerfile` | Imagen `python:3.12-slim`, usuario sin privilegios, `CMD ["python","-m","server"]`. |
| `.../README.md` | Variables, uso y comandos del día a día. |

### 3. Recorrido

1. `docker compose --env-file ../../../.env up -d --build` construye la imagen de Citas y arranca `citas-db`.
2. PostgreSQL ejecuta los scripts de `/docker-entrypoint-initdb.d` **solo si la base está vacía**.
3. Cuando `citas-db` está `healthy` (`pg_isready`), arranca `citas`, que se conecta por la red interna de Docker al puerto `5432` del contenedor.
4. `citas` queda publicado en `0.0.0.0:8005`; la base solo en `127.0.0.1:5433` de esta computadora.
5. El grupo llega por Tailscale a `http://<ip-tailscale>:8005/mcp`; la regla de firewall abre el `8005` solo para `100.64.0.0/10`.

### 4. Decisiones y por qué

| Decisión | Razón | Cifra o evidencia |
| --- | --- | --- |
| La base solo se publica en `127.0.0.1:5433` | Quien habla con ella es el servidor, por la red interna. | `docker compose ps`: `127.0.0.1:5433->5432/tcp`. |
| Puerto `5433` por defecto para la base | El `5432` suele estar ocupado por un PostgreSQL local. | Con `5432` ocupado falla con `ports are not available`. |
| `${VAR:?mensaje}` en `JWT_SECRETO` y las claves | Sin ellas el servicio no debe arrancar con valores vacíos. | Falla al interpolar con el mensaje en español. |
| Usuario sin privilegios (`app`, uid 10001) en la imagen | Un fallo del servidor no da root dentro del contenedor. | `Dockerfile`. |

### 5. Preguntas probables del tutor

**¿Por qué cambiar `ROBOTIN_CITAS_PASSWORD` después de crear la base no surte efecto?**
Respuesta: Los scripts de inicio solo corren cuando la base está vacía. Hay que usar `docker compose down -v` y volver a levantar, o aplicar el cambio con `psql` dentro del contenedor.

**¿Cómo compruebas que la base cargó bien?**
Respuesta: Con una consulta al esquema `agenda`: debe dar 4 servicios, 84 horarios y 0 citas. Y `curl http://localhost:8005/mcp` debe responder `401` (sin token), que confirma que el servidor está arriba.

### 6. Recetas de cambio en vivo

#### Receta: levantar el servicio cuando el puerto de la base está ocupado

* **Archivos que se tocan:** ninguno.
* **Pasos:** en PowerShell, desde `Proyecto_2\despliegue\computadora-3`:

  ```powershell
  $env:CITAS_DB_PUERTO = "5433"
  docker compose --env-file ..\..\..\.env up -d --build
  ```
* **Cómo comprobar que funcionó:** `docker compose --env-file ..\..\..\.env ps`.
* **Qué debería verse:** `citas-db` y `citas` en `healthy`, con `127.0.0.1:5433->5432/tcp` y `0.0.0.0:8005->8005/tcp`.
* **Errores comunes:** olvidar `--env-file` en los comandos siguientes (`ps`, `logs`, `exec`); el compose falla al no encontrar `CITAS_POSTGRES_PASSWORD`.

#### Receta: comprobar que la base cargó

* **Pasos:**

  ```powershell
  docker compose --env-file ..\..\..\.env exec citas-db psql -U postgres -d citas -c "SELECT (SELECT count(*) FROM agenda.servicio) AS servicios, (SELECT count(*) FROM agenda.horario_atencion) AS horarios, (SELECT count(*) FROM agenda.cita) AS citas;"
  ```
* **Qué debería verse:** `servicios = 4`, `horarios = 84`, `citas = 0`.
* **Errores comunes:** consultar `servicio` sin el esquema `agenda` (`relation "servicio" does not exist`).

### 7. Cómo ejecutar y diagnosticar

```powershell
cd Proyecto_2\despliegue\computadora-3
docker compose --env-file ..\..\..\.env up -d --build
docker compose --env-file ..\..\..\.env ps
docker compose --env-file ..\..\..\.env logs -f citas
docker compose --env-file ..\..\..\.env down        # conserva los datos
docker compose --env-file ..\..\..\.env down -v     # borra la base
```

| Síntoma | Causa probable | Dónde mirar |
| --- | --- | --- |
| `ports are not available: exposing port TCP 127.0.0.1:5432` | Hay un PostgreSQL local en el `5432` | `$env:CITAS_DB_PUERTO = "5433"` |
| `required variable ... is missing a value` | Falta una variable en el `.env` o falta `--env-file` | `.env`, README de `computadora-3` |
| El servidor responde `401` a todo | Falta el token o `JWT_SECRETO` distinto | `Authorization: Bearer <token>` |
| Los compañeros no llegan | Firewall o Tailscale | `tailscale status`, regla `Robotin Citas 8005 (Tailscale)` |

---

## Cifras que debo saber de memoria

* **Citas:** puerto `8005`, ruta `/mcp`, `7` tools, `3` resources, `2` prompts, `3` roles (cliente, farmacéutico, gerente).
* **Token:** HS256, `exp` obligatorio, vigencia máxima `5` minutos (`300` s) más `30` s de tolerancia; `JWT_SECRETO` de `32` caracteres o más.
* **Códigos de error:** `ARGUMENTO_INVALIDO`, `NO_ENCONTRADO`, `PERMISO_DENEGADO`, `NO_DISPONIBLE`, `CONFLICTO`, `DEPENDENCIA_CAIDA`, `ERROR_INTERNO`.
* **Base de Citas:** esquema `agenda` (tablas `servicio`, `horario_atencion`, `cita`), `4` servicios, `84` horarios, `0` citas; usuario `robotin_citas`; restricción `cita_sin_traslape`.
* **Docker (Computadora 3):** servidor en `0.0.0.0:8005`, base en `127.0.0.1:5433`; IP en Tailscale `100.114.0.38`; regla de firewall `Robotin Citas 8005 (Tailscale)` (TCP `8005`, `100.64.0.0/10`).
* **Pruebas:** Citas `119` (calendario simulado), limpieza `142`, corrida `31`.
* **Limpieza:** IQR con `k = 10` en cantidad y `k = 3` en precio; similitud de nombres ≥ `0.88`; con los datos de práctica `venta` pasó de `6160` a `6046` filas, `detalle_venta` de `8942` a `8704`, `cliente` de `124` a `120` y `producto` de `20` a `19`; el zip ya limpio da `0` diferencias en `11` tablas.
* **Corrida:** meta de mejora del pronóstico `15 %` sobre la mejor línea base; códigos de salida `0` (todo bien), `1` (un paso falló), `2` (parámetro inválido); umbral por defecto automático con criterio `f1`.

---

## Revisado por

* **Revisó:** _(pendiente)_
* **Receta practicada en una parte que no programó:** _(pendiente)_
* **Fecha:** _(pendiente)_
