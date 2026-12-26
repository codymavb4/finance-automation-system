"""
Candidatos para reemplazar modelos de IA (IA que se repara sola, parte 2).

Solo entran modelos GRATIS de Groq (plan Free, sin tarjeta) y de OpenRouter (":free" y precio 0).
Gemini no es candidato: si el proyecto de Google tuviera facturación, otro modelo podría cobrar.

Acá solo hay lógica pura (filtrar las listas que devuelven las APIs); las llamadas están en
scripts/modelos_gratis.py y en el chequeo.
"""
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

URL_MODELOS = {
    "groq": "https://api.groq.com/openai/v1/models",
    "openrouter": "https://openrouter.ai/api/v1/models",   # pública: no hace falta clave
}

# Modelos que no sirven para pasar texto a JSON: audio, moderación, solo imágenes, agentes con herramientas
_NO_CHAT = re.compile(r"whisper|tts|guard|safeguard|playai|orpheus|distil|embed|compound|vision|image|audio",
                      re.IGNORECASE)


@dataclass
class Disponible:
    modelo: str                 # "proveedor/id", como en MODELOS_IA
    contexto: Optional[int] = None
    nota: str = ""


def _gratis_openrouter(m: Dict[str, Any]) -> bool:
    precio = m.get("pricing") or {}
    try:
        return all(float(precio.get(k, "1")) == 0 for k in ("prompt", "completion"))
    except (TypeError, ValueError):
        return False


def es_candidato_permitido(modelo: str, datos_openrouter: Optional[Dict[str, Any]] = None) -> bool:
    """Regla única para que un modelo pueda ser candidato.
    Groq: cualquiera (la cuenta está en plan Free). OpenRouter: ":free" y, si se tienen sus datos,
    precio 0 de entrada y de salida. Otro proveedor: nunca."""
    proveedor, _, resto = modelo.partition("/")
    if not resto:
        return False
    if proveedor == "groq":
        return True
    if proveedor == "openrouter":
        if not resto.endswith(":free"):
            return False
        return datos_openrouter is None or _gratis_openrouter(datos_openrouter)
    return False


def filtrar_groq(datos: Dict[str, Any]) -> List[Disponible]:
    salida = []
    for m in datos.get("data") or []:
        mid = m.get("id") or ""
        if not mid or m.get("active") is False or _NO_CHAT.search(mid):
            continue
        salida.append(Disponible(f"groq/{mid}", m.get("context_window"), m.get("owned_by") or ""))
    return sorted(salida, key=lambda d: d.modelo)


def filtrar_openrouter(datos: Dict[str, Any]) -> List[Disponible]:
    salida = []
    for m in datos.get("data") or []:
        mid = m.get("id") or ""
        arq = m.get("architecture") or {}
        entrada = arq.get("input_modalities") or ["text"]
        sale = arq.get("output_modalities") or ["text"]
        if (not mid.endswith(":free") or not _gratis_openrouter(m) or _NO_CHAT.search(mid)
                or "text" not in entrada or sale != ["text"]):
            continue
        params = m.get("supported_parameters") or []
        nota = "JSON" if ("response_format" in params or "structured_outputs" in params) else ""
        salida.append(Disponible(f"openrouter/{mid}", m.get("context_length"), nota))
    return sorted(salida, key=lambda d: d.modelo)


def precios_openrouter() -> Optional[Dict[str, Dict[str, Any]]]:
    """id -> datos del modelo, de la lista pública de OpenRouter. None si no responde (y entonces
    ningún candidato de OpenRouter se acepta: sin precio confirmado no entra)."""
    import requests
    try:
        r = requests.get(URL_MODELOS["openrouter"], timeout=20)
        r.raise_for_status()
        return {m.get("id"): m for m in r.json().get("data") or []}
    except Exception as e:
        print(f"[WARN] No se pudo leer la lista de precios de OpenRouter ({type(e).__name__}): "
              "no se aceptan sus candidatos.")
        return None


def permitido_con(leer_precios=precios_openrouter):
    """Regla de candidato gratis, consultando los precios de OpenRouter una sola vez (y solo si hace falta)."""
    memoria: Dict[str, Any] = {}

    def permitido(modelo: str) -> bool:
        if modelo.startswith("openrouter/"):
            if "precios" not in memoria:
                memoria["precios"] = leer_precios()
            precios = memoria["precios"]
            info = None if precios is None else precios.get(modelo.split("/", 1)[1])
            return info is not None and es_candidato_permitido(modelo, info)
        return es_candidato_permitido(modelo)
    return permitido


def tabla(disponibles: Iterable[Disponible]) -> str:
    filas = ["| Modelo | Contexto | Nota |", "|---|---:|---|"]
    for d in disponibles:
        filas.append(f"| `{d.modelo}` | {d.contexto or '—'} | {d.nota} |")
    return "\n".join(filas)
