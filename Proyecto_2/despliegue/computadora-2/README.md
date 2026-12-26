# Computadora del integrante 2

**Responsable:** Integrante 2

Levanta la base de datos de la farmacia (`farmacia-db`), el servidor MCP de Base de datos (`base-datos`, puerto `8004`) y el servidor MCP de Marketing (`marketing`, puerto `8003`).

Variables obligatorias en el `.env` de la raíz del repositorio:

- `JWT_SECRETO` (mínimo 32 caracteres)
- `POSTGRES_PASSWORD`
- `ROBOTIN_AUTH_PASSWORD`
- `ROBOTIN_CLIENTE_PASSWORD`
- `ROBOTIN_FARMACEUTICO_PASSWORD`
- `ROBOTIN_GERENTE_PASSWORD`

Ejecución desde esta carpeta:

```bash
docker compose --env-file ../../../.env up -d --build
```
