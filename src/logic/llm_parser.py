import os

from google import genai
from google.genai import types
import json
import typing_extensions as typing
from typing import List, Dict, Any, Optional
from datetime import datetime

class LLMTransactionParser:
    def __init__(self, config):
        self.config = config
        self.api_key = config.GOOGLE_API_KEY
        
        self.client = None
        # Modelo configurable sin tocar código (GEMINI_MODEL); por defecto, el último Flash
        self.model_name = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

        if not self.api_key:
            return

        self.client = genai.Client(api_key=self.api_key)

    def _generate_json(self, prompt: str) -> str:
        """Una llamada a Gemini que devuelve JSON (texto)."""
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        return response.text

    def parse_batch(self, raw_rows: List[Any]) -> List[Dict[str, Any]]:
        """
        raw_rows: lista de {"id": int, "texto": str} (o de strings, por compatibilidad).
        Cada objeto devuelto incluye el "id" del texto del que salió, para poder
        asignarle su fecha/hora de carga.
        """
        if not self.api_key or not raw_rows:
            return []

        items = [
            r if isinstance(r, dict) else {"id": i, "texto": str(r)}
            for i, r in enumerate(raw_rows)
        ]

        categories_context = self._get_categories_string()
        
         # Prompt Engineering Avanzado
        prompt = f"""
        Rol: Eres un Contador Público Argentino Senior experto en categorización de gastos y finanzas personales.
        Tu trabajo es interpretar un listado de movimientos financieros informales (escritos en jerga argentina o natural) y estructurarlos en formato JSON estricto.

        ### TUS HERRAMIENTAS - CATEGORÍAS VÁLIDAS:
        Debes clasificar CADA movimiento en la categoría que MEJOR encaje conceptualmente de la siguiente lista.
        Usa tu razonamiento semántico (ej: "Burguer King" -> Comida rápida -> "Salidas" o "Delivery").
        
        LISTA DE CATEGORÍAS AUTORIZADAS:
        [{categories_context}]

        ### REGLAS DE INTERPRETACIÓN (ARGENTINA):
        1. **Monto y Moneda:**
           - Prioriza siempre el MONTO TOTAL del gasto.
           - "15k" o "15 lucas" = 15000.
           - "1 palo" = 1000000.
           - "5 gambas" = 500.
           - Si dice "20 USD a 980", el gasto real es en pesos (20 * 980), calcula el total.
           - **IMPORTANTE:** Si dice "Dolar" a secas (sin "Blue", "MEP", "Turista"), asume **Dolar Oficial** (`rate_type: "oficial"`).
        
        2. **Categorización Inteligente (Prioridad Máxima):**
           - NO uses "Varios" a menos que sea realmente imposible de clasificar.
           - Si es un supermercado (Coto, Dia, Jumbo, Chino) -> "Supermercado".
           - Si es una billetera virtual o banco (MercadoPago, Brubank) sin más contexto -> "Transferencias/Ahorro" o "Ingresos" según el signo, pero busca contexto primero.
           - Marcas conocidas: Analiza qué venden (Adidas -> Ropa, Shell -> Transporte/Combustible).

        3. **Formato de Salida:**
           - "id": el MISMO "id" del texto de entrada del que sale el movimiento (número entero). Obligatorio.
           - "descripcion": Texto limpio, breve, Title Case. Elimina montos y palabras funcionales.
           - "categoria": Exactamente una de la lista provista.
           - "tipo": "Ingreso" o "Gasto".
           - "is_investment": Boolean (true si es compra de Activos: Dolar, Cedears, Crypto).
           - "tipo_activo": String o null. Valores: "Dolar Blue", "Dolar MEP", "Dolar Oficial", "CEDEAR", "Crypto".
           - "input_currency": "USD" o "ARS".
           - "amount": Número flotante (el valor numérico que dijo el usuario).
           - "rate_type": "blue", "mep", "oficial" (o null).
           - "explicit_rate": Número flotante (si especificó cotización, sino null).

        ### INPUT (Raw Data): array de objetos con "id" y "texto".
        {json.dumps(items, indent=2, ensure_ascii=False)}

        ### OUTPUT (JSON ONLY):
        Devuelve puramente un Array de Objetos JSON. Ejemplo:
        [
            {{ "id": 0, "descripcion": "Compra Usd Ahorro", "amount": 100, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "tipo_activo": "Dolar Blue", "input_currency": "USD", "rate_type": "blue", "explicit_rate": null }},
            {{ "id": 1, "descripcion": "Compra Oficial", "amount": 20000, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "tipo_activo": "Dolar Oficial", "input_currency": "ARS", "rate_type": "oficial", "explicit_rate": 1470 }}
        ]
        """

        try:
            parsed_data = json.loads(self._generate_json(prompt))
            return parsed_data if isinstance(parsed_data, list) else []
                
        except Exception as e:
            print(f"(!) Error API Gemini: {e}")
            return []

    def _get_categories_string(self) -> str:
        all_cats = set(self.config.PRIORITY_KEYWORDS.values())
        all_cats.update(self.config.STANDARD_KEYWORDS.values())
        return ", ".join(sorted(list(all_cats)))
    
    def is_active(self) -> bool:
        return bool(self.api_key)

    def parse_goals(self, raw_rows: List[str]) -> List[Dict[str, Any]]:
        if not self.api_key or not raw_rows:
            return []

        current_date_str = datetime.now().strftime("%Y-%m-%d")
        
        prompt = f"""
        Rol: Eres un Asistente Financiero experto.
        Tu tarea es extraer METAS FINANCIERAS de textos informales.
        
        CONTEXTO TEMPORAL: Hoy es {current_date_str}.
        
        INPUT:
        {json.dumps(raw_rows, indent=2)}

        REGLAS:
        1. Identifica el OBJETIVO (qué quiere comprar/hacer).
        2. Identifica el MONTO TOTAL (el valor objetivo).
        3. Identifica la FECHA OBJETIVO (cuándo quiere lograrlo).
           - 🔥 REGLA DE ORO DE FECHAS:
             * Si menciona "Diciembre", "Navidad", "fin de año" SIN AÑO, asume el año actual ({current_date_str[:4]}).
             * SOLO SI la fecha resultante ya pasó hoy ({current_date_str}), entonces usa el AÑO SIGUIENTE.
             * JAMÁS devuelvas una fecha del pasado (ej: 2024 si estamos en 2026).
           - Si dice "enero 2027", respeta el año.
           - Si no hay fecha, deja string vacío "".

        OUTPUT JSON OBLIGATORIO:
        Un array de objetos con:
        - "nombre": string (ej: "Viaje Disney")
        - "monto": number (ej: 5000)
        - "fecha": string (YYYY-MM-DD)

        Ejemplo Output:
        [ {{ "nombre": "Cambiar Auto", "monto": 15000000, "fecha": "2026-06-30" }} ]
        """

        try:
            parsed_data = json.loads(self._generate_json(prompt))
            return parsed_data if isinstance(parsed_data, list) else []
        except Exception as e:
            print(f"(!) Error Gemini Goals: {e}")
            return []
