# Red del grupo con Tailscale · guía paso a paso

**Para qué sirve:** que las cuatro computadoras se vean entre sí como si estuvieran en la misma red, sin abrir puertos en el router ni depender del Wi-Fi de nadie. Los servidores MCP, Robotín y la base de la farmacia se hablan por esta red (puertos fijos en [`contratos.md`](contratos.md), sección 1).

**Tiempo:** unos 15 minutos por persona.
**Cuenta:** el plan gratuito *Personal* de Tailscale permite hasta 6 usuarios y dispositivos ilimitados (verificado en diciembre de 2026), así que caben los cuatro. Es para uso no comercial, como este curso.

> **Regla:** una cuenta de Tailscale por persona. No se comparte la cuenta entre integrantes.

## Nombres y puertos

| Computadora | Nombre del equipo en la red | Puertos que escucha |
|---|---|---|
| Integrante 1 | `robotin-int1` | 8001 (Medicina), 8002 (Soporte) |
| Integrante 2 | `robotin-int2` | 8003 (Marketing), 8004 (Base de datos) |
| Integrante 3 | `robotin-int3` | 8005 (Citas) |
| Integrante 4 | `robotin-int4` | 8501 (interfaz de Robotín, solo uso local) |

---

## Parte A · Administrador de la red (una sola vez)

**Administrador:** Integrante 4 (Capitán).

1. Entra a <https://login.tailscale.com> e inicia sesión con tu cuenta de Google, Microsoft, GitHub o Apple. Esto crea la red del grupo (un *tailnet*) y te hace su dueño.
2. En la consola de administración abre **Users** y elige **Invite external users**.
3. Invita a los otros tres de una de estas dos formas:
   - **Por correo:** escribe el correo de cada uno y pulsa **Invite**.
   - **Por enlace:** pestaña **Copy invite link**, elige el rol de **Member**, pulsa **Generate & copy invite link** y mándalo por mensaje privado. Cada enlace sirve para **una sola persona**; genera uno por integrante.
4. Trata los enlaces como contraseñas: no los pegues en el repositorio, en issues ni en canales con gente de fuera del grupo.
5. En **Users**, el filtro `status:invited` muestra quién aún no ha aceptado, y desde el menú de cada uno puedes **Resend user invite**.

## Parte B · Cada integrante

### B1. Aceptar la invitación

1. Abre en el navegador el enlace de invitación (o el del correo).
2. Inicia sesión con tu identidad (Google, Microsoft, GitHub, Apple o passkey).
3. Descarga el cliente de Tailscale si aún no lo tienes.

### B2. Instalar y conectar el equipo

- **Windows:** instala con `winget` (PowerShell) o descarga el instalador desde <https://tailscale.com/download>:
  ```powershell
  winget install --id Tailscale.Tailscale -e
  ```
  Abre Tailscale desde el menú Inicio e inicia sesión con **la misma identidad con la que aceptaste la invitación**. Después **cierra y vuelve a abrir PowerShell** para que reconozca el comando `tailscale`.
- **macOS:** descarga el instalador desde <https://tailscale.com/download>, instálalo, abre Tailscale e inicia sesión con **la misma identidad con la que aceptaste la invitación**.
- **Linux:**
  ```bash
  curl -fsSL https://tailscale.com/install.sh | sh
  sudo tailscale up
  ```
  El comando muestra un enlace; ábrelo en el navegador para autorizar el equipo.

> **Si ya usabas Tailscale por tu cuenta**, tu cuenta ahora tiene dos redes: la tuya y la del grupo. Cambia a la del grupo desde el menú de la cuenta en el icono de Tailscale (*Switch account*), no crees otra.

### B3. Ponerle nombre al equipo

Abre una terminal (PowerShell en Windows) y ejecuta, cambiando el número por el tuyo:

```bash
tailscale set --hostname=robotin-int2
```

En Linux va con `sudo`. Si prefieres, también puedes renombrarlo en la consola, en **Machines**.

### B4. Comprobar que ves a los demás

```bash
tailscale status
tailscale ip -4
```

- `tailscale status` debe listar las cuatro computadoras (las que ya estén conectadas).
- `tailscale ip -4` muestra tu dirección en la red del grupo, de la forma `100.x.y.z`.

Prueba también la conexión con alguno de los demás:

```bash
tailscale ping robotin-int1
```

### B5. Permitir conexiones entrantes a tus puertos

Por defecto, el sistema operativo puede bloquear lo que llegue desde otra computadora.

- **Windows** (PowerShell como administrador), con tus puertos de la tabla de arriba:
  ```powershell
  New-NetFirewallRule -DisplayName "Robotin (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8001-8005 -RemoteAddress 100.64.0.0/10 -Action Allow
  ```
  La regla solo acepta conexiones que vienen de la red de Tailscale (`100.64.0.0/10`).
  Si pruebas con el servidor de ejemplo (puerto **8010**, ver B8), agrega una regla aparte, también solo para la red de Tailscale:
  ```powershell
  New-NetFirewallRule -DisplayName "Robotin ejemplo MCP 8010 (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8010 -RemoteAddress 100.64.0.0/10 -Action Allow
  ```
- **macOS:** la primera vez que un programa escuche en un puerto, el sistema pregunta si permites conexiones entrantes; responde **Permitir**.
- **Linux con `ufw`:**
  ```bash
  sudo ufw allow in on tailscale0 to any port 8001:8005 proto tcp
  ```

### B6. Probar un puerto de verdad

Esto confirma que otra persona puede llegar a un servicio tuyo. Quien tiene los puertos 8001 y 8002 (integrante 1) hace la prueba con el suyo; los demás pueden repetirla con el suyo.

1. En tu computadora, levanta un servidor de prueba en tu puerto (ejemplo con el 8001):
   ```bash
   python -m http.server 8001 --bind 0.0.0.0
   ```
2. Desde **otra computadora** del grupo:
   ```bash
   curl http://robotin-int1:8001
   ```
   En Windows usa `curl.exe` en lugar de `curl`.
3. Si ves una página con el listado de archivos, funciona. Detén el servidor de prueba con `Ctrl + C` para liberar el puerto.

### B7. Recordatorios para los servidores reales

- Cada servidor debe escuchar en **`0.0.0.0`**, no en `127.0.0.1`; de lo contrario, nadie más puede llegar.
- Con Docker, publica los puertos en el compose (por ejemplo `"8001:8001"`).
- Las contraseñas y el secreto de los tokens van por `.env`, nunca por el repositorio.

### B8. Probar un servidor MCP desde otra computadora (Issue #10)

Con el servidor de ejemplo de [`servidores/ejemplos/python`](../servidores/ejemplos/python/README.md) corriendo en tu equipo (puerto 8010, `0.0.0.0`):

1. **Quien levanta el servidor** comprueba su dirección y que escucha: `tailscale ip -4`.
2. **Quien prueba** (otra computadora) revisa que el puerto responde:
   ```powershell
   Test-NetConnection robotin-int2 -Port 8010
   ```
   `TcpTestSucceeded : True` significa que llega. Si dice `False`, revisa B5 y B7.
3. Abre el Inspector apuntando al servidor del compañero (usa su nombre o su `100.x.y.z`):
   ```powershell
   npx @modelcontextprotocol/inspector --web --transport http --server-url http://robotin-int2:8010/mcp
   ```
   Guía completa del Inspector y capturas en [`mcp-inspector.md`](mcp-inspector.md).
4. La dirección `http://127.0.0.1:6274/?MCP_INSPECTOR_API_TOKEN=...` que imprime el Inspector es **solo de tu propia computadora** y lleva un token: no la compartas ni la pegues en issues o capturas.

## Problemas frecuentes

| Qué pasa | Probable causa y solución |
|---|---|
| `tailscale status` no muestra a los demás | Estás conectado a tu red personal en lugar de la del grupo. Cambia de cuenta en el menú de Tailscale |
| El enlace de invitación no sirve | Se usó antes, venció o es de otra persona. El administrador genera uno nuevo |
| `tailscale ping` funciona pero `curl` no | Firewall (B5) o el servidor escucha en `127.0.0.1` (B7) |
| `tailscale` no se reconoce en Windows | Cierra y vuelve a abrir PowerShell. Si sigue: confirma que está instalado con `Test-Path "C:\Program Files\Tailscale\tailscale.exe"` y, solo en esa ventana, `$env:Path += ";C:\Program Files\Tailscale"`. Si da `False`, instala con `winget install --id Tailscale.Tailscale -e` |
| `Test-NetConnection` da `False` en el puerto 8010 | Falta la regla de firewall de B5 o el servidor escucha en `127.0.0.1` |
| Falla desde la red de la universidad | Tailscale suele funcionar igual a través de relés; prueba otra red o datos del teléfono para descartar |
| El nombre no resuelve | Usa la dirección `100.x.y.z` que muestra `tailscale ip -4` mientras se arregla |

## Seguridad

- Dentro de la red del grupo cualquiera de los cuatro puede llegar a los puertos que tu computadora tenga abiertos. Abre solo los de la tabla.
- Si alguien deja el grupo, el administrador lo elimina en **Users** y revoca sus invitaciones pendientes.
