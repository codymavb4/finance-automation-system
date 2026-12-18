"""Tabla de activos de Patrimonio, pensada para que entre en un celular de 390 px sin deslizar.

5 columnas cortas: Activo, Cant., Precio, Valor y Rend. El costo por activo y el
rendimiento en pesos no van en la tabla (el total está en "Capital Invertido" y el
rendimiento en pesos es Valor − Costo); la fuente o la nota de cada activo va
debajo, solo cuando hay algo que aclarar.
"""
from typing import Iterable, List, Tuple

import pandas as pd

from src.logic.formato import cantidad, pesos, pesos_corto, porcentaje

COLUMNAS = ["Activo", "Cant.", "Precio", "Valor", "Rend."]


def tabla_activos(valuaciones: Iterable) -> Tuple[pd.DataFrame, List[str]]:
    """(tabla ya formateada, notas "Activo: nota" de los que no tienen cotización)."""
    filas, notas = [], []
    for v in valuaciones:
        t = v.tenencia
        filas.append({
            "Activo": t.nombre,
            "Cant.": "—" if t.incompleta else cantidad(t.cantidad),
            "Precio": "—" if v.precio is None else pesos_corto(v.precio),  # BTC: "$ 78,6 M"
            "Valor": pesos(v.valor),
            "Rend.": porcentaje(v.rendimiento_pct, 1),
        })
        if v.al_costo and v.nota:
            notas.append(f"{t.nombre}: {v.nota}")
        elif v.fuente.startswith("Último precio conocido"):
            notas.append(f"{t.nombre}: {v.fuente} (las fuentes no respondieron)")
    return pd.DataFrame(filas, columns=COLUMNAS), notas


CON_DEMORA = {"data912", "BYMA"}


def linea_fuentes(resultado) -> str:
    """"Precios: data912 (con demora) 15:30 · CriptoYa 15:32", con la hora más reciente de cada fuente.
    Vacío si no hay precios por símbolo."""
    from src.logic.patrimonio import hora_argentina
    ultimas = {}
    for cot in getattr(resultado, "cotizaciones", {}).values():
        if not cot.guardada and (cot.fuente not in ultimas or cot.hora > ultimas[cot.fuente]):
            ultimas[cot.fuente] = cot.hora
    if not ultimas:
        return ""
    partes = [f"{f}{' (con demora)' if f in CON_DEMORA else ''} {hora_argentina(h)[-5:]}" for f, h in sorted(ultimas.items())]
    return "Precios: " + " · ".join(partes)
