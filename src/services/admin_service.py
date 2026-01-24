import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
import streamlit as st

# SCOPES necesarios para manipular archivos en Drive y Sheets
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# --- 1. FUNCIONES DE GOOGLE DRIVE (MANTENIMIENTO) ---

def get_drive_service():
    """Conecta con la API de Drive v3"""
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(
        creds_dict,
        scopes=SCOPES
    )
    return build('drive', 'v3', credentials=creds)

def obtener_estado_almacenamiento():
    """Consulta cuánto espacio está usando el Service Account."""
    try:
        service = get_drive_service()
        about = service.about().get(fields="storageQuota").execute()
        quota = about.get('storageQuota', {})
        
        usage = int(quota.get('usage', 0))
        limit = int(quota.get('limit', 15 * 1024 * 1024 * 1024)) # Default 15GB
        
        usage_mb = round(usage / (1024 * 1024), 2)
        limit_mb = round(limit / (1024 * 1024), 2)
        percent = (usage / limit) * 100 if limit > 0 else 0
        
        return {
            "success": True,
            "usage_mb": usage_mb, 
            "limit_mb": limit_mb, 
            "percent": percent
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

def listar_archivos_papelera():
    """Trae una lista de lo que hay en la basura."""
    try:
        service = get_drive_service()
        results = service.files().list(
            q="trashed = true",
            fields="files(id, name, mimeType, size)",
            pageSize=20
        ).execute()
        return results.get('files', [])
    except Exception as e:
        print(f"Error listando basura: {e}")
        return []

def vaciar_papelera_nuclear():
    """⚠️ BORRADO DEFINITIVO DE LA PAPELERA"""
    try:
        service = get_drive_service()
        service.files().emptyTrash().execute()
        return True, "Papelera vaciada correctamente."
    except Exception as e:
        return False, str(e)

# --- 2. FUNCIONES DE CREACIÓN DE CLIENTES (ADMIN) ---

def clonar_hoja_cliente(nombre_cliente, email_cliente, template_id):
    """
    Crea una copia de la Hoja Maestra, la renombra y la comparte.
    """
    try:
        # 1. Autenticación con gspread
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds = Credentials.from_service_account_info(
            creds_dict,
            scopes=SCOPES
        )
        client = gspread.authorize(creds)

        # 2. Copiar la Plantilla
        new_sheet = client.copy(template_id, title=f"EconoTotal - {nombre_cliente}")

        # 3. Compartir con el Cliente (Permiso de Escritura)
        new_sheet.share(email_cliente, perm_type='user', role='writer')

        # 4. Retornar datos de éxito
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
