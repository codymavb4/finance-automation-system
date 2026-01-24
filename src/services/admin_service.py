import gspread
from google.oauth2.service_account import Credentials
import streamlit as st

# SCOPES necesarios para manipular archivos en Drive
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

def clonar_hoja_cliente(nombre_cliente, email_cliente, template_id):
    """
    Crea una copia de la Hoja Maestra, la renombra y la comparte.
    """
    try:
        # 1. Autenticación usando los secretos de Streamlit
        # Reutilizamos la key 'gcp_service_account' que ya usa Settings
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds = Credentials.from_service_account_info(
            creds_dict,
            scopes=SCOPES
        )
        client = gspread.authorize(creds)

        # 2. Copiar la Plantilla
        # El bot (Service Account) será el dueño inicial del archivo
        # new_sheet es un objeto Spreadsheet
        new_sheet = client.copy(template_id, title=f"EconoTotal - {nombre_cliente}")

        # 3. Compartir con el Cliente (Permiso de Escritura)
        new_sheet.share(email_cliente, perm_type='user', role='writer')

        # 4. (Opcional) Compartir contigo mismo (esto es útil si el owner es la service account)
        # Si prefieres que el usuario lo haga manual o hardcodear tu email:
        # new_sheet.share("tu_email_admin@gmail.com", perm_type='user', role='writer')

        return {
            "success": True,
            "sheet_name": new_sheet.title,
            "sheet_id": new_sheet.id,
            "url": new_sheet.url
        }


    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

def get_service_client():
    """Helper para obtener cliente autenticado."""
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(
        creds_dict,
        scopes=SCOPES
    )
    return gspread.authorize(creds)

def listar_archivos_bot():
    """
    Lista todos los archivos (spreadsheets) visibles para el bot.
    Used for storage maintenance.
    """
    try:
        client = get_service_client()
        # list_spreadsheet_files devuelve una lista de diccionarios {id, name, createdTime, etc}
        files = client.list_spreadsheet_files()
        return files
    except Exception as e:
        print(f"Error listando archivos: {e}")
        return []

def eliminar_archivo_bot(file_id):
    """Elimina permanentemente un archivo por ID."""
    try:
        client = get_service_client()
        client.del_spreadsheet(file_id)
        return True, "Eliminado correctamente"
    except Exception as e:
        return False, str(e)
