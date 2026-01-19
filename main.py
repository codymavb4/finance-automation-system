import os
import time
from src.app import FinanceApp
from src.settings import Settings

# --- CONFIGURACIÓN DE CLIENTES ---
CLIENTS_TO_PROCESS = {
    "JUAN_ADMIN": "1aVT-swpTypgMC202AffTfV125Dyi8-a0Y6EdrrScXYM",
    "CLIENTE_ECONOTOTAL": "1Vr4CAxsM6UOHVfsh2I-Bm25SPplVWQBfSuxoCjCQi5Y",
}

def run_automation():
    print(">>> Iniciando Protocolo de Automatización...")
    
    first_client = True
    for client_name, sheet_id in CLIENTS_TO_PROCESS.items():
        if not first_client:
            print("\n... Esperando ciclo de enfriamiento (10s) ...")
            time.sleep(10)
        
        first_client = False
        
        print(f"\n[{client_name}] Procesando...")
        print(f"ID: {sheet_id[:10]}***")
        
        try:
            conf = Settings()
            conf.SHEET_NAME = sheet_id
            
            app = FinanceApp(custom_config=conf)
            app.run() 
            
            print(f"[OK] {client_name}: Actualización completa.")
            
        except Exception as e:
            print(f"[ERROR] Error en {client_name}: {e}")

    print("\n>>> Proceso finalizado.")

if __name__ == "__main__":
    run_automation()