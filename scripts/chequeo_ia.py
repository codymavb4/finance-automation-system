"""
Chequeo diario de los modelos de IA. Lo corre .github/workflows/chequeo_ia.yml; al terminar arranca el bot.

    python scripts/chequeo_ia.py              # cadena del bot y de la app
    python scripts/chequeo_ia.py --modo app   # solo una

Con la base (DATABASE_URL), la cadena vive en la tabla modelos_ia y el chequeo la acomoda
(src/logic/cadena_ia.py): el que falla va al final, el que vuelve a aprobar recupera su lugar y,
si hace falta, entra un candidato gratis. La primera vez la cadena sale de MODELOS_IA y
MODELOS_IA_APP. Sin la base, solo informa sobre esas dos variables (como antes).

Sale con error (GitHub marca el job en rojo y avisa por mail) si en alguna lista no aprobó
ningún modelo o si no se pudo guardar la cadena. Si solo falla alguno, avisa sin cortar. Los que
no respondieron por un error pasajero (429, 5xx o demora) se vuelven a probar una vez al final,
después de esperar 2 minutos.
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import cadena_ia  # noqa: E402
from src.logic.candidatos_ia import permitido_con, precios_openrouter  # noqa: E402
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


_AUTO = object()
ACCIONES = {"semilla": "entra", "al_final": "pasa al final", "vuelve": "vuelve a su lugar",
            "entra": "entra", "sale": "sale de la cadena"}


def repositorio():
    """La base, si está DATABASE_URL. Sin ella el chequeo solo informa."""
    if not get_setting("DATABASE_URL"):
        return None
    try:
        from src.data.postgres import RepositorioPostgres
        return RepositorioPostgres()
    except Exception as e:
        print(f"[WARN] Sin conexión a la base ({type(e).__name__}): el chequeo solo informa.")
        return None


def texto_cambios(cambios) -> str:
    return "\n".join(f"- {c.modo}: `{c.modelo}` {ACCIONES.get(c.accion, c.accion)} ({c.motivo})" for c in cambios)


def main(argv=None, repo=_AUTO, leer_precios=precios_openrouter) -> int:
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

    modos = [opciones.modo] if opciones.modo else ["bot", "app"]
    repo = repositorio() if repo is _AUTO else repo
    base = []                            # la cadena como está en la base al empezar
    semillas = {}                        # modo -> (nombres, variable): la primera vez sale de la variable
    if repo is not None:
        try:
            base = repo.modelos_ia()
        except Exception as e:
            print(f"[WARN] No se pudo leer la cadena de la base ({type(e).__name__}): el chequeo solo informa.")
            repo = None

    resultados = []
    avisos = []                          # van arriba de la tabla del resumen
    for modo in modos:
        if repo is not None and cadena_ia.orden(base, modo):
            nombres = cadena_ia.orden(base, modo)
        else:
            variable = LISTAS[modo]
            texto = get_setting(variable)
            if modo == "app" and not texto and repo is not None:
                variable, texto = "MODELOS_IA", get_setting("MODELOS_IA")   # como la app sin MODELOS_IA_APP
            if modo == "app" and not texto and not opciones.modo:
                print(">>> Sin MODELOS_IA_APP: no se chequea la lista de la app.")
                avisos.append(AVISO_SIN_LISTA_APP)
                if os.getenv("GITHUB_ACTIONS"):
                    print(f"::warning::{AVISO_SIN_LISTA_APP}")
                continue
            nombres = [m.etiqueta for m in leer_lista(texto, get_setting("GEMINI_MODEL"))]
            if repo is not None and nombres:
                semillas[modo] = (nombres, variable)
        modelos = leer_lista(", ".join(nombres), get_setting("GEMINI_MODEL"))
        print(f">>> Lista {modo}: {', '.join(m.etiqueta for m in modelos)}")
        for m in modelos:
            modelos_de[(modo, m.etiqueta)] = m
            resultados.append(probar(m, modo))

    # Un 429, un 5xx o una demora no es una falla del modelo: se lo prueba una vez más al final.
    resultados = reintentar_pasajeros(resultados, lambda r: probar(modelos_de[(r.modo, r.modelo)], r.modo))

    candidatos = []
    guardado_ok = True
    filas, cambios = [], []
    if repo is not None:
        ahora = datetime.now(timezone.utc)

        def acomodar(cadena_base, probados_por_modo):
            """La cadena nueva a partir de `cadena_base` y los resultados de esta corrida."""
            nuevas_filas, nuevos_cambios = list(cadena_base), []
            for m, (nombres, variable) in semillas.items():
                if not cadena_ia.orden(nuevas_filas, m):
                    iniciales, cambios_semilla = cadena_ia.semilla(m, nombres, variable)
                    nuevas_filas += iniciales
                    nuevos_cambios += cambios_semilla
            nuevas_filas = cadena_ia.agregar_candidatos(nuevas_filas, modos)
            nuevas_filas, acomodos, nec = cadena_ia.aplicar_resultados(nuevas_filas, resultados, ahora)
            nuevos_cambios += acomodos
            for m, probados in probados_por_modo.items():
                nuevas_filas, entradas = cadena_ia.colocar_candidatos(nuevas_filas, m, nec.get(m) or [], probados, ahora)
                nuevos_cambios += entradas
            return nuevas_filas, nuevos_cambios, nec

        filas, cambios, necesitan = acomodar(base, {})
        permitido = permitido_con(leer_precios)
        probados_por_modo = {}
        for modo in modos:
            faltan = necesitan.get(modo) or []
            if not faltan:
                continue
            probados = []
            for nombre in cadena_ia.candidatos_a_probar(filas, modo, permitido):
                if sum(r.aprobado for r in probados) >= len(faltan):
                    break
                print(f">>> Candidato {modo}: {nombre}")
                probados.append(probar(leer_lista(nombre)[0], modo))
            probados_por_modo[modo] = probados
            candidatos += probados
        filas, cambios, _ = acomodar(base, probados_por_modo)
        guardada = {}

        def recalcular(frescas):
            # Con la tabla bloqueada: si desde el panel cambiaron algo mientras corría, se parte de eso
            guardada["filas"], guardada["cambios"], _ = acomodar(frescas, probados_por_modo)
            return guardada["filas"], guardada["cambios"]
        try:
            repo.guardar_chequeo_ia(os.getenv("GITHUB_RUN_ID"), filas,
                                    [cadena_ia.fila_chequeo(r) for r in resultados + candidatos], cambios,
                                    recalcular=recalcular)
            filas, cambios = guardada.get("filas", filas), guardada.get("cambios", cambios)
        except Exception as e:
            guardado_ok = False
            print(f"::error::No se pudo guardar la cadena en la base ({type(e).__name__}): queda la de ayer."
                  if os.getenv("GITHUB_ACTIONS") else f"[ERROR] No se pudo guardar la cadena ({type(e).__name__}).")
        if os.getenv("GITHUB_ACTIONS"):
            for c in cambios:
                if c.accion != "semilla":
                    print(f"::notice::{c.modo}: {c.modelo} {ACCIONES.get(c.accion, c.accion)} ({c.motivo})")

    if os.getenv("GITHUB_ACTIONS"):
        for r in resultados:
            if not r.aprobado:
                print(f"::warning::{r.modelo} ({r.modo}) no aprobó el chequeo"
                      f"{' (tampoco en el reintento)' if r.reintentado else ''}: {r.error or f'{r.aciertos}/{r.total}'}")

    partes = [*(f"> ⚠️ {a}" for a in avisos), resumen_markdown(resultados)]
    if candidatos:
        partes += ["**Candidatos probados**", resumen_markdown(candidatos)]
    if repo is not None:
        partes += ["**Cambios en la cadena**", texto_cambios(cambios) or "Ninguno."]
        partes += ["**Cadena de hoy**", "\n".join(f"- {m}: {', '.join(cadena_ia.orden(filas, m)) or '(vacía)'}"
                                                  for m in modos)]
    resumen = "\n\n".join(partes)
    print("\n" + resumen)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Chequeo de modelos de IA\n\n" + resumen + "\n")

    sin_aprobados = listas_sin_aprobados(resultados)
    for modo in sin_aprobados:
        print(f"::error::Ningún modelo de la lista {modo} aprobó el chequeo." if os.getenv("GITHUB_ACTIONS")
              else f"[ERROR] Ningún modelo de la lista {modo} aprobó el chequeo.")
    return 1 if (sin_aprobados or not resultados or not guardado_ok) else 0


if __name__ == "__main__":
    sys.exit(main())
