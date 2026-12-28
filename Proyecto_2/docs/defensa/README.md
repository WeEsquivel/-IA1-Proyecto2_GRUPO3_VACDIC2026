# Guía de defensa · Proyecto 2 · Robotín

Esta carpeta existe para una sola cosa: **que cualquiera de los cuatro sepa por dónde empezar si el tutor le pregunta o le pide un cambio en cualquier parte del sistema**, no solo en la suya.

## Qué pide la defensa (criterio 1.3 del enunciado)

- Vale **12 puntos** y es **individual**.
- El tutor elige **al azar** qué parte del sistema te pregunta, de cualquiera de las dos fases y sin importar quién la programó.
- Pregunta cosas como: el recorrido de una pregunta por el agente y MCP, por qué RAG no entrena al modelo, los `GRANT` de un rol, cómo Citas valida la identidad, el k elegido, un quiebre de los datos nuevos, el umbral del modelo de abandono, una regla de asociación.
- Pide **un cambio en vivo** en algo que quizá no programaste: agregar una tool a un servidor, cambiar un permiso, agregar una variable a un modelo.
- Si alguien saca **menos de 4 puntos**, su factor de participación queda en **0.50 como máximo**, sin importar lo que diga el informe.

Los servidores están en tres lenguajes (Python, Go y TypeScript). Por eso las guías incluyen **recetas de cambio en vivo**, paso a paso: son lo que permite modificar el código de otra persona sin haberlo escrito.

## Cómo se usa

1. Cada integrante copia `_plantilla.md` a su archivo (por ejemplo `integrante-1.md`) y llena **una sección por cada componente que programó**.
2. Cada archivo entra por su propio pull request, revisado por otra persona (queda como evidencia de participación).
3. Cada archivo termina con **«Revisado por»**. Solo se firma si esa persona **leyó la guía y practicó al menos una receta** en la parte ajena. Es lo que pide el issue #70: explicar y modificar en vivo una parte que no programaste.
4. Las guías son prácticas y cortas. No repiten el manual técnico: lo enlazan.
5. **Nunca** se escriben claves, contraseñas ni tokens.

## Archivos

| Archivo | Responsable | Componentes | Estado |
|---|---|---|---|
| `integrante-1.md` | Integrante 1 | Medicina, Soporte, reglas de asociación | ☐ |
| `integrante-2.md` | Integrante 2 | Marketing, Base de datos y `roles.sql`, clasificador de abandono | ☐ |
| `integrante-3.md` | Integrante 3 | Citas, limpieza de datos, pipeline | ☐ |
| `integrante-4-robotin.md` | Integrante 4 | Robotín, quiebres y pronóstico, red, Docker y CI | ☐ |

## Banco de preguntas del tutor

**Todos deben poder responder todas**, no solo su dueño. La columna indica dónde está la respuesta escrita.

| Pregunta | Dónde repasarla |
|---|---|
| ¿Qué recorrido sigue una pregunta por el agente y por MCP? | `integrante-4-robotin.md`, sección 2 |
| ¿Cómo sabe el agente qué tarjeta y qué herramienta usar? | `integrante-4-robotin.md`, secciones 2 y 5 |
| ¿Por qué RAG no entrena al modelo? ¿Qué se guarda y qué se consulta? | Guía de Soporte (integrante 1) |
| Explica los `GRANT` de un rol. ¿Qué ve y qué no ve cada usuario de la base? | Guía de Base de datos (integrante 2) |
| ¿Cómo valida Citas la identidad? ¿Qué impide ver o cancelar citas ajenas? | Guía de Citas (integrante 3) y `integrante-4-robotin.md`, sección 3 |
| ¿Cómo se eligió el k de la segmentación? | Guía de Marketing (integrante 2) |
| Explica un quiebre de los datos nuevos: causa, periodo y efecto | Guía de quiebres (integrante 4) |
| ¿Cómo se eligió el umbral del modelo de abandono? | Guía del clasificador (integrante 2) |
| Explica una regla de asociación: soporte, confianza y lift | Guía de reglas (integrante 1) |
| ¿Cómo se evaluó el agente y qué metas se cumplieron? | `integrante-4-robotin.md`, sección 4 |

## Cambios en vivo: ejemplos de lo que podrían pedir

- Agregar una tool nueva a un servidor (en el lenguaje de ese servidor).
- Cambiar quién puede usar una tool: `roles.yaml`, el servidor o un `GRANT`.
- Cambiar el modelo o la vigencia del token.
- Agregar una variable al modelo de regresión o de abandono, o cambiar un parámetro (el k, el umbral, el soporte mínimo).
- Hacer que una tool pida confirmación.

## Práctica de cambios en vivo

Cada vez que alguien practique una receta en la parte de otra persona, se anota aquí. Es evidencia de que la preparación fue real y, además, muestra qué partes nadie ha probado todavía.

| Fecha | Quién practicó | Parte de quién | Cambio | ¿Salió? | Tiempo |
|---|---|---|---|---|---|
|  |  |  |  |  |  |

## Ensayo de defensa (1 a 2 horas, todos conectados)

1. **Preparación:** cada quien deja corriendo su parte, con el repositorio actualizado y los servidores en línea.
2. **Ronda de preguntas (cada persona, 2 minutos por pregunta):** otra persona le saca al azar una pregunta del banco de arriba sobre **una parte que no programó**. Se responde sin mirar la guía; después se compara con ella.
3. **Ronda de cambios en vivo (cada persona, 10 minutos):** le toca un cambio del apartado anterior en la parte de otro. Puede abrir la receta de esa guía. Si algo falla, se anota por qué.
4. **Cierre:** se llena la tabla de práctica y se corrigen las guías donde una receta no funcionó o estaba incompleta. Una receta que falla en el ensayo es un hallazgo útil: mejor aquí que frente al tutor.

## Reglas de estilo

- Frases cortas, comandos que se puedan copiar y pegar, rutas reales de archivos.
- Cada receta incluye **cómo comprobar que funcionó**.
- Si algo cambia en el código, se actualiza la receta en el mismo pull request.
