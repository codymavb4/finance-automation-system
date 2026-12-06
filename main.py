"""
Bot nocturno de EconoTotal (lo corre GitHub Actions todos los días a las 00:00 ART).

Procesa el borrador de TODOS los clientes activos del Registro de Clientes
(CLIENTS_REGISTRY_ID). No hay IDs de hojas escritos en el código.
"""
import os
import sys
import time

import gspread

from src.app import FinanceApp
from src.settings import Settings
from src.services.client_registry import ClientRegistry
from src.logic.private_content import describe_sources

PAUSA_ENTRE_CLIENTES = 10  # segundos, para no pasar los límites de la API de Google


def hojas_a_procesar(registry, template_id):
    """Clientes activos, sin repetir hojas y sin la plantilla maestra."""
    vistos = set()
    for row in registry.active():
        sheet_id = row["sheet_id"]
        if sheet_id in vistos:
            continue
        vistos.add(sheet_id)
        if template_id and sheet_id == template_id:
            print(f"[{row.get('nombre') or sheet_id[:10]}] Omitido: es la plantilla maestra (TEMPLATE_ID).")
            continue
        yield row


def run_automation() -> int:
    print(">>> Iniciando Protocolo de Automatización...")
    print(f">>> {describe_sources()}")  # muestra el ORIGEN del prompt, nunca su contenido

    base = Settings()
    registry = ClientRegistry(gspread.authorize(base.get_credentials()))
    template_id = (os.getenv("TEMPLATE_ID") or "").strip()

    clientes = list(hojas_a_procesar(registry, template_id))
    print(f">>> Clientes activos a procesar: {len(clientes)}")

    errores = 0
    for i, row in enumerate(clientes):
        nombre = row.get("nombre") or row.get("email") or row["sheet_id"][:10]
        if i > 0:
            print(f"\n... Esperando ciclo de enfriamiento ({PAUSA_ENTRE_CLIENTES}s) ...")
            time.sleep(PAUSA_ENTRE_CLIENTES)

        print(f"\n[{nombre}] Procesando... ID: {row['sheet_id'][:10]}***")
        try:
            conf = Settings()
            conf.SHEET_NAME = row["sheet_id"]
            FinanceApp(custom_config=conf).run()
            print(f"[OK] {nombre}: Actualización completa.")
        except Exception as e:
            errores += 1
            print(f"[ERROR] Error en {nombre}: {e}")

    print(f"\n>>> Proceso finalizado. OK: {len(clientes) - errores} · Con error: {errores}")
    # Código de salida != 0 si algo falló: GitHub marca el job en rojo y te avisa por mail.
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(run_automation())
