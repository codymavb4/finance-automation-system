"""
Cadena de modelos que se acomoda sola (IA que se repara sola, parte 2). Lógica pura: no llama a la
IA ni a la base. La usa scripts/chequeo_ia.py; la cadena vive en la tabla modelos_ia.

Reglas (una cadena por modo, "bot" y "app"):
- Falla = respondió mal, o no respondió y tampoco en el reintento del chequeo.
- El que falla pasa al final de la cadena ('fallando'); no se borra. Si aprueba otra vez, vuelve a
  su lugar y su suplente vuelve a ser candidato (la cadena no crece).
- Si hay uno fallando sin suplente, se prueban candidatos gratis (como mucho MAX_CANDIDATOS_POR_NOCHE
  por modo, en el orden de CANDIDATOS); el primero que aprueba entra en su lugar.
- Si el proveedor dice que el modelo no existe dos días seguidos, sale ('fuera').
- Si en un modo no aprueba ninguno, no se cambia nada (probablemente el problema es otro).
"""
import copy
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.data.base import CambioModelo, FilaModelo

# Elegidos por Juan el 26/12/2026 de la lista de scripts/modelos_gratis.py, en este orden.
CANDIDATOS: Tuple[str, ...] = (
    "groq/openai/gpt-oss-20b",
    "groq/qwen/qwen3.8-27b",
    "openrouter/google/gemma-4-31b-it:free",
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
)
MAX_CANDIDATOS_POR_NOCHE = 2
NO_EXISTE = "no existe"

_NO_EXISTE = re.compile(r"HTTP 404|\b404 [A-Z_]{4,}|NOT_FOUND|model_not_found|does not exist|decommission"
                        r"|no longer (?:supported|available)", re.IGNORECASE)


def causa(r: Any) -> str:
    """Resultado de un chequeo en palabras fijas (nunca el texto del error del proveedor)."""
    if r.aprobado:
        return f"aprobó {r.aciertos}/{r.total}"
    error = r.error or ""
    if not error:
        return f"respuesta incorrecta ({r.aciertos}/{r.total})"
    if error == "sin clave":
        return "sin clave"
    if _NO_EXISTE.search(error):
        return NO_EXISTE
    m = re.search(r"HTTP (\d{3})", error) or re.search(r"\b(\d{3}) [A-Z_]{4,}", error)
    if m:
        return f"HTTP {m.group(1)}"
    if re.search(r"tiempo agotado|sin tiempo|timed? ?out|DEADLINE", error, re.IGNORECASE):
        return "demora"
    if "vacía" in error or "formato" in error or "JSON" in error:
        return "respuesta vacía o con otro formato"
    return "error"


def orden(filas: Sequence[FilaModelo], modo: str) -> List[str]:
    """La cadena como la usan el bot y la app: activos por lugar, después los que fallan."""
    en_cadena = [f for f in filas if f.modo == modo and f.estado in ("activo", "fallando")]
    return [f.modelo for f in sorted(en_cadena, key=lambda f: (f.estado != "activo", f.posicion or 0))]


def _lista(nombres: List[str]) -> str:
    return ", ".join(nombres)


def semilla(modo: str, nombres: Sequence[str], origen_texto: str) -> Tuple[List[FilaModelo], List[CambioModelo]]:
    """La primera vez: la cadena sale de la variable (MODELOS_IA o MODELOS_IA_APP)."""
    vistos: List[str] = []
    for n in nombres:
        if n not in vistos:
            vistos.append(n)
    filas = [FilaModelo(modo, n, "activo", i + 1, origen="semilla") for i, n in enumerate(vistos)]
    cambios = [CambioModelo(modo, n, "semilla", f"lista inicial desde {origen_texto}", "", _lista(vistos))
               for n in vistos]
    return filas, cambios


def agregar_candidatos(filas: Sequence[FilaModelo], modos: Sequence[str],
                       candidatos: Sequence[str] = CANDIDATOS) -> List[FilaModelo]:
    """Suma como 'candidato' los que todavía no están en ese modo (los que ya están no se tocan)."""
    nuevas = list(filas)
    presentes = {(f.modo, f.modelo) for f in filas}
    for modo in modos:
        for c in candidatos:
            if (modo, c) not in presentes:
                nuevas.append(FilaModelo(modo, c, "candidato", None, origen="candidato"))
    return nuevas


def _suplente_de(filas: Sequence[FilaModelo], modo: str, titular: str) -> Optional[FilaModelo]:
    return next((f for f in filas if f.modo == modo and f.estado == "activo" and f.reemplaza == titular), None)


def sin_suplente(filas: Sequence[FilaModelo], modo: str) -> List[str]:
    """Los que están fallando y nadie ocupa su lugar, por lugar."""
    fallando = sorted((f for f in filas if f.modo == modo and f.estado == "fallando"), key=lambda f: f.posicion or 0)
    return [f.modelo for f in fallando if _suplente_de(filas, modo, f.modelo) is None]


def aplicar_resultados(filas: Sequence[FilaModelo], resultados: Sequence[Any], ahora: datetime
                       ) -> Tuple[List[FilaModelo], List[CambioModelo], Dict[str, List[str]]]:
    """Con el resultado de los modelos de la cadena (ya con el reintento): la cadena nueva, los cambios
    y, por modo, los que necesitan suplente. Un modelo sin clave no se toca."""
    filas = copy.deepcopy(list(filas))
    idx = {(f.modo, f.modelo): f for f in filas}
    cambios: List[CambioModelo] = []
    necesitan: Dict[str, List[str]] = {}
    modos = list(dict.fromkeys(r.modo for r in resultados))
    for modo in modos:
        rs = [r for r in resultados if r.modo == modo and (modo, r.modelo) in idx
              and idx[(modo, r.modelo)].estado in ("activo", "fallando") and r.error != "sin clave"]
        if not rs:
            continue
        antes = orden(filas, modo)
        reacomodar = any(r.aprobado for r in rs)   # si no aprobó ninguno, no se cambia nada
        hubo: List[Tuple[str, str, str, Optional[str]]] = []
        for r in rs:
            f = idx[(modo, r.modelo)]
            c, previo = causa(r), f.ultimo_resultado
            f.ultimo_chequeo, f.ultimo_resultado = ahora, c
            if r.aprobado:
                f.fallas_seguidas = 0
            else:
                f.fallas_seguidas += 1
            if not reacomodar or f.estado not in ("activo", "fallando"):
                continue
            detalle = c + (" también en el reintento" if r.reintentado else "")
            if r.aprobado:
                if f.estado == "fallando":
                    f.estado = "activo"
                    hubo.append((f.modelo, "vuelve", f"{c}: vuelve a su lugar", None))
                    s = _suplente_de(filas, modo, f.modelo)
                    if s is not None:
                        s.estado, s.posicion, s.reemplaza = "candidato", None, None
                        hubo.append((s.modelo, "sale", f"vuelve {f.modelo} a su lugar", f.modelo))
            elif c == NO_EXISTE and previo == NO_EXISTE:
                s = _suplente_de(filas, modo, f.modelo)
                f.estado, f.posicion, f.reemplaza = "fuera", None, None
                hubo.append((f.modelo, "sale", "el proveedor dice que no existe, dos días seguidos", None))
                if s is not None:
                    s.reemplaza = None   # se queda con el lugar
            elif f.reemplaza is not None:
                titular = f.reemplaza
                f.estado, f.posicion, f.reemplaza = "candidato", None, None
                hubo.append((f.modelo, "sale", f"falló como suplente: {detalle}", titular))
            elif f.estado == "activo":
                f.estado = "fallando"
                hubo.append((f.modelo, "al_final", detalle, None))
        despues = orden(filas, modo)
        cambios += [CambioModelo(modo, m, accion, motivo, _lista(antes), _lista(despues), reemplaza)
                    for m, accion, motivo, reemplaza in hubo]
        necesitan[modo] = sin_suplente(filas, modo) if reacomodar else []
    return filas, cambios, necesitan


def candidatos_a_probar(filas: Sequence[FilaModelo], modo: str, permitido: Callable[[str], bool],
                        maximo: int = MAX_CANDIDATOS_POR_NOCHE, preferidos: Sequence[str] = CANDIDATOS) -> List[str]:
    """Hasta `maximo` candidatos de ese modo, en el orden elegido; solo los gratis (permitido)."""
    lugar = {c: i for i, c in enumerate(preferidos)}
    cands = [f.modelo for f in filas if f.modo == modo and f.estado == "candidato" and permitido(f.modelo)]
    return sorted(cands, key=lambda m: (lugar.get(m, len(lugar)), m))[:maximo]


def colocar_candidatos(filas: Sequence[FilaModelo], modo: str, necesitan: Sequence[str],
                       resultados: Sequence[Any], ahora: datetime) -> Tuple[List[FilaModelo], List[CambioModelo]]:
    """El primero que aprueba entra en el lugar del primero que falla, y así."""
    filas = copy.deepcopy(list(filas))
    idx = {(f.modo, f.modelo): f for f in filas}
    faltan = list(necesitan)
    antes = orden(filas, modo)
    hubo: List[Tuple[str, str, str, Optional[str]]] = []
    for r in resultados:
        f = idx.get((modo, r.modelo))
        if f is None or f.estado != "candidato" or r.error == "sin clave":
            continue
        c, previo = causa(r), f.ultimo_resultado
        f.ultimo_chequeo, f.ultimo_resultado = ahora, c
        if r.aprobado and faltan:
            titular = idx[(modo, faltan.pop(0))]
            f.estado, f.posicion, f.reemplaza = "activo", titular.posicion, titular.modelo
            hubo.append((f.modelo, "entra", f"{c}, en lugar de {titular.modelo}", titular.modelo))
        elif not r.aprobado and c == NO_EXISTE and previo == NO_EXISTE:
            f.estado = "fuera"
            hubo.append((f.modelo, "sale", "el proveedor dice que no existe, dos días seguidos", None))
    despues = orden(filas, modo)
    return filas, [CambioModelo(modo, m, a, mot, _lista(antes), _lista(despues), rem) for m, a, mot, rem in hubo]


def fila_chequeo(r: Any) -> Dict[str, Any]:
    """Una fila de chequeos_ia (sin textos: solo números y la causa en palabras fijas)."""
    return {"modo": r.modo, "modelo": r.modelo, "aprobado": r.aprobado, "aciertos": r.aciertos, "total": r.total,
            "mediana_ms": None if r.segundos is None else int(r.segundos * 1000),
            "causa": causa(r)[:120], "reintentado": bool(r.reintentado)}
