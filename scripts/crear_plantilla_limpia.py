"""
Crea una PLANTILLA MAESTRA vacía a partir de una hoja existente.

Copia la hoja de origen (mantiene pestañas, formato y Apps Script),
borra todos los datos y deja solo los encabezados. Imprime el ID nuevo
para que lo pongas en TEMPLATE_ID.

Uso (desde la raíz del repo, con el .env configurado):
    python scripts/crear_plantilla_limpia.py <ID_HOJA_ORIGEN> [tu-email@gmail.com]

El email opcional recibe permiso de edición sobre la plantilla, para que
puedas abrirla y pegarle el Apps Script de apps_script/registro_hora.gs.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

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
    "Mes_Año", "Tipo_Activo", "Cantidad_Activo", "Cotizacion_Compra",
]]


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    origen_id = sys.argv[1].strip()
    email_editor = sys.argv[2].strip() if len(sys.argv) > 2 else None

    creds = Credentials.from_service_account_info(get_gcp_creds_dict(), scopes=SCOPES)
    client = gspread.authorize(creds)

    print(f"Copiando {origen_id[:10]}*** ...")
    nueva = client.copy(origen_id, title=TITULO)

    for ws in nueva.worksheets():
        nombre = ws.title
        if nombre == "Borrador_Finanzas":
            ws.clear()
            ws.update(values=HEADER_BORRADOR, range_name="A1")
        elif nombre == "Base_Datos_Historica":
            ws.clear()
            ws.update(values=HEADER_HISTORICO, range_name="A1")
        elif nombre == "App_Config":
            ws.clear()
        else:
            print(f"  · Pestaña '{nombre}' sin cambios (revisala a mano por si tiene datos).")

    if email_editor:
        nueva.share(email_editor, perm_type="user", role="writer", notify=False)
        print(f"  · Compartida con {email_editor} (editor).")

    print("\n✅ Plantilla limpia creada.")
    print(f"   URL: {nueva.url}")
    print(f"   ID:  {nueva.id}")
    print("\nPróximos pasos:")
    print("  1. Abrila y pegá apps_script/registro_hora.gs en Extensiones > Apps Script.")
    print("  2. Poné ese ID en TEMPLATE_ID (secrets.toml, Streamlit Cloud y secret de GitHub).")


if __name__ == "__main__":
    main()
