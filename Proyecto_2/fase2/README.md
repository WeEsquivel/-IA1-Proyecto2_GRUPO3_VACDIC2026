# Fase 2

Desde la raíz del repositorio:

    pip install -r fase2/requirements.txt
    python -m pytest fase2/pipeline/tests      # o, desde fase2/: python -m pytest pipeline/tests

Conexión (cualquiera de las dos; la contraseña nunca va en argumentos ni en archivos):

    export FARMACIA_DB_URL=postgresql+psycopg://USUARIO:CLAVE@HOST:5432/farmacia
    # o las variables de la limpieza: FARMACIA_DB_HOST, FARMACIA_DB_PUERTO, FARMACIA_DB_NOMBRE,
    # FARMACIA_DB_USUARIO y ROBOTIN_GERENTE_PASSWORD

Notebooks (cada uno se ejecuta con `jupyter nbconvert --to notebook --execute --inplace fase2/notebooks/<nombre>.ipynb`).
En PowerShell: `$env:FARMACIA_DB_URL = "..."`.
