"""
Cargas pendientes (IA que se repara sola, parte 4).

Cuando al cargar no responde ningún modelo de IA o no hay cotización, el texto queda en la
tabla cargas_pendientes con su hora original (src/logic/carga.py). Acá se procesan después:
el bot nocturno las toma de a una, de la más vieja a la más nueva, venga de donde venga la carga.

- Se procesan con la hora original: misma fecha y cotización de ese día.
- Movimientos, meta y estado 'procesada' se guardan en UNA transacción (completar_pendiente).
- Dos procesos nunca toman la misma (tomar_pendientes).
- El log nunca muestra el texto de la carga ni montos: solo id, cantidades y el motivo
  armado con un vocabulario fijo (motivo_seguro). Lo que imprime el processor mientras tanto
  también pasa por un filtro que tapa el texto.
"""
import contextlib
import io
import re
from dataclasses import dataclass
from typing import Callable, List, Optional

from src.data.base import CargaPendiente, PendienteYaTomada, RepositorioDatos, meta_desde_lista

TAPADO = "[texto de la carga]"
_TZ = "America/Argentina/Buenos_Aires"
_PROVEEDORES = r"(?:gemini|groq|cerebras|openrouter)"


def normalizar(texto: str) -> str:
    """Para comparar cargas: minúsculas, sin espacios de más ni líneas vacías."""
    lineas = (" ".join(l.split()).lower() for l in (texto or "").splitlines())
    return "\n".join(l for l in lineas if l)


def hora_corta(momento) -> str:
    """"24/12 21:10", en hora argentina."""
    import pytz
    return momento.astimezone(pytz.timezone(_TZ)).strftime("%d/%m %H:%M")


def mensaje_pendiente(cargado_en) -> str:
    """Aviso amarillo cuando la carga quedó pendiente (markdown)."""
    return ("⏳ La IA no está disponible en este momento. **Guardamos tu carga** y la procesamos sola apenas "
            f"vuelva, con la fecha y hora en que la cargaste ({hora_corta(cargado_en)}). "
            "No hace falta que la cargues de nuevo.")


def mensaje_procesada(p: CargaPendiente) -> str:
    """Aviso verde, una sola vez, cuando el bot (u otro proceso) ya la procesó."""
    n = p.movimientos or 0
    detalle = f"{n} movimiento{'s' if n != 1 else ''} guardado{'s' if n != 1 else ''}" if n else "sin movimientos nuevos"
    return f"✅ Se procesó tu carga pendiente del {hora_corta(p.cargado_en)}: {detalle}."


def pendiente_igual(texto: str, pendientes: List[CargaPendiente]) -> Optional[CargaPendiente]:
    """Una pendiente (o en proceso) del usuario con el mismo texto: hay que preguntarle si es otra."""
    clave = normalizar(texto)
    for p in pendientes:
        if p.estado in ("pendiente", "procesando") and normalizar(p.texto) == clave:
            return p
    return None


def _causa(segmento: str) -> str:
    m = re.search(r"HTTP (\d{3})", segmento) or re.search(r"\b(\d{3}) [A-Z_]{4,}", segmento)
    if m:
        return f"HTTP {m.group(1)}"
    if re.search(r"tiempo agotado|sin tiempo|timed? ?out|DEADLINE", segmento, re.IGNORECASE):
        return "demora"
    if "vacía" in segmento:
        return "respuesta vacía"
    if "cortada" in segmento:
        return "respuesta cortada"
    if "formato" in segmento or "JSON" in segmento:
        return "respuesta con otro formato"
    return "error"


def motivo_seguro(error: BaseException) -> str:
    """Por qué no se procesó, con palabras fijas y nombres de modelos: nunca el texto ni montos
    (un proveedor podría devolver parte del pedido en su mensaje de error)."""
    from src.logic.processor import ErrorProcesamiento
    texto = str(error)
    if "con clave configurada" in texto:
        return "sin claves de IA configuradas"
    if "Sin cotización" in texto:
        return "sin cotización del día"
    if "no devolvió resultados" in texto:
        return "la IA no devolvió resultados"
    if "Falta el monto" in texto:
        return "falta el monto"
    causas = {}
    for etiqueta, segmento in re.findall(rf"\b({_PROVEEDORES}/[\w.:/-]+)(?: \(intento \d\))?: ([^|]*)", texto):
        causas[etiqueta] = _causa(segmento)       # si hubo dos intentos, queda el último
    if causas:
        return "ningún modelo respondió: " + "; ".join(f"{e} {c}" for e, c in causas.items())
    if isinstance(error, ErrorProcesamiento):
        return "la IA no entendió la carga"
    return type(error).__name__


def _tapar(linea: str, texto: str) -> str:
    partes = sorted({p.strip() for p in [texto, *texto.splitlines()] if len(p.strip()) >= 3}, key=len, reverse=True)
    for p in partes:
        linea = linea.replace(p, TAPADO)
    return linea


def procesar_pendiente(repo: RepositorioDatos, pendiente: CargaPendiente, processor,
                       modo_diccionario: Optional[str] = None) -> int:
    """Procesa UNA pendiente ya tomada, con su hora original. Devuelve cuántos movimientos guardó."""
    from src.logic.carga import interpretar_texto
    if pendiente.cliente is None:
        raise ValueError(f"La carga pendiente #{pendiente.id} no trae su cliente.")
    ahora = pendiente.cargado_en.astimezone(processor.tz)
    movimientos, metas, diccionario = interpretar_texto(repo, pendiente.cliente, pendiente.texto, processor,
                                                        ahora, modo_diccionario)
    meta = meta_desde_lista(metas[-1]) if metas else None   # si hay varias, gana la última (como la app)
    repo.completar_pendiente(pendiente, movimientos, meta)
    if diccionario is not None:
        diccionario.confirmar()
    return len(movimientos)


@dataclass
class ResumenPendientes:
    procesadas: int = 0
    siguen: int = 0      # se devolvieron a 'pendiente' para otro intento
    errores: int = 0     # error inesperado (base, código): el job tiene que avisar
    cortado: bool = False  # se dejó de procesar porque la IA o la cotización no están


def procesar_pendientes(repo: RepositorioDatos, processor, limite: int, usuario_id: Optional[int] = None,
                        modo_diccionario: Optional[str] = None, reintentar_en_min: int = 60,
                        log: Callable[[str], None] = print) -> ResumenPendientes:
    """Toma de a una (las más viejas primero) hasta `limite`. Si la IA o la cotización no están,
    devuelve esa y corta: las demás fallarían igual y cada intento puede tardar minutos."""
    from src.logic.processor import ErrorProcesamiento, ServicioNoDisponible
    res = ResumenPendientes()
    vistas = set()
    while res.procesadas + res.siguen + res.errores < limite:
        tomadas = repo.tomar_pendientes(1, usuario_id)
        if not tomadas:
            break
        p = tomadas[0]
        if p.id in vistas:   # no debería pasar (reintentar_en_min la deja para más tarde): por las dudas
            repo.devolver_pendiente(p, "ya se intentó en esta corrida", max(1, reintentar_en_min))
            break
        vistas.add(p.id)
        salida = io.StringIO()
        try:
            with contextlib.redirect_stdout(salida):
                n = procesar_pendiente(repo, p, processor, modo_diccionario)
        except PendienteYaTomada:
            log(f"[INFO] Carga pendiente #{p.id}: la tomó otro proceso, no se guarda nada.")
        except ServicioNoDisponible as e:
            motivo = motivo_seguro(e)
            repo.devolver_pendiente(p, motivo, reintentar_en_min)
            res.siguen += 1
            res.cortado = True
            log(f"[WARN] Carga pendiente #{p.id}: sigue pendiente ({motivo}). Se corta hasta el próximo intento.")
            break
        except ErrorProcesamiento as e:
            motivo = motivo_seguro(e)
            repo.devolver_pendiente(p, motivo, reintentar_en_min)
            res.siguen += 1
            log(f"[WARN] Carga pendiente #{p.id}: sigue pendiente ({motivo}).")
        except Exception as e:
            res.errores += 1
            log(f"[ERROR] Carga pendiente #{p.id}: {type(e).__name__}.")
            try:
                repo.devolver_pendiente(p, type(e).__name__, reintentar_en_min)
            except Exception:
                pass   # si no se puede devolver, a los 15 minutos se considera trabada y se vuelve a tomar
        else:
            res.procesadas += 1
            log(f"[OK] Carga pendiente #{p.id}: {n} movimiento(s) guardado(s).")
        finally:
            for linea in salida.getvalue().splitlines():
                if linea.strip():
                    log("      " + _tapar(linea, p.texto))
    return res
