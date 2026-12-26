# Pruebas de Marketing

**Responsable:** Integrante 2

Suite en Vitest con cliente MCP real sobre Streamable HTTP:

- `marketing.test.ts`: autenticación JWT, configuración, carga de artefactos, `productos_relacionados` y permisos básicos.
- `kmeans.test.ts`: algoritmo K-means, cliente MCP hacia Base de datos, paginación y tools de segmentación.
- `campanas_recursos.test.ts`: abandono (sin modelo y con ONNX simulado), `proponer_campana`, 5 resources/template y 3 prompts.
- `cobertura_servidor.test.ts`: casos borde de JWT/CORS/métodos HTTP, `.env`, artefactos, errores de Base de datos, abandono (`Map`), márgenes/receta en campañas y bitácoras sin exposición de tokens.

Ejecución:

```bash
npm test
```
