"""
Carga en el momento (Fase 3, Paso 4): lo que el usuario escribe en la app web se
procesa al instante y se guarda en la capa de datos, sin pasar por la hoja de Google.

Usa el MISMO TransactionProcessor que el bot nocturno: cada línea del texto es
un movimiento (o una meta, si empieza con "META"), con la hora de carga real.
Si la IA no puede procesar todo, no se guarda nada (igual que el bot).

Si no responde ningún modelo o no hay cotización (ServicioNoDisponible) y la base lo permite,
el texto queda como carga pendiente con su hora original y se procesa después
(src/logic/pendientes.py). Si la IA respondió pero no entendió, es un error: reintentar daría lo mismo.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional

from src.data.base import COLUMNAS_FILA, Cliente, Meta, RepositorioDatos, meta_desde_lista, numero_de_celda
from src.logic.formato import escapar_markdown, pesos

MAX_LINEAS_AVISO = 3  # en el celular, más de 3 líneas tapan el dashboard


@dataclass
class ResultadoCarga:
    movimientos: int = 0
    meta: Optional[Meta] = None
    metas_sin_monto: List[str] = field(default_factory=list)
    filas: List[List[Any]] = field(default_factory=list)  # lo guardado, en el orden de COLUMNAS_FILA
    pendiente_id: Optional[int] = None   # no se procesó: quedó como carga pendiente
    cargado_en: Optional[datetime] = None
    ids: List[int] = field(default_factory=list)   # ids de los movimientos guardados (solo con registrar_envio)


def lineas_a_filas(texto: str, ahora: datetime) -> List[List[str]]:
    """Una fila de borrador por línea no vacía: [texto, hora de carga]."""
    marca = ahora.strftime("%Y-%m-%d %H:%M:%S")
    return [[linea.strip(), marca] for linea in (texto or "").splitlines() if linea.strip()]


def interpretar_texto(repo: RepositorioDatos, cliente: Cliente, texto: str, processor, ahora: datetime,
                      modo_diccionario: Optional[str] = None):
    """Pasa el texto por el diccionario y la IA, SIN guardar. Devuelve (movimientos, metas, diccionario).
    Quien guarda llama diccionario.confirmar() después."""
    from src.logic.jerga import crear_diccionario
    filas = lineas_a_filas(texto, ahora)
    if not filas:
        raise ValueError("No hay nada para cargar.")
    diccionario = crear_diccionario(repo, cliente, processor, modo_diccionario)
    if diccionario is not None:
        movimientos, metas = processor.process_batch(filas, diccionario=diccionario)
    else:
        movimientos, metas = processor.process_batch(filas)
    return movimientos, metas, diccionario


def cargar_texto(repo: RepositorioDatos, cliente: Cliente, texto: str, processor,
                 ahora: Optional[datetime] = None, modo_diccionario: Optional[str] = None,
                 clave_envio: Optional[str] = None, origen: str = "app",
                 registrar_envio: bool = False) -> ResultadoCarga:
    """Procesa el texto con la IA (y el diccionario de jerga) y guarda movimientos y meta con ese origen.
    clave_envio: una por envío del formulario. Con ella, si la IA o la cotización no están, queda pendiente.
    registrar_envio (API): movimientos, meta y la clave se guardan juntos; la misma clave dos veces no
    guarda dos veces (CargaRepetida)."""
    from src.data.base import LimitePendientes
    from src.logic.pendientes import ESPERAS_APP_MIN, MAX_ABIERTAS, MENSAJE_LIMITE
    from src.logic.processor import ServicioNoDisponible
    ahora = ahora or processor._now()
    try:
        movimientos, metas, diccionario = interpretar_texto(repo, cliente, texto, processor, ahora, modo_diccionario)
    except ServicioNoDisponible as e:
        if not clave_envio or not repo.soporta_pendientes:
            raise
        try:
            pendiente_id = repo.crear_pendiente(cliente, texto, ahora, clave_envio, origen=origen,
                                                primer_intento_en_min=ESPERAS_APP_MIN[0], max_abiertas=MAX_ABIERTAS)
        except LimitePendientes as e2:
            raise LimitePendientes(MENSAJE_LIMITE) from e2
        except Exception as e2:
            raise RuntimeError(f"{e} Y no se pudo guardar la carga para más tarde ({type(e2).__name__}).") from e2
        return ResultadoCarga(pendiente_id=pendiente_id, cargado_en=ahora)
    resultado = ResultadoCarga(metas_sin_monto=list(getattr(processor, "metas_pendientes", [])))

    if registrar_envio and clave_envio:
        meta = meta_desde_lista(metas[-1]) if metas else None
        resultado.ids = repo.guardar_carga(cliente, movimientos, meta, clave_envio, texto, ahora, origen=origen)
        resultado.movimientos, resultado.filas, resultado.meta = len(movimientos), [list(f) for f in movimientos], meta
        if diccionario is not None:
            diccionario.confirmar()
        return resultado

    if movimientos:
        repo.guardar_movimientos(cliente, movimientos, origen=origen)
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
    linea = " · ".join(partes)
    if str(m.get("Precio_Fuente") or "").strip():
        quien = "cobraste" if (numero_de_celda(m["Monto"]) or 0) > 0 else "pagaste"
        linea += f" (monto calculado con el precio de {m['Precio_Fuente']}; si {quien} otro, editalo)"
    return linea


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
