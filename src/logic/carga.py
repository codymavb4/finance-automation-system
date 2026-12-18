"""
Carga en el momento (Fase 3, Paso 4): lo que el usuario escribe en la app web se
procesa al instante y se guarda en la capa de datos, sin pasar por la hoja de Google.

Usa el MISMO TransactionProcessor que el bot nocturno: cada línea del texto es
un movimiento (o una meta, si empieza con "META"), con la hora de carga real.
Si la IA no puede procesar todo, no se guarda nada (igual que el bot).
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from src.data.base import Cliente, Meta, RepositorioDatos, meta_desde_lista


@dataclass
class ResultadoCarga:
    movimientos: int = 0
    meta: Optional[Meta] = None
    metas_sin_monto: List[str] = field(default_factory=list)


def lineas_a_filas(texto: str, ahora: datetime) -> List[List[str]]:
    """Una fila de borrador por línea no vacía: [texto, hora de carga]."""
    marca = ahora.strftime("%Y-%m-%d %H:%M:%S")
    return [[linea.strip(), marca] for linea in (texto or "").splitlines() if linea.strip()]


def cargar_texto(repo: RepositorioDatos, cliente: Cliente, texto: str, processor,
                 ahora: Optional[datetime] = None) -> ResultadoCarga:
    """Procesa el texto con la IA y guarda movimientos y meta con origen 'app'."""
    filas = lineas_a_filas(texto, ahora or processor._now())
    if not filas:
        raise ValueError("No hay nada para cargar.")

    movimientos, metas = processor.process_batch(filas)
    resultado = ResultadoCarga(metas_sin_monto=list(getattr(processor, "metas_pendientes", [])))

    if movimientos:
        repo.guardar_movimientos(cliente, movimientos, origen="app")
        resultado.movimientos = len(movimientos)

    meta = meta_desde_lista(metas[-1]) if metas else None  # si hay varias, gana la última (como el bot)
    if meta:
        repo.guardar_meta(cliente, meta)
        resultado.meta = meta
    return resultado
