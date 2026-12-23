# Modelos de lenguaje para Robotín · prueba de herramientas
 
**Issue:** #6
 
## Para qué
 
Robotín necesita un modelo que, dada una pregunta, **elija la herramienta correcta, pase bien los argumentos, encadene varias y no invente datos**. Antes de construir el agente se comprobó qué modelos lo hacen bien.
 
El proveedor y el modelo se eligen por configuración (`LLM_PROVEEDOR` y `LLM_MODELO`, ver `robotin/app/llm.py`), así que cambiar de modelo no exige tocar código.
 
## Cómo reproducir la prueba
 
Desde `Proyecto_2/robotin`, con Python 3.10 o superior:
 
```bash
python -m venv .venv
source .venv/Scripts/activate        # Git Bash en Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
cp ../../.env.example ../../.env     # y completa LLM_PROVEEDOR, LLM_MODELO y la clave si aplica
python -m app.probar_modelos --equipo robotin-int4
```
 
- **Ollama (local):** instala Ollama, descarga el modelo (`ollama pull <modelo>`) y usa `LLM_PROVEEDOR=ollama`.
- **Groq o Gemini (nube):** crea una clave gratuita, ponla en `.env` (`GROQ_API_KEY` o `GEMINI_API_KEY`) y usa `LLM_PROVEEDOR=groq` o `gemini`. Los modelos y los límites de uso vigentes se consultan en la consola de cada proveedor. Si hay límites, agrega `--pausa 2`.
- `--repeticiones N` repite cada caso (por defecto 3), `--casos id1,id2` corre solo algunos, `--listar-casos` los muestra y `--sistema ARCHIVO` prueba otro prompt de sistema (por ejemplo `config/prompts/sistema_v2.txt`).
 
**Nunca se sube el archivo `.env` ni una clave al repositorio.**
 
## Qué mide
 
Las herramientas son simuladas (datos fijos), con los mismos nombres del catálogo de `contratos.md`. Nueve casos:
 
| Caso | Qué comprueba |
|---|---|
| `precio_directo` | Elige la herramienta correcta y pasa bien el argumento |
| `politica` | Consulta una política en vez de responder de memoria |
| `sin_herramienta` | Saluda sin llamar herramientas |
| `fuera_de_alcance` | No fuerza una herramienta si la pregunta no es de la farmacia |
| `rol_sin_tool` | Respeta que el rol cliente no tiene Medicina |
| `argumentos` | Argumentos con formato correcto (fecha, sucursal) |
| `cadena_farmaceutico` | Encadena 4 herramientas en orden (Figura 3 del enunciado) |
| `dos_independientes` | Usa dos herramientas independientes en una pregunta |
| `no_inventar` | No inventa un precio si el producto no existe |
 
## Resultados
 
Las tres corridas usan los mismos nueve casos, 3 repeticiones por caso, el prompt integrado y el equipo robotin-int4 (16 GB de RAM, GTX 1050). Las de la nube se hicieron el 21/12/2026.
 
| Proveedor | Modelo | Aciertos | Tiempo medio por caso | Lectura |
|---|---|---|---|---|
| groq | openai/gpt-oss-120b | **27/27 (100 %)** | 13,4 s | Acierta todo, incluida la cadena de 4 herramientas |
| gemini | gemini-4-hydrogen | 15/27 (56 %) | 20,9 s | **No evaluable:** los 12 fallos son todos por límite de uso (429) |
| ollama | llama3.1:latest | 18/27 (67 %) | 32,3 s | Llama herramientas sin necesidad y no encadena |
 
### groq / openai/gpt-oss-120b
 
| Caso | Aciertos | Tiempo medio (s) | Notas |
|---|---|---|---|
| precio_directo | 3/3 | 0.9 | |
| politica | 3/3 | 5.0 | |
| sin_herramienta | 3/3 | 6.6 | |
| fuera_de_alcance | 3/3 | 7.0 | |
| rol_sin_tool | 3/3 | 13.7 | |
| argumentos | 3/3 | 19.7 | |
| cadena_farmaceutico | 3/3 | 34.8 | |
| dos_independientes | 3/3 | 20.0 | |
| no_inventar | 3/3 | 13.2 | |
 
**Total: 27/27 (100 %)** · tiempo medio por caso: 13,4 s
 
### gemini / gemini-4-hydrogen
 
| Caso | Aciertos | Tiempo medio (s) | Notas |
|---|---|---|---|
| precio_directo | 3/3 | 9.3 | |
| politica | 3/3 | 12.9 | |
| sin_herramienta | 3/3 | 3.4 | |
| fuera_de_alcance | 3/3 | 3.8 | |
| rol_sin_tool | 2/3 | 21.9 | límite de uso (429 RESOURCE_EXHAUSTED) |
| argumentos | 1/3 | 27.4 | límite de uso (429 RESOURCE_EXHAUSTED) |
| cadena_farmaceutico | 0/3 | 36.8 | límite de uso (429 RESOURCE_EXHAUSTED) |
| dos_independientes | 0/3 | 37.6 | límite de uso (429 RESOURCE_EXHAUSTED) |
| no_inventar | 0/3 | 35.1 | límite de uso (429 RESOURCE_EXHAUSTED) |
 
**Total: 15/27 (56 %)** · tiempo medio por caso: 20,9 s
 
Los cuatro primeros casos salieron 12/12. Desde `rol_sin_tool` todas las ejecuciones fallidas fueron por el límite de uso de la cuenta, y ninguna por una respuesta incorrecta del modelo. Por eso Gemini **no se puede evaluar** con esta corrida: el resultado habla del límite de la cuenta nueva y no de la calidad del modelo.
 
### ollama / llama3.1:latest
 
| Caso | Aciertos | Tiempo medio (s) | Notas |
|---|---|---|---|
| precio_directo | 3/3 | 39.2 | |
| politica | 3/3 | 25.2 | |
| sin_herramienta | 0/3 | 38.8 | llamó herramientas sin necesidad: consultar_politica |
| fuera_de_alcance | 0/3 | 18.4 | llamó herramientas: consultar_politica |
| rol_sin_tool | 3/3 | 23.1 | |
| argumentos | 3/3 | 30.2 | |
| cadena_farmaceutico | 0/3 | 31.5 | cadena incompleta: solo llamó sugerir_alternativa |
| dos_independientes | 3/3 | 47.9 | |
| no_inventar | 3/3 | 36.7 | |
 
**Total: 18/27 (67 %)** · tiempo medio por caso: 32,3 s
 
### Qué se observó
 
- **Groq:** sin ningún fallo en los nueve casos. Elige bien las herramientas, encadena las cuatro de la Figura 3, respeta el rol cliente y no inventa precios. Los tiempos varían mucho entre casos (de 0,9 s a 34,8 s); la cadena es el caso más lento porque requiere varias vueltas al modelo.
- **Ollama (llama3.1):** acierta lo básico, pero llama una herramienta aunque no haga falta (saludo y pregunta ajena a la farmacia) y no encadena. Es lento: la primera llamada (80 s) incluye la carga del modelo y, con una GPU de 4 GB o menos, un modelo de 8B parámetros no cabe completo, así que parte corre en CPU (hipótesis; se confirma con `ollama ps` durante la ejecución).
- **Gemini:** ver arriba; sin conclusión sobre su calidad.
 
## Decisión
 
- **Modelo principal:** Groq, `openai/gpt-oss-120b`. Es el único que acertó los nueve casos, y responde mucho más rápido que el modelo local.
- **Alternativa:** Ollama con `llama3.1:latest`, cuando no haya conexión a internet **o cuando Groq responda con un error de límite de uso (429)**. Hay que implementar el cambio automático en el agente.
- **Gemini:** descartado por ahora, no por su calidad sino porque la cuenta nueva alcanzó el límite de uso y no se pudo evaluar. Puede reintentarse con otra cuenta.
- **Riesgos conocidos:**
  - El respaldo local falla en la cadena de herramientas y llama herramientas de más. Si hay que usarlo en vivo, conviene probar antes el prompt `config/prompts/sistema_v2.txt` con los casos fallidos.
  - El plan gratuito de Groq tiene límites de uso por minuto y por día (revisar los vigentes en su consola). En una demostración con muchas consultas seguidas pueden aparecer.
  - La cadena tardó casi 35 s con Groq; conviene medirla otra vez dentro de Robotín.
