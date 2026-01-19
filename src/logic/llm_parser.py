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
            print("⚠️ ADVERTENCIA: No se encontró GOOGLE_API_KEY. El modo LLM estará desactivado.")
            return

        genai.configure(api_key=self.api_key)
        
        # Usamos el modelo Flash por velocidad y eficiencia
        self.model = genai.GenerativeModel('gemini-flash-latest') 

    def parse_batch(self, raw_rows: List[str]) -> List[Dict[str, Any]]:
        """
        Envía un lote de textos al LLM y devuelve una lista de diccionarios parseados.
        """
        if not self.api_key:
            return []

        if not raw_rows:
            return []

        # Construcción del Prompt con Contexto Rico
        categories_context = self._get_categories_string()
        
        prompt = f"""
        Eres un Experto Contador Argentino con especialidad en categorización de gastos personales.
        Tu misión es analizar una lista de transacciones informales (jerga argentina) y convertirlas a JSON estructurado.

        ### REGLAS DE ORO:
        1. **Monto:** Extrae el valor monetario principal. 
           - Si dice "20 USD a 30000", el monto es 30000 (el total en pesos/moneda local).
           - Si dice "15k", significa 15000. 
           - Ignora números que sean cantidades de items (ej: "2 hamburguesas 5000" -> Monto 5000).
        2. **Categoría:** Usa ESTRICTAMENTE una de las siguientes categorías basándote en el contexto:
           {categories_context}
           - Si no encaja en ninguna, usa "Varios".
        3. **Tipo:** "Ingreso" (si recibo plata) o "Gasto" (si pago).
        4. **Descripción:** Limpia el texto original para que sea breve y profesional (Title Case).

        ### INPUT (Lista de transacciones):
        {json.dumps(raw_rows, indent=2)}

        ### OUTPUT ESPERADO:
        Responde SOLAMENTE con una lista de objetos JSON válida, sin markdown extra.
        Formato: [{{ "original": "...", "descripcion": "...", "monto": 123.00, "categoria": "...", "tipo": "..." }}]
        """

        try:
            # Generación
            response = self.model.generate_content(
                prompt,
                generation_config=genai.GenerationConfig(
                    response_mime_type="application/json"
                )
            )
            
            # Parsing de respuesta
            parsed_data = json.loads(response.text)
            
            # Validación básica
            if isinstance(parsed_data, list):
                return parsed_data
            else:
                return []
                
        except Exception as e:
            print(f"(!) Error consultando a Gemini: {e}")
            return []

    def _get_categories_string(self) -> str:
        """Genera un listado de categorías únicas basado en la config del usuario."""
        # Unificamos categorías de estándar y prioridad
        all_cats = set(self.config.PRIORITY_KEYWORDS.values())
        all_cats.update(self.config.STANDARD_KEYWORDS.values())
        return ", ".join(sorted(list(all_cats)))
    
    def is_active(self) -> bool:
        return bool(self.api_key)
