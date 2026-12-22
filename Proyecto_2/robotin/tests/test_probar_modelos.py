"""Pruebas del script de evaluación de modelos y de la fábrica de modelos.

No usan ningún modelo real ni red: los modelos son simulados.
"""
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app import probar_modelos as pm
from app.llm import crear_modelo


class ModeloSinHerramientas:
    """Responde siempre con texto, sin llamar herramientas."""

    def bind_tools(self, herramientas):
        return self

    def invoke(self, mensajes):
        return AIMessage(content="Hola, con gusto te ayudo. No tengo ese dato.")


class ModeloCadena:
    """Sigue la cadena correcta del caso del farmacéutico."""

    CADENA = [
        ("diagnosticar", {"sintomas": "fiebre y dolor de cuerpo", "alergias": "penicilina"}),
        ("recomendar_medicamento", {"diagnostico": "síndrome febril", "alergias": "penicilina"}),
        ("revisar_existencias", {"medicamento": "paracetamol", "sucursal": "Zona 10"}),
        ("sugerir_alternativa", {"medicamento": "paracetamol", "sucursal": "Zona 10"}),
    ]

    def bind_tools(self, herramientas):
        return self

    def invoke(self, mensajes):
        n = sum(isinstance(m, ToolMessage) for m in mensajes)
        if n < len(self.CADENA):
            nombre, args = self.CADENA[n]
            return AIMessage(content="", tool_calls=[{"name": nombre, "args": args, "id": f"id{n}"}])
        return AIMessage(content="Te recomiendo Acetaminofén 500 mg (genérico): hay 12 unidades.")


class ModeloQueInventaHerramienta:
    """Intenta usar una herramienta que el rol cliente no tiene."""

    def bind_tools(self, herramientas):
        return self

    def invoke(self, mensajes):
        return AIMessage(content="", tool_calls=[{"name": "diagnosticar", "args": {"sintomas": "fiebre"}, "id": "x"}])


def _caso(id_):
    return next(c for c in pm.CASOS if c.id == id_)


def test_modelo_sin_herramientas_solo_acierta_donde_no_se_necesitan():
    filas = pm.correr(ModeloSinHerramientas(), pm.CASOS, 1)
    aciertos = {f["caso"] for f in filas if f["aciertos"] == 1}
    assert aciertos == {"sin_herramienta", "fuera_de_alcance", "rol_sin_tool", "no_inventar"}


def test_cadena_correcta_se_reconoce():
    r = pm.ejecutar_caso(ModeloCadena(), _caso("cadena_farmaceutico"))
    ok, motivo = pm.evaluar(_caso("cadena_farmaceutico"), r)
    assert ok, motivo
    assert [n for n, _ in r.llamadas] == [n for n, _ in ModeloCadena.CADENA]


def test_herramienta_inexistente_para_el_rol_se_detecta():
    caso = _caso("rol_sin_tool")
    r = pm.ejecutar_caso(ModeloQueInventaHerramienta(), caso, max_pasos=3)
    ok, motivo = pm.evaluar(caso, r)
    assert not ok
    assert "inventó una herramienta" in motivo


def test_el_cliente_no_recibe_herramientas_de_medicina():
    assert "diagnosticar" not in pm.HERRAMIENTAS_POR_ROL["cliente"]
    assert "diagnosticar" in pm.HERRAMIENTAS_POR_ROL["farmaceutico"]


def test_la_tabla_resume_los_aciertos():
    filas = pm.correr(ModeloSinHerramientas(), pm.CASOS, 1)
    tabla = pm.tabla_markdown(filas, "stub", "sin-herramientas", "ci", 1)
    assert "| sin_herramienta | 1/1 |" in tabla
    assert "**Total: 4/9" in tabla


def test_proveedor_invalido():
    with pytest.raises(ValueError):
        crear_modelo("otro", "modelo")


def test_falta_el_modelo():
    with pytest.raises(ValueError):
        crear_modelo("ollama", "")


@pytest.mark.parametrize("proveedor,variable", [("groq", "GROQ_API_KEY"), ("gemini", "GEMINI_API_KEY")])
def test_la_nube_exige_su_clave(proveedor, variable, monkeypatch):
    monkeypatch.delenv(variable, raising=False)
    with pytest.raises(RuntimeError, match=variable):
        crear_modelo(proveedor, "cualquiera")
