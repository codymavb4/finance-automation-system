import json

import gspread
import requests
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from src.services.secrets_helper import get_gcp_creds_dict, get_setting
from src.services.client_registry import get_registry_id

# SCOPES necesarios para manipular archivos en Drive y Sheets
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# --- 1. FUNCIONES DE GOOGLE DRIVE (MANTENIMIENTO) ---

def get_drive_service():
    """Conecta con la API de Drive v3"""
    creds_dict = get_gcp_creds_dict()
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

def verificar_plantilla_limpia(client, template_id):
    """
    Devuelve None si la plantilla está vacía, o un mensaje de error si tiene datos.
    Evita clonar por error una hoja con movimientos reales para un cliente nuevo.
    """
    sh = client.open_by_key(template_id)
    for nombre in ("Base_Datos_Historica", "Borrador_Finanzas"):
        try:
            filas = len(sh.worksheet(nombre).col_values(1))
        except gspread.exceptions.WorksheetNotFound:
            continue
        if filas > 1:
            return (
                f"La plantilla tiene {filas - 1} fila(s) cargadas en '{nombre}'. "
                "Parece una hoja con datos reales: no se clona. "
                "Creá una plantilla vacía con scripts/crear_plantilla_limpia.py "
                "y poné su ID en TEMPLATE_ID."
            )
    return None


def clonar_hoja_cliente(nombre_cliente, email_cliente, template_id):
    """
    Crea una copia de la Hoja Maestra, la renombra y la comparte.
    """
    try:
        # 1. Autenticación con gspread
        creds_dict = get_gcp_creds_dict()
        creds = Credentials.from_service_account_info(
            creds_dict,
            scopes=SCOPES
        )
        client = gspread.authorize(creds)

        # 2. Seguridad: la plantilla tiene que estar vacía
        problema = verificar_plantilla_limpia(client, template_id)
        if problema:
            return {"success": False, "error": problema}

        # 3. Copiar la Plantilla
        new_sheet = client.copy(template_id, title=f"EconoTotal - {nombre_cliente}")

        # 4. Compartir con el Cliente (Permiso de Escritura)
        new_sheet.share(email_cliente, perm_type='user', role='writer')

        # 5. Retornar datos de éxito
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


# --- 3. ALTA COMPLETA DE CLIENTES ---

def alta_por_webapp_configurada() -> bool:
    return bool(get_setting("ALTA_WEBAPP_URL") and get_setting("ALTA_TOKEN"))


def alta_solo_en_base() -> bool:
    """Con DATA_BACKEND=postgres el alta no crea hoja: el cliente carga desde la app web."""
    from src.data import backend_configurado
    return backend_configurado() == "postgres"


def alta_en_base(nombre_cliente, email_cliente):
    """Anota al cliente en Supabase, activo y sin hoja. Sin Apps Script ni TEMPLATE_ID."""
    if not nombre_cliente or "@" not in email_cliente:
        return {"success": False, "error": "Nombre o email inválido."}
    try:
        from src.data import obtener_repositorio
        obtener_repositorio().agregar_cliente(email_cliente, nombre_cliente, None, "activo")
    except Exception as e:
        return {"success": False, "error": str(e)}
    return {"success": True, "solo_base": True}


def alta_cliente(nombre_cliente, email_cliente, template_id=None):
    """
    Da de alta a un cliente.

    Con DATA_BACKEND=postgres: solo lo anota en Supabase (activo, sin hoja).

    Con DATA_BACKEND=sheets: crea su hoja, la comparte y lo agrega al Registro de Clientes.
    - Si ALTA_WEBAPP_URL y ALTA_TOKEN están configurados, lo hace el Apps Script
      apps_script/alta_clientes.gs, que corre con la cuenta del admin (la hoja
      queda en su Drive y usa su cuota).
    - Si no, intenta copiar con la Service Account (solo funciona con cuentas
      creadas antes del 15/04/2025) y agrega la fila al registro desde acá.
    """
    email_cliente = (email_cliente or "").strip().lower()
    nombre_cliente = (nombre_cliente or "").strip()

    if alta_solo_en_base():
        return alta_en_base(nombre_cliente, email_cliente)

    if alta_por_webapp_configurada():
        try:
            resp = requests.post(
                get_setting("ALTA_WEBAPP_URL"),
                data=json.dumps({"token": get_setting("ALTA_TOKEN"), "nombre": nombre_cliente, "email": email_cliente}),
                headers={"Content-Type": "text/plain"},  # evita el preflight; Apps Script lee postData.contents
                timeout=90,
            )
            try:
                return resp.json()
            except ValueError:
                return {
                    "success": False,
                    "error": "La app web no devolvió JSON. Revisá que esté implementada con "
                             "'Quién tiene acceso: Cualquier persona' y que la URL termine en /exec.",
                }
        except requests.RequestException as e:
            return {"success": False, "error": f"No se pudo contactar a la app web de alta: {e}"}

    # Plan B: Service Account
    resultado = clonar_hoja_cliente(nombre_cliente, email_cliente, template_id)
    if not resultado.get("success"):
        if "storage quota" in str(resultado.get("error", "")).lower():
            resultado["error"] = (
                "La Service Account no puede crear archivos (no tiene cuota de Drive). "
                "Configurá la app web de alta (apps_script/alta_clientes.gs) y las claves "
                "ALTA_WEBAPP_URL y ALTA_TOKEN."
            )
        return resultado

    if get_registry_id():
        try:
            from src.data import obtener_repositorio
            obtener_repositorio().agregar_cliente(email_cliente, nombre_cliente, resultado["sheet_id"])
        except Exception as e:
            resultado["warning"] = f"La hoja se creó pero no se pudo agregar al registro: {e}"
    return resultado
