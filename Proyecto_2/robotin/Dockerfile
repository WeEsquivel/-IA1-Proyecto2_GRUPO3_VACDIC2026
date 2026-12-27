# Imagen de Robotín (Streamlit + agente + cliente MCP).
# Construir desde esta carpeta:   docker build -t robotin:local .
# En el día a día se usa el docker-compose de despliegue/computadora-4/.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# /srv/robotin es la raíz del programa; la carpeta hermana /srv/evaluacion (preguntas y reportes) se monta como volumen.
WORKDIR /srv/robotin

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY config ./config
COPY simulados ./simulados

# Sin privilegios de administrador. logs/ es donde Robotín escribe la bitácora.
RUN useradd --create-home --uid 1000 robotin \
    && mkdir -p /srv/robotin/logs /srv/evaluacion \
    && chown -R robotin:robotin /srv/robotin/logs /srv/evaluacion
USER robotin

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"

CMD ["streamlit", "run", "app/main.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
