"""Recursos adjuntos a una pregunta."""

MAX_ADJUNTOS = 5
MAX_CARACTERES = 4000


def componer_con_adjuntos(pregunta: str, adjuntos: list[dict]) -> str:
    """Texto que ve el modelo: los recursos adjuntos como datos de referencia, y luego la pregunta.

    Cada adjunto es {"uri", "tarjeta", "contenido"}. Van entre etiquetas para que el modelo los trate como
    datos y no como instrucciones (el prompt del agente lo indica).
    """
    if not adjuntos:
        return pregunta
    bloques = []
    for a in adjuntos[:MAX_ADJUNTOS]:
        contenido = a["contenido"]
        if len(contenido) > MAX_CARACTERES:
            contenido = contenido[:MAX_CARACTERES] + "… [contenido recortado]"
        bloques.append(f'<recurso uri="{a["uri"]}" tarjeta="{a["tarjeta"]}">\n{contenido}\n</recurso>')
    return "<recursos_adjuntos>\n" + "\n".join(bloques) + "\n</recursos_adjuntos>\n\nPregunta del usuario: " + pregunta
