# Seguridad de credenciales

Acuerdo del grupo: **ninguna clave, contraseña ni credencial entra jamás al historial del repositorio.** Subir una cuesta 10 puntos sobre 100 y además bloquea el requisito de la sección 9.1 de la calificación.

## Reglas

1. Las contraseñas y `JWT_SECRETO` viven en `.env`, que está en `.gitignore`. Lo que se sube es `.env.example`, solo con nombres de variables.
2. Cada `docker-compose.yml` lee esos valores de `.env` y falla si faltan:
   ```yaml
   environment:
     JWT_SECRETO: ${JWT_SECRETO:?define JWT_SECRETO en .env}
     POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?define POSTGRES_PASSWORD en .env}
   ```
3. No se copian los valores `cambiar_*` ni el secreto de clase de los ejemplos del tutor. Cada integrante genera los suyos (por ejemplo, `openssl rand -hex 32`).
4. Las credenciales de Google (cuenta de servicio) se guardan fuera del repositorio. En `.env` solo va la ruta.
5. En `.gitignore` la línea es `/token`, nunca `token` a secas, para no ignorar carpetas como `cmd/token`.
6. En el CI se usan credenciales de prueba y un calendario simulado, nunca reales.

## Antes de cada commit

```bash
git status          # que no aparezca .env, credentials.json ni token.json
git diff --staged   # revisar que no haya claves ni contraseñas
```

## Si algo se subió por error

Borrar el archivo en un commit nuevo **no basta**: queda en el historial. Hay que:
1. Cambiar o revocar la clave de inmediato (generar un secreto nuevo, revocar la cuenta de servicio de Google, cambiar la contraseña).
2. Avisar al capitán y al grupo.
3. Limpiar el historial solo si el grupo lo acuerda (por ejemplo con `git filter-repo`) y después forzar el push, lo cual requiere desactivar la protección de `main` un momento.
