"""
Feriados de Argentina, para saber qué días hubo rueda (compra de CEDEARs sin monto).

Fuente: ArgentinaDatos (la misma de las cotizaciones históricas), /v1/feriados/{año}.
Cuenta como día sin rueda todo lo que trae: feriados inamovibles, trasladables y los puentes
turísticos no laborables. Cada año se pide una vez por proceso; si falla, se vuelve a probar
recién a los 10 minutos y mientras tanto se avisa con SinFeriados (quien lo usa no inventa la fecha).
"""
import time
from datetime import date
from typing import Callable, Dict, Set, Tuple

import requests

URL = "https://api.argentinadatos.com/v1/feriados/{anio}"
ESPERA = 4            # segundos: la carga espera esto como mucho
REINTENTO = 600       # segundos sin volver a pedir un año que falló


class SinFeriados(Exception):
    """No se sabe qué días son feriado ese año."""


def pedir_feriados(anio: int) -> Set[date]:
    r = requests.get(URL.format(anio=anio), timeout=ESPERA)
    r.raise_for_status()
    dias = {date.fromisoformat(f["fecha"]) for f in r.json() if f.get("fecha")}
    if not dias:                       # un año sin ningún feriado es un error de la fuente
        raise SinFeriados(f"sin datos de {anio}")
    return dias


class Feriados:
    def __init__(self, pedir: Callable[[int], Set[date]] = pedir_feriados, reloj: Callable[[], float] = time.monotonic):
        self._pedir, self._reloj = pedir, reloj
        self._anios: Dict[int, Set[date]] = {}
        self._fallas: Dict[int, float] = {}

    def __call__(self, anio: int) -> Set[date]:
        if anio in self._anios:
            return self._anios[anio]
        if anio in self._fallas and self._reloj() - self._fallas[anio] < REINTENTO:
            raise SinFeriados(f"{anio}: la fuente falló hace poco")
        try:
            dias = set(self._pedir(anio))
        except Exception as e:
            self._fallas[anio] = self._reloj()
            print(f"[WARN] No se pudieron leer los feriados de {anio} ({type(e).__name__})")
            raise SinFeriados(str(anio)) from e
        self._anios[anio] = dias
        self._fallas.pop(anio, None)
        return dias


_compartidos = Feriados()


def feriados_de_argentina() -> Feriados:
    """Una sola lista por proceso (app o API)."""
    return _compartidos
