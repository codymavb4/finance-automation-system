"""
Compra (o venta) sin monto: "compré 0.01 BTC", "compré 5 cedears de Apple".

El monto sale de unidades × precio del momento, solo si ese precio es confiable (pilar 3):
  - La carga tiene que ser de hace 30 minutos o menos. Una carga más vieja (el bot nocturno, una
    pendiente que se procesa horas después) no se calcula: el precio de ese momento ya no se sabe.
  - Cripto, y CEDEARs con la rueda abierta: precio de los últimos 30 minutos.
  - CEDEARs con la rueda cerrada (fuera de lunes a viernes de 11 a 17): el precio de cierre de la
    última rueda, y se dice en la confirmación ("precio de cierre del viernes").
  - Si no hay ni eso, no se calcula: queda como "falta el monto".
Los feriados no se detectan: un feriado de semana cuenta como rueda abierta y pide precio fresco.

Los dólares no pasan por acá: "compré 100 dólares blue" ya trae la cantidad y usa la cotización del día.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Callable, Optional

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


def rueda_abierta(ahora: datetime) -> bool:
    a = ahora.astimezone(TZ)
    return a.weekday() < 5 and APERTURA <= a.time() < CIERRE


def ultima_rueda(ahora: datetime) -> date:
    """El último día hábil cuya rueda ya terminó (o está en curso)."""
    a = ahora.astimezone(TZ)
    dia = a.date()
    if a.weekday() >= 5 or a.time() < APERTURA:
        dia -= timedelta(days=1)
    while dia.weekday() >= 5:
        dia -= timedelta(days=1)
    return dia


def _nombre_dia(dia: date, ahora: datetime) -> str:
    hoy = ahora.astimezone(TZ).date()
    if dia == hoy:
        return "de hoy"
    return f"del {DIAS[dia.weekday()]} {dia:%d/%m}"


def precio_para_compra(servicio, clase: str, simbolo: str, hora_carga: Optional[datetime],
                       ahora: datetime) -> Optional[PrecioMomento]:
    """servicio: ServicioPrecios (precios(claves) -> ResultadoPrecios). None = no se puede calcular."""
    if hora_carga is None or not simbolo:
        return None
    if hora_carga.tzinfo is None:
        hora_carga = TZ.localize(hora_carga)
    if ahora - hora_carga > FRESCO:
        return None
    try:
        cot = servicio.precios([(clase, simbolo)]).de(clase, simbolo)
    except Exception as e:   # sin precio no se inventa: falta el monto
        print(f"[WARN] Sin precio para la compra sin monto ({type(e).__name__})")
        return None
    if cot is None or not cot.precio or cot.precio <= 0:
        return None
    hora = cot.hora.astimezone(TZ)
    if clase != "CEDEAR" or rueda_abierta(ahora):
        if ahora - cot.hora <= FRESCO:
            return PrecioMomento(cot.precio, f"{cot.fuente}, {hora:%H:%M}", cot.hora)
        return None
    rueda = ultima_rueda(ahora)
    if hora >= TZ.localize(datetime.combine(rueda, APERTURA)):
        return PrecioMomento(cot.precio, f"{cot.fuente}, cierre {_nombre_dia(rueda, ahora)}", cot.hora)
    return None


def crear(servicio, reloj: Optional[Callable[[], datetime]] = None):
    """La función que usa el procesador: (clase, símbolo, hora de carga) -> PrecioMomento o None."""
    def calcular(clase: str, simbolo: str, hora_carga: Optional[datetime]) -> Optional[PrecioMomento]:
        ahora = reloj() if reloj else datetime.now(TZ)
        return precio_para_compra(servicio, clase, simbolo, hora_carga, ahora)
    return calcular
