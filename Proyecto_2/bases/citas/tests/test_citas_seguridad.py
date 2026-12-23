"""Issue #8: traslapes, seguridad por filas y usuario robotin_citas."""
import psycopg
import pytest
from psycopg import errors

from citas_ayudas import crear_cita, hora


# --- Usuario robotin_citas -----------------------------------------------------------------

def test_robotin_citas_no_es_superusuario(conn):
    fila = conn.execute(
        "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    assert conn.execute("SELECT current_user").fetchone()[0] == "robotin_citas"
    assert fila == (False, False, False, False)


def test_robotin_citas_no_es_dueno_de_la_tabla(conn):
    dueno = conn.execute("SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid = 'agenda.cita'::regclass").fetchone()[0]
    assert dueno != "robotin_citas"


def test_rls_activa_y_forzada(conn):
    assert conn.execute(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = 'agenda.cita'::regclass"
    ).fetchone() == (True, True)


def test_set_local_no_se_filtra_a_la_siguiente_transaccion(dsn):
    with psycopg.connect(**dsn) as c:
        c.execute("SELECT set_config('app.rol', 'gerente', true)")
        assert c.execute("SELECT current_setting('app.rol', true)").fetchone()[0] == "gerente"
        c.commit()
        # nueva transacción: el contexto desapareció
        assert c.execute("SELECT nullif(current_setting('app.rol', true), '')").fetchone()[0] is None


def test_no_puede_borrar_ni_alterar_la_tabla(ctx, conn):
    ctx.como("farmaceutico", sucursal=1)
    cid = crear_cita(conn, 15, 1, hora(), por="farmaceutico")
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("DELETE FROM agenda.cita WHERE cita_id = %s", (cid,))
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("ALTER TABLE agenda.cita DISABLE ROW LEVEL SECURITY")


# --- Traslapes -------------------------------------------------------------------------------

def test_dos_citas_traslapadas_en_la_misma_sucursal_fallan(ctx, conn):
    ctx.como("cliente", cliente=15)
    crear_cita(conn, 15, 1, hora(h=10, m=0), minutos=20)
    ctx.como("cliente", cliente=27)
    with pytest.raises(errors.ExclusionViolation):
        with conn.transaction():
            crear_cita(conn, 27, 1, hora(h=10, m=10), minutos=20)  # empieza a mitad de la primera


def test_misma_hora_en_otra_sucursal_si_se_permite(ctx, conn):
    ctx.como("cliente", cliente=15)
    crear_cita(conn, 15, 1, hora(h=10), minutos=20)
    ctx.como("cliente", cliente=27)
    crear_cita(conn, 27, 2, hora(h=10), minutos=20)


def test_citas_consecutivas_no_se_traslapan(ctx, conn):
    ctx.como("cliente", cliente=15)
    crear_cita(conn, 15, 1, hora(h=10, m=0), minutos=20)
    ctx.como("cliente", cliente=27)
    crear_cita(conn, 27, 1, hora(h=10, m=20), minutos=20)  # empieza justo cuando termina la otra


def test_cita_cancelada_libera_el_espacio(ctx, conn):
    ctx.como("cliente", cliente=15)
    cid = crear_cita(conn, 15, 1, hora(h=10), minutos=20)
    assert conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (cid,)).rowcount == 1
    ctx.como("cliente", cliente=27)
    crear_cita(conn, 27, 1, hora(h=10), minutos=20)


# --- Cliente --------------------------------------------------------------------------------

def _dos_clientes_con_cita(ctx, conn):
    ctx.como("cliente", cliente=15)
    c15 = crear_cita(conn, 15, 1, hora(h=9), minutos=20)
    ctx.como("cliente", cliente=27)
    c27 = crear_cita(conn, 27, 2, hora(h=11), minutos=20)
    return c15, c27


def test_cliente_no_ve_citas_ajenas(ctx, conn):
    c15, c27 = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    assert [f[0] for f in conn.execute("SELECT cita_id FROM agenda.cita").fetchall()] == [c15]
    ctx.como("cliente", cliente=27)
    assert [f[0] for f in conn.execute("SELECT cita_id FROM agenda.cita").fetchall()] == [c27]
    assert conn.execute("SELECT count(*) FROM agenda.cita WHERE cita_id = %s", (c15,)).fetchone()[0] == 0


def test_cliente_no_puede_cancelar_cita_ajena(ctx, conn):
    c15, c27 = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    assert conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (c27,)).rowcount == 0
    ctx.como("farmaceutico", sucursal=2)
    assert conn.execute("SELECT estado FROM agenda.cita WHERE cita_id = %s", (c27,)).fetchone()[0] == "activa"


def test_cliente_cancela_la_suya(ctx, conn):
    c15, _ = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    assert conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (c15,)).rowcount == 1
    assert conn.execute("SELECT estado FROM agenda.cita WHERE cita_id = %s", (c15,)).fetchone()[0] == "cancelada"


def test_cliente_no_puede_agendar_a_nombre_de_otro(ctx, conn):
    ctx.como("cliente", cliente=15)
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            crear_cita(conn, 27, 1, hora())


def test_cliente_no_puede_reasignar_su_cita_a_otro(ctx, conn):
    c15, _ = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    with pytest.raises(errors.InsufficientPrivilege):  # sin permiso de UPDATE sobre cliente_id
        with conn.transaction():
            conn.execute("UPDATE agenda.cita SET cliente_id = 27 WHERE cita_id = %s", (c15,))


def test_cita_cancelada_no_se_reactiva(ctx, conn):
    c15, _ = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (c15,))
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("UPDATE agenda.cita SET estado = 'activa' WHERE cita_id = %s", (c15,))


def test_cliente_no_marca_asistencia(ctx, conn):
    c15, _ = _dos_clientes_con_cita(ctx, conn)
    ctx.como("cliente", cliente=15)
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("UPDATE agenda.cita SET asistio = true WHERE cita_id = %s", (c15,))


# --- Farmacéutico ---------------------------------------------------------------------------

def test_farmaceutico_solo_ve_su_sucursal(ctx, conn):
    c15, c27 = _dos_clientes_con_cita(ctx, conn)   # c15 en sucursal 1, c27 en sucursal 2
    ctx.como("farmaceutico", sucursal=1)
    assert [f[0] for f in conn.execute("SELECT cita_id FROM agenda.cita").fetchall()] == [c15]
    ctx.como("farmaceutico", sucursal=2)
    assert [f[0] for f in conn.execute("SELECT cita_id FROM agenda.cita").fetchall()] == [c27]


def test_farmaceutico_cancela_y_marca_asistencia_en_su_sucursal_no_en_otra(ctx, conn):
    c15, c27 = _dos_clientes_con_cita(ctx, conn)
    ctx.como("farmaceutico", sucursal=1)
    assert conn.execute("UPDATE agenda.cita SET asistio = true WHERE cita_id = %s", (c15,)).rowcount == 1
    assert conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (c27,)).rowcount == 0


def test_farmaceutico_no_agenda_en_otra_sucursal(ctx, conn):
    ctx.como("farmaceutico", sucursal=1)
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            crear_cita(conn, 15, 2, hora(), por="farmaceutico")


# --- Gerente --------------------------------------------------------------------------------

def test_gerente_ve_todas_pero_no_modifica(ctx, conn):
    c15, c27 = _dos_clientes_con_cita(ctx, conn)
    ctx.como("gerente")
    assert {f[0] for f in conn.execute("SELECT cita_id FROM agenda.cita").fetchall()} == {c15, c27}
    assert conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (c15,)).rowcount == 0
    with pytest.raises(errors.InsufficientPrivilege):
        with conn.transaction():
            crear_cita(conn, 15, 1, hora(h=14), por="farmaceutico")


# --- Sin contexto o contexto inválido ---------------------------------------------------------

@pytest.mark.parametrize("rol", [None, "", "admin", "CLIENTE", "superusuario"])
def test_sin_contexto_valido_no_se_ve_nada(ctx, conn, rol):
    _dos_clientes_con_cita(ctx, conn)
    if rol is None:
        conn.execute("SELECT set_config('app.rol', '', true)")
    else:
        ctx.como(rol, cliente=15, sucursal=1)
    assert conn.execute("SELECT count(*) FROM agenda.cita").fetchone()[0] == 0
