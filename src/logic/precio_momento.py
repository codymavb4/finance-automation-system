"""
Compra (o venta) sin monto: "compré 0.01 BTC", "compré 5 cedears de Apple".

El monto sale de unidades × precio del momento, solo si ese precio es confiable (pilar 3):
  - La carga tiene que ser de hace 30 minutos o menos. Una carga más vieja (el bot nocturno, una
    pendiente que se procesa horas después) no se calcula: el precio de ese momento ya no se sabe.
  - Cripto, y CEDEARs con la rueda abierta: precio de los últimos 30 minutos.
  - CEDEARs con la rueda cerrada (fuera de días hábiles de 11 a 17): el precio de cierre de la
    última rueda, y se dice en la confirmación ("cierre del miércoles 24/12").
  - Si no hay ni eso, no se calcula: queda como "falta el monto".
Días de rueda: lunes a viernes que no son feriado ni puente (src/services/feriados.py). Las fuentes
de CEDEARs (data912, BYMA) no traen la fecha de cada precio, solo el último operado: la fecha del
cierre sale de los feriados. Si no se pueden leer, el CEDEAR sin monto no se calcula (sin saber si
hubo rueda, la fecha del precio podría ser falsa).

Los dólares no pasan por acá: "compré 100 dólares blue" ya trae la cantidad y usa la cotización del día.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Callable, Iterable, Optional, Set

import pytz

TZ = pytz.timezone("America/Argentina/Buenos_Aires")
FRESCO = timedelta(minutes=30)
APERTURA, CIERRE = time(11, 0), time(17, 0)
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


@dataclass(frozen=True)
class PrecioMomento:
    precio: float          # pesos por unidad
    fuente: str            # para guardar y mostrar: "CriptoYa, 14:03" · "data912, cierre del viernes 26/12"
    cotizado_en: datetime  # hora del precio en la fuente


Feriados = Callable[[int], Iterable[date]]   # año -> feriados (puede lanzar SinFeriados)


def _sin_feriados(_anio: int) -> Set[date]:
    return set()


def hay_rueda(dia: date, feriados: Feriados = _sin_feriados) -> bool:
    return dia.weekday() < 5 and dia not in set(feriados(dia.year))


def rueda_abierta(ahora: datetime, feriados: Feriados = _sin_feriados) -> bool:
    a = ahora.astimezone(TZ)
    return APERTURA <= a.time() < CIERRE and hay_rueda(a.date(), feriados)


def ultima_rueda(ahora: datetime, feriados: Feriados = _sin_feriados) -> date:
    """El último día de rueda que ya empezó (terminada o en curso)."""
    a = ahora.astimezone(TZ)
    dia = a.date()
    if a.time() < APERTURA:
        dia -= timedelta(days=1)
    while not hay_rueda(dia, feriados):
        dia -= timedelta(days=1)
    return dia


def _nombre_dia(dia: date, ahora: datetime) -> str:
    hoy = ahora.astimezone(TZ).date()
    if dia == hoy:
        return "de hoy"
    return f"del {DIAS[dia.weekday()]} {dia:%d/%m}"


def precio_para_compra(servicio, clase: str, simbolo: str, hora_carga: Optional[datetime],
                       ahora: datetime, feriados: Feriados = _sin_feriados) -> Optional[PrecioMomento]:
    """servicio: ServicioPrecios (precios(claves) -> ResultadoPrecios). None = no se puede calcular."""
    if hora_carga is None or not simbolo:
        return None
    if hora_carga.tzinfo is None:
        hora_carga = TZ.localize(hora_carga)
    if ahora - hora_carga > FRESCO:
        return None
    if clase == "CEDEAR":
        try:
            abierta, rueda = rueda_abierta(ahora, feriados), ultima_rueda(ahora, feriados)
        except Exception as e:   # sin feriados no se sabe qué día fue la rueda: falta el monto
            print(f"[WARN] Sin feriados para la compra sin monto ({type(e).__name__})")
            return None
    try:
        cot = servicio.precios([(clase, simbolo)]).de(clase, simbolo)
    except Exception as e:   # sin precio no se inventa: falta el monto
        print(f"[WARN] Sin precio para la compra sin monto ({type(e).__name__})")
        return None
    if cot is None or not cot.precio or cot.precio <= 0:
        return None
    hora = cot.hora.astimezone(TZ)
    if clase != "CEDEAR" or abierta:
        if ahora - cot.hora <= FRESCO:
            return PrecioMomento(cot.precio, f"{cot.fuente}, {hora:%H:%M}", cot.hora)
        return None
    if hora >= TZ.localize(datetime.combine(rueda, APERTURA)):
        return PrecioMomento(cot.precio, f"{cot.fuente}, cierre {_nombre_dia(rueda, ahora)}", cot.hora)
    return None


def crear(servicio, reloj: Optional[Callable[[], datetime]] = None, feriados: Optional[Feriados] = None):
    """La función que usa el procesador: (clase, símbolo, hora de carga) -> PrecioMomento o None.
    feriados: por defecto, los de Argentina (ArgentinaDatos)."""
    if feriados is None:
        from src.services.feriados import feriados_de_argentina
        feriados = feriados_de_argentina()

    def calcular(clase: str, simbolo: str, hora_carga: Optional[datetime]) -> Optional[PrecioMomento]:
        ahora = reloj() if reloj else datetime.now(TZ)
        return precio_para_compra(servicio, clase, simbolo, hora_carga, ahora, feriados)
    return calcular
