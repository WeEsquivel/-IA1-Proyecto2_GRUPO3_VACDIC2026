# Reglas de limpieza de datos (Módulo 9)


- **Datos:** los de `practica/` (producto, cliente, sucursal, venta, detalle_venta) traen los errores a propósito. Los del zip de estudiantes ya vienen limpios: sirven para comprobar que el módulo **no cambia datos válidos** (0 diferencias en las 11 tablas, verificado).
- **Resultado con los datos de práctica**, comparado contra la base limpia: se recuperan los totales vacíos de venta, los precios en 0 o ×100 del catálogo y de las ventas, los nombres de laboratorio, el género y los booleanos, las fechas de todos los formatos (con año de 2 dígitos incluido) y los duplicados. Lo que no se puede recuperar queda como nulo o se excluye: segundos que el formato `dd/mm/aaaa hh:mm` no trae, correos y municipios vacíos, y 53 ventas sin sucursal.
- **Esquema:** el de `farmacia/01_esquema.sql` es orientativo; si el definitivo cambia columnas, se ajusta `config_farmacia.py`.

## Qué buscamos y qué hacemos

| Problema | Cómo se detecta | Qué se hace por defecto | Dónde se cambia |
|---|---|---|---|
| **Nulos** | vacío, `NULL`, `N/A`, `-`, `s/d`, `?`... | Obligatorio (llave, fecha de venta, total): se elimina la fila. Con valor típico razonable: se imputa y se anota. El resto se conserva (ver «nulos legítimos») | `obligatorias`, `imputar` |
| **Duplicados exactos** | todas las columnas iguales | se conserva la primera | automático |
| **Duplicados por llave / clave única** | misma llave o mismo nombre/correo | se conserva la fila más completa; las tablas hijas se reasignan | `clave_primaria`, `clave_unica` |
| **Duplicados lógicos** | misma venta con diferencias menores: misma sucursal + cliente + minuto + total | se conserva la más completa; sus detalles se reasignan y se vuelven a deduplicar | `clave_logica` |
| **Fechas mezcladas** | `2026-01-31`, `31/01/2026`, `31-ene-2026`, `31 de enero de 2026`, `20260131`... | todas pasan a fecha real; `05/01/2026` se lee día/mes y se reporta como ambigua | `Config.dia_primero` |
| **Fechas imposibles** | `31/02/2026`, mes 13, texto, años fuera de 1900–2100 | la celda queda vacía y la regla de nulos decide | `fecha_minima/maxima` |
| **Fechas en desorden** | fin antes del inicio, entrega antes del pedido | evento y abastecimiento: se vacía la fecha de fin/entrega; promoción: se excluye | `orden_fechas` |
| **Atípicos de negocio** | cantidad ≤ 0, precio ≤ 0, descuento fuera de 0–100, existencias < 0, total ≤ 0 | cantidad, descuento, existencias, total: **se excluye**. Precio 0: **se corrige** con el precio típico del mismo producto | `rangos` |
| **Atípicos por IQR** | fuera de Q1 − k·IQR / Q3 + k·IQR por producto (si el IQR es 0: más de 10 veces la mediana) | precio unitario (k=3): **se corrige** con el típico del producto. Cantidad (k=10, para que 3 unidades no cuenten pero 999 sí): **se excluye**. Casos de IRA: **se conservan y se reportan** | `iqr` |
| **Precio del catálogo contra ventas** | `producto.precio_venta` ≤ 0 o más de 10 veces distinto de la mediana de `detalle_venta.precio_unitario` de ese producto | **se corrige** con esa mediana (es el precio que realmente se cobró) | `contrastes` |
| **Total de venta vacío** | `venta.total` nulo | se recalcula con las líneas ya limpias, solo si la venta conserva todas; si no, queda vacío y la venta se elimina | `recalcular` |
| **Fechas «sin fecha»** | `1900-01-01` (valor por defecto de Excel/SQL Server) | se rechaza como imposible | `fecha_minima` |
| **Género / booleanos** | `Femenino`, `mujer`, `f`; `Sí`, `true`, `1`... | tabla de equivalencias en `config_farmacia.py` (F/M/O); los booleanos se leen a verdadero/falso | `equivalencias` |
| **Nombres inconsistentes** | misma clave: minúsculas, sin tildes ni signos, sin S.A./Ltda./Laboratorios/Farma | un solo nombre (el más frecuente) y se lista la equivalencia en el reporte. Solo se reescribe lo que tiene más de una forma | `nombres`, `equivalencias` |
| **Llaves huérfanas** | venta de una sucursal que no existe, detalle de una venta eliminada | se excluye la fila (cliente de una venta: se anula, porque la venta puede ser anónima) | `referencias` |
| **Texto sucio** | espacios al inicio, al final o repetidos | se normalizan siempre | automático |

### Nulos legítimos (no se «arreglan»)

Estos nulos existen en los datos limpios del zip y significan algo, así que el módulo los deja:

- `venta.cliente_id`: venta sin cliente identificado (≈ 38 % de las ventas).
- `abastecimiento.fecha_entrega`: pedido `no_surtido`.
- `promocion.categoria` y `promocion.sucursal_id`: promoción general (el esquema exige una de las dos opciones).

## Por tabla

| Tabla | Obligatorias | Imputación | Rangos (decisión) | IQR (decisión) | Nombres |
|---|---|---|---|---|---|
| `laboratorio` | id, nombre | — | — | — | nombre (con similitud 0.88), tipo |
| `producto` | id, nombre | precio y costo: mediana de su categoría; precio contrastado con ventas (corregir) | precio y costo > 0 (corregir) | — | nombre, categoría, laboratorio (con similitud) |
| `sucursal` | id, nombre | — | — | — | región, estado |
| `inventario` | id, producto, sucursal, fecha | existencias: mediana del producto | existencias ≥ 0 (excluir) | — | — |
| `cliente` | id | — | — | — | municipio, género |
| `venta` | id, fecha, sucursal, total | total: recalculado desde sus líneas | total > 0 (excluir) | — | — |
| `detalle_venta` | id, venta, producto, cantidad | precio: mediana del producto · descuento: 0 | cantidad > 0 (excluir) · precio > 0 (corregir) · descuento 0–100 (excluir) | precio (corregir) · cantidad k=10 (excluir) | — |
| `evento_sucursal` | id, sucursal, inicio | — | — | — | tipo |
| `abastecimiento` | id, laboratorio, producto, sucursal, fecha de pedido | — | pedida > 0, entregada ≥ 0 (excluir) | — | estado |
| `promocion` | id, inicio, fin | — | descuento 0–100 (excluir) | — | — |
| `reporte_epidemiologico` | id, región, semana | casos: mediana de la región | casos ≥ 0 (excluir) | casos por región (conservar) | región |

## Decisiones tomadas

Estas son las decisiones con las que quedó el módulo, elegidas para que cuadren con el resto del proyecto: **los datos que alimentan el análisis (Fase 2: reglas de asociación, BI, Robotín) deben ser coherentes entre tablas** (el total de cada venta es la suma de sus líneas, cada línea tiene su producto y cada venta su sucursal) y **no se inventa lo que no se puede saber**. Cada una se cambia en `config_farmacia.py` sin tocar las reglas; si el grupo discrepa, se edita ahí y se vuelve a correr.

| # | Tema | Decisión | Por qué |
|---|---|---|---|
| 1 | Precio en 0 o ×100 | **Se corrige** con el precio típico del producto (mediana de sus ventas). El del catálogo se contrasta con el de las ventas | Es el valor que realmente se cobró, y así el total de la venta sigue cuadrando. Excluir la línea dejaría ventas incompletas |
| 2 | Cantidad atípica (999) | **Se excluye** la línea (k = 10 sobre el IQR del producto, para que 3 unidades no cuenten) | No se sabe cuántas fueron; inventar una cantidad contamina las canastas de la Fase 2. Esa venta queda sin total recalculable |
| 3 | Venta sin sucursal | **Se excluye** con sus líneas | La sucursal es obligatoria en el esquema y no se puede deducir; sin ella la venta no entra a ningún análisis por sucursal |
| 4 | Ventas anónimas iguales | **No se fusionan** (el duplicado lógico exige cliente) | Dos clientes distintos pueden comprar lo mismo en el mismo minuto; borrar una sería dañar datos válidos |
| 5 | Nulos en precio, costo, existencias y casos | **Se imputa** con la mediana de su grupo (categoría, producto o región) y se anota | Perder el producto arrastraría sus ventas. La mediana es resistente a valores extremos. Las llaves y la fecha de la venta, en cambio, **no** se imputan: se elimina la fila |
| 6 | Fecha ambigua (`05/01/2026`) | **Día/mes** y se reporta cuántas fueron ambiguas | Formato de Guatemala y del resto del proyecto. `--mes-primero` lo invierte |
| 7 | Nombres | Se unifican mayúsculas, tildes, signos y sufijos (S.A., Inc.). Queda la forma **más frecuente sin sufijo** («Pfizer», no «Pfizer Inc.»). Similitud 0.88 solo en laboratorios; los errores grandes van a la tabla de equivalencias | Coincide con los nombres del catálogo (`laboratorio.nombre`). La similitud baja evita mezclar laboratorios distintos |
| 8 | Género y correo | Género a **F / M / O** con tabla de equivalencias. El correo no se valida | Es lo que exige el esquema (`genero IN ('F','M','O')`). Validar correos no lo pide el enunciado |
| 9 | Clientes repetidos con nombre en MAYÚSCULAS | Gana la fila **más completa**; a igualdad, la que **no** está en mayúsculas; a igualdad, la primera | La copia ensuciada es la que grita; así se conserva el nombre bien escrito |
| 10 | Filas quitadas | Cada una va a `rechazados/<tabla>.csv` con su motivo. **No se suben al repositorio** (`*.csv` ya está en `.gitignore`); en el repo queda el reporte | Son datos de clientes y ventas; el reporte basta para justificar cada decisión |

**Para el reporte final:** correr con `--salida` fuera del repositorio (o en una carpeta ignorada) y copiar solo `reporte_limpieza.md` a `fase2/reportes/`. Evitar subir `reporte_limpieza.json` si trae ejemplos de valores reales.

## Cómo se prueba cada regla

Las pruebas (`fase2/limpieza/tests/`, `pytest -q limpieza`) usan datos sintéticos que escribimos nosotros y cubren cada regla del enunciado:

- **Nulos:** tokens de nulo, obligatorio, imputación (mediana, grupo, moda, cero, constante).
- **Duplicados:** exacto, misma llave, clave única, lógico (diferencia de segundos y centavos) y que dos ventas anónimas no se fusionen.
- **Fechas:** 15 formatos válidos, 10 imposibles, ambiguas con día o mes primero, rango y orden.
- **Atípicos:** cantidad negativa, precio 0 y ×100, descuento 150 %, IQR con y sin dispersión, grupos chicos y datos constantes.
- **Nombres:** «Bayer», «BAYER S.A.», «bayer », tabla de equivalencias, similitud y nombres distintos que **no** deben mezclarse.
- **Todo junto:** una base sucia completa, el reporte, la línea de comandos, que correr dos veces dé lo mismo y que datos limpios pasen **sin cambios** con otra configuración.

Además se ensució una copia de los datos reales del zip (formatos, precios ×100 y en cero, cantidades negativas, duplicados y laboratorios «BAYER S.A.»): se recuperó el 100 % de las cantidades, precios y descuentos de las filas conservadas.
