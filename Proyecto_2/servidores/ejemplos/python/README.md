# Servidor de ejemplo · Clima (Python, Streamable HTTP)

Servidor MCP de práctica para comprobar que la red del grupo, el transporte y MCP Inspector funcionan **antes** de programar las tarjetas reales. Parte de `MCP/clima_mcp.py` del auxiliar: las mismas 4 tools, 2 resources y 2 prompts, con datos simulados. Lo único que cambia es el arranque: sin stdio, escucha en la red en un puerto fijo y expone el endpoint `/mcp`.

| Dato | Valor |
|---|---|
| Transporte | Streamable HTTP |
| Endpoint | `/mcp` |
| Puerto | `8010` (variable `PUERTO`). Los servidores reales usan 8001 a 8005, ver [`contratos.md`](../../../docs/contratos.md) |
| Interfaz | `0.0.0.0` (variable `HOST`), para que otra computadora llegue |
| Dependencias | `mcp>=2.4` (clase `MCPServer`), Python 3.11 o superior |

## 1. Levantarlo

En PowerShell, desde esta carpeta:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python clima_mcp.py
```

Debe imprimir `Clima MCP (Streamable HTTP) en http://0.0.0.0:8010/mcp`. Para otro puerto: `$env:PUERTO = "8011"` antes de arrancar.

## 2. Dejar que otra computadora llegue

1. Tu dirección en la red del grupo: `tailscale ip -4` (de la forma `100.x.y.z`) o el nombre del equipo (por ejemplo `robotin-int1`). Ver [`red_tailscale.md`](../../../docs/red_tailscale.md).
2. El firewall de Windows debe permitir el puerto 8010 desde Tailscale (PowerShell como administrador). La regla de `red_tailscale.md` cubre 8001 a 8005, así que el 8010 necesita la suya:

```powershell
New-NetFirewallRule -DisplayName "Robotin ejemplo 8010 (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8010 -RemoteAddress 100.64.0.0/10 -Action Allow
```

Cuando termines la práctica, se puede borrar con `Remove-NetFirewallRule -DisplayName "Robotin ejemplo 8010 (Tailscale)"`.

## 3. Abrirlo en MCP Inspector desde otra computadora

Se necesita Node.js. En la **otra** computadora, con la dirección del servidor ya puesta:

```powershell
npx @modelcontextprotocol/inspector --web --transport http --server-url http://<ip-o-nombre-de-la-compu-del-servidor>:8010/mcp
```

O desde la pantalla del Inspector: **Add Servers**, tipo **Streamable HTTP**, la misma URL, y encender el interruptor de la tarjeta hasta que diga **Connected**. La guía completa, con capturas de este servidor, está en [`mcp-inspector.md`](../../../docs/mcp-inspector.md).

El Inspector corre en la computadora donde lo abres, así que esa computadora es la que debe llegar al servidor por la red del grupo.

Qué revisar (lo mismo que pide el Módulo 7 del enunciado):

- **Tools:** aparecen `temperatura`, `probabilidad_lluvia`, `pronostico` y `a_fahrenheit`, con sus esquemas.
- Una tool con argumentos válidos: `temperatura` con `ciudad = guatemala` devuelve `22`.
- Una tool con argumentos inválidos: `temperatura` con `ciudad = narnia` devuelve un error (`No tengo datos de narnia`).
- **Resources:** leer `clima://ciudades`.
- **Prompts:** obtener `que_ropa` con `ciudad = madrid`.

Sin interfaz gráfica, el mismo servidor se prueba con el modo de línea de comandos:

```powershell
npx @modelcontextprotocol/inspector --cli http://<direccion>:8010/mcp --transport http --method tools/list
npx @modelcontextprotocol/inspector --cli http://<direccion>:8010/mcp --transport http --method tools/call --tool-name temperatura --tool-arg ciudad=guatemala
```

Las capturas van en `Proyecto_2/docs/img/Inspector/`, recortadas para que no se vea la barra del navegador.

## 4. Pruebas automáticas

```powershell
pip install pytest
pytest test_clima_mcp.py
```

Las pruebas levantan el servidor en un puerto libre y lo usan como cliente MCP: lista de tools, resources y prompts, una tool válida, otra inválida, un resource, un prompt y que solo exista `/mcp`.

## Qué cambia en un servidor real

Este ejemplo no tiene autenticación ni base de datos. Los servidores de las tarjetas, además de usar su puerto de [`contratos.md`](../../../docs/contratos.md):

- exigen el token firmado (JWT HS256) en el encabezado `Authorization` y responden 401 si falta o es inválido;
- validan el encabezado `Origin`;
- leen el secreto de `JWT_SECRETO` y el puerto de `PUERTO`, nunca del código.
