import sys
import os
import json

# Add project root to path
sys.path.append(os.getcwd())

from src.settings import Settings
from src.logic.llm_parser import LLMTransactionParser

def test_llm():
    print("\n" + "="*50)
    print(" >>> TEST DE INTELIGENCIA ARTIFICIAL (GEMINI) <<<")
    print("="*50 + "\n")

    # 1. Cargar Settings
    try:
        settings = Settings()
        if not settings.GOOGLE_API_KEY:
            print("(!) GOOGLE_API_KEY no encontrada en .env.")
            print("    Agrega: GOOGLE_API_KEY=AIzaSy...")
            return
        print("(OK) API Key detectada.")
    except Exception as e:
        print(f"(!) Error cargando settings: {e}")
        return

    # 2. Inicializar Parser
    try:
        parser = LLMTransactionParser(settings)
        print("(OK) Parser Inicializado.")
    except Exception as e:
        print(f"(!) Error inicializando parser: {e}")
        return

    # 3. Casos de Prueba (Los del usuario)
    test_cases = [
        "Cine 11000",
        "Compra 20 USD MEP 30000",
        "Asado con los pibes 15k",
        "Sueldo Enero 2.500.000",
        "Uber al laburo 4500",
        "Carga sube 2k"
    ]
    
    print("\n>>> Enviando casos de prueba a Gemini...")
    for case in test_cases:
        print(f"   - {case}")

    # 4. Ejecución
    results = parser.parse_batch(test_cases)
    
    # 5. Resultados
    print("\n<<< RESULTADOS RECIBIDOS:")
    print("-" * 50)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    print("-" * 50)

    # Verificación
    if len(results) == len(test_cases):
        print("\n(OK) Se procesaron todos los casos.")
    else:
        print(f"\n(!) ALERTA: Se enviaron {len(test_cases)} y volvieron {len(results)}.")

if __name__ == "__main__":
    test_llm()
