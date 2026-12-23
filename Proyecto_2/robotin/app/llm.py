"""Fábrica del modelo de lenguaje de Robotín.

El proveedor y el modelo se eligen por variables de entorno, sin tocar código:

    LLM_PROVEEDOR = ollama | groq | gemini
    LLM_MODELO    = nombre del modelo en ese proveedor (ej. llama3.1:latest en Ollama)

Variables de cada proveedor (ver .env.example en la raíz del repositorio):
    ollama  -> OLLAMA_BASE_URL (opcional, por defecto http://localhost:11434)
    groq    -> GROQ_API_KEY
    gemini  -> GEMINI_API_KEY

Las claves van en .env (que NO se sube al repositorio), nunca en el código.
"""
import os

PROVEEDORES = ("ollama", "groq", "gemini")


def _exigir(variable: str, proveedor: str) -> None:
    if not os.getenv(variable):
        raise RuntimeError(
            f"Falta la variable de entorno {variable} para usar '{proveedor}'. "
            "Defínela en tu archivo .env (no se sube al repositorio)."
        )


def _falta_paquete(paquete: str):
    raise RuntimeError(f"Falta instalar el paquete: pip install {paquete}")


def crear_modelo(proveedor: str | None = None, modelo: str | None = None,
                 temperatura: float = 0.0):
    """Devuelve un modelo de chat de LangChain listo para usar con bind_tools()."""
    proveedor = (proveedor or os.getenv("LLM_PROVEEDOR", "")).strip().lower()
    modelo = (modelo or os.getenv("LLM_MODELO", "")).strip()

    if proveedor not in PROVEEDORES:
        raise ValueError(
            f"LLM_PROVEEDOR inválido: '{proveedor}'. Opciones: {', '.join(PROVEEDORES)}."
        )
    if not modelo:
        raise ValueError("Falta LLM_MODELO (nombre del modelo del proveedor elegido).")

    if proveedor == "ollama":
        try:
            from langchain_ollama import ChatOllama
        except ImportError:
            _falta_paquete("langchain-ollama")
        return ChatOllama(
            model=modelo,
            temperature=temperatura,
            base_url=os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434",
        )

    if proveedor == "groq":
        _exigir("GROQ_API_KEY", proveedor)
        try:
            from langchain_groq import ChatGroq
        except ImportError:
            _falta_paquete("langchain-groq")
        return ChatGroq(model=modelo, temperature=temperatura)

    _exigir("GEMINI_API_KEY", proveedor)
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        _falta_paquete("langchain-google-genai")
    return ChatGoogleGenerativeAI(
        model=modelo, temperature=temperatura, google_api_key=os.getenv("GEMINI_API_KEY")
    )
