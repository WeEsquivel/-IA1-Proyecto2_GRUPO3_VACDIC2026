# Servidor 2 · Soporte al cliente (RAG)

**Responsable:** Integrante 1

Go + SDK oficial de MCP. Índice vectorial local, embeddings con Ollama, citas con fuente.

Subcarpetas: `cmd/`, `internal/`, `catalogo/` (documentos que entrega el tutor), `tests/` si hace falta, `Dockerfile`.

El índice vectorial generado no se sube (ver `.gitignore`).

## Fragmentos y umbrales

Cada producto del catálogo es un fragmento. Las políticas se parten por encabezado y un texto de más de 1200 caracteres se divide por párrafos, para que cada cita apunte a una sola sección.

Con nomic-embed-text los productos válidos dan una similitud de 0.60 a 0.77 y los temas ajenos de 0.53 a 0.60. Las políticas válidas dan de 0.66 a 0.80. Por eso hay dos umbrales, `UMBRAL_SIMILITUD=0.6` para productos y `UMBRAL_POLITICAS=0.66` para documentos. Los precios no dependen del umbral porque `consultar_precio` exige el nombre exacto.
