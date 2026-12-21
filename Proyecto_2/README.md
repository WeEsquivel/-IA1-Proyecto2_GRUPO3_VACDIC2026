# Proyecto 2 · Robotín

Asistente inteligente de farmacia con tarjetas MCP (Fase 1) y aprendizaje automático e inteligencia de negocios (Fase 2). Grupo 3, Escuela de Vacaciones Diciembre 2026.

## Estructura

```
Proyecto_2/
├── README.md
├── robotin/                  Robotín: cliente MCP y agente (Python)
│   ├── app/  config/  tests/
├── servidores/
│   ├── medicina/             Servidor 1 (Python + Prolog)
│   ├── soporte/              Servidor 2 (Go, RAG)
│   ├── marketing/            Servidor 3 (TypeScript)
│   ├── base-datos/           Servidor 4 (Go)
│   └── citas/                Servidor 5 (Python, Google Calendar)
├── bases/
│   ├── farmacia/             roles.sql + pruebas de permisos
│   └── citas/                citas.sql + pruebas de seguridad por filas
├── fase2/
│   ├── limpieza/  notebooks/  pipeline/  reportes/
├── models/
│   ├── abandono/             ONNX + metrics.json
│   └── reglas/               JSON + metrics.json
├── evaluacion/               Conjunto de evaluación del agente y su reporte
├── despliegue/
│   └── computadora-1/ ... computadora-4/   docker-compose de cada integrante
└── docs/                     Manuales, documentación técnica, capturas
```

## Responsables

| Integrante | Fase 1 | Fase 2 |
|---|---|---|
| 1 · Conocimiento | Servidor Medicina y servidor Soporte | Reglas de asociación |
| 2 · Datos y marketing | Servidor Marketing, servidor Base de datos, `roles.sql` | Clasificador de abandono (ONNX) |
| 3 · Citas | Servidor Citas, `citas.sql` | Limpieza de datos y pipeline parametrizado |
| 4 · Capitán(a) y cliente | Robotín, red del grupo, Docker, CI, evaluación del agente | Quiebres y pronóstico |

## Reglas del repositorio

- `main` protegida: sin push directo, pull request con la aprobación de otro integrante y CI en verde.
- Cada issue se cierra con un pull request que lo referencia (`Closes #N`).
- Ninguna clave, contraseña ni credencial entra al historial. Ver `docs/seguridad-credenciales.md`.
- Las variables de entorno van en `.env` (no se sube). El modelo es `.env.example`.
- Cada servidor corre en la computadora de su responsable y se conecta por Streamable HTTP con token firmado.

