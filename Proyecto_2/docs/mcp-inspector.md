# Probar los servidores MCP con MCP Inspector

El enunciado pide que cada servidor se pruebe con [MCP Inspector](https://github.com/modelcontextprotocol/inspector), conectándose por Streamable HTTP, y que la documentación incluya **una captura por servidor** y **el comando o la configuración para abrirlo**. Esta guía explica cómo hacerlo y recoge las capturas.

Requisito: Node.js en la computadora desde la que se abre el Inspector. No hace falta instalar nada más: `npx` lo descarga la primera vez (pide confirmar con `y`).

## 1. Abrir el Inspector

### Opción A. Con la dirección ya puesta (la más corta)

```powershell
npx @modelcontextprotocol/inspector --web --transport http --server-url http://<host>:<puerto>/mcp
```

Si el servidor exige token (todos los reales, según [`contratos.md`](contratos.md), sección 2), se agrega el encabezado:

```powershell
npx @modelcontextprotocol/inspector --web --transport http --server-url http://<host>:<puerto>/mcp --header "Authorization: Bearer <token>"
```

El token vence en pocos minutos. Nunca se escribe en la documentación, en un commit ni en una captura.

### Opción B. Desde la pantalla

```powershell
npx @modelcontextprotocol/inspector
```

1. Se abre una página en el navegador, en `127.0.0.1:6274`. La dirección lleva un token del propio Inspector; sirve solo en esa computadora y solo mientras el programa esté abierto.
2. Pulsa **Add Servers** y elige el servidor de tipo **HTTP (Streamable HTTP)**.
3. Escribe un nombre y la URL del servidor, con el formato `http://<host>:<puerto>/mcp`.
4. Enciende el interruptor de la tarjeta: debe pasar de **Disconnected** a **Connected**.

### Opción C. Sin interfaz (línea de comandos)

```powershell
npx @modelcontextprotocol/inspector --cli http://<host>:<puerto>/mcp --transport http --method tools/list
npx @modelcontextprotocol/inspector --cli http://<host>:<puerto>/mcp --transport http --method tools/call --tool-name <tool> --tool-arg <argumento>=<valor>
npx @modelcontextprotocol/inspector --cli http://<host>:<puerto>/mcp --transport http --method resources/read --uri <uri>
npx @modelcontextprotocol/inspector --cli http://<host>:<puerto>/mcp --transport http --method prompts/get --prompt-name <prompt> --prompt-args <argumento>=<valor>
```

## 2. Direcciones

Los puertos son fijos y salen de [`contratos.md`](contratos.md). El host es la dirección o el nombre de la computadora del responsable en la red del grupo ([`red_tailscale.md`](red_tailscale.md)).

| Servidor | Responsable | Puerto | URL |
|---|---|---|---|
| Medicina | Integrante 1 | 8001 | `http://<host-1>:8001/mcp` |
| Soporte | Integrante 1 | 8002 | `http://<host-1>:8002/mcp` |
| Marketing | Integrante 2 | 8003 | `http://<host-2>:8003/mcp` |
| Base de datos | Integrante 2 | 8004 | `http://<host-2>:8004/mcp` |
| Citas | Integrante 3 | 8005 | `http://<host-3>:8005/mcp` |
| Ejemplo Clima (práctica) | DevOps | 8010 | `http://<host>:8010/mcp` |

## 3. Qué se prueba en cada servidor (Módulo 7)

1. Conectarse y mostrar la lista completa de **tools**, **resources** y **prompts**, con sus esquemas y descripciones.
2. Ejecutar una tool con argumentos válidos y otra con argumentos inválidos.
3. Leer un resource.
4. Obtener un prompt.
5. Guardar las capturas en `Proyecto_2/docs/img/Inspector/`, **recortadas**: sin la barra del navegador (la dirección lleva el token del Inspector) ni marcadores personales, y sin ningún token JWT visible.

| Servidor | Capturas | Estado |
|---|---|---|
| Ejemplo Clima | Conexión, tool, resource y prompt (más abajo) | Hechas en la computadora del integrante de DevOps |
| Medicina | Tools, resources, prompts y llamadas (sección 5) | Hechas |
| Soporte | Tools, resources, prompts y llamadas (sección 5) | Hechas |
| Marketing | Pendiente | Cuando el servidor esté listo |
| Base de datos | Pendiente | Cuando el servidor esté listo |
| Citas | Pendiente | Cuando el servidor esté listo |

## 4. Ejemplo: servidor Clima

Servidor de práctica en `Proyecto_2/servidores/ejemplos/python/`. Se levanta con `python clima_mcp.py` y se abre con:

```powershell
npx @modelcontextprotocol/inspector --web --transport http --server-url http://localhost:8010/mcp
```

(`localhost` si el Inspector corre en la misma computadora; desde otra computadora de la red, la dirección de quien corre el servidor.)

**Conexión.** La tarjeta `clima-ejemplo` aparece como **Connected**, con transporte Streamable HTTP.

![Servidor conectado en MCP Inspector](img/Inspector/01-servidor-conectado.png)

**Tools.** Las cuatro tools del servidor (`a_fahrenheit`, `probabilidad_lluvia`, `pronostico` y `temperatura`). Al ejecutar `temperatura` con `ciudad = guatemala` responde `22`, con su salida estructurada. A la derecha, el panel de mensajes muestra cada llamada con su resultado.

![Tools y llamada a temperatura](img/Inspector/02-tools-temperatura.png)

**Resources.** El resource `clima://ciudades` devuelve `guatemala, lima, madrid`, y hay una plantilla (`ficha`).

![Resources, clima://ciudades](img/Inspector/03-resources-ciudades.png)

**Prompts.** Los dos prompts (`que_ropa` y `planear_salida`). Al obtener `que_ropa` con `ciudad = madrid` devuelve el mensaje de usuario con la consulta.

![Prompts, que_ropa](img/Inspector/04-prompts-que-ropa.png)

### Capturas que faltan del ejemplo

- [ ] Una tool con argumentos **inválidos** (`temperatura` con `ciudad = narnia`, que responde con un error).
- [ ] La conexión **desde otra computadora** de la red del grupo, con la URL que apunta a la dirección de Tailscale de quien corre el servidor.

## 5. Medicina y Soporte

Medicina se abre en `http://localhost:8001/mcp` y Soporte en `http://localhost:8002/mcp`. Los dos piden token. Se firma con el `JWT_SECRETO` del `.env` y dura cinco minutos.

```powershell
python -c "import os,time,jwt;print(jwt.encode({'sub':'prueba','rol':'gerente','exp':int(time.time())+300},os.environ['JWT_SECRETO'],algorithm='HS256'))"
```

### Medicina

**Tools.**

![Tools de Medicina](img/Inspector/medicina_tools.png)

**Resources.**

![Resources de Medicina](img/Inspector/medicina_resources.png)

**Prompts.**

![Prompts de Medicina](img/Inspector/medicina_prompts.png)

**Esquema de una tool.**

![Esquema de una tool de Medicina](img/Inspector/medicina_tool_esquema.png)

**Llamada válida.**

![Llamada válida de Medicina](img/Inspector/medicina_llamada_existencias.png)

**Llamada inválida.**

![Llamada inválida de Medicina](img/Inspector/medicina_tool_invalida.png)

**Resource.**

![Resource de Medicina](img/Inspector/medicina_resource.png)

**Prompt.**

![Prompt de Medicina](img/Inspector/medicina_prompt.png)

### Soporte

**Tools.**

![Tools de Soporte](img/Inspector/soporte_tools.png)

**Resources.**

![Resources de Soporte](img/Inspector/soporte_resources.png)

**Prompts.**

![Prompts de Soporte](img/Inspector/soporte_prompts.png)

**Esquema de una tool.**

![Esquema de una tool de Soporte](img/Inspector/soporte_tool_esquema.png)

**Llamada válida.**

![Llamada válida de Soporte](img/Inspector/soporte_llamada_precio.png)

**Llamada inválida.**

![Llamada inválida de Soporte](img/Inspector/soporte_tool_invalida.png)

**Resource.**

![Resource de Soporte](img/Inspector/soporte_resource.png)

**Prompt.**

![Prompt de Soporte](img/Inspector/soporte_prompt.png)
