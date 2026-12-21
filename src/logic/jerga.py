"""
Diccionario de jerga que aprende (Fase 3, Paso 6).

Para textos simples ("birra 3000", "nafta 20 mil": un solo monto y unas pocas palabras), el
concepto ("birra") se busca en un diccionario. Lo que la IA responde para esos textos se aprende:
  - Por usuario. Una entrada empieza "candidata" y pasa a "activa" cuando la IA dio la misma
    categoría y el mismo tipo en 3 días distintos (varias cargas del mismo día cuentan una vez).
    Si una entrada personal no se ve ni se usa en 60 días, vence: no se usa y vuelve a empezar. Si después la IA responde otra cosa, queda
    "en_conflicto" y no se usa hasta que el admin decida. El admin también puede bloquearla.
  - Si la IA elige una categoría que depende del monto (categorias_por_monto, ej. Gastos Hormiga),
    el concepto queda "por_monto" (Depende del monto): va siempre a la IA hasta que el admin decida.
  - Compartida (usuario_id null): solo la crea el admin, cuando 3 usuarios tienen la misma activa.
  - Nunca se guarda el monto ni el texto completo: solo el concepto normalizado.
  - Errores de tipeo: si la IA corrigió una palabra del concepto ("asafo" -> "asado"), se aprende
    la palabra corregida. Si la IA dudó (correccion_dudosa) o las correcciones vienen mal, no se aprende.

DICCIONARIO_MODO:
  - "sombra" (por defecto): todo va a la IA; el diccionario aprende y cuenta si hubiera acertado.
  - "activo": los textos con concepto activo se resuelven sin IA (el monto sale siempre del texto).

Dólares, CEDEARs, cripto, metas y textos con más de un número van siempre a la IA. También los
montos menores a monto_minimo_atajo: ahí la IA puede elegir una categoría por el monto (Gastos
Hormiga) y la palabra sola no alcanza.
Las palabras de relleno y los multiplicadores de jerga son privados: JERGA_JSON o
private/jerga.json; en el repo hay un ejemplo genérico (prompts/jerga.example.json).
Sin Streamlit: lo usan la app y el bot.
"""
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Set

from src.logic.private_content import _load

MODOS = ("sombra", "activo")
COINCIDENCIAS_PARA_ACTIVAR = 3   # en días distintos: dos errores de tipeo seguidos no alcanzan
DIAS_PARA_VENCER = 60
USUARIOS_PARA_COMPARTIR = 3
MAX_PALABRAS = 4
TIPOS = ("Gasto", "Ingreso")

# Siempre a la IA: activos, monedas y cotizaciones (son parte del contrato público del parser)
A_LA_IA = {
    "usd", "us", "u", "dolar", "dolares", "dolarcitos", "verde", "verdes", "mep", "ccl", "blue", "oficial",
    "cotizacion", "cedear", "cedears", "accion", "acciones", "bono", "bonos", "cripto", "crypto", "bitcoin",
    "btc", "eth", "usdt", "usdc", "plazo", "fci", "meta", "euro", "euros", "real", "reales",
}
_META = re.compile(r"^\s*meta\b", re.IGNORECASE)
_MILES = re.compile(r"^\d{1,3}(\.\d{3})+(,\d+)?$")       # 3.000 · 1.500.000,50
_COMA = re.compile(r"^\d+(,\d+)?$")                      # 3000 · 1,5
_PUNTO = re.compile(r"^\d+\.\d{1,2}$")                   # 2.5 (no 2.500: eso son miles)
_SUFIJO = re.compile(r"^(\d[\d.,]*)([a-zñ]+)$")          # 15k


@lru_cache(maxsize=1)
def config_jerga() -> Dict[str, Any]:
    raw, _origen = _load("JERGA_JSON", "jerga.json", "jerga.example.json")
    data = json.loads(raw)
    return {"relleno": set(data.get("relleno", [])),
            "multiplicadores": {k: float(v) for k, v in data.get("multiplicadores", {}).items()},
            "a_la_ia": set(data.get("a_la_ia", [])),
            "monto_minimo_atajo": float(data.get("monto_minimo_atajo", 0) or 0),
            "categorias_por_monto": set(data.get("categorias_por_monto", []))}


def modo_diccionario(valor: Optional[str] = None) -> str:
    """DICCIONARIO_MODO: "sombra" salvo que diga exactamente "activo"."""
    v = (os.getenv("DICCIONARIO_MODO", "") if valor is None else str(valor)).strip().lower()
    return v if v in MODOS else "sombra"


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes (la ñ se conserva)."""
    t = str(texto).lower().replace("ñ", "\0")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    return t.replace("\0", "ñ")


def _numero(token: str) -> Optional[float]:
    s = token.lstrip("$")
    if _MILES.match(s):
        return float(s.replace(".", "").replace(",", "."))
    if _COMA.match(s):
        return float(s.replace(",", "."))
    if _PUNTO.match(s):
        return float(s)
    return None


@dataclass(frozen=True)
class Atajo:
    concepto: str   # "birra" · "super coto"
    monto: float    # siempre positivo


def analizar(texto: str, config: Optional[Dict[str, Any]] = None) -> Optional[Atajo]:
    """Texto simple -> (concepto, monto). None si el texto tiene que ir a la IA."""
    config = config or config_jerga()
    if not texto or _META.match(texto):
        return None
    tokens = [t.strip(".,;:!?¡¿()\"'") for t in _plano(texto).split()]
    tokens = [t for t in tokens if t and t != "$"]
    monto, palabras, i = None, [], 0
    while i < len(tokens):
        tok = tokens[i]
        if any(c.isdigit() for c in tok):
            if monto is not None:
                return None                      # dos números: fecha, cuotas, cotización... a la IA
            sufijo = _SUFIJO.match(tok.lstrip("$"))
            mult = 1.0
            if sufijo and sufijo.group(2) in config["multiplicadores"]:
                tok, mult = sufijo.group(1), config["multiplicadores"][sufijo.group(2)]
            valor = _numero(tok)
            if valor is None:
                return None                      # "2x", "1/12", "15hs"
            if i + 1 < len(tokens) and tokens[i + 1] in config["multiplicadores"]:
                mult *= config["multiplicadores"][tokens[i + 1]]
                i += 1
            monto = valor * mult
        elif not re.fullmatch(r"[a-zñ]+", tok):
            return None                          # u$s, símbolos raros
        elif tok in A_LA_IA or tok in config["a_la_ia"]:
            return None
        elif tok not in config["relleno"] and tok not in config["multiplicadores"]:
            palabras.append(tok)
        i += 1
    if not monto or monto <= 0 or not palabras or len(palabras) > MAX_PALABRAS:
        return None
    if monto < config.get("monto_minimo_atajo", 0):
        return None                              # monto chico: la categoría puede depender del monto
    concepto = " ".join(palabras)
    return Atajo(concepto, round(monto, 2)) if len(concepto) <= 40 else None


# ---------- Aprendizaje ----------
@dataclass(frozen=True)
class Observacion:
    concepto: str
    categoria: str
    tipo: str
    descripcion: str
    por_monto: bool = False   # la IA eligió una categoría que depende del monto


def aprendible(res: Dict[str, Any], atajo: Atajo, categorias: Set[str]) -> bool:
    """La respuesta de la IA sirve para aprender: movimiento común en pesos, con el mismo monto que leyó el atajo."""
    try:
        monto = float(res.get("amount", res.get("monto", 0)) or 0)
    except (TypeError, ValueError):
        return False
    return (not res.get("is_investment") and not str(res.get("tipo_activo") or "").strip()
            and str(res.get("input_currency") or "ARS").strip().upper() == "ARS"
            and not res.get("explicit_rate") and res.get("tipo") in TIPOS
            and res.get("categoria") in categorias and bool(str(res.get("descripcion") or "").strip())
            and abs(monto - atajo.monto) < 0.005)


_PALABRA = re.compile(r"[a-zñ]+")


def concepto_corregido(concepto: str, res: Dict[str, Any]) -> Optional[str]:
    """El concepto con las correcciones de tipeo de la IA ("asafo" -> "asado"). None: no aprender
    (la IA dudó, las correcciones vienen mal o el resultado no es un concepto válido)."""
    if res.get("correccion_dudosa") not in (None, False):
        return None
    correcciones = res.get("correcciones")
    if correcciones is None:
        correcciones = []
    if not isinstance(correcciones, list):
        return None
    cambios = {}
    for c in correcciones:
        if not isinstance(c, dict) or not isinstance(c.get("de"), str) or not isinstance(c.get("a"), str):
            return None
        de, a = _plano(c["de"]).strip(), _plano(c["a"]).strip()
        if not _PALABRA.fullmatch(de) or not _PALABRA.fullmatch(a):
            return None                                  # una sola palabra, sin números ni símbolos
        cambios[de] = a
    palabras = [cambios.get(p, p) for p in concepto.split()]
    if any(p in A_LA_IA for p in palabras):
        return None
    nuevo = " ".join(palabras)
    return nuevo if len(nuevo) <= 40 else None


def dia_de(marca: Any) -> Optional[date]:
    """Día de una marca de carga ("2026-12-21T18:30:00"), de un datetime o de una fecha. None si no es una fecha."""
    if isinstance(marca, datetime):
        return marca.date()
    if isinstance(marca, date):
        return marca
    try:
        return date.fromisoformat(str(marca or "")[:10])
    except ValueError:
        return None


def ultima_actividad(entrada: Dict[str, Any]) -> Optional[date]:
    """El último día en que la IA confirmó la entrada o el atajo la usó."""
    dias = [d for d in (dia_de(entrada.get("ultima_carga")), dia_de(entrada.get("ultimo_uso"))) if d]
    return max(dias) if dias else None


def vencida(entrada: Dict[str, Any], hoy: Optional[date]) -> bool:
    """Activa o candidata sin actividad en más de DIAS_PARA_VENCER días: no se usa y vuelve a empezar."""
    ultima = ultima_actividad(entrada)
    return (hoy is not None and ultima is not None and entrada.get("estado") in ("activa", "candidata")
            and (hoy - ultima).days > DIAS_PARA_VENCER)


def _mismo_dia(a: Any, b: Any) -> bool:
    da, db = dia_de(a), dia_de(b)
    return da == db if (da and db) else a == b


def siguiente_estado(entrada: Optional[Dict[str, Any]], obs: Observacion, carga: str) -> Optional[Dict[str, Any]]:
    """Qué escribir en la entrada (personal) después de que la IA respondió `obs`. None: no cambia nada."""
    if entrada is not None and entrada["estado"] in ("bloqueada", "en_conflicto", "por_monto"):
        return None                                      # decide el admin
    if obs.por_monto:                                    # la palabra sola no alcanza: siempre a la IA
        if entrada is None:
            return {"categoria": obs.categoria, "tipo": obs.tipo, "descripcion": obs.descripcion,
                    "estado": "por_monto", "observaciones": 0, "ultima_carga": carga, "conflicto": None}
        return {**_campos(entrada), "estado": "por_monto", "ultima_carga": carga,
                "conflicto": f"{obs.categoria} · {obs.tipo}"}
    if entrada is None or vencida(entrada, dia_de(carga)):   # nueva, o vencida: empieza de cero
        return {"categoria": obs.categoria, "tipo": obs.tipo, "descripcion": obs.descripcion,
                "estado": "candidata", "observaciones": 1, "ultima_carga": carga, "conflicto": None}
    if (entrada["categoria"], entrada["tipo"]) != (obs.categoria, obs.tipo):
        return {**_campos(entrada), "estado": "en_conflicto", "conflicto": f"{obs.categoria} · {obs.tipo}"}
    if _mismo_dia(entrada.get("ultima_carga"), carga):
        return None                                      # el mismo día cuenta una sola vez
    n = int(entrada["observaciones"]) + 1
    return {**_campos(entrada), "observaciones": n, "ultima_carga": carga,
            "estado": "activa" if n >= COINCIDENCIAS_PARA_ACTIVAR else "candidata"}


def _campos(e: Dict[str, Any]) -> Dict[str, Any]:
    return {k: e.get(k) for k in ("categoria", "tipo", "descripcion", "estado", "observaciones", "ultima_carga", "conflicto")}


def elegir_entradas(filas: Iterable[Dict[str, Any]], conceptos: Iterable[str],
                    hoy: Optional[date] = None) -> Dict[str, Dict[str, Any]]:
    """Qué entrada se usa para cada concepto: la personal activa; si la personal es candidata, está
    vencida o no existe, la compartida activa. Personal bloqueada o en conflicto: ninguna (tampoco la
    compartida). Las compartidas no vencen: las aprobó el admin."""
    filas = list(filas)
    personales = {f["concepto"]: f for f in filas if f.get("usuario_id") is not None}
    compartidas = {f["concepto"]: f for f in filas if f.get("usuario_id") is None and f["estado"] == "activa"}
    res = {}
    for concepto in conceptos:
        p = personales.get(concepto)
        if p and p["estado"] == "activa" and not vencida(p, hoy):
            res[concepto] = dict(p)
        elif (not p or p["estado"] in ("candidata", "activa")) and concepto in compartidas:
            res[concepto] = dict(compartidas[concepto])
    return res


def categorias_autorizadas(config) -> Set[str]:
    return set(config.PRIORITY_KEYWORDS.values()) | set(config.STANDARD_KEYWORDS.values())


# ---------- Una carga ----------
class Diccionario:
    """
    El diccionario de UN usuario para UNA carga. El procesador llama preparar, resolver y observar;
    quien guarda llama confirmar DESPUÉS de guardar los movimientos (si algo falla antes, no se
    aprende nada). Un error de la base nunca frena la carga: el diccionario se apaga y sigue la IA.
    """

    def __init__(self, repo, usuario_id: int, modo: str, categorias: Set[str],
                 config: Optional[Dict[str, Any]] = None, hoy: Optional[datetime] = None):
        self.repo, self.usuario_id, self.modo, self.categorias = repo, usuario_id, modo_diccionario(modo), categorias
        self.config, self.hoy = config, hoy
        self.atajos: Dict[int, Atajo] = {}
        self.entradas: Dict[str, Dict[str, Any]] = {}
        self.pendientes: List[Observacion] = []
        self.usadas: List[int] = []
        self.carga = ""
        self.contadores = {"movimientos": 0, "resueltos_sin_ia": 0, "llamadas_evitadas": 0,
                           "sombra_aciertos": 0, "sombra_fallos": 0}

    def preparar(self, items: Iterable[Dict[str, Any]], carga: str) -> None:
        self.carga = carga
        for it in items:
            a = analizar(it["texto"], self.config)
            if a:
                self.atajos[it["id"]] = a
        if not self.atajos:
            return
        try:
            self.entradas = self.repo.buscar_jerga(self.usuario_id, sorted({a.concepto for a in self.atajos.values()}),
                                                   hoy=dia_de(carga))
        except Exception as e:
            print(f"[WARN] Diccionario de jerga no disponible: {type(e).__name__}")
            self.entradas = {}

    def prediccion(self, item_id: int) -> Optional[Dict[str, Any]]:
        a = self.atajos.get(item_id)
        e = self.entradas.get(a.concepto) if a else None
        return e if e and e["categoria"] in self.categorias else None

    def resolver(self, item_id: int) -> Optional[Dict[str, Any]]:
        """Modo activo: la respuesta "como la IA" para el procesador. Sombra: siempre None."""
        e = self.prediccion(item_id) if self.modo == "activo" else None
        if not e:
            return None
        self.usadas.append(e["id"])
        self.contadores["resueltos_sin_ia"] += 1
        return {"id": item_id, "descripcion": e["descripcion"], "amount": self.atajos[item_id].monto,
                "categoria": e["categoria"], "tipo": e["tipo"], "is_investment": False, "operacion": None,
                "tipo_activo": None, "simbolo": None, "cantidad": None, "precio_unitario": None,
                "input_currency": "ARS", "rate_type": None, "explicit_rate": None}

    def observar(self, item_id: int, res: Dict[str, Any]) -> None:
        """Lo que respondió la IA para un texto: compara con el diccionario (sombra) y lo anota para aprender."""
        a = self.atajos.get(item_id)
        if not a:
            return
        ok = aprendible(res, a, self.categorias)
        e = self.prediccion(item_id)
        if e and self.modo == "sombra":
            acerto = ok and (e["categoria"], e["tipo"]) == (res.get("categoria"), res.get("tipo"))
            self.contadores["sombra_aciertos" if acerto else "sombra_fallos"] += 1
        concepto = concepto_corregido(a.concepto, res) if ok else None
        if concepto:
            por_monto = res["categoria"] in (self.config or config_jerga()).get("categorias_por_monto", set())
            self.pendientes.append(Observacion(concepto, res["categoria"], res["tipo"],
                                               str(res["descripcion"]).strip().title(), por_monto))

    def cerrar(self, movimientos: int, llamo_ia: bool) -> None:
        self.contadores["movimientos"] = movimientos
        self.contadores["llamadas_evitadas"] = 1 if (movimientos and not llamo_ia) else 0

    def confirmar(self) -> None:
        """Después de guardar: aprende, suma usos y contadores. Si la base falla, solo se avisa en el log."""
        try:
            if self.pendientes:
                self.repo.aprender_jerga(self.usuario_id, self.pendientes, self.carga)
            if self.usadas:
                self.repo.usar_jerga(self.usadas)
            if self.contadores["movimientos"]:
                self.repo.contar_jerga((self.hoy or datetime.now()).date(), self.modo, self.contadores)
        except Exception as e:
            print(f"[WARN] No se pudo actualizar el diccionario de jerga: {type(e).__name__}")


ESTADOS = {"activa": "Activa", "candidata": "Candidata", "en_conflicto": "En conflicto",
           "por_monto": "Depende del monto", "bloqueada": "Bloqueada"}


def cifras_panel(resumen: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    """Números del Panel de Admin a partir de repo.resumen_jerga() (7 días y total, por modo)."""
    s, a = resumen.get("sombra", {}), resumen.get("activo", {})

    def pct(parte: int, total: int) -> Optional[float]:
        return parte / total if total else None

    def periodo(sufijo: str) -> Dict[str, Any]:
        aciertos, fallos = s.get(f"sombra_aciertos_{sufijo}", 0), s.get(f"sombra_fallos_{sufijo}", 0)
        movs_activo = a.get(f"movimientos_{sufijo}", 0)
        return {"aciertos": aciertos, "fallos": fallos, "acierto_pct": pct(aciertos, aciertos + fallos),
                "comparados_pct": pct(aciertos + fallos, s.get(f"movimientos_{sufijo}", 0)),
                "resueltos_sin_ia": a.get(f"resueltos_sin_ia_{sufijo}", 0),
                "llamadas_evitadas": a.get(f"llamadas_evitadas_{sufijo}", 0),
                "resueltos_pct": pct(a.get(f"resueltos_sin_ia_{sufijo}", 0), movs_activo)}
    return {"7d": periodo("7d"), "total": periodo("total")}


def crear_diccionario(repo, cliente, processor, modo: Optional[str] = None):
    """El diccionario del cliente para una carga, o None si no tiene id en la base (Sheets)."""
    config = getattr(processor, "config", None)
    if getattr(cliente, "id", None) is None or config is None or not hasattr(repo, "buscar_jerga"):
        return None
    ahora = processor._now() if hasattr(processor, "_now") else None
    return Diccionario(repo, cliente.id, modo_diccionario(modo), categorias_autorizadas(config), hoy=ahora)
