# Reporte de limpieza de datos


## Advertencias generales

- La tabla `laboratorio` de la configuración no vino en los datos.
- La tabla `inventario` de la configuración no vino en los datos.
- La tabla `evento_sucursal` de la configuración no vino en los datos.
- La tabla `abastecimiento` de la configuración no vino en los datos.
- La tabla `promocion` de la configuración no vino en los datos.
- La tabla `reporte_epidemiologico` de la configuración no vino en los datos.

## Resumen antes y después

| Tabla | Filas antes | Filas después | Nulos antes → después | Duplicados exactos | Duplicados por clave o lógicos | Fechas corregidas | Fechas rechazadas | Atípicos tratados | Nombres unificados |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| producto | 20 | 19 | 0 → 0 | 1 | 0 | 0 | 0 | 2 | 10 |
| sucursal | 4 | 4 | 0 → 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cliente | 124 | 120 | 27 → 29 | 0 | 4 | 38 | 4 | 0 | 16 |
| venta | 6160 | 6046 | 2495 → 2274 | 60 | 0 | 999 | 0 | 0 | 0 |
| detalle_venta | 8942 | 8704 | 0 → 0 | 80 | 0 | 0 | 0 | 111 | 0 |

## producto

Filas: 20 → 19 (1 quitadas).

Qué se encontró y se hizo:

- **tipos:** espacios (categoria: 1)
- **nombres:** unificados=10
- **duplicados:** exactos=1
- **atipicos:** detectados_contraste (precio_venta: 2); corregidos=2

Equivalencias de `categoria` (variante → nombre final):

- `GASTROINTESTINAL` → `gastrointestinal`

Equivalencias de `laboratorio` (variante → nombre final):

- `GENFAR` → `Genfar`
- `Genfar S.A.` → `Genfar`
- `PFIZER` → `Pfizer`
- `Pfizer Inc.` → `Pfizer`

Decisiones y justificación:

- Texto: espacios sobrantes fuera; "", "N/A", "null", "-" y similares son nulos; los números y booleanos escritos como texto pasan a su tipo (lo ilegible queda vacío y lo trata la regla de nulos).
- `nombre`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `categoria`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `laboratorio`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa y las muy parecidas (similitud ≥ 0.88); el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `producto_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `nombre` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `precio_venta` se imputa con mediana del grupo: un precio o cantidad se parece más a los de su mismo grupo.
- `costo` se imputa con mediana del grupo: un precio o cantidad se parece más a los de su mismo grupo.
- Duplicado exacto: se conserva la primera fila y se quitan las demás.
- Misma llave primaria con otro contenido: se conserva la fila con más datos completos.
- Clave única (nombre, presentacion): la repetida se fusiona con la fila más completa y las tablas hijas apuntan a la que queda.
- `precio_venta` se contrasta con la mediana de `detalle_venta.precio_unitario` por `producto_id`: si es ≤ 0 o se aparta más de 10 veces, se corrige con esa mediana. El precio del catálogo debe ser el que se cobró en las ventas.
- `precio_venta` debe ser > 0: lo que no cumple se corrige (mediana de `categoria`). Un precio de cero o negativo es un error de captura; se reemplaza por el típico de su categoría.
- `costo` debe ser > 0: lo que no cumple se corrige (mediana de `categoria`).

Advertencias:

- la columna configurada `laboratorio_id` no existe en los datos.

## sucursal

Filas: 4 → 4 (0 quitadas).

Qué se encontró y se hizo:

- **fechas:** formatos (iso: 4)

Decisiones y justificación:

- Fechas: se aceptan varios formatos y todas quedan como fecha real; si es imposible (31/02, mes 13, texto), se vacía y la regla de nulos decide. Ambigua (05/01) = día primero.
- `region`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `estado`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `sucursal_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `nombre` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- Duplicado exacto: se conserva la primera fila y se quitan las demás.
- Misma llave primaria con otro contenido: se conserva la fila con más datos completos.
- Clave única (nombre): la repetida se fusiona con la fila más completa y las tablas hijas apuntan a la que queda.

## cliente

Filas: 124 → 120 (4 quitadas).

Nulos por columna (antes → después):

- `correo`: 10 → 10
- `fecha_nacimiento`: 0 → 4
- `municipio`: 17 → 15

Qué se encontró y se hizo:

- **tipos:** tokens_a_nulo (correo: 10, municipio: 17)
- **fechas:** corregidas=38; rechazadas=4; ambiguas=12; formatos (iso: 206, dia_mes_anio: 38)
- **nombres:** unificados=16
- **duplicados:** por_clave=4

Equivalencias de `genero` (variante → nombre final):

- `Femenino` → `F`
- `Masculino` → `M`
- `f` → `F`
- `hombre` → `M`
- `m` → `M`
- `mujer` → `F`

Decisiones y justificación:

- Texto: espacios sobrantes fuera; "", "N/A", "null", "-" y similares son nulos; los números y booleanos escritos como texto pasan a su tipo (lo ilegible queda vacío y lo trata la regla de nulos).
- Fechas: se aceptan varios formatos y todas quedan como fecha real; si es imposible (31/02, mes 13, texto), se vacía y la regla de nulos decide. Ambigua (05/01) = día primero.
- `municipio`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `genero`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, espacios o sufijos de empresa; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.
- `cliente_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- Duplicado exacto: se conserva la primera fila y se quitan las demás.
- Misma llave primaria con otro contenido: se conserva la fila con más datos completos.
- Clave única (correo): la repetida se fusiona con la fila más completa y las tablas hijas apuntan a la que queda.

Advertencias:

- `fecha_nacimiento`: 4 fecha(s) imposibles o ilegibles quedaron vacías (ej.: 1900-01-01).
- `fecha_nacimiento`: 12 fecha(s) con día y mes ≤ 12 se leyeron como día/mes.

## venta

Filas: 6160 → 6046 (114 quitadas).

Nulos por columna (antes → después):

- `cliente_id`: 2314 → 2274
- `sucursal_id`: 53 → 0
- `total`: 128 → 0

Qué se encontró y se hizo:

- **tipos:** tokens_a_nulo (sucursal_id: 53, cliente_id: 2314, total: 128)
- **fechas:** corregidas=999; ambiguas=355; formatos (iso: 5161, dia_mes_anio: 999)
- **nulos:** recalculados (total: 127); eliminadas=54
- **duplicados:** exactos=60

Decisiones y justificación:

- Texto: espacios sobrantes fuera; "", "N/A", "null", "-" y similares son nulos; los números y booleanos escritos como texto pasan a su tipo (lo ilegible queda vacío y lo trata la regla de nulos).
- Fechas: se aceptan varios formatos y todas quedan como fecha real; si es imposible (31/02, mes 13, texto), se vacía y la regla de nulos decide. Ambigua (05/01) = día primero.
- `total` vacío se recalcula con la suma de las líneas de `detalle_venta` ya limpias (cantidad × precio × (1 − descuento)), solo si la venta conserva todas sus líneas; si no, queda vacío y la regla de nulos decide.
- `venta_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `fecha` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `sucursal_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `total` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- Duplicado exacto: se conserva la primera fila y se quitan las demás.
- Misma llave primaria con otro contenido: se conserva la fila con más datos completos.
- Duplicado lógico (misma sucursal_id, cliente_id, fecha, total): se conserva la fila con más datos completos; solo se evalúa si hay valor en cliente_id.
- `total` debe ser > 0: lo que no cumple se excluye. Una venta de cero o negativa no es una venta.
- `sucursal_id` debe existir en `sucursal.sucursal_id`: si no, se excluye la fila.
- `cliente_id` debe existir en `cliente.cliente_id`: si no, se anula el valor.

Advertencias:

- `fecha`: 355 fecha(s) con día y mes ≤ 12 se leyeron como día/mes.

## detalle_venta

Filas: 8942 → 8704 (238 quitadas).

Qué se encontró y se hizo:

- **duplicados:** exactos=80
- **atipicos:** detectados_rango (cantidad: 48, precio_unitario: 27); excluidos=84; corregidos=27; detectados_iqr (cantidad: 36)
- **integridad:** huerfanas_excluidas=74

Decisiones y justificación:

- `detalle_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `venta_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `producto_id` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `cantidad` es obligatorio: si falta, la fila se elimina (no se puede inferir).
- `precio_unitario` se imputa con mediana del grupo: un precio o cantidad se parece más a los de su mismo grupo.
- `descuento` se imputa con cero: la ausencia equivale a «ninguno».
- Duplicado exacto: se conserva la primera fila y se quitan las demás.
- Misma llave primaria con otro contenido: se conserva la fila con más datos completos.
- Duplicado lógico (misma venta_id, producto_id, cantidad, precio_unitario, descuento): se conserva la fila con más datos completos.
- `cantidad` debe ser > 0: lo que no cumple se excluye. Cantidad negativa o cero: no se puede saber la real.
- `precio_unitario` debe ser > 0: lo que no cumple se corrige (mediana de `producto_id`). Precio cero: se usa el precio típico del mismo producto.
- `descuento` debe ser ≥ 0 y ≤ 100: lo que no cumple se excluye.
- `precio_unitario`: fuera de Q1 − 3·IQR / Q3 + 3·IQR dentro de cada `producto_id` (grupos de al menos 8 datos; si el IQR es 0, más de 10 veces la mediana o menos de su 10-ava parte) se corrige. Un precio 100 veces mayor que el normal es un error de captura.
- `cantidad`: fuera de Q1 − 10·IQR / Q3 + 10·IQR dentro de cada `producto_id` (grupos de al menos 8 datos; si el IQR es 0, más de 10 veces la mediana o menos de su 10-ava parte) se excluye. Un 999 en una compra de 1 a 3 unidades es un error; con k=10 las compras grandes normales no se tocan.
- `venta_id` debe existir en `venta.venta_id`: si no, se excluye la fila.
- `producto_id` debe existir en `producto.producto_id`: si no, se excluye la fila.
