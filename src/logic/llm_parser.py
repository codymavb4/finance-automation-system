import os

from google import genai
from google.genai import types
import json
import typing_extensions as typing
from typing import List, Dict, Any, Optional
from datetime import datetime

from src.logic.private_content import parser_rules

# Modelo fijo y con nombre: el alias "gemini-flash-latest" dejó de existir (14/12/2026)
# y el bot falló sin que cambiara nada del código. Para cambiarlo sin tocar código:
# variable GEMINI_MODEL (en GitHub: Settings → Secrets and variables → Actions → Variables).
MODELO_POR_DEFECTO = "gemini-3.8-flash"

class LLMTransactionParser:
    def __init__(self, config, rapido: bool = False):
        """
        rapido=True: sin razonamiento extendido (thinking_budget=0). Lo usa la carga
        en la app web, donde el usuario espera: ~5 s en vez de 1-3 minutos (18/12/2026).
        El bot nocturno usa el modo normal, que entiende mejor la jerga.
        """
        self.config = config
        self.api_key = config.GOOGLE_API_KEY
        self.rapido = rapido
        
        self.client = None
        self.model_name = (os.getenv("GEMINI_MODEL") or "").strip() or MODELO_POR_DEFECTO

        if not self.api_key:
            return

        self.client = genai.Client(api_key=self.api_key)

    def _generate_json(self, prompt: str) -> str:
        """Una llamada a Gemini que devuelve JSON (texto)."""
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                thinking_config=types.ThinkingConfig(thinking_budget=0) if self.rapido else None,
            ),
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
        reglas, _origen = parser_rules()  # contenido privado (o ejemplo genérico)

        # El prompt tiene dos partes:
        #  - REGLAS: privadas, son las que entienden la jerga argentina (src/logic/private_content.py)
        #  - CONTRATO: público, define el JSON que espera processor.py. No depende de las reglas.
        prompt = f"""
{reglas}

        ### CATEGORÍAS AUTORIZADAS (usar exactamente una):
        [{categories_context}]

        ### FORMATO DE SALIDA (obligatorio):
           - "id": el MISMO "id" del texto de entrada del que sale el movimiento (número entero). Obligatorio.
           - "descripcion": Texto limpio, breve, Title Case. Elimina montos y palabras funcionales.
           - "categoria": Exactamente una de la lista provista.
           - "tipo": "Ingreso" o "Gasto".
           - "is_investment": Boolean (true si es compra o venta de Activos: Dolar, Cedears, Crypto).
           - "operacion": "compra" o "venta" (solo si is_investment; si no, null). "Vendí 50 dólares" es venta.
           - "tipo_activo": String o null. Valores: "Dolar Blue", "Dolar MEP", "Dolar Oficial", "CEDEAR", "Crypto".
           - "simbolo": Solo para CEDEAR y Crypto: el símbolo en mayúsculas ("AAPL", "KO", "MELI", "BTC", "ETH", "USDT").
             Si el texto no dice cuál es con seguridad, null. NUNCA adivines un símbolo.
           - "cantidad": Solo para CEDEAR y Crypto: cuántas unidades (10 cedears, 0.01 BTC), siempre positiva.
             Si el texto no lo dice, null. NUNCA la calcules ni la inventes.
           - "precio_unitario": Solo para CEDEAR y Crypto: precio de UNA unidad en input_currency, si el texto lo dice; si no, null.
           - "input_currency": "USD" o "ARS".
           - "amount": Número flotante (el valor numérico que dijo el usuario). Para CEDEAR y Crypto, el TOTAL
             de la operación (no la cantidad de unidades); si el texto solo dice unidades y precio unitario, 0.
           - "rate_type": "blue", "mep", "oficial", "cripto" (o null).
           - "explicit_rate": Número flotante: cotización del DÓLAR si el usuario la dijo (sino null). No es el precio de un CEDEAR.

        ### INPUT (Raw Data): array de objetos con "id" y "texto".
        {json.dumps(items, indent=2, ensure_ascii=False)}

        ### OUTPUT (JSON ONLY):
        Devuelve puramente un Array de Objetos JSON. Ejemplo:
        [
            {{ "id": 0, "descripcion": "Compra Usd Ahorro", "amount": 100, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "operacion": "compra", "tipo_activo": "Dolar Blue", "simbolo": null, "cantidad": null, "precio_unitario": null, "input_currency": "USD", "rate_type": "blue", "explicit_rate": null }},
            {{ "id": 1, "descripcion": "Compra Oficial", "amount": 20000, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "operacion": "compra", "tipo_activo": "Dolar Oficial", "simbolo": null, "cantidad": null, "precio_unitario": null, "input_currency": "ARS", "rate_type": "oficial", "explicit_rate": 1470 }},
            {{ "id": 2, "descripcion": "Compra Cedears Apple", "amount": 150000, "categoria": "Ahorro e Inversion", "tipo": "Gasto", "is_investment": true, "operacion": "compra", "tipo_activo": "CEDEAR", "simbolo": "AAPL", "cantidad": 10, "precio_unitario": null, "input_currency": "ARS", "rate_type": null, "explicit_rate": null }},
            {{ "id": 3, "descripcion": "Venta Usd", "amount": 50, "categoria": "Ahorro e Inversion", "tipo": "Ingreso", "is_investment": true, "operacion": "venta", "tipo_activo": "Dolar Blue", "simbolo": null, "cantidad": null, "precio_unitario": null, "input_currency": "USD", "rate_type": "blue", "explicit_rate": null }}
        ]
        """

        # Si Gemini falla, el error sube con su causa real (modelo inexistente, límite de uso,
        # JSON roto) y el processor no guarda nada. Antes se tragaba y decía "¿caída o límite?".
        try:
            parsed_data = json.loads(self._generate_json(prompt))
        except Exception as e:
            raise RuntimeError(f"Gemini ({self.model_name}): {e}") from e
        return parsed_data if isinstance(parsed_data, list) else []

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
