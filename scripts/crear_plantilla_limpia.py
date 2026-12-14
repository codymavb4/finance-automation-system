"""
Deja una PLANTILLA MAESTRA vacía (solo encabezados) para clonar clientes nuevos.

Las Service Accounts creadas después del 15/04/2025 no pueden ser dueñas de
archivos en Drive, así que no pueden copiar hojas. Por eso hay dos modos:

  A) RECOMENDADO — limpiar una copia que hiciste vos en Drive:
     1. Abrí la hoja de origen > Archivo > Hacer una copia.
     2. Compartí la copia como Editor con el email de la Service Account
        (client_email del JSON de GCP).
     3. python scripts/crear_plantilla_limpia.py --limpiar <ID_DE_LA_COPIA>

  B) Copiar con la Service Account (solo funciona con cuentas viejas que
     todavía tienen cuota de Drive):
     python scripts/crear_plantilla_limpia.py <ID_HOJA_ORIGEN> [tu-email@gmail.com]

Antes de borrar nada, el script muestra el título y las filas de cada pestaña,
se niega a tocar hojas de clientes conocidas y pide confirmación escrita.
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import gspread
from google.oauth2.service_account import Credentials

from src.services.secrets_helper import get_gcp_creds_dict

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

TITULO = "EconoTotal - PLANTILLA MAESTRA (no cargar datos)"
HEADER_BORRADOR = [["Pegar aquí datos (ej: 'META: Disney, 5000' o gastos normales)"]]
HEADER_HISTORICO = [[
    "Fecha_Registro", "Fecha_Movimiento", "Descripción", "Categoría", "Monto",
    "Mes_Año", "Tipo_Activo", "Cantidad_Activo", "Cotizacion_Compra", "Simbolo",
]]
TABS_CONOCIDAS = ("Borrador_Finanzas", "Base_Datos_Historica", "App_Config")


def ids_protegidos():
    """IDs de hojas con datos reales (las de main.py). Nunca se limpian."""
    try:
        with open(os.path.join(ROOT, "main.py"), encoding="utf-8") as f:
            return set(re.findall(r'"([A-Za-z0-9_-]{30,})"', f.read()))
    except OSError:
        return set()


def get_client():
    creds = Credentials.from_service_account_info(get_gcp_creds_dict(), scopes=SCOPES)
    return gspread.authorize(creds)


def limpiar(sh):
    for ws in sh.worksheets():
        if ws.title == "Borrador_Finanzas":
            ws.clear()
            ws.update(values=HEADER_BORRADOR, range_name="A1")
        elif ws.title == "Base_Datos_Historica":
            ws.clear()
            ws.update(values=HEADER_HISTORICO, range_name="A1")
        elif ws.title == "App_Config":
            ws.clear()
        else:
            print(f"  · Pestaña '{ws.title}' sin cambios (revisala a mano por si tiene datos).")


def modo_limpiar(client, sheet_id):
    if sheet_id in ids_protegidos():
        print("⛔ Ese ID es una hoja con datos reales (figura en main.py). No se limpia.")
        sys.exit(1)

    sh = client.open_by_key(sheet_id)
    print(f"\nHoja: {sh.title}")
    for ws in sh.worksheets():
        filas = len(ws.col_values(1))
        marca = "  <- se borra" if ws.title in TABS_CONOCIDAS and filas > 1 else ""
        print(f"  · {ws.title}: {filas} fila(s){marca}")

    print("\n⚠️  Se van a BORRAR todos los datos de esta hoja (quedan solo los encabezados).")
    if input("Escribí LIMPIAR para confirmar: ").strip() != "LIMPIAR":
        print("Cancelado. No se tocó nada.")
        sys.exit(0)

    limpiar(sh)
    try:
        sh.update_title(TITULO)
    except Exception:
        pass  # si la Service Account no puede renombrar, no importa

    print("\n✅ Plantilla limpia lista.")
    print(f"   ID:  {sh.id}")
    print("\nPróximos pasos:")
    print("  1. Pegá apps_script/registro_hora.gs en Extensiones > Apps Script de esta hoja.")
    print("  2. Poné este ID en TEMPLATE_ID (secrets.toml, Streamlit Cloud y secret de GitHub).")


def modo_copiar(client, origen_id, email_editor):
    print(f"Copiando {origen_id[:10]}*** ...")
    try:
        nueva = client.copy(origen_id, title=TITULO)
    except gspread.exceptions.APIError as e:
        if "storage quota" in str(e).lower():
            print("\n⛔ Esta Service Account no tiene cuota de Drive y no puede crear archivos.")
            print("   Usá el modo A: copiá la hoja a mano en Drive, compartila con la")
            print("   Service Account como Editor y corré:")
            print("   python scripts/crear_plantilla_limpia.py --limpiar <ID_DE_LA_COPIA>")
            sys.exit(1)
        raise

    limpiar(nueva)
    if email_editor:
        nueva.share(email_editor, perm_type="user", role="writer", notify=False)
        print(f"  · Compartida con {email_editor} (editor).")

    print("\n✅ Plantilla limpia creada.")
    print(f"   URL: {nueva.url}")
    print(f"   ID:  {nueva.id}")


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)

    client = get_client()
    if args[0] == "--limpiar":
        if len(args) < 2:
            print("Falta el ID: --limpiar <ID_DE_LA_COPIA>")
            sys.exit(1)
        modo_limpiar(client, args[1].strip())
    else:
        modo_copiar(client, args[0].strip(), args[1].strip() if len(args) > 1 else None)


if __name__ == "__main__":
    main()
