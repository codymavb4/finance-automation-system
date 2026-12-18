"""Tabla de activos de Patrimonio, pensada para que entre en un celular de 390 px sin deslizar.

5 columnas cortas: Activo, Cant., Precio, Valor y Rend. El costo por activo y el
rendimiento en pesos no van en la tabla (el total está en "Capital Invertido" y el
rendimiento en pesos es Valor − Costo); la fuente o la nota de cada activo va
debajo, solo cuando hay algo que aclarar.
"""
from typing import Iterable, List, Tuple

import pandas as pd

from src.logic.formato import cantidad, pesos, porcentaje

COLUMNAS = ["Activo", "Cant.", "Precio", "Valor", "Rend."]


def tabla_activos(valuaciones: Iterable) -> Tuple[pd.DataFrame, List[str]]:
    """(tabla ya formateada, notas "Activo: nota" de los que no tienen cotización)."""
    filas, notas = [], []
    for v in valuaciones:
        t = v.tenencia
        filas.append({
            "Activo": t.nombre,
            "Cant.": "—" if t.incompleta else cantidad(t.cantidad),
            "Precio": "—" if v.precio is None else pesos(v.precio),
            "Valor": pesos(v.valor),
            "Rend.": porcentaje(v.rendimiento_pct, 1),
        })
        if v.al_costo and v.nota:
            notas.append(f"{t.nombre}: {v.nota}")
    return pd.DataFrame(filas, columns=COLUMNAS), notas
