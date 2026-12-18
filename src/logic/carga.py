"""
Carga en el momento (Fase 3, Paso 4): lo que el usuario escribe en la app web se
procesa al instante y se guarda en la capa de datos, sin pasar por la hoja de Google.

Usa el MISMO TransactionProcessor que el bot nocturno: cada línea del texto es
un movimiento (o una meta, si empieza con "META"), con la hora de carga real.
Si la IA no puede procesar todo, no se guarda nada (igual que el bot).
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional

from src.data.base import COLUMNAS_FILA, Cliente, Meta, RepositorioDatos, meta_desde_lista
from src.logic.formato import escapar_markdown, pesos

MAX_LINEAS_AVISO = 3  # en el celular, más de 3 líneas tapan el dashboard


@dataclass
class ResultadoCarga:
    movimientos: int = 0
    meta: Optional[Meta] = None
    metas_sin_monto: List[str] = field(default_factory=list)
    filas: List[List[Any]] = field(default_factory=list)  # lo guardado, en el orden de COLUMNAS_FILA


def lineas_a_filas(texto: str, ahora: datetime) -> List[List[str]]:
    """Una fila de borrador por línea no vacía: [texto, hora de carga]."""
    marca = ahora.strftime("%Y-%m-%d %H:%M:%S")
    return [[linea.strip(), marca] for linea in (texto or "").splitlines() if linea.strip()]


def cargar_texto(repo: RepositorioDatos, cliente: Cliente, texto: str, processor,
                 ahora: Optional[datetime] = None, modo_diccionario: Optional[str] = None) -> ResultadoCarga:
    """Procesa el texto con la IA (y el diccionario de jerga) y guarda movimientos y meta con origen 'app'."""
    from src.logic.jerga import crear_diccionario
    filas = lineas_a_filas(texto, ahora or processor._now())
    if not filas:
        raise ValueError("No hay nada para cargar.")

    diccionario = crear_diccionario(repo, cliente, processor, modo_diccionario)
    if diccionario is not None:
        movimientos, metas = processor.process_batch(filas, diccionario=diccionario)
    else:
        movimientos, metas = processor.process_batch(filas)
    resultado = ResultadoCarga(metas_sin_monto=list(getattr(processor, "metas_pendientes", [])))

    if movimientos:
        repo.guardar_movimientos(cliente, movimientos, origen="app")
        resultado.movimientos = len(movimientos)
        resultado.filas = [list(f) for f in movimientos]

    meta = meta_desde_lista(metas[-1]) if metas else None  # si hay varias, gana la última (como el bot)
    if meta:
        repo.guardar_meta(cliente, meta)
        resultado.meta = meta
    if diccionario is not None:
        diccionario.confirmar()  # aprende recién con todo guardado
    return resultado


def linea_movimiento(fila: List[Any]) -> str:
    """"Super Coto · Supermercado · −$ 15.000", con el activo si lo hay ("Dolar Blue: 100")."""
    m = dict(zip(COLUMNAS_FILA, list(fila) + [""] * len(COLUMNAS_FILA)))
    partes = [str(m["Descripción"]).strip() or "Sin descripción", str(m["Categoría"]).strip() or "Varios",
              pesos(m["Monto"])]
    activo = " ".join(str(x).strip() for x in (m["Tipo_Activo"], m["Simbolo"]) if str(x).strip())
    if activo:
        cantidad = str(m["Cantidad_Activo"]).strip()
        partes.append(f"{activo}: {cantidad}" if cantidad else activo)
    return " · ".join(partes)


def mensaje_carga(res: ResultadoCarga) -> str:
    """Aviso de la app después de guardar: lo que entendió la IA, listo para st.success (markdown)."""
    lineas = [linea_movimiento(f) for f in res.filas[:MAX_LINEAS_AVISO]]
    if len(res.filas) > MAX_LINEAS_AVISO:
        lineas.append(f"y {len(res.filas) - MAX_LINEAS_AVISO} más")
    if res.meta:
        fecha = f" para el {res.meta.fecha}" if res.meta.fecha else ""
        lineas.append(f"🎯 Meta: {res.meta.nombre} · {pesos(res.meta.monto)}{fecha}")
    if not lineas:
        return ""
    titulo = "✅ Guardado:" if len(lineas) > 1 else "✅ Guardado"
    if len(lineas) == 1:
        return escapar_markdown(f"{titulo} · {lineas[0]}")
    return escapar_markdown(titulo + "  \n" + "  \n".join(f"• {l}" for l in lineas))
