"""
Lista los modelos GRATIS disponibles hoy en Groq y OpenRouter, para elegir candidatos
(IA que se repara sola, parte 2). Solo lee: no cambia ninguna lista.

    python scripts/modelos_gratis.py

Groq necesita GROQ_API_KEY (.env o variable de entorno); la lista de OpenRouter es pública.
Nunca imprime claves: solo nombres de modelos.
"""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.logic.candidatos_ia import URL_MODELOS, filtrar_groq, filtrar_openrouter, tabla  # noqa: E402


def _leer(clave: str) -> str:
    if os.getenv(clave):
        return os.environ[clave]
    try:
        from dotenv import dotenv_values
        return dotenv_values(".env").get(clave) or ""
    except Exception:
        return ""


def main() -> int:
    errores = 0
    clave = _leer("GROQ_API_KEY")
    print("## Groq (plan Free)\n")
    if not clave:
        print("Sin GROQ_API_KEY: no se puede listar Groq.\n")
        errores += 1
    else:
        try:
            r = requests.get(URL_MODELOS["groq"], headers={"Authorization": f"Bearer {clave}"}, timeout=20)
            r.raise_for_status()
            print(tabla(filtrar_groq(r.json())) + "\n")
        except Exception as e:
            print(f"No se pudo listar Groq: {type(e).__name__} (HTTP {getattr(getattr(e, 'response', None), 'status_code', '—')}).\n")
            errores += 1
    print("## OpenRouter (solo :free con precio 0)\n")
    try:
        r = requests.get(URL_MODELOS["openrouter"], timeout=20)
        r.raise_for_status()
        print(tabla(filtrar_openrouter(r.json())))
    except Exception as e:
        print(f"No se pudo listar OpenRouter: {type(e).__name__}.")
        errores += 1
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
