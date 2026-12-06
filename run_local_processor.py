import sys
import os

# Ensure src is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.app import FinanceApp

def run_manual():
    print("🚀 Iniciando Procesamiento Manual (Local .env)...")
    print("ℹ️  Esto procesará la hoja configurada en tu archivo .env")
    from src.logic.private_content import describe_sources
    print(f"ℹ️  {describe_sources()}")
    
    try:
        # Al no pasar custom_config, FinanceApp carga Settings() que lee .env
        app = FinanceApp()
        app.run()
        print("\n✅ Proceso manual finalizado.")
    except Exception as e:
        print(f"\n❌ Error durante el proceso: {e}")

if __name__ == "__main__":
    run_manual()
