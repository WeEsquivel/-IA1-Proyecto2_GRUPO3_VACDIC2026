"""Levanta los cinco servidores simulados en un solo proceso (hilo con su propio bucle de eventos)."""
import asyncio
import socket
import threading
import time

import uvicorn

from simulados.catalogo import TARJETAS
from simulados.servidor import ServidorSimulado

PUERTOS_CONTRATO = {"medicina": 8001, "soporte": 8002, "marketing": 8003, "base_datos": 8004, "citas": 8005}


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ServidoresSimulados:
    """Uso: with ServidoresSimulados(secreto) as s: s.urls -> {tarjeta: 'http://127.0.0.1:PUERTO/mcp'}"""

    def __init__(self, secreto: str, puertos: dict | None = None, host: str = "127.0.0.1", tarjetas=None):
        claves = list(tarjetas or TARJETAS)
        self.host = host
        self._sonda = "127.0.0.1" if host in ("0.0.0.0", "") else host      # a dónde preguntar si ya arrancó
        self.puertos = puertos or {c: puerto_libre() for c in claves}
        self._servidores = {
            c: uvicorn.Server(uvicorn.Config(
                ServidorSimulado(TARJETAS[c], secreto, host, self.puertos[c]).aplicacion(),
                host=host, port=self.puertos[c], log_level="warning"))
            for c in claves
        }
        self._hilo: threading.Thread | None = None

    @property
    def urls(self) -> dict:
        return {c: f"http://{self.host}:{p}/mcp" for c, p in self.puertos.items()}

    def _ejecutar(self):
        async def principal():
            await asyncio.gather(*(s.serve() for s in self._servidores.values()))
        asyncio.run(principal())

    def iniciar(self, espera_s: float = 15.0):
        self._hilo = threading.Thread(target=self._ejecutar, daemon=True)
        self._hilo.start()
        limite = time.time() + espera_s
        pendientes = dict(self.puertos)
        while pendientes and time.time() < limite:
            for c, p in list(pendientes.items()):
                try:
                    with socket.create_connection((self._sonda, p), timeout=0.2):
                        del pendientes[c]
                except OSError:
                    pass
            time.sleep(0.05)
        if pendientes:
            raise RuntimeError(f"Los servidores simulados no arrancaron: {sorted(pendientes)}")
        return self

    def detener(self):
        for s in self._servidores.values():
            s.should_exit = True
        if self._hilo:
            self._hilo.join(timeout=10)

    def detener_uno(self, clave: str):
        """Apaga una sola tarjeta (para probar el estado 'caído')."""
        self._servidores[clave].should_exit = True

    def __enter__(self):
        return self.iniciar()

    def __exit__(self, *exc):
        self.detener()
