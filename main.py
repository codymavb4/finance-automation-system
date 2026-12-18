"""
Bot nocturno de EconoTotal (lo corre GitHub Actions todos los días a las 00:00 ART).

Procesa el borrador de TODOS los clientes activos que tienen hoja. La lista de
clientes y lo que se guarda (movimientos y metas) pasan por la capa de datos
(DATA_BACKEND=postgres: Supabase). De Google solo se lee y limpia el borrador,
hasta que deje de existir (Paso 5). Los clientes sin hoja cargan desde la app web.
TEMPLATE_ID es opcional: si está, esa hoja nunca se procesa.
"""
import os
import sys
import time

from src.app import FinanceApp
from src.settings import Settings
from src.data import obtener_repositorio
from src.logic.private_content import describe_sources

PAUSA_ENTRE_CLIENTES = 10  # segundos, para no pasar los límites de la API de Google


def hojas_a_procesar(clientes, template_id):
    """Clientes activos con hoja, sin repetir hojas y sin la plantilla maestra.
    Los que no tienen hoja (alta desde la app) no tienen borrador: se saltean."""
    vistos = set()
    for cliente in clientes:
        sheet_id = cliente.sheet_id
        if not sheet_id or sheet_id in vistos:
            continue
        vistos.add(sheet_id)
        if template_id and sheet_id == template_id:
            print(f"[{cliente.nombre or sheet_id[:10]}] Omitido: es la plantilla maestra (TEMPLATE_ID).")
            continue
        yield cliente


def run_automation() -> int:
    print(">>> Iniciando Protocolo de Automatización...")
    print(f">>> {describe_sources()}")  # muestra el ORIGEN del prompt, nunca su contenido

    repo = obtener_repositorio()
    template_id = (os.getenv("TEMPLATE_ID") or "").strip()

    clientes = list(hojas_a_procesar(repo.clientes_activos(), template_id))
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

    print(f"\n>>> Proceso finalizado. OK: {len(clientes) - errores} · Con error: {errores}")
    # Código de salida != 0 si algo falló: GitHub marca el job en rojo y te avisa por mail.
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(run_automation())
