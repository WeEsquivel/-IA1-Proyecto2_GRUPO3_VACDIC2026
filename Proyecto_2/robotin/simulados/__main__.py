"""Levanta las cinco tarjetas simuladas en los puertos del contrato (8001 a 8005).

    python -m simulados

Usa el mismo JWT_SECRETO que Robotín (del .env). Detener con Ctrl + C.
Por defecto escucha solo en esta computadora (127.0.0.1). En Docker se usa SIMULADOS_HOST=0.0.0.0 para que otro
contenedor (Robotín) las alcance.
Para que Robotín las use: SERVERS_YAML=config/servers.local.yaml streamlit run app/main.py
"""
import os
import time

from dotenv import load_dotenv

from simulados.lanzador import PUERTOS_CONTRATO, ServidoresSimulados

load_dotenv()
secreto = os.getenv("JWT_SECRETO", "")
if len(secreto) < 32:
    raise SystemExit("Define JWT_SECRETO (32 caracteres o más) en tu .env, igual que para Robotín.")

host = os.getenv("SIMULADOS_HOST") or "127.0.0.1"
with ServidoresSimulados(secreto, puertos=dict(PUERTOS_CONTRATO), host=host) as s:
    print(f"Servidores simulados en línea, escuchando en {host} (Ctrl + C para detenerlos):", flush=True)
    for tarjeta, url in s.urls.items():
        print(f"  {tarjeta:12} {url}", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nDeteniendo...")
