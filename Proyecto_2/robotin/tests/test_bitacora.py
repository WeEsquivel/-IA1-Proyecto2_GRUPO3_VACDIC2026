import json

from app import bitacora


def test_registra_una_entrada_con_fecha_usuario_rol_tool_y_error():
    bitacora.registrar("tool", "consultar_precio → 12.5", usuario="cliente15", rol="cliente",
                       tool="consultar_precio", tarjeta="soporte", error=False, ms=84.6)
    (e,) = bitacora.leer()
    assert e["usuario"] == "cliente15" and e["rol"] == "cliente" and e["tool"] == "consultar_precio"
    assert e["tarjeta"] == "soporte" and e["error"] is False and e["ms"] == 85
    assert "T" in e["fecha"] and ("+" in e["fecha"] or "-" in e["fecha"][10:])      # fecha y hora con zona horaria


def test_cada_linea_es_json_valido():
    bitacora.registrar("mensaje", "hola", usuario="a")
    bitacora.registrar("error", "falló", usuario="a", error=True)
    lineas = bitacora.ruta().read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 2 and all(isinstance(json.loads(x), dict) for x in lineas)


def test_nunca_guarda_un_token():
    jwt_falso = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJnZXJlbnRlIn0.firma_de_prueba"
    bitacora.registrar("error", f"Falló la llamada con Bearer {jwt_falso}", usuario="gerente")
    contenido = bitacora.ruta().read_text(encoding="utf-8")
    assert "eyJ" not in contenido and "[token]" in contenido


def test_recorta_textos_largos():
    bitacora.registrar("mensaje", "x" * 5000, usuario="a")
    assert len(bitacora.leer()[0]["detalle"]) <= 501


def test_leer_filtra_por_usuario_y_devuelve_lo_mas_reciente_primero():
    for i in range(3):
        bitacora.registrar("mensaje", f"a{i}", usuario="ana")
    bitacora.registrar("mensaje", "b0", usuario="beto")
    assert [e["detalle"] for e in bitacora.leer(usuario="ana")] == ["a2", "a1", "a0"]
    assert [e["detalle"] for e in bitacora.leer()][0] == "b0"
    assert len(bitacora.leer(ultimos=2)) == 2


def test_si_no_hay_archivo_devuelve_lista_vacia():
    assert bitacora.leer() == []


def test_si_no_se_puede_escribir_no_rompe_la_app(monkeypatch, tmp_path, capsys):
    archivo = tmp_path / "es_un_archivo"
    archivo.write_text("x")
    monkeypatch.setenv("BITACORA_RUTA", str(archivo / "bitacora.jsonl"))      # el "directorio" es un archivo
    bitacora.registrar("mensaje", "no debe lanzar")
    assert "no se pudo escribir" in capsys.readouterr().err


def test_las_lineas_corruptas_se_ignoran():
    bitacora.registrar("mensaje", "ok", usuario="a")
    with open(bitacora.ruta(), "a", encoding="utf-8") as f:
        f.write("{esto no es json\n")
    assert [e["detalle"] for e in bitacora.leer()] == ["ok"]
