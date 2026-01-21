import google.generativeai as genai
import json
import typing_extensions as typing
from typing import List, Dict, Any, Optional
from datetime import datetime

class LLMTransactionParser:
    def __init__(self, config):
        self.config = config
        self.api_key = config.GOOGLE_API_KEY
        
        if not self.api_key:
            return

        genai.configure(api_key=self.api_key)
        self.model = genai.GenerativeModel('gemini-flash-latest') 

    def parse_batch(self, raw_rows: List[str]) -> List[Dict[str, Any]]:
        if not self.api_key or not raw_rows:
            return []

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
        
        2. **Categorización Inteligente (Prioridad Máxima):**
           - NO uses "Varios" a menos que sea realmente imposible de clasificar.
           - Si es un supermercado (Coto, Dia, Jumbo, Chino) -> "Supermercado".
           - Si es una billetera virtual o banco (MercadoPago, Brubank) sin más contexto -> "Transferencias/Ahorro" o "Ingresos" según el signo, pero busca contexto primero.
           - Marcas conocidas: Analiza qué venden (Adidas -> Ropa, Shell -> Transporte/Combustible).

        3. **Formato de Salida:**
           - "descripcion": Texto limpio, breve, Title Case. Elimina montos y palabras funcionales del texto original.
           - "monto": Número flotante positivo (el signo lo decide el procesador, dame siempre el valor absoluto).
           - "categoria": Exactamente una de la lista provista.
           - "tipo": "Ingreso" o "Gasto".
           - "is_investment": Boolean (true si es compra de Activos: Dolar, Cedears, Plazo Fijo, Crypto).
           - "tipo_activo": String o null. Valores válidos: "Dolar Blue", "Dolar MEP", "Dolar Oficial", "Plazo Fijo", "CEDEAR", "Crypto", "Acciones". Si no es inversión, null.
           - "moneda_origen": "ARS" o "USD".

        ### INPUT (Raw Data):
        {json.dumps(raw_rows, indent=2)}

        ### OUTPUT (JSON ONLY):
        Devuelve puramente un Array de Objetos JSON. Sin markdown, sin explicaciones.
        Ejemplo: [
            {{ "descripcion": "Coto Compra Semanal", "monto": 45000.50, "categoria": "Supermercado", "tipo": "Gasto", "is_investment": false, "tipo_activo": null, "moneda_origen": "ARS" }},
            {{ "descripcion": "Compra Dolar Blue", "monto": 20000.00, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "tipo_activo": "Dolar Blue", "moneda_origen": "ARS" }}
        ]
        """

        try:
            response = self.model.generate_content(
                prompt,
                generation_config=genai.GenerationConfig(
                    response_mime_type="application/json"
                )
            )
            
            parsed_data = json.loads(response.text)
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

        prompt = f"""
        Rol: Eres un Asistente Financiero experto.
        Tu tarea es extraer METAS FINANCIERAS de textos informales.
        
        INPUT:
        {json.dumps(raw_rows, indent=2)}

        REGLAS:
        1. Identifica el OBJETIVO (qué quiere comprar/hacer).
        2. Identifica el MONTO TOTAL (el valor objetivo).
        3. Identifica la FECHA OBJETIVO (cuándo quiere lograrlo).
           - Si dice "fin de año", asume 31/12 del año actual (o sig si estamos cerca).
           - Si dice "enero 2026", asume fin de mes o día 1, formato YYYY-MM-DD.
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
            response = self.model.generate_content(
                prompt,
                generation_config=genai.GenerationConfig(
                    response_mime_type="application/json"
                )
            )
            parsed_data = json.loads(response.text)
            return parsed_data if isinstance(parsed_data, list) else []
        except Exception as e:
            print(f"(!) Error Gemini Goals: {e}")
            return []
