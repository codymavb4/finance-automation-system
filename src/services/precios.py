"""
Precios de CEDEARs y cripto en pesos (Fase 3, Paso 7).

Fuentes gratuitas, sin clave:
  - CEDEARs: data912 (/live/arg_cedears) y, de respaldo, BYMA Open Data. Un pedido trae todos.
  - Cripto:  CriptoYa (/api/{SIMBOLO}/ARS/0.1, un pedido por moneda) y, de respaldo, CoinGecko
             (un pedido para todas; COINGECKO_API_KEY es opcional, plan Demo gratis).

Reglas:
  - Precio de COMPRA (lo que te dan si vendés), como los dólares. Si no hay punta compradora
    (mercado cerrado), el último operado, y la nota lo dice.
  - Carrera con prioridad: principal y respaldo se piden a la vez, CEDEARs y cripto en paralelo.
    Cada clase termina apenas tiene la respuesta de su fuente principal (o cuando ya respondieron
    todas); nada espera más de ESPERA segundos. Abrir Patrimonio tarda lo que la fuente más lenta.
  - Caché en memoria: CEDEARs 10 min, cripto 5 min.
  - Último precio conocido en la base (tabla `precios`, compartida): si las fuentes no responden,
    se usa con su hora, hasta 3 días. Más viejo, o símbolo que ninguna fuente conoce: sin
    cotización. Nunca se inventa un precio.

Sin Streamlit: lo usan la app y lo puede usar el bot o la API del Paso 5.
"""
import statistics
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import requests

CEDEAR, CRYPTO = "CEDEAR", "Crypto"
Clave = Tuple[str, str]  # (clase, símbolo)

ESPERA = 5.0                       # segundos, como máximo, para todas las fuentes juntas
CONEXION = 3.0
CACHE = {CEDEAR: 600.0, CRYPTO: 300.0}
MAX_EDAD_GUARDADO = timedelta(days=3)

URL_DATA912 = "https://data912.com/live/arg_cedears"
URL_BYMA = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/cedears"
URL_CRIPTOYA = "https://criptoya.com/api/{simbolo}/ARS/0.1"
URL_COINGECKO = "https://api.coingecko.com/api/v3/simple/price"

# Monedas que cubren CriptoYa y CoinGecko (símbolo -> id de CoinGecko). Otra moneda: sin cotización.
COINGECKO_IDS = {
    "BTC": "bitcoin", "ETH": "ethereum", "USDT": "tether", "USDC": "usd-coin", "DAI": "dai",
    "SOL": "solana", "BNB": "binancecoin", "ADA": "cardano", "XRP": "ripple", "DOGE": "dogecoin",
    "AVAX": "avalanche-2", "DOT": "polkadot", "LTC": "litecoin", "TRX": "tron", "POL": "polygon-ecosystem-token",
}


@dataclass(frozen=True)
class Cotizacion:
    clase: str
    simbolo: str
    precio: float          # pesos por unidad
    fuente: str            # data912, BYMA, CriptoYa, CoinGecko
    punta: str             # "compra", "último operado" o "promedio"
    hora: datetime         # cuándo se cotizó (UTC)
    guardada: bool = False  # True: último precio conocido, leído de la base (las fuentes no respondieron)


@dataclass
class ResultadoPrecios:
    cotizaciones: Dict[Clave, Cotizacion] = field(default_factory=dict)
    motivos: Dict[Clave, str] = field(default_factory=dict)   # por qué no hay cotización

    def de(self, clase: str, simbolo: str) -> Optional[Cotizacion]:
        return self.cotizaciones.get((clase, simbolo))


# ---------- Fuentes: cada una devuelve {símbolo: Cotizacion} ----------
def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _numero(valor: Any) -> float:
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return 0.0
    return n if n > 0 else 0.0


def _get(url: str, **kw) -> Any:
    r = requests.get(url, timeout=(CONEXION, ESPERA), **kw)
    r.raise_for_status()
    return r.json()


def _cedear(simbolo: str, compra: Any, ultimo: Any, fuente: str, hora: datetime) -> Optional[Cotizacion]:
    if _numero(compra):
        return Cotizacion(CEDEAR, simbolo, _numero(compra), fuente, "compra", hora)
    if _numero(ultimo):
        return Cotizacion(CEDEAR, simbolo, _numero(ultimo), fuente, "último operado", hora)
    return None


def data912_cedears(_simbolos: Iterable[str] = ()) -> Dict[str, Cotizacion]:
    """Todos los CEDEARs en pesos: px_bid (compra) o c (último operado)."""
    hora = _ahora()
    res = {}
    for fila in _get(URL_DATA912):
        simbolo = str(fila.get("symbol") or "").strip().upper()
        cot = _cedear(simbolo, fila.get("px_bid"), fila.get("c"), "data912", hora) if simbolo else None
        if cot:
            res[simbolo] = cot
    return res


def byma_cedears(_simbolos: Iterable[str] = ()) -> Dict[str, Cotizacion]:
    """Respaldo: BYMA Open Data (backend público de la web de BYMA, sin documentación oficial)."""
    r = requests.post(URL_BYMA, json={"excludeZeroPxAndQty": True, "T1": True, "T0": False},
                      headers={"Content-Type": "application/json"}, timeout=(CONEXION, ESPERA))
    r.raise_for_status()
    datos = r.json()
    filas = datos.get("data", []) if isinstance(datos, dict) else datos
    hora = _ahora()
    res = {}
    for fila in filas:
        simbolo = str(fila.get("symbol") or "").strip().upper()
        if not simbolo or simbolo in res:
            continue
        cot = _cedear(simbolo, fila.get("bidPrice"), fila.get("trade"), "BYMA", hora)
        if cot:
            res[simbolo] = cot
    return res


def criptoya(simbolos: Iterable[str]) -> Dict[str, Cotizacion]:
    """Un pedido por moneda (en paralelo): mediana de lo que pagan los exchanges argentinos (totalBid)."""
    simbolos = sorted(set(simbolos))
    tareas = {s: (lambda s=s: _get(URL_CRIPTOYA.format(simbolo=s))) for s in simbolos}
    res = {}
    for simbolo, datos in en_paralelo(tareas, ESPERA).items():
        if isinstance(datos, BaseException) or not isinstance(datos, dict):
            continue
        ofertas = [(v.get("totalBid"), v.get("time")) for v in datos.values() if isinstance(v, dict)]
        precios = [_numero(p) for p, _ in ofertas if _numero(p)]
        if not precios:
            continue
        horas = [t for p, t in ofertas if _numero(p) and isinstance(t, (int, float))]
        hora = datetime.fromtimestamp(max(horas), timezone.utc) if horas else _ahora()
        res[simbolo] = Cotizacion(CRYPTO, simbolo, statistics.median(precios), "CriptoYa", "compra", hora)
    return res


def coingecko(simbolos: Iterable[str], clave: str = "") -> Dict[str, Cotizacion]:
    """Respaldo: precio promedio global en pesos, un pedido para todas las monedas."""
    ids = {COINGECKO_IDS[s]: s for s in simbolos if s in COINGECKO_IDS}
    if not ids:
        return {}
    datos = _get(URL_COINGECKO, params={"ids": ",".join(sorted(ids)), "vs_currencies": "ars",
                                        "include_last_updated_at": "true"},
                 headers={"x-cg-demo-api-key": clave} if clave else None)
    res = {}
    for cg_id, simbolo in ids.items():
        fila = datos.get(cg_id) or {}
        if _numero(fila.get("ars")):
            hora = (datetime.fromtimestamp(fila["last_updated_at"], timezone.utc)
                    if isinstance(fila.get("last_updated_at"), (int, float)) else _ahora())
            res[simbolo] = Cotizacion(CRYPTO, simbolo, _numero(fila["ars"]), "CoinGecko", "promedio", hora)
    return res


# ---------- Paralelo con espera máxima ----------
def en_paralelo(tareas: Dict[str, Callable[[], Any]], espera: float,
                listo: Optional[Callable[[Dict[str, Any]], bool]] = None) -> Dict[str, Any]:
    """Corre cada tarea en un hilo. Devuelve {nombre: resultado o excepción} de las que terminaron
    antes de `espera` segundos, o antes si `listo(resultados)` da True. Las demás siguen solas
    (hilos daemon) y su resultado se descarta."""
    resultados: Dict[str, Any] = {}
    cambio = threading.Condition()

    def correr(nombre, tarea):
        try:
            valor = tarea()
        except BaseException as e:  # noqa: BLE001 - se devuelve como resultado
            valor = e
        with cambio:
            resultados[nombre] = valor
            cambio.notify_all()

    for nombre, tarea in tareas.items():
        threading.Thread(target=correr, args=(nombre, tarea), daemon=True, name=f"precio-{nombre}").start()
    limite = time.monotonic() + espera
    with cambio:
        while len(resultados) < len(tareas) and not (listo and listo(dict(resultados))):
            restante = limite - time.monotonic()
            if restante <= 0:
                break
            cambio.wait(restante)
        return dict(resultados)


# ---------- Servicio ----------
class ServicioPrecios:
    """
    precios(claves) -> ResultadoPrecios. Una instancia compartida (caché en memoria).
    almacen: objeto con guardar_precios(list[Cotizacion]) y ultimos_precios(claves, desde) -> list[dict]
    (el repositorio de datos). Si falla o no está, se sigue sin él.
    """

    def __init__(self, almacen=None, fuentes: Optional[Dict[str, List[Tuple[str, Callable]]]] = None,
                 reloj: Callable[[], float] = time.monotonic, ahora: Callable[[], datetime] = _ahora,
                 espera: float = ESPERA, coingecko_clave: str = ""):
        self.almacen = almacen
        self.fuentes = fuentes or {
            CEDEAR: [("data912", data912_cedears), ("BYMA", byma_cedears)],
            CRYPTO: [("CriptoYa", criptoya), ("CoinGecko", lambda s: coingecko(s, coingecko_clave))],
        }
        self._reloj, self._ahora, self.espera = reloj, ahora, espera
        self._cache: Dict[Clave, Tuple[Optional[Cotizacion], float]] = {}  # None = ninguna fuente lo conoce
        self._lock = threading.Lock()

    def precios(self, claves: Iterable[Clave]) -> ResultadoPrecios:
        claves = {(c, s.upper()) for c, s in claves if c in self.fuentes and s}
        resultado = ResultadoPrecios()
        faltan: Dict[str, Set[str]] = {}
        with self._lock:
            for clave in claves:
                en_cache = self._cache.get(clave)
                if en_cache and self._reloj() < en_cache[1]:
                    if en_cache[0]:
                        resultado.cotizaciones[clave] = en_cache[0]
                    else:
                        resultado.motivos[clave] = "desconocido"
                else:
                    faltan.setdefault(clave[0], set()).add(clave[1])
        if faltan:
            self._pedir(faltan, resultado)
        return resultado

    def _pedir(self, faltan: Dict[str, Set[str]], resultado: ResultadoPrecios) -> None:
        # Todas las fuentes de todas las clases a la vez
        tareas = {f"{clase}|{nombre}": (lambda f=f, s=frozenset(simbolos): f(s))
                  for clase, simbolos in faltan.items() for nombre, f in self.fuentes[clase]}

        def listo(parcial: Dict[str, Any]) -> bool:
            """Cada clase está lista cuando su fuente principal trajo todo, o ya respondieron todas."""
            for clase, simbolos in faltan.items():
                nombres = [f"{clase}|{n}" for n, _ in self.fuentes[clase]]
                principal = parcial.get(nombres[0])
                if isinstance(principal, dict) and simbolos <= set(principal):
                    continue
                if not all(n in parcial for n in nombres):
                    return False
            return True

        respuestas = en_paralelo(tareas, self.espera, listo)
        nuevas: List[Cotizacion] = []
        sin_datos: Set[Clave] = set()
        with self._lock:
            for clase, simbolos in faltan.items():
                validas = [r for n, _ in self.fuentes[clase]
                           if isinstance(r := respuestas.get(f"{clase}|{n}"), dict)]
                todas_respondieron = len(validas) == len(self.fuentes[clase])
                for simbolo in simbolos:
                    clave = (clase, simbolo)
                    cot = next((r[simbolo] for r in validas if simbolo in r), None)  # en orden de prioridad
                    if cot:
                        resultado.cotizaciones[clave] = cot
                        self._cache[clave] = (cot, self._reloj() + CACHE[clase])
                        nuevas.append(cot)
                    elif todas_respondieron:
                        # Todas las fuentes respondieron y ninguna lo tiene: símbolo que no existe
                        resultado.motivos[clave] = "desconocido"
                        self._cache[clave] = (None, self._reloj() + CACHE[clase])
                    else:
                        sin_datos.add(clave)
        if nuevas:
            self._guardar(nuevas)
        if sin_datos:
            self._ultimos_conocidos(sin_datos, resultado)

    def _guardar(self, cotizaciones: List[Cotizacion]) -> None:
        if self.almacen is None:
            return
        try:
            self.almacen.guardar_precios(cotizaciones)
        except Exception as e:  # el precio se muestra igual; solo no queda guardado
            print(f"[WARN] No se pudieron guardar los precios: {type(e).__name__}")

    def _ultimos_conocidos(self, claves: Set[Clave], resultado: ResultadoPrecios) -> None:
        filas = []
        if self.almacen is not None:
            try:
                filas = self.almacen.ultimos_precios(sorted(claves), self._ahora() - MAX_EDAD_GUARDADO)
            except Exception as e:
                print(f"[WARN] No se pudieron leer los últimos precios: {type(e).__name__}")
        for fila in filas:
            clave = (fila["clase"], fila["simbolo"])
            hora = fila["cotizado_en"]
            if clave in claves and self._ahora() - hora <= MAX_EDAD_GUARDADO and _numero(fila["precio"]):
                resultado.cotizaciones[clave] = Cotizacion(clave[0], clave[1], float(fila["precio"]), fila["fuente"],
                                                           fila["punta"], hora, guardada=True)
        for clave in claves - set(resultado.cotizaciones):
            resultado.motivos[clave] = "sin_datos"
