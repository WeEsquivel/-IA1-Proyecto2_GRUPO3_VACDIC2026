# Google Calendar para el servidor de Citas

El servidor de Citas crea, mueve y cancela eventos en Google Calendar con una **cuenta de servicio**.
Hay un calendario por sucursal. Esta guía deja todo listo sin subir ninguna credencial al repositorio.

| Sucursal | Nombre | Variable en `.env` |
|---|---|---|
| 1 | Zona 1 | `GOOGLE_CALENDARIO_SUCURSAL_1` |
| 2 | Zona 10 | `GOOGLE_CALENDARIO_SUCURSAL_2` |
| 3 | Quetzaltenango | `GOOGLE_CALENDARIO_SUCURSAL_3` |
| 4 | Escuintla | `GOOGLE_CALENDARIO_SUCURSAL_4` |

## 1. Activar la API y crear la cuenta de servicio

1. En <https://console.cloud.google.com> crear un proyecto (por ejemplo `robotin-grupo3`).
2. **APIs y servicios > Biblioteca**, buscar **Google Calendar API** y pulsar **Habilitar**.
3. **IAM y administración > Cuentas de servicio > Crear cuenta de servicio** (nombre `robotin-citas`).
   No hace falta darle roles del proyecto; el acceso se da compartiendo cada calendario.
4. Abrir la cuenta creada > **Claves > Agregar clave > Crear clave nueva > JSON**. Se descarga un archivo.
5. Copiar el correo de la cuenta (termina en `.iam.gserviceaccount.com`); se usa en el paso 3.

## 2. Guardar la clave fuera del repositorio

- Mover el JSON a una carpeta **fuera** del repo (por ejemplo `C:\secretos\robotin\google-citas.json`).
- En el `.env` local (no se sube) poner solo la ruta: `GOOGLE_CREDENCIALES_RUTA=C:\secretos\robotin\google-citas.json`.
- Nunca pegar el contenido del JSON en un chat, issue, PR ni commit. Si pasa, revocar la clave en la consola y crear otra.
- Antes de cada commit: `git status` no debe mostrar ningún `.json` de credenciales ni `.env`.

## 3. Crear los 4 calendarios y compartirlos

Con una cuenta de Google (puede ser una del grupo), en <https://calendar.google.com>:

1. **Otros calendarios > + > Crear calendario nuevo**. Nombres sugeridos: `Robotín - Zona 1`, `Robotín - Zona 10`,
   `Robotín - Quetzaltenango`, `Robotín - Escuintla`.
2. **Zona horaria: (GMT-06:00) hora de Guatemala** (`America/Guatemala`).
3. En cada calendario: **Configuración > Compartir con personas o grupos > Agregar personas**, poner el correo de la
   cuenta de servicio con el permiso **Realizar cambios en eventos**.
4. En **Integrar el calendario** copiar el **ID de calendario** (termina en `@group.calendar.google.com`).
5. Guardar los 4 ids en el `.env` local como `GOOGLE_CALENDARIO_SUCURSAL_1` a `_4`.

## 4. Poner los ids reales en la base

Los ids no se escriben en ningún archivo del repo. Se pasan al script `Proyecto_2/bases/citas/calendarios.sql`
como variables de psql (con el `.env` cargado en la terminal; en PowerShell, `$env:...` o los valores directos):

```bash
psql -U postgres -d citas \
  -v cal1="$GOOGLE_CALENDARIO_SUCURSAL_1" -v cal2="$GOOGLE_CALENDARIO_SUCURSAL_2" \
  -v cal3="$GOOGLE_CALENDARIO_SUCURSAL_3" -v cal4="$GOOGLE_CALENDARIO_SUCURSAL_4" \
  -f Proyecto_2/bases/citas/calendarios.sql
```

El script falla si falta un id, si dos sucursales comparten calendario o si queda algún `REEMPLAZAR_calendario_N`.
Se puede repetir. Al final muestra las 4 sucursales con su calendario.

Para comprobar:

```sql
SELECT DISTINCT sucursal_id, calendario_google FROM agenda.horario_atencion ORDER BY 1;
-- 4 filas, ninguna con REEMPLAZAR
```
