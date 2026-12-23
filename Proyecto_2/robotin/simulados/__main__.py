"""Levanta las cinco tarjetas simuladas en localhost, en los puertos del contrato (8001 a 8005).

    python -m simulados

Usa el mismo JWT_SECRETO que Robotín (del .env). Detener con Ctrl + C.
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

with ServidoresSimulados(secreto, puertos=dict(PUERTOS_CONTRATO)) as s:
    print("Servidores simulados en línea (Ctrl + C para detenerlos):")
    for tarjeta, url in s.urls.items():
        print(f"  {tarjeta:12} {url}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nDeteniendo...")
