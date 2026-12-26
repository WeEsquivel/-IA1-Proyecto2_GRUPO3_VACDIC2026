# Módulo de limpieza de datos

**Responsable:** Integrante 3 · Issue #13 · reglas completas y decisiones del grupo en [`docs/limpieza-reglas.md`](../../docs/limpieza-reglas.md)

Módulo reutilizable de Python (no celdas sueltas) que limpia las tablas de la farmacia y deja un reporte de calidad antes y después. Cada regla está en su archivo y tiene sus pruebas con pytest.

> **Estado:** probado con datos sintéticos, con los datos limpios del zip (no los modifica) y con los CSV de `practica/` del tutor; su reporte está en `fase2/reportes/reporte_limpieza_practica.md`. Las decisiones de limpieza están tomadas y justificadas en `docs/limpieza-reglas.md`; el grupo puede cambiarlas en `config_farmacia.py`.

## Uso

Desde `Proyecto_2/fase2`:

```powershell
# Con una carpeta de CSV (un archivo por tabla: venta.csv, detalle_venta.csv...)
python -m limpieza --entrada C:\ruta\datos_practica --salida salida

# Directo desde PostgreSQL (mismas variables que reglas/datos.py; la contraseña NO va por argumentos)
$env:ROBOTIN_GERENTE_PASSWORD = Read-Host "Contraseña"
python -m limpieza --bd --salida salida
```

Escribe:

| Archivo | Qué es |
|---|---|
| `salida/datos/<tabla>.csv` | tablas limpias |
| `salida/reporte_limpieza.md` | reporte para personas (se copia a `fase2/reportes/`) |
| `salida/reporte_limpieza.json` | el mismo reporte para máquinas |
| `salida/rechazados/<tabla>.csv` | cada fila que se quitó, con el motivo |

`--mes-primero` lee `05/01/2026` como 1 de mayo (por defecto es 5 de enero). La entrada nunca se modifica. **No subir `salida/` al repositorio** si trae datos reales; el reporte final sí va en `fase2/reportes/`.

Desde código (notebooks, pipeline):

```python
from limpieza import CONFIG_FARMACIA, limpiar_base

limpias, reporte = limpiar_base(tablas, CONFIG_FARMACIA)   # tablas = {"venta": DataFrame, ...}
reporte.guardar("reportes/limpieza")
```

## Qué hace cada regla

| Archivo | Regla | Pruebas |
|---|---|---|
| `tipos.py`, `nulos.py`, `recalculo.py` | nulos (también «N/A», «-», «null»): elimina, imputa o recalcula el total desde sus líneas, con justificación | `test_nulos.py`, `test_cruces.py` |
| `duplicados.py` | exactos, misma llave, clave única (nombre, correo) y duplicados lógicos (misma venta dos veces) | `test_duplicados.py` |
| `fechas.py` | formatos mezclados → fecha real; imposibles (31/02, mes 13) se rechazan; fin antes del inicio | `test_fechas.py` |
| `atipicos.py` | rangos de negocio (cantidad ≤ 0, precio 0, descuento 150 %), IQR por grupo y contraste del precio del catálogo con las ventas | `test_atipicos.py`, `test_cruces.py` |
| `nombres.py` | «Bayer», «BAYER S.A.», «bayer » → un solo nombre (equivalencias + similitud) | `test_nombres.py` |
| `integridad.py` | filas que apuntan a algo que ya no existe | `test_integridad.py` |
| `pipeline.py` | orden de las reglas y reasignación de llaves de filas fusionadas | `test_pipeline.py` |

Las reglas por tabla están en **`config_farmacia.py`**: si el tutor cambia un nombre de columna o el grupo cambia una decisión (excluir ↔ corregir ↔ conservar), se edita ahí y no en el código. Los nombres de laboratorio, fechas o precios **no están escritos en el código**: todo sale de la configuración o de los datos.

## Formato del reporte

`reporte_limpieza.md` siempre trae lo mismo, para poder comparar corridas:

1. Encabezado: fecha, origen y versión de las reglas.
2. **Resumen antes y después**: una fila por tabla con filas, nulos, duplicados exactos y lógicos, fechas corregidas y rechazadas, atípicos tratados y nombres unificados.
3. **Detalle por tabla**: nulos por columna (antes → después), qué se encontró y se hizo, tabla de equivalencias de nombres (variante → nombre final), **decisiones con su justificación** y advertencias (ej.: fechas imposibles que quedaron vacías, columnas que no existen).

Ejemplo (datos sintéticos de `tests/datos_sucios.py`):

```text
| Tabla | Filas antes | Filas después | Nulos antes → después | Duplicados exactos | Duplicados por clave o lógicos | Fechas corregidas | Fechas rechazadas | Atípicos tratados | Nombres unificados |
| laboratorio | 6 | 3 | 0 → 0 | 1 | 2 | 0 | 0 | 0 | 2 |
| venta | 8 | 3 | 7 → 2 | 1 | 1 | 2 | 1 | 1 | 0 |

Equivalencias de `nombre` (variante → nombre final):
- `BAYER S.A.` → `Bayer`
- `bayer` → `Bayer`
```

## Pruebas

```powershell
cd Proyecto_2\fase2
pip install -r requirements.txt
pytest -q limpieza
```

Solo necesitan pandas y pytest (no hay base de datos), así que corren también en CI. Una prueba verifica que **datos ya limpios pasan sin cambios** con otra configuración y otras tablas, que es lo que se evalúa con los datos nuevos.

## Reporte antes y después

`reporte_limpieza.md` y `reporte_limpieza.json` traen, por tabla: filas antes y después, nulos antes y después,
duplicados (exactos, por clave y lógicos), fechas corregidas y rechazadas, atípicos tratados y nombres
unificados, además de la decisión que se aplicó en cada regla. Lo que se quita queda en `rechazados/<tabla>.csv`
con su motivo. Correr el módulo sobre datos que ya estaban limpios devuelve las mismas tablas y un reporte sin
cambios.

## Atípicos y nombres

- **Rangos de negocio** (`Rango`): un precio de cero, una cantidad negativa o un descuento de 150 % son
  imposibles. Cada regla trae su `decision` (`excluir`, `corregir` con la mediana de su grupo, `conservar`) y su
  `motivo`, que aparece en el reporte.
- **IQR** (`Iqr`): fuera de Q1 − k·IQR / Q3 + k·IQR dentro de cada grupo. Con `k=10` en las cantidades, un 999
  entre compras de 1 a 3 unidades se detecta y una compra grande normal no. Si el grupo es casi constante
  (IQR = 0) se compara con la mediana; los grupos de menos de `min_grupo` datos no se evalúan.
- **Nombres** (`Nombre`): `Bayer`, `BAYER S.A.` y `bayer ` pasan a una sola forma (la más frecuente, sin sufijo de
  empresa). Con `difuso=True` también se unen las variantes con error de escritura (similitud de 0.88 o más), y
  `Config.equivalencias` permite fijar a mano `{"mk": "Merck"}`.

## Con otra base de datos

Nada del código conoce la farmacia: las tablas y reglas viven en una `Config`. Para limpiar otra base se
declara una `Tabla` por cada tabla y se llama a `limpiar_base`:

```python
from limpieza import limpiar_base
from limpieza.config import Config, Tabla

cfg = Config(tablas={"paciente": Tabla(
    "paciente",
    columnas={"paciente_id": "entero", "nombre": "texto", "nacimiento": "fecha", "peso_kg": "decimal"},
    clave_primaria=("paciente_id",),
    obligatorias=("paciente_id", "nombre"),      # vacío -> la fila se elimina
    imputar={"peso_kg": "mediana"},              # vacío -> se rellena y se anota en el reporte
    clave_unica=("correo",),                     # misma persona escrita dos veces
)})
limpias, reporte = limpiar_base({"paciente": df}, cfg)
```

- **Nulos:** `obligatorias` elimina la fila (una llave o una fecha de venta no se inventan); `imputar` acepta
  `mediana`, `mediana_por:<columna>`, `moda`, `cero` y `constante:<valor>`; lo demás se conserva porque muchos
  vacíos son legítimos.
- **Duplicados:** exactos, por llave primaria repetida, por clave única y lógicos (`clave_logica`).
- **Fechas:** ISO, día/mes/año, mes en texto y compacto pasan a una fecha real; las imposibles se vacían.

## Con datos nuevos (o los de práctica)

1. Guardar los CSV en una carpeta **fuera del repositorio** (`practica/` del zip: `producto`, `cliente`, `sucursal`, `venta`, `detalle_venta`; las tablas que falten se avisan y se saltan).
2. `python -m limpieza --entrada <carpeta> --salida salida` y revisar `reporte_limpieza.md`: ¿cada error del enunciado aparece detectado?
3. Mirar `rechazados/` (¿se quitó algo válido?) y las advertencias (columnas con otro nombre, fechas ambiguas).
4. Ajustar `config_farmacia.py` y la tabla de equivalencias si el grupo lo decide; repetir.
5. Guardar el reporte final en `fase2/reportes/` y revisar con el grupo las decisiones de `docs/limpieza-reglas.md`.
