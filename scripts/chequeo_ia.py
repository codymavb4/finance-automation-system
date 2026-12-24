"""
Chequeo diario de los modelos de IA (solo informa). Lo corre .github/workflows/chequeo_ia.yml.

    python scripts/chequeo_ia.py              # lista del bot (MODELOS_IA) y, si está, la de la app (MODELOS_IA_APP)
    python scripts/chequeo_ia.py --modo app   # solo una

Sale con error (GitHub marca el job en rojo y avisa por mail) si en alguna lista no aprobó
ningún modelo. Si solo falla alguno, avisa sin cortar. Los que no respondieron por un error
pasajero (429, 5xx o demora) se vuelven a probar una vez al final, después de esperar 2 minutos.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic.chequeo_ia import (chequear_modelo, fragmentos_privados, listas_sin_aprobados,  # noqa: E402
                                  reintentar_pasajeros, resumen_markdown)
from src.logic.llm_parser import LLMTransactionParser  # noqa: E402
from src.logic.modelos_ia import leer_lista  # noqa: E402
from src.logic.private_content import describe_sources  # noqa: E402
from src.services.secrets_helper import get_setting  # noqa: E402
from src.settings import Settings  # noqa: E402

LISTAS = {"bot": "MODELOS_IA", "app": "MODELOS_IA_APP"}
AVISO_SIN_LISTA_APP = ("La lista de la app llegó vacía: MODELOS_IA_APP no está en Settings > Secrets and "
                       "variables > Actions > Variables > Repository variables (o tiene otro nombre). "
                       "No se chequeó el modo app.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--modo", choices=sorted(LISTAS), help="chequear solo esa lista")
    opciones = p.parse_args(argv)

    print(f">>> {describe_sources()}")  # el ORIGEN del prompt, nunca su contenido
    config = Settings()

    def leer(clave: str) -> str:
        if clave in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            return config.GOOGLE_API_KEY or ""
        return get_setting(clave)

    fragmentos = fragmentos_privados()   # lo que nunca puede salir en el log
    modelos_de = {}                      # (modo, etiqueta) -> Modelo, para el reintento

    def probar(m, modo):
        r = chequear_modelo(m, modo, lambda cadena: LLMTransactionParser(
            config, rapido=(modo == "app"), cadena=cadena), leer, fragmentos=fragmentos)
        for linea in r.log:
            print(f"      {linea}")
        print(f"    {r.modelo} ({modo}): {'APROBADO' if r.aprobado else 'FALLÓ'} {r.aciertos}/{r.total}"
              f"{f' en {r.segundos:.1f} s' if r.segundos is not None else ''}{f' · {r.error}' if r.error else ''}")
        for f in r.fallas:
            print(f"      - {f}")
        return r

    resultados = []
    avisos = []                          # van arriba de la tabla del resumen
    for modo in ([opciones.modo] if opciones.modo else ["bot", "app"]):
        texto = get_setting(LISTAS[modo])
        if modo == "app" and not texto and not opciones.modo:
            print(">>> Sin MODELOS_IA_APP: no se chequea la lista de la app.")
            avisos.append(AVISO_SIN_LISTA_APP)
            if os.getenv("GITHUB_ACTIONS"):
                print(f"::warning::{AVISO_SIN_LISTA_APP}")
            continue
        modelos = leer_lista(texto, get_setting("GEMINI_MODEL"))
        print(f">>> Lista {modo}: {', '.join(m.etiqueta for m in modelos)}")
        for m in modelos:
            modelos_de[(modo, m.etiqueta)] = m
            resultados.append(probar(m, modo))

    # Un 429, un 5xx o una demora no es una falla del modelo: se lo prueba una vez más al final.
    resultados = reintentar_pasajeros(resultados, lambda r: probar(modelos_de[(r.modo, r.modelo)], r.modo))

    if os.getenv("GITHUB_ACTIONS"):
        for r in resultados:
            if not r.aprobado:
                print(f"::warning::{r.modelo} ({r.modo}) no aprobó el chequeo"
                      f"{' (tampoco en el reintento)' if r.reintentado else ''}: {r.error or f'{r.aciertos}/{r.total}'}")

    resumen = "\n\n".join([*(f"> ⚠️ {a}" for a in avisos), resumen_markdown(resultados)])
    print("\n" + resumen)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Chequeo de modelos de IA\n\n" + resumen + "\n")

    sin_aprobados = listas_sin_aprobados(resultados)
    for modo in sin_aprobados:
        print(f"::error::Ningún modelo de la lista {modo} aprobó el chequeo." if os.getenv("GITHUB_ACTIONS")
              else f"[ERROR] Ningún modelo de la lista {modo} aprobó el chequeo.")
    return 1 if (sin_aprobados or not resultados) else 0


if __name__ == "__main__":
    sys.exit(main())
