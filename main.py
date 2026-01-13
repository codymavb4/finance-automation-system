import os
import json
import gspread
import pandas as pd
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

# 1. Configuración Inicial
# Carga variables de entorno del archivo .env (solo para pruebas locales)
load_dotenv()

def get_credentials():
    """Obtiene las credenciales desde la variable de entorno segura."""
    json_creds = os.getenv("GCP_SERVICE_ACCOUNT_JSON")
    if not json_creds:
        raise ValueError("❌ Error Crítico: No se encontró la variable de entorno 'GCP_SERVICE_ACCOUNT_JSON'.")
    
    try:
        creds_dict = json.loads(json_creds)
        scope = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive"
        ]
        return Credentials.from_service_account_info(creds_dict, scopes=scope)
    except json.JSONDecodeError:
        raise ValueError("❌ Error: La variable GCP_SERVICE_ACCOUNT_JSON no tiene un formato JSON válido.")

def main():
    print("🚀 Iniciando Bot Financiero...")
    
    try:
        # 2. Autenticación
        creds = get_credentials()
        client = gspread.authorize(creds)
        print("✅ Autenticación exitosa con Google Cloud.")

        # 3. Conexión a la Hoja (CAMBIA ESTO POR EL NOMBRE DE TU HOJA REAL)
        SHEET_NAME = "Finance_Automation_Test" 
        try:
            sh = client.open(SHEET_NAME)
            worksheet = sh.sheet1
        except gspread.exceptions.SpreadsheetNotFound:
            print(f"⚠️ No se encontró la hoja '{SHEET_NAME}'. Creándola ahora...")
            sh = client.create(SHEET_NAME)
            worksheet = sh.sheet1
            # Importante: Compartir la nueva hoja con tu email personal para que la veas
            # sh.share('tu_email@gmail.com', perm_type='user', role='owner') 

        # 4. Lógica con Pandas (Requisito del Agente)
        print(f"📂 Leyendo datos de: {SHEET_NAME}")
        data = worksheet.get_all_records()
        df = pd.DataFrame(data)

        # 5. Manejo de Hoja Vacía (Requisito del Agente)
        if df.empty:
            print("⚠️ La hoja está vacía. Generando datos dummy para inicializar...")
            dummy_data = [
                ["Date", "Revenue", "Expense", "Profit"],  # Encabezados
                ["2024-01-01", 1000, 500, 500],
                ["2024-01-02", 1500, 400, 1100]
            ]
            worksheet.update(values=dummy_data, range_name='A1')
            print("✅ Datos dummy escritos exitosamente.")
        else:
            print("📊 Análisis de Datos Actual:")
            print(df.head())
            print(f"💰 Total Ingresos: ${df['Revenue'].sum() if 'Revenue' in df.columns else 0}")

    except Exception as e:
        print(f"❌ Ocurrió un error inesperado: {e}")

if __name__ == "__main__":
    main()