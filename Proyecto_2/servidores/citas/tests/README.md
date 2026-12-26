# Pruebas de Citas

**Responsable:** Integrante 3

pytest con un calendario simulado; nunca credenciales reales en el CI.

```
cd Proyecto_2/servidores/citas
pip install -r requirements.txt
ROBOTIN_CITAS_PASSWORD=... CITAS_DB_PUERTO=5433 python -m pytest
```

Las pruebas que usan la base necesitan `ROBOTIN_CITAS_PASSWORD` y la base `citas` creada con los scripts de
`Proyecto_2/bases/citas/` (incluido `citas.sql`); sin esa variable se omiten y quedan las de autenticación.

| Archivo | Cubre |
|---|---|
| `test_autenticacion.py` | Token, Origin y la identidad que sale del token. |
| `test_base.py` | `SET LOCAL` de rol, cliente y sucursal en cada transacción. |
| `test_listas.py` | Lo que lista cada rol y el rechazo de herramientas fuera del rol. |
| `test_disponibilidad.py` | `listar_servicios` y `consultar_disponibilidad`. |
| `test_agendar.py` | `agendar_cita`, reversa si Google falla y reservas simultáneas. |
| `test_citas_propias.py` | `mis_citas`, `cancelar_cita`, `agenda_sucursal` y `registrar_asistencia`. |
| `test_recursos_y_prompts.py` | Catálogo completo, resources y prompts por rol. |
| `test_rechazos.py` | Tokens inválidos y citas ajenas sobre el servidor completo. |
