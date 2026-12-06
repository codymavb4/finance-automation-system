"""
Contenido privado de EconoTotal: lo que hace que el parser entienda jerga argentina.

El repo es público, pero la "receta" no:
  - Reglas del prompt (rol, jerga, pistas de categorización)
  - Palabras clave y categorías

Orden de búsqueda para cada uno:
  1. Variable de entorno (GitHub Actions / hosting):  PARSER_RULES, KEYWORDS_JSON
  2. Archivo local ignorado por git:                  private/parser_rules.md, private/keywords.json
  3. Ejemplo genérico incluido en el repo:            prompts/*.example.*

Con el ejemplo el sistema funciona, pero con resultados más básicos.
"""
import json
import os
from functools import lru_cache
from typing import Dict, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PRIVATE_DIR = os.path.join(ROOT, "private")
EXAMPLE_DIR = os.path.join(ROOT, "prompts")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _load(env_var: str, private_file: str, example_file: str) -> Tuple[str, str]:
    """Devuelve (contenido, origen). El origen sirve para el log, nunca el contenido."""
    value = os.getenv(env_var, "").strip()
    if value:
        return value, f"privado (variable {env_var})"
    path = os.path.join(PRIVATE_DIR, private_file)
    if os.path.exists(path):
        return _read(path), f"privado (private/{private_file})"
    return _read(os.path.join(EXAMPLE_DIR, example_file)), f"EJEMPLO genérico (prompts/{example_file})"


@lru_cache(maxsize=1)
def parser_rules() -> Tuple[str, str]:
    return _load("PARSER_RULES", "parser_rules.md", "parser_rules.example.md")


@lru_cache(maxsize=1)
def keywords() -> Tuple[Dict[str, Dict[str, str]], str]:
    raw, origen = _load("KEYWORDS_JSON", "keywords.json", "keywords.example.json")
    data = json.loads(raw)
    return {"priority": data.get("priority", {}), "standard": data.get("standard", {})}, origen


def describe_sources() -> str:
    return f"Reglas del parser: {parser_rules()[1]} · Palabras clave: {keywords()[1]}"
