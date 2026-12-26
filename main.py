"""
Bot nocturno de EconoTotal (lo corre GitHub Actions todos los días a las 00:00 ART).

Procesa el borrador de TODOS los clientes activos que tienen hoja. La lista de
clientes y lo que se guarda (movimientos y metas) pasan por la capa de datos
(DATA_BACKEND=postgres: Supabase). De Google solo se lee y limpia el borrador,
hasta que deje de existir (Paso 5). Los clientes sin hoja cargan desde la app web.

Después procesa las cargas pendientes (las que no se pudieron procesar en el momento porque la
IA o la cotización no estaban), vengan de donde vengan, con su hora original.

    python main.py                    # borradores de las hojas y después las cargas pendientes
    python main.py --solo-pendientes  # solo cargas_pendientes: no toca hojas de Google ni borradores
"""
import argparse
import sys
import time

from src.app import FinanceApp
from src.settings import Settings
from src.data import obtener_repositorio
from src.logic.private_content import describe_sources

PAUSA_ENTRE_CLIENTES = 10  # segundos, para no pasar los límites de la API de Google
MAX_PENDIENTES_POR_NOCHE = 200


def procesar_cargas_pendientes(repo) -> int:
    """Devuelve la cantidad de errores inesperados (los que tienen que poner el job en rojo).
    Que la IA siga sin responder no es un error del bot: la carga queda para el próximo intento."""
    if not getattr(repo, "soporta_pendientes", False):
        return 0
    import os
    from src.logic.pendientes import DIAS_LIMPIEZA, procesar_pendientes
    from src.logic.processor import TransactionProcessor
    from src.services.secrets_helper import get_setting
    print("\n>>> Cargas pendientes...")
    try:
        processor = TransactionProcessor(Settings(), medidor=repo.registrar_llamada_ia)
        res = procesar_pendientes(repo, processor, MAX_PENDIENTES_POR_NOCHE, modo="bot",
                                  modo_diccionario=get_setting("DICCIONARIO_MODO"))
    except Exception as e:
        print(f"[ERROR] Cargas pendientes: {type(e).__name__}.")
        return 1
    print(f">>> Cargas pendientes: {res.procesadas} procesada(s) · {res.siguen} siguen pendientes"
          f"{' (se cortó: la IA o la cotización no están)' if res.cortado else ''} · {res.fallidas} pasaron a "
          f"fallida · {res.errores} con error")
    errores = res.errores
    try:
        total_fallidas = repo.contar_pendientes().get("fallida", 0)
    except Exception as e:
        total_fallidas = None
        print(f"[WARN] No se pudieron contar las cargas fallidas: {type(e).__name__}.")
    if res.fallidas:
        # Solo cantidades: nunca el texto ni montos
        aviso = (f"{res.fallidas} carga(s) pendiente(s) pasaron a fallida esta noche"
                 f"{f' (fallidas en total: {total_fallidas})' if total_fallidas is not None else ''}. "
                 "El usuario las ve en la app con Reintentar y Descartar.")
        print(f"::warning::{aviso}" if os.getenv("GITHUB_ACTIONS") else f"[WARN] {aviso}")
    try:
        borradas = repo.limpiar_pendientes(DIAS_LIMPIEZA)
        print(f">>> Limpieza: {borradas} carga(s) procesada(s) o descartada(s) de más de {DIAS_LIMPIEZA} días borrada(s).")
    except Exception as e:
        errores += 1
        print(f"[ERROR] Limpieza de cargas pendientes: {type(e).__name__}.")
    return errores


def hojas_a_procesar(clientes):
    """Clientes activos con hoja, sin repetir hojas.
    Los que no tienen hoja (alta desde la app) no tienen borrador: se saltean."""
    vistos = set()
    for cliente in clientes:
        sheet_id = cliente.sheet_id
        if not sheet_id or sheet_id in vistos:
            continue
        vistos.add(sheet_id)
        yield cliente


def solo_pendientes(repo) -> int:
    """Solo la tabla cargas_pendientes: ni la lista de clientes con hoja ni Google."""
    if not getattr(repo, "soporta_pendientes", False):
        print("[ERROR] --solo-pendientes necesita DATA_BACKEND=postgres (las pendientes viven en Supabase).")
        return 1
    errores = procesar_cargas_pendientes(repo)
    print(f"\n>>> Proceso finalizado (solo cargas pendientes). Con error: {errores}")
    return 1 if errores else 0


def run_automation(argv=None) -> int:
    p = argparse.ArgumentParser(description="Bot nocturno de EconoTotal.")
    p.add_argument("--solo-pendientes", action="store_true",
                   help="procesar solo las cargas pendientes, sin tocar las hojas de Google ni los borradores")
    opciones = p.parse_args(argv)

    print(">>> Iniciando Protocolo de Automatización...")
    print(f">>> {describe_sources()}")  # muestra el ORIGEN del prompt, nunca su contenido

    repo = obtener_repositorio()
    from src.logic.modelos_ia import usar_cadena_de
    if usar_cadena_de(repo):   # la cadena del bot sale de la base (la acomodó el chequeo); si no, MODELOS_IA
        print(">>> Cadena de modelos: la de la base (si no responde, MODELOS_IA).")
    if opciones.solo_pendientes:
        return solo_pendientes(repo)
    clientes = list(hojas_a_procesar(repo.clientes_activos()))
    print(f">>> Clientes activos a procesar: {len(clientes)}")

    errores = 0
    for i, cliente in enumerate(clientes):
        nombre = cliente.etiqueta
        if i > 0:
            print(f"\n... Esperando ciclo de enfriamiento ({PAUSA_ENTRE_CLIENTES}s) ...")
            time.sleep(PAUSA_ENTRE_CLIENTES)

        print(f"\n[{nombre}] Procesando... ID: {cliente.sheet_id[:10]}***")
        try:
            conf = Settings()
            conf.SHEET_NAME = cliente.sheet_id
            FinanceApp(custom_config=conf, repo=repo, cliente=cliente).run()
            print(f"[OK] {nombre}: Actualización completa.")
        except Exception as e:
            errores += 1
            print(f"[ERROR] Error en {nombre}: {e}")

    errores_pendientes = procesar_cargas_pendientes(repo)

    print(f"\n>>> Proceso finalizado. OK: {len(clientes) - errores} · Con error: {errores}")
    # Código de salida != 0 si algo falló: GitHub marca el job en rojo y te avisa por mail.
    return 1 if (errores or errores_pendientes) else 0


if __name__ == "__main__":
    sys.exit(run_automation())
