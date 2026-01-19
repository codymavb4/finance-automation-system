import sys
import os
import json

# Add project root to path
sys.path.append(os.getcwd())

from src.settings import Settings
from src.services.google_sheets import GoogleSheetClient
from src.logic.processor import TransactionProcessor

def diagnose():
    print("\n" + "="*50)
    print(" >>> DIAGNOSTICO DE PIPELINE <<<")
    print("="*50 + "\n")

    # 1. Configuración
    print("[1] Cargando Settings...")
    try:
        settings = Settings()
        print(f"    (OK) Source: {settings.CONFIG_SOURCE}")
    except Exception as e:
        print(f"    (FAIL) Settings Init: {e}")
        return

    # 2. Inyección Manual para Test (Simulando main.py)
    # ID de Finance_Automation_Test (visible en screenshot o known)
    # Por defecto usamos el valor de settings si existe, sino pedimos input o usamos hardcoded
    # El usuario dijo "mi hoja Finance_Automation_Test"
    # Asumimos que es una de las de la lista en main.py o env
    
    # ID MANUAL: EconoTotal Client ID? O Admin ID?
    # El usuario dijo que es "CLIENTE_ECONOTOTAL" en Main.py -> "1Vr4CAxsM6UOHVfsh2I-Bm25SPplVWQBfSuxoCjCQi5Y"
    # O "JUAN_ADMIN" -> "1aVT-swpTypgMC202AffTfV125Dyi8-a0Y6EdrrScXYM"
    # Vamos a probar con la hoja que tenga acceso.
    
    target_sheet_id = "1aVT-swpTypgMC202AffTfV125Dyi8-a0Y6EdrrScXYM" # Default to Juan Admin
    # Si tenemos .env, intentamos usar ese
    if settings.SHEET_NAME and len(settings.SHEET_NAME) > 10:
        target_sheet_id = settings.SHEET_NAME
        print(f"    (INFO) Usando Sheet ID detectado: {target_sheet_id}")
    else:
        print(f"    (WARN) No se detectó Sheet ID, usando Default (Juan Admin): {target_sheet_id}")
    
    settings.SHEET_NAME = target_sheet_id

    # 3. Conexión a Google Sheets
    print("\n[2] Conectando a GSheets...")
    try:
        client = GoogleSheetClient(settings)
        print("    (OK) Cliente Conectado.")
    except Exception as e:
        print(f"    (FAIL) Connection Error: {e}")
        return

    # 4. Leer Borrador
    print("\n[3] Leyendo 'Borrador_Finanzas'...")
    try:
        ws_borr, raw_rows = client.read_borrador()
        print(f"    (OK) Filas Leídas: {len(raw_rows)}")
        print("    --- CONTENIDO CRUDO (Primeras 5 filas) ---")
        for i, row in enumerate(raw_rows[:5]):
            print(f"    Row {i+1}: {row}")
        print("    ------------------------------------------")
    except Exception as e:
        print(f"    (FAIL) Read Error: {e}")
        return

    # 5. Parsing (Processor)
    print("\n[4] Test de Procesamiento...")
    processor = TransactionProcessor(settings)
    
    clean_rows, metas = processor.process_batch(raw_rows)
    
    print(f"    (REZ) Filas Detectadas para Guardar: {len(clean_rows)}")
    if clean_rows:
        for r in clean_rows:
            print(f"      -> {r}")
    else:
        print("      (WARN) Ninguna fila fue considerada válida para guardar.")
        print("      Posibles causas: Filtro de 'Pegar aquí', filas vacías, o falta de datos requeridos.")

    print(f"    (REZ) Metas Detectadas: {len(metas)}")
    if metas:
        print(f"      -> {metas}")

    print("\n" + "="*50)
    print(" FIN DEL DIAGNOSTICO")
    print("="*50 + "\n")

if __name__ == "__main__":
    diagnose()
