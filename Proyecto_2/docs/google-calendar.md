# Cómo se configuró Google Calendar para el servidor de Citas

Guía paso a paso de lo que se hizo en Google Cloud y Google Calendar. En las capturas, lo que hay que tocar o revisar está marcado en rojo, y los datos personales, los ids de calendario y el id de la clave están tapados.

**Dónde queda cada cosa:** esta guía y sus capturas están en el repositorio. La clave JSON, el `.env` y los ids de los calendarios **no**: viven solo en la computadora de quien corre el servidor de Citas.

**Resultado:** una cuenta de servicio que puede crear, mover y cancelar eventos en 4 calendarios, uno por sucursal.

| Dato | Valor |
|---|---|
| Proyecto | `robotin-grupo3` |
| API | Google Calendar API |
| Cuenta de servicio | `robotin-citas@robotin-grupo3.iam.gserviceaccount.com` |
| Zona horaria | `America/Guatemala` (GMT-06:00) |

No hizo falta activar la prueba gratis ni la facturación.

## Parte 1. Google Cloud

### 1. Crear el proyecto

1. Entrar a <https://console.cloud.google.com/projectcreate>.
2. En **Nombre del proyecto** escribir `robotin-grupo3`. El ID se genera solo y no se puede cambiar después.
3. Dejar **Sin organización** y pulsar **Crear**.

![Formulario para crear el proyecto](img/google-calendar/01-crear-proyecto.png)

> El ID de proyecto es único en todo Google Cloud. Si repites la guía, Google te asignará otro, y el correo de la cuenta de servicio también cambiará.

### 2. Habilitar Google Calendar API

1. Revisar que arriba esté seleccionado el proyecto `robotin-grupo3`.
2. Ir a **APIs y servicios > Biblioteca** y buscar **Google Calendar API**.
3. Pulsar **Habilitar**.

![Botón Habilitar de Google Calendar API](img/google-calendar/02-habilitar-api.png)

Al terminar, el **Estado** debe decir **Habilitada**.

![API habilitada](img/google-calendar/03-api-habilitada.png)

### 3. Crear la cuenta de servicio

1. Ir a **IAM y administración > Cuentas de servicio > Crear cuenta de servicio**.
2. En el nombre escribir `robotin-citas`. El ID se llena solo.
3. Pulsar **Crear y cerrar**. No se le da ningún rol, porque el acceso se da al compartir cada calendario.

![Formulario de la cuenta de servicio](img/google-calendar/04-crear-cuenta-servicio.png)

Copiar el correo de la cuenta, porque se usa en la parte 2.

![Correo de la cuenta de servicio](img/google-calendar/05-cuenta-servicio-lista.png)

### 4. Crear la clave JSON

1. Entrar a la cuenta `robotin-citas` y abrir la pestaña **Claves**.
2. Pulsar **Agregar clave > Crear clave nueva**.

![Menú Agregar clave](img/google-calendar/06-agregar-clave.png)

3. Dejar marcado **JSON** y pulsar **Crear**. El archivo se descarga solo.

![Tipo de clave JSON](img/google-calendar/07-clave-json.png)

4. Mover el archivo a una carpeta fuera del repo, por ejemplo `C:\secretos\robotin\google-citas.json`.

> La clave se descarga una sola vez. Si se pierde o se filtra, hay que borrarla en esta pantalla y crear otra. Su contenido nunca va en un chat, issue, PR ni commit.

## Parte 2. Google Calendar

### 5. Crear los 4 calendarios

1. Entrar a <https://calendar.google.com> y abrir **Otros calendarios > + > Crear calendario nuevo**.
2. Escribir el nombre y revisar que la zona horaria sea la de Guatemala.
3. Pulsar **Crear calendario**.

![Formulario para crear un calendario](img/google-calendar/08-crear-calendario.png)

Repetir hasta tener los 4:

| Sucursal | Nombre del calendario | Variable en `.env` |
|---|---|---|
| 1 | Robotín - Zona 1 | `GOOGLE_CALENDARIO_SUCURSAL_1` |
| 2 | Robotín - Zona 10 | `GOOGLE_CALENDARIO_SUCURSAL_2` |
| 3 | Robotín - Quetzaltenango | `GOOGLE_CALENDARIO_SUCURSAL_3` |
| 4 | Robotín - Escuintla | `GOOGLE_CALENDARIO_SUCURSAL_4` |

### 6. Compartir cada calendario con la cuenta de servicio

Se repite en los 4 calendarios.

1. En **Configuración**, elegir el calendario en el menú de la izquierda.
2. En **Uso compartido**, pulsar **Agregar personas y grupos**.

![Botón Agregar personas y grupos](img/google-calendar/09-agregar-personas.png)

3. Escribir el correo de la cuenta de servicio y seleccionarlo en la sugerencia.
4. En **Permisos**, elegir **Realizar cambios y ver los detalles de todos los eventos**.

![Permiso para realizar cambios](img/google-calendar/10-elegir-permiso.png)

5. Pulsar **Enviar**. La cuenta debe aparecer en la lista con ese permiso.

![Calendario ya compartido](img/google-calendar/11-calendario-compartido.png)

### 7. Copiar el ID de cada calendario

En la misma pantalla, bajar hasta **Integrar calendario** y copiar el **ID del calendario**. Termina en `@group.calendar.google.com`.

![ID del calendario](img/google-calendar/12-id-del-calendario.png)

## Parte 3. Conectar con el proyecto

### 8. Completar el `.env` local

Si todavía no existe, se crea a partir del modelo del repo (el `.env` está ignorado por git; el `.env.example` es el que se sube y se queda con los valores vacíos):

```powershell
Copy-Item .env.example .env
```

Y se llenan estas variables:

```env
GOOGLE_CREDENCIALES_RUTA=C:\secretos\robotin\google-citas.json
GOOGLE_CALENDARIO_SUCURSAL_1=ID_DE_ZONA_1@group.calendar.google.com
GOOGLE_CALENDARIO_SUCURSAL_2=ID_DE_ZONA_10@group.calendar.google.com
GOOGLE_CALENDARIO_SUCURSAL_3=ID_DE_QUETZALTENANGO@group.calendar.google.com
GOOGLE_CALENDARIO_SUCURSAL_4=ID_DE_ESCUINTLA@group.calendar.google.com
```

### 9. Pasar los ids a la base

Requisito: la base `citas` ya cargada con los scripts `00` a `02` y `citas.sql` (están en `Proyecto_2/bases/citas/`). El script `calendarios.sql` recibe los ids como variables de psql; no están escritos en ningún archivo del repo.

En PowerShell, desde la raíz del repo. Si el `.env` está en otra carpeta, cambiar la ruta en la primera línea.

```powershell
Get-Content .env | Where-Object { $_ -match '^GOOGLE_CALENDARIO' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  Set-Item "env:$k" $v.Trim()
}

psql -U postgres -d citas `
  -v "cal1=$env:GOOGLE_CALENDARIO_SUCURSAL_1" -v "cal2=$env:GOOGLE_CALENDARIO_SUCURSAL_2" `
  -v "cal3=$env:GOOGLE_CALENDARIO_SUCURSAL_3" -v "cal4=$env:GOOGLE_CALENDARIO_SUCURSAL_4" `
  -f Proyecto_2/bases/citas/calendarios.sql
```

El script se detiene si falta un id, si dos sucursales comparten calendario o si queda algún `REEMPLAZAR_calendario_N`, y se puede repetir sin problema. Para comprobar que salgan 4 filas y ninguna diga `REEMPLAZAR`:

```sql
SELECT DISTINCT sucursal_id, calendario_google FROM agenda.horario_atencion ORDER BY 1;
```

### 10. Revisar antes del commit

```powershell
git status
git check-ignore -v .env
```

- `git status` no debe mostrar el `.env` ni ningún `.json` de credenciales.
- `git check-ignore` debe mostrar la regla que ignora el `.env`.
- `.env.example` debe seguir con los valores vacíos, sin la ruta de la clave ni los ids.

## Si la clave se filtra

Si el JSON se pegó en un chat, issue, PR o commit, se considera filtrado: en **IAM y administración > Cuentas de servicio > `robotin-citas` > Claves** se borra esa clave y se crea otra. Borrar el archivo del repositorio no la quita del historial de git.

## Qué se prueba y qué no

- En el CI no se usan calendarios reales: se trabaja con los marcadores de `02_datos_ejemplo.sql`.
- Que la cuenta de servicio pueda escribir en los 4 calendarios se comprueba cuando el servidor de Citas crea el primer evento en cada uno. Si responde 403 o 404, hay que revisar que el calendario esté compartido con el correo de la cuenta de servicio con el permiso **Realizar cambios y ver los detalles de todos los eventos**.

