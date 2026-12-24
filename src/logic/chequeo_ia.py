"""
Chequeo diario de los modelos de IA (Fase 3, paso "IA que se repara sola", parte 1).

Le manda a cada modelo de la lista, en UNA llamada y con el mismo prompt real del parser,
unas frases de ejemplo cuya respuesta correcta se conoce, y compara categoría, tipo, monto
y, en las inversiones, el activo. Por ahora SOLO INFORMA: no cambia ninguna lista.

Si un modelo no respondió por un error pasajero (429, 5xx o demora), al final de la corrida
se espera unos minutos y se lo prueba UNA vez más. Solo cuenta como falla si respondió mal o
si siguió sin responder después de ese reintento.

Las frases son genéricas (el repo es público): no usan la jerga privada del prompt.
Hay frases con "lucas" y con "k" para atrapar modelos que multiplican o dividen por 1000.
El monto tiene que coincidir EXACTO y ser positivo: el signo lo pone el processor según
el tipo, así que un -15000 para un gasto también es un error.

El log es público en GitHub: solo muestra modelo, frase, esperado contra obtenido y tiempo
(y el motivo si un modelo no respondió). Todo lo que se imprime mientras se prueba un modelo
pasa por `limpiar`, que tapa cualquier fragmento del contenido privado (reglas del prompt,
palabras clave, jerga) y recorta los textos largos. El prompt nunca se imprime.
"""
import contextlib
import io
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from src.logic.modelos_ia import CadenaModelos, Modelo, clave_de

MAX_VALOR = 40      # caracteres de un valor "obtenido" en el log
MAX_ERROR = 200     # caracteres del motivo de un error
TAPADO = "[contenido privado]"


def fragmentos_privados() -> List[str]:
    """Líneas del contenido privado (variables de entorno o private/) que no pueden salir en el log."""
    from src.logic.private_content import _load
    textos = []
    for variable, archivo, ejemplo in (("PARSER_RULES", "parser_rules.md", "parser_rules.example.md"),
                                       ("KEYWORDS_JSON", "keywords.json", "keywords.example.json"),
                                       ("JERGA_JSON", "jerga.json", "jerga.example.json")):
        try:
            contenido, origen = _load(variable, archivo, ejemplo)
        except Exception:
            continue
        if not origen.startswith("EJEMPLO"):
            textos.append(contenido)
    lineas = {l.strip().strip(",") for t in textos for l in t.splitlines()}
    return sorted((l for l in lineas if len(l) >= 12), key=len, reverse=True)


def limpiar(texto: Any, fragmentos: List[str], largo: int = MAX_ERROR) -> str:
    """Tapa los fragmentos privados y recorta. Para todo lo que va al log."""
    texto = str(texto)
    for f in fragmentos:
        if f in texto:
            texto = texto.replace(f, TAPADO)
    return texto if len(texto) <= largo else texto[:largo] + "…"


def _corto(valor: Any) -> str:
    """Un valor obtenido del modelo, recortado (puede devolver cualquier cosa)."""
    texto = repr(valor)
    return texto if len(texto) <= MAX_VALOR else texto[:MAX_VALOR] + "…"


@dataclass(frozen=True)
class Frase:
    texto: str
    categoria: str
    tipo: str
    monto: float
    tipo_activo: Optional[str] = None   # solo inversiones


FRASES: List[Frase] = [
    Frase("súper 15 lucas", "Supermercado", "Gasto", 15000),
    Frase("cargué nafta 20k", "Transporte", "Gasto", 20000),
    Frase("uber 4,5k", "Transporte", "Gasto", 4500),
    Frase("luz 32 lucas", "Servicios", "Gasto", 32000),
    Frase("farmacia 7500", "Salud", "Gasto", 7500),
    Frase("pagué el alquiler 1 palo", "Vivienda", "Gasto", 1000000),
    Frase("cobré el sueldo 850000", "Ingresos", "Ingreso", 850000),
    Frase("compré 100 dólares blue", "Ahorro e Inversion", "Gasto", 100, tipo_activo="Dolar Blue"),
]


@dataclass
class Resultado:
    modelo: str
    modo: str                       # "bot" o "app"
    aciertos: int = 0
    total: int = len(FRASES)
    segundos: Optional[float] = None
    error: Optional[str] = None     # el modelo no respondió o la respuesta no sirve
    fallas: List[str] = field(default_factory=list)
    log: List[str] = field(default_factory=list)   # lo que imprimió la cadena de modelos, ya limpio

    reintentado: bool = False       # se volvió a probar al final de la corrida por un error pasajero

    @property
    def aprobado(self) -> bool:
        return self.error is None and self.aciertos == self.total

    @property
    def pasajero(self) -> bool:
        """No respondió por un límite de uso (429), un error del servidor (5xx) o una demora.
        Un modelo que respondió mal NO es pasajero: eso es una falla de verdad."""
        return bool(self.error) and es_error_pasajero(self.error)


# 429/5xx con el formato de los proveedores OpenAI-compatibles ("HTTP 429") y de Gemini
# ("429 RESOURCE_EXHAUSTED", "503 UNAVAILABLE", "504 DEADLINE_EXCEEDED"), y las demoras.
_PASAJERO = re.compile(
    r"HTTP (408|425|429|5\d\d)\b|\b(429|5\d\d) [A-Z_]{4,}|RESOURCE_EXHAUSTED|UNAVAILABLE|DEADLINE_EXCEEDED"
    r"|tiempo agotado|sin tiempo|timed? ?out",
    re.IGNORECASE)

ESPERA_REINTENTO = 120.0   # segundos antes del único reintento (se cambia con CHEQUEO_ESPERA_REINTENTO)


def es_error_pasajero(error: str) -> bool:
    return bool(_PASAJERO.search(error or ""))


def reintentar_pasajeros(resultados: List[Resultado], probar: Callable[[Resultado], Resultado],
                         esperar: Callable[[float], None] = time.sleep,
                         segundos: Optional[float] = None) -> List[Resultado]:
    """Al final de la corrida: si hubo errores pasajeros, espera UNA vez y vuelve a probar esos
    modelos UNA sola vez. El resultado del reintento reemplaza al primero (queda marcado)."""
    pendientes = [i for i, r in enumerate(resultados) if r.pasajero]
    if not pendientes:
        return resultados
    if segundos is None:
        segundos = float(os.getenv("CHEQUEO_ESPERA_REINTENTO") or ESPERA_REINTENTO)
    print(f">>> {len(pendientes)} modelo(s) con error pasajero: reintento en {segundos:.0f} s.")
    esperar(segundos)
    nuevos = list(resultados)
    for i in pendientes:
        r = probar(resultados[i])
        r.reintentado = True
        nuevos[i] = r
    return nuevos


def _numero(valor: Any) -> Optional[float]:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def evaluar(respuesta: Any, frases: List[Frase] = FRASES) -> List[str]:
    """Una línea por frase que no coincide ("[2] uber 4,5k: monto 4.5 (esperado 4500)"). Vacía = todo bien."""
    if not isinstance(respuesta, list):
        return ["la respuesta no es una lista"]
    por_id: Dict[int, Dict[str, Any]] = {}
    for r in respuesta:
        if isinstance(r, dict) and _numero(r.get("id")) is not None:
            por_id.setdefault(int(_numero(r["id"])), r)
    fallas = []
    for i, f in enumerate(frases):
        r = por_id.get(i)
        if r is None:
            fallas.append(f"[{i}] {f.texto}: sin respuesta")
            continue
        errores = []
        if r.get("categoria") != f.categoria:
            errores.append(f"categoría {_corto(r.get('categoria'))} (esperada {f.categoria!r})")
        if r.get("tipo") != f.tipo:
            errores.append(f"tipo {_corto(r.get('tipo'))} (esperado {f.tipo!r})")
        monto = _numero(r.get("amount", r.get("monto")))
        if monto != f.monto:
            errores.append(f"monto {_corto(r.get('amount', r.get('monto')))} (esperado {f.monto:g})")
        if f.tipo_activo:
            if r.get("is_investment") is not True or r.get("tipo_activo") != f.tipo_activo:
                errores.append(f"activo {_corto(r.get('tipo_activo'))} (esperado {f.tipo_activo!r})")
        elif r.get("is_investment") is True:
            errores.append("lo tomó como inversión")
        if errores:
            fallas.append(f"[{i}] {f.texto}: " + ", ".join(errores))
    return fallas


def chequear_modelo(modelo: Modelo, modo: str, parser_para: Callable[[CadenaModelos], Any],
                    leer: Callable[[str], str], frases: List[Frase] = FRASES,
                    fragmentos: Optional[List[str]] = None) -> Resultado:
    """Prueba UN modelo, solo, sin respaldo. parser_para(cadena) arma el parser real con esa cadena.
    Lo que la cadena imprime se captura y se guarda limpio en res.log (no sale directo al log)."""
    fragmentos = fragmentos_privados() if fragmentos is None else fragmentos
    res = Resultado(modelo.etiqueta, modo, total=len(frases))
    if not clave_de(modelo.proveedor, leer):
        res.error = "sin clave"
        return res
    cadena = CadenaModelos(modelos=[modelo], rapido=(modo == "app"), leer=leer)
    parser = parser_para(cadena)
    salida = io.StringIO()
    inicio = time.monotonic()
    try:
        with contextlib.redirect_stdout(salida):
            respuesta = parser.parse_batch([{"id": i, "texto": f.texto} for i, f in enumerate(frases)])
    except Exception as e:
        respuesta, res.error = None, limpiar(e, fragmentos)
    res.segundos = round(time.monotonic() - inicio, 1)
    res.log = [limpiar(l, fragmentos) for l in salida.getvalue().splitlines() if l.strip()]
    if res.error:
        return res
    if not respuesta:
        res.error = "respuesta vacía o con otro formato"
        return res
    res.fallas = evaluar(respuesta, frases)
    res.aciertos = len(frases) - len(res.fallas)
    return res


def resumen_markdown(resultados: List[Resultado]) -> str:
    """Tabla para el resumen de GitHub Actions (y para el log)."""
    lineas = ["| Modo | Modelo | Resultado | Aciertos | Tiempo |", "|---|---|---|---|---|"]
    for r in resultados:
        estado = "✅ aprobado" if r.aprobado else ("⚠️ " + r.error if r.error else "❌ falló")
        if r.reintentado:
            estado += " (en el reintento)"
        tiempo = f"{r.segundos:.1f} s" if r.segundos is not None else "—"
        lineas.append(f"| {r.modo} | `{r.modelo}` | {estado} | {r.aciertos}/{r.total} | {tiempo} |")
    detalles = [f"- `{r.modelo}` ({r.modo}): {f}" for r in resultados for f in r.fallas]
    if detalles:
        lineas += ["", "**Frases que fallaron**", *detalles]
    return "\n".join(lineas)


def listas_sin_aprobados(resultados: List[Resultado]) -> List[str]:
    """Modos en los que ningún modelo aprobó: ahí la cadena entera está en riesgo."""
    modos = []
    for r in resultados:
        if r.modo not in modos:
            modos.append(r.modo)
    return [m for m in modos if not any(r.aprobado for r in resultados if r.modo == m)]
