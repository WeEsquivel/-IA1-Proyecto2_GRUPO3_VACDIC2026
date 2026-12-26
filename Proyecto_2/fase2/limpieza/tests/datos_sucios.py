"""Base pequeña de práctica con los errores del enunciado, escrita como lo traería un CSV (todo texto).

No es el dato real del tutor: solo sirve para probar que cada error se detecta y se trata.
"""
import pandas as pd


def _df(columnas, filas):
    return pd.DataFrame(filas, columns=columnas, dtype=str)


def base_sucia() -> dict:
    return {
        "laboratorio": _df(["laboratorio_id", "nombre", "tipo"], [
            ["1", "Bayer", "marca"], ["2", "BAYER S.A.", "marca"], ["3", "bayer ", "marca"],
            ["4", "Genfar", "generico"], ["5", "Pfizer", "marca"], ["5", "Pfizer", "marca"],
        ]),
        "producto": _df(["producto_id", "nombre", "laboratorio_id", "presentacion", "categoria", "precio_venta", "costo"], [
            ["1", "Aspirina", "1", "500 mg", "analgesico", "10.00", "6.00"],
            ["2", "Ibuprofeno", "2", "400 mg", "analgesico", "20.00", "12.00"],
            ["3", "Jarabe", "4", "120 ml", "tos", "N/A", "9.00"],
            ["4", "Vitamina C", "99", "1 g", "vitamina", "15.00", "8.00"],
        ]),
        "sucursal": _df(["sucursal_id", "nombre", "region", "fecha_apertura", "estado"], [
            ["1", "Central", "Metropolitana", "15/03/2020", "abierta"],
            ["2", "Norte", "metropolitana ", "2021-07-01", "abierta"],
        ]),
        "venta": _df(["venta_id", "fecha", "sucursal_id", "cliente_id", "total"], [
            ["1", "2026-03-01 10:15:05", "1", "", "10.00"],
            ["2", "01/03/2026 11:00", "1", "7", "20.00"],
            ["3", "1 de marzo de 2026 11:00:30", "1", "7", "20.00"],       # misma venta que la 2
            ["4", "31/02/2026", "1", "", "5.00"],                           # fecha imposible
            ["5", "2026-03-02 09:00:00", "2", "", "-4.00"],                 # total negativo
            ["6", "2026-03-02 09:00:00", "2", "", "N/A"],                   # total nulo
            ["7", "2026-03-03 09:00:00", "1", "", "10.00"],
            ["7", "2026-03-03 09:00:00", "1", "", "10.00"],                 # duplicado exacto
        ]),
        "detalle_venta": _df(["detalle_id", "venta_id", "producto_id", "cantidad", "precio_unitario", "descuento"], [
            ["1", "1", "1", "1", "10.00", "0"],
            ["2", "2", "2", "1", "20.00", "0"],
            ["3", "3", "2", "1", "20.00", "0"],
            ["4", "7", "1", "-2", "10.00", "0"],
            ["5", "7", "1", "1", "0", "0"],
            ["6", "7", "1", "1", "1000.00", "0"],
            ["7", "7", "1", "1", "10.00", "150"],
            ["8", "1", "1", "1", "10.00", "5"],
            ["9", "7", "1", "1", "10,00", ""],
            ["10", "999", "1", "1", "10.00", "0"],                          # venta que no existe
        ]),
    }
