# Fase 2

Desde la raíz del repositorio:

    pip install -r fase2/requirements.txt
    python -m pytest fase2/pipeline/tests fase2/limpieza   # o, desde fase2/: python -m pytest pipeline/tests limpieza

Conexión (cualquiera de las dos; la contraseña nunca va en argumentos ni en archivos):

    export FARMACIA_DB_URL=postgresql+psycopg://USUARIO:CLAVE@HOST:5432/farmacia
    # o las variables de la limpieza: FARMACIA_DB_HOST, FARMACIA_DB_PUERTO, FARMACIA_DB_NOMBRE,
    # FARMACIA_DB_USUARIO y ROBOTIN_GERENTE_PASSWORD

Reporte de BI (limpia las tablas y luego analiza; `LIMPIAR`, `FECHA_CORTE` y `MODELO` son parámetros):

    jupyter nbconvert --to notebook --execute --inplace fase2/reportes/reporte_bi.ipynb

En PowerShell: `$env:FARMACIA_DB_URL = "..."`.

Corrida completa de la Fase 2 con un solo comando (pronóstico, abandono, reglas y reporte de BI; cambian solo la conexión y las fechas de corte):

    python -m corrida   # desde fase2/

Parámetros, salidas y ejemplos en [corrida/README.md](corrida/README.md).
