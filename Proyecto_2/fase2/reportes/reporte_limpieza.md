# Reporte de limpieza de datos

**Responsable:** Integrante 3 · Issue #76 · Fase 2

Este reporte cuenta, tabla por tabla, cómo estaban los datos antes de limpiarlos, qué hizo el módulo [`limpieza`](../limpieza/README.md) y cómo quedaron, con la razón de cada decisión. Las cifras salen de ejecutar el módulo sobre los CSV de `practica/` (producto, cliente, sucursal, venta y detalle_venta), que traen los errores a propósito. El reporte que genera el programa, con todas las reglas aplicadas, está en [`reporte_limpieza_practica.md`](reporte_limpieza_practica.md). Las reglas y sus parámetros están en [`docs/limpieza-reglas.md`](../../docs/limpieza-reglas.md) y se cambian en `limpieza/config_farmacia.py`.

Se reproduce con:

```powershell
cd Proyecto_2/fase2
python -m limpieza --entrada C:\ruta\practica --salida salida
```

## Resumen antes y después

| Tabla | Filas antes | Filas después | Filas quitadas | Qué se corrigió sin quitar la fila |
|---|---:|---:|---:|---|
| producto | 20 | 19 | 1 | 2 precios, 10 nombres unificados |
| sucursal | 4 | 4 | 0 | nada |
| cliente | 124 | 120 | 4 | 38 fechas de nacimiento, 4 fechas imposibles vaciadas, 16 valores de género unificados |
| venta | 6160 | 6046 | 114 | 999 fechas, 127 totales recalculados |
| detalle_venta | 8942 | 8704 | 238 | 27 precios en cero |

La regla general: lo que se puede reconstruir con un dato confiable se **corrige**; lo que no se puede reconstruir y es indispensable se **excluye** (y queda en `salida/rechazados/<tabla>.csv` con el motivo); lo que no es indispensable se **conserva vacío**.

## producto (20 → 19)

| Problema | Antes | Después | Decisión y razón |
|---|---|---|---|
| Fila repetida | El producto 5 «Antigripal» aparece dos veces, con todas las columnas iguales | Una sola fila | Se conserva la primera. Una copia exacta no aporta información y contaría dos veces el producto. |
| Precio en cero | Ibuprofeno (id 4): `precio_venta` = 0 | 15.0 | Se corrige con la mediana de lo que se cobró en `detalle_venta` para ese producto. Un precio de cero es un error de captura, y el precio real ya está en las ventas. |
| Precio ×100 | Pañuelos desechables (id 7): `precio_venta` = 1400.0 | 14.0 | Misma regla: se contrasta con la mediana de las ventas y, si se aparta más de 10 veces, se corrige. Borrar el producto perdería el catálogo y sus ventas. |
| Laboratorio escrito de varias formas | `Genfar S.A.`, `GENFAR`, `Genfar`; `Pfizer Inc.`, `PFIZER`, `Pfizer` | `Genfar`, `Pfizer` | Se unifican las variantes que solo difieren en mayúsculas, tildes, signos o sufijos de empresa. El nombre final es el más frecuente. Sin esto, un análisis por laboratorio partiría cada uno en tres. |
| Categoría en mayúsculas | `GASTROINTESTINAL` | `gastrointestinal` | Misma regla de nombres. Solo se reescribe lo que tenía más de una forma. |
| Booleano como texto | `requiere_receta`: `0`, `1`, `sí`, `no`, `true`, `false` | `False` / `True` | Todo pasa a verdadero o falso para que se pueda filtrar y contar. |

Los laboratorios y productos ficticios (Stark Industries Farma, Oscorp, Wakanda, Latveria) **no se tocan**: son nombres únicos y válidos, no variantes de otro.

## sucursal (4 → 4)

Sin cambios: las cuatro sucursales ya traían llave, nombre y fechas en formato ISO. Se deja constancia de que el módulo no inventa correcciones donde no hay error.

## cliente (124 → 120)

| Problema | Antes | Después | Decisión y razón |
|---|---|---|---|
| Misma persona dos veces con distinto formato | Cliente 2: `Andrea Pérez` y `ANDREA PÉREZ`, mismo `cliente_id`; igual el 53, el 50 y el 72 | Una fila por cliente (4 quitadas) | Misma llave primaria con otro contenido: se conserva la fila con más datos completos (la de nombre normal). Una llave repetida rompería las uniones con `venta`. |
| Fecha de nacimiento en otro formato | `16/10/1952` (38 filas) | `1952-10-16` | Todas las fechas pasan a fecha real. Si es ambigua (`05/07/1990`), se lee día/mes, que es el formato de Guatemala, y se reporta (12 casos). |
| Fecha «sin fecha» | `1900-01-01` (4 filas, por ejemplo clientes 19, 43, 57 y 84) | vacío | Es el valor por defecto de Excel y SQL Server, no un nacimiento. Se rechaza como imposible y queda nula: no es un campo obligatorio y inventarla sesgaría la edad. |
| Género con varias escrituras | `m`, `hombre`, `Masculino`, `f`, `Femenino`, `mujer` | solo `F` y `M` (60 y 60) | Se usa la tabla de equivalencias de `config_farmacia.py`. |
| Afiliado a lealtad | `Sí`, `No`, `1`, `0`, `true`, `false` | `True` / `False` | Igual que los booleanos de producto. |
| Correo y municipio vacíos | `correo`: 10, `municipio`: 15 | se quedan vacíos | No se pueden recuperar, y no son llave ni dato crítico. Imputar un municipio o inventar un correo sería falsear al cliente. |

## venta (6160 → 6046)

| Problema | Antes | Después | Decisión y razón |
|---|---|---|---|
| Filas exactamente repetidas | 60 ventas duplicadas | 0 | Se conserva la primera. Duplicadas, inflarían los ingresos. |
| Fechas con formato local | `03/10/2025 18:29` (999 filas) | `2025-10-03 18:29:00` | Se normalizan. 355 tenían día y mes ≤ 12 y se leyeron como día/mes; se avisa en las advertencias del reporte. |
| Total vacío | Venta 2868: `total` vacío (128 filas) | 124.0 (127 recalculados) | Se recalcula con la suma de las líneas de `detalle_venta` ya limpias (cantidad × precio × (1 − descuento)), solo si la venta conserva todas sus líneas. Es el dato que falta, calculado con los datos propios de la venta. |
| Total vacío que no se puede recalcular | Venta 4645, sin `total` | excluida | Si no hay forma de saber cuánto fue, la venta no sirve para análisis de ingresos. Es 1 caso. |
| Sucursal vacía | 53 ventas sin `sucursal_id` (por ejemplo la 4019 y la 4925) | excluidas | La sucursal es obligatoria: sin ella no hay forma de saber dónde fue la venta y no se puede inferir. Quedan en `rechazados/venta.csv` para revisión. |
| Cliente vacío | 2274 ventas sin `cliente_id` después de limpiar | se conserva | Es un nulo legítimo: venta a un cliente no identificado (cerca del 38 %). No es un error. |

## detalle_venta (8942 → 8704)

| Problema | Antes | Después | Decisión y razón |
|---|---|---|---|
| Filas exactamente repetidas | 80 | 0 | Se conserva la primera. |
| Precio en cero | 27 líneas con `precio_unitario` = 0 (detalle 422, producto 3) | 10.0 | Se corrige con el precio típico del mismo producto (mediana). El precio real se conoce; borrar la línea quitaría una venta verdadera. |
| Cantidad negativa | 48 líneas con cantidad -1 o -2 (por ejemplo la 172 y la 445) | excluidas | No se sabe cuál fue la cantidad real (una devolución mal capturada o un error). No se corrige a positivo porque sería inventarla. |
| Cantidad absurda | 36 líneas con cantidad 999 de un producto que se vende de 1 a 3 unidades (detalle 229 y 289) | excluidas | Se detecta con rango intercuartílico por producto (Q3 + 10·IQR). Con k = 10 las compras grandes normales no se tocan, y 999 sí. |
| Detalle de una venta que no existe | 74 líneas con `venta_id` sin venta (por ejemplo las de la venta 193) | excluidas | Los 74 casos son líneas de las 114 ventas quitadas arriba; si se conservaran, quedarían sueltas y romperían las uniones. |
| Descuento | rango real de 0 a 30 | sin cambios | Está dentro de 0 a 100. La regla no tuvo nada que corregir en esta muestra. |

## Lo que queda sin resolver, a propósito

- **53 ventas sin sucursal:** hay que pedirle el dato al dueño de la fuente; el módulo no lo inventa.
- **Correos y municipios vacíos de clientes:** no se imputan.
- **355 fechas de venta ambiguas:** se asumió día primero. Si el origen fuera mes primero, se corre con `--mes-primero`.
- **Tablas de la configuración que no vinieron en `practica/`:** `laboratorio`, `inventario`, `evento_sucursal`, `abastecimiento`, `promocion` y `reporte_epidemiologico`. Sus reglas están definidas en `config_farmacia.py` y se aplican cuando lleguen.

## Con los datos del zip

Los datos del zip de estudiantes ya vienen limpios. Al pasarlos por el mismo módulo no cambia nada en las 11 tablas, lo que muestra que las reglas no alteran datos válidos.
