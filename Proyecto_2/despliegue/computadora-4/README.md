# Computadora del integrante 4 · Robotín

Levanta Robotín (la aplicación con inicio de sesión, el agente y el cliente MCP) en un contenedor.

```
despliegue/computadora-4/
├── docker-compose.yml     Robotín y, opcionalmente, los servidores simulados
└── README.md              esta guía
../../robotin/Dockerfile   la imagen
```

## Requisitos

- Docker (Docker Desktop en Windows o macOS).
- La computadora unida a la red del grupo (`docs/red-tailscale.md`) y las otras computadoras con sus servidores en línea.
- El archivo `.env` en la raíz del repositorio (copia de `.env.example`) con, como mínimo:

| Variable | Para qué |
|---|---|
| `JWT_SECRETO` | El mismo secreto que usan los servidores (32 caracteres o más) |
| `IP_INT1`, `IP_INT2`, `IP_INT3` | Direcciones de Tailscale de las otras computadoras (`tailscale ip -4` en cada una) |
| `ROBOTIN_AUTH_PASSWORD`, `FARMACIA_DB_PUERTO` | Para iniciar sesión contra la base de la farmacia (computadora 2) |
| `LLM_PROVEEDOR`, `LLM_MODELO` y la clave (`GROQ_API_KEY`...) | Modelo de lenguaje |
| `LLM_RESPALDO_PROVEEDOR`, `LLM_RESPALDO_MODELO` | Opcional: modelo de respaldo (por ejemplo Ollama) |

Las direcciones hacen falta porque, dentro del contenedor, los nombres `robotin-int1`, `robotin-int2` y `robotin-int3` de `config/servers.yaml` no se resuelven solos: el compose los asigna a las direcciones de `IP_INT1`, `IP_INT2` e `IP_INT3`.

## Levantarlo

```bash
cd Proyecto_2/despliegue/computadora-4
docker compose --env-file ../../../.env up -d --build
```

Abre <http://localhost:8501>. Para ver lo que pasa: `docker compose --env-file ../../../.env logs -f robotin`. Para detenerlo: `docker compose --env-file ../../../.env down`. Después de cambiar código, repite el `up -d --build`.

El compose usa `${JWT_SECRETO:?...}`: si falta el secreto, se niega a arrancar y lo dice, en vez de levantar algo inseguro.

## Probarlo sin las otras computadoras

Con los servidores simulados en otro contenedor del mismo compose. En el `.env`:

```
SERVERS_YAML=config/servers.docker.yaml
AUTH_MODO=demo
AUTH_DEMO_CLAVE=<una contraseña tuya de 8 o más caracteres>
```

y luego:

```bash
docker compose --env-file ../../../.env --profile simulados up -d --build
```

Las cuentas son `cliente15`, `farm.zona1`, `farm.zona10` y `gerente`, todas con esa contraseña. **El modo demo no se usa en la calificación**: ahí va `AUTH_MODO=bd` y los servidores reales.

## Comprobar la red desde el contenedor

Si en Robotín una tarjeta sale 🔴 y el servidor sí está corriendo, comprueba si el contenedor llega a él:

```bash
docker compose --env-file ../../../.env exec robotin python -c "
import socket
for h, p in [('robotin-int1', 8001), ('robotin-int1', 8002), ('robotin-int2', 8003), ('robotin-int2', 8004), ('robotin-int2', 5432), ('robotin-int3', 8005)]:
    try: socket.create_connection((h, p), 3).close(); print(h, p, 'OK')
    except OSError as e: print(h, p, 'FALLA', e)"
```

## Correr la evaluación del agente

La carpeta `evaluacion/` del repositorio está montada dentro del contenedor, así que los reportes quedan en tu repositorio:

```bash
docker compose --env-file ../../../.env run --rm robotin python -m app.evaluar_agente --sin-respaldo --pausa 2
docker compose --env-file ../../../.env run --rm robotin python -m app.evaluar_agente --simulados --sin-respaldo   # con simulados
```

## Problemas frecuentes

| Qué pasa | Causa probable |
|---|---|
| «Falta JWT_SECRETO en el .env» | No se pasó `--env-file ../../../.env`, o el `.env` no tiene el secreto |
| Tarjetas 🔴 «no está en línea» | `IP_INT*` vacías (el compose usa 127.0.0.1), Tailscale apagado, el firewall (`docs/red-tailscale.md`, B5) o el servidor escucha solo en 127.0.0.1 |
| Todas 🔴 «rechazó el token (401)» | `JWT_SECRETO` distinto al de los servidores |
| No se puede iniciar sesión | `ROBOTIN_AUTH_PASSWORD` o el puerto de la base (`FARMACIA_DB_PUERTO`) no coinciden con los de la computadora 2, o no hay conexión con ella |
| El modelo local (Ollama) no responde | En Linux, Ollama debe escuchar en todas las interfaces (`OLLAMA_HOST=0.0.0.0`). El contenedor lo busca en `host.docker.internal` |
| En Docker Desktop (Windows) el contenedor no llega a las otras computadoras aunque Tailscale funcione | La red de Docker Desktop no siempre enruta hacia Tailscale. Corre Robotín sin Docker (ver `robotin/README.md`), que usa directamente la red del equipo |

## Qué contiene la imagen, y qué no

- Contiene el código (`app/`, `config/`, `simulados/`) y las dependencias. Corre sin privilegios de administrador.
- **No** contiene el `.env`, claves ni contraseñas: llegan como variables de entorno al arrancar el contenedor.
- La bitácora se guarda en un volumen de Docker (`bitacora_robotin`) y sobrevive a reiniciar el contenedor.
