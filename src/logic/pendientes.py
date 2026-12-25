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

Parte 4b, reintentos:
- La app reintenta a los 5 min, 30 min y 2 h (ESPERAS_APP_MIN), como mucho 3 por apertura.
- El bot prueba todas una vez por noche; a las 3 noches (NOCHES_PARA_FALLIDA) pasa a 'fallida'.
- Motivo de contenido (ContenidoInvalido: falta el monto, no hay movimientos): 'fallida' enseguida.
- Falla del modelo (RespuestaInvalida: formato inválido) o IA caída: se reintenta normalmente.
- Como mucho MAX_ABIERTAS cargas abiertas por usuario; las procesadas y descartadas se borran
  a los DIAS_LIMPIEZA días.
"""
import contextlib
import io
import re
from dataclasses import dataclass
from typing import Callable, List, Optional

from src.data.base import CargaPendiente, PendienteYaTomada, RepositorioDatos, meta_desde_lista

TAPADO = "[texto de la carga]"
ESPERAS_APP_MIN = (5, 30, 120)   # espera antes del 1.º, 2.º y 3.º intento desde la app
MAX_POR_APERTURA = 3             # pendientes que la app procesa al abrirse (una vez por sesión)
NOCHES_PARA_FALLIDA = 3
MAX_ABIERTAS = 20                # pendientes + en proceso + fallidas por usuario
DIAS_LIMPIEZA = 30
MENSAJE_LIMITE = (f"La IA no está disponible y ya tenés {MAX_ABIERTAS} cargas sin procesar, así que esta no se "
                  "guardó. Descartá alguna de la lista o probá de nuevo más tarde.")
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


def mensaje_fallida(p: CargaPendiente) -> str:
    """Por qué no se pudo procesar, para el recuadro (el motivo es de vocabulario fijo)."""
    if p.motivo in ("falta el monto", "no se encontró ningún movimiento"):
        return f"No se pudo procesar: {p.motivo}. Descartala y cargala de nuevo corregida."
    return f"No se pudo procesar después de {NOCHES_PARA_FALLIDA} noches ({p.motivo or 'sin motivo'})."


def espera_app(p: CargaPendiente) -> int:
    """Minutos hasta el próximo intento desde la app, después del intento que se está haciendo."""
    hechos = p.intentos - p.noches + 1
    return ESPERAS_APP_MIN[min(hechos, len(ESPERAS_APP_MIN) - 1)]


def pendiente_igual(texto: str, pendientes: List[CargaPendiente]) -> Optional[CargaPendiente]:
    """Una carga abierta (pendiente, en proceso o fallida) con el mismo texto: hay que preguntar si es otra."""
    clave = normalizar(texto)
    for p in pendientes:
        if p.estado in ("pendiente", "procesando", "fallida") and normalizar(p.texto) == clave:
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
    from src.logic.processor import ErrorProcesamiento, RespuestaInvalida
    texto = str(error)
    if isinstance(error, RespuestaInvalida):
        return "respuesta inválida de la IA"
    if "con clave configurada" in texto:
        return "sin claves de IA configuradas"
    if "Sin cotización" in texto:
        return "sin cotización del día"
    if "no devolvió resultados" in texto:
        return "la IA no devolvió resultados"
    if "Falta el monto" in texto:
        return "falta el monto"
    if "ningún movimiento" in texto:
        return "no se encontró ningún movimiento"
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
    fallidas: int = 0    # pasaron a 'fallida' (contenido, o la 3.ª noche)
    errores: int = 0     # error inesperado (base, código): el job tiene que avisar
    cortado: bool = False  # se dejó de procesar porque la IA o la cotización no están


def procesar_pendientes(repo: RepositorioDatos, processor, limite: int, usuario_id: Optional[int] = None,
                        modo: str = "bot", ids: Optional[List[int]] = None,
                        modo_diccionario: Optional[str] = None,
                        log: Callable[[str], None] = print) -> ResumenPendientes:
    """Toma de a una (las más viejas primero) hasta `limite`.
    modo 'bot': todas, una vez por noche (cuenta la noche). modo 'app': solo las de su turno.
    Si la IA o la cotización no están, devuelve esa y corta: las demás fallarían igual y cada intento
    puede tardar minutos (y no les cuenta la noche: no es culpa de la carga)."""
    from src.logic.processor import ContenidoInvalido, ErrorProcesamiento, RespuestaInvalida, ServicioNoDisponible
    noche = modo == "bot"
    res = ResumenPendientes()
    vistas: set = set()

    def devolver(p: CargaPendiente, motivo: str) -> None:
        espera = ESPERAS_APP_MIN[0] if noche else espera_app(p)
        estado = repo.devolver_pendiente(p, motivo, espera, noche=noche, noches_para_fallida=NOCHES_PARA_FALLIDA)
        if estado == "fallida":
            res.fallidas += 1
            log(f"[WARN] Carga pendiente #{p.id}: pasó a fallida después de {NOCHES_PARA_FALLIDA} noches ({motivo}).")
        else:
            res.siguen += 1
            log(f"[WARN] Carga pendiente #{p.id}: sigue pendiente ({motivo}).")

    while res.procesadas + res.siguen + res.fallidas + res.errores < limite:
        tomadas = repo.tomar_pendientes(1, usuario_id, modo=modo, excluir=sorted(vistas), ids=ids)
        if not tomadas:
            break
        p = tomadas[0]
        vistas.add(p.id)
        salida = io.StringIO()
        try:
            with contextlib.redirect_stdout(salida):
                n = procesar_pendiente(repo, p, processor, modo_diccionario)
        except PendienteYaTomada:
            log(f"[INFO] Carga pendiente #{p.id}: la tomó otro proceso, no se guarda nada.")
        except ContenidoInvalido as e:          # reintentar no lo arregla
            motivo = motivo_seguro(e)
            repo.marcar_fallida(p, motivo)
            res.fallidas += 1
            log(f"[WARN] Carga pendiente #{p.id}: pasó a fallida ({motivo}).")
        except RespuestaInvalida as e:          # falla del modelo con esta carga: se reintenta, sin cortar
            devolver(p, motivo_seguro(e))
        except ServicioNoDisponible as e:       # la IA o la cotización no están: se corta
            devolver(p, motivo_seguro(e))
            res.cortado = True
            log("[WARN] Cargas pendientes: se corta hasta el próximo intento (la IA o la cotización no están).")
            break
        except ErrorProcesamiento as e:         # por las dudas: como falla del modelo
            devolver(p, motivo_seguro(e))
        except Exception as e:
            res.errores += 1
            log(f"[ERROR] Carga pendiente #{p.id}: {type(e).__name__}.")
            try:
                repo.devolver_pendiente(p, type(e).__name__, ESPERAS_APP_MIN[0])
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
