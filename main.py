import os
from src.app import FinanceApp
from src.settings import Settings

# --- LISTA DE CLIENTES A AUTOMATIZAR ---
# Aquí defines quiénes quieres que el robot procese cada noche.
# Formato: "Nombre": "ID_DE_LA_HOJA"
CLIENTS_TO_PROCESS = {
    "JUAN_ADMIN": "1aVT-swpTypgMC202AffTfV125Dyi8-a0Y6EdrrScXYM",
    "CLIENTE_ECONOTOTAL": "1Vr4CAxsM6UOHVfsh2I-Bm25SPplVWQBfSuxoCjCQi5Y", # Hoja ID o Nombre "EconoTotal"
}

import time

def run_automation():
    print("🚀 Iniciando Protocolo de Automatización Masiva...")
    
    first_client = True
    for client_name, sheet_id in CLIENTS_TO_PROCESS.items():
        if not first_client:
            print("\n⏳ Esperando 10 segundos para el siguiente cliente...")
            time.sleep(10) # Reducido de 5 min a 10 seg (Optimización)
        
        first_client = False
        
        print(f"\n------------------------------------------------")
        print(f"🤖 Procesando cliente: {client_name}")
        print(f"📄 ID Hoja: {sheet_id[:10]}...") # Muestra solo el inicio por seguridad
        
        try:
            # 1. Creamos una configuración vacía
            conf = Settings()
            
            # 2. 💉 INYECCIÓN MANUAL: Le decimos al robot qué hoja usar
            # Esto evita que el sistema busque un usuario de Streamlit
            conf.SHEET_NAME = sheet_id
            
            # 3. Iniciamos la App pasando esta configuración específica
            app = FinanceApp(custom_config=conf)
            
            # 4. Ejecutamos el proceso
            app.run() 
            
            print(f"✅ Éxito: {client_name} actualizado correctamente.")
            
        except Exception as e:
            print(f"❌ Error procesando a {client_name}: {e}")
            # No hacemos 'raise' para que si falla uno, siga con los demás.

    print("\n------------------------------------------------")
    print("🏁 Automatización finalizada.")

if __name__ == "__main__":
    run_automation()