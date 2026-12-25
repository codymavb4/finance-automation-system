import os

import json
import typing_extensions as typing
from typing import List, Dict, Any, Optional
from datetime import datetime

from src.logic.private_content import parser_rules

from src.logic.modelos_ia import MODELO_GEMINI_POR_DEFECTO, CadenaModelos

# Modelo fijo y con nombre: el alias "gemini-flash-latest" dejó de existir (14/12/2026).
# Los modelos se eligen con el secret MODELOS_IA (ver src/logic/modelos_ia.py); sin él,
# Gemini con GEMINI_MODEL o este modelo.
MODELO_POR_DEFECTO = MODELO_GEMINI_POR_DEFECTO


class LLMTransactionParser:
    def __init__(self, config, rapido: bool = False, medidor=None, cadena: Optional[CadenaModelos] = None):
        """
        rapido=True: la carga en la app web, donde el usuario espera (timeout corto,
        plazo total y Gemini sin razonamiento extendido). El bot usa el modo normal.
        medidor: guarda cada intento en llamadas_ia (ver RepositorioDatos.registrar_llamada_ia).
        """
        self.config = config
        self.api_key = config.GOOGLE_API_KEY
        self.rapido = rapido
        self.cadena = cadena or CadenaModelos(rapido=rapido, medidor=medidor, leer=self._leer)
        primero = self.cadena.modelos[0] if self.cadena.modelos else None
        self.model_name = primero.nombre if primero else MODELO_POR_DEFECTO

    def _leer(self, clave: str) -> str:
        """La clave de Gemini sale del config (como siempre); el resto, de secrets/.env."""
        if clave in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            return self.api_key or ""
        from src.services.secrets_helper import get_setting
        return get_setting(clave)

    def _generate_json(self, prompt: str, tarea: str = "movimientos") -> Any:
        """JSON (ya interpretado) de la primera respuesta válida de la cadena de modelos."""
        return self.cadena.generar_json(prompt, tarea=tarea)

    def parse_batch(self, raw_rows: List[Any]) -> List[Dict[str, Any]]:
        """
        raw_rows: lista de {"id": int, "texto": str} (o de strings, por compatibilidad).
        Cada objeto devuelto incluye el "id" del texto del que salió, para poder
        asignarle su fecha/hora de carga.
        """
        if not self.is_active() or not raw_rows:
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
             Corregí errores de tipeo OBVIOS ("asafo" -> "Asado", "nafra" -> "Nafta").
             Si no estás seguro de qué quiso escribir, dejá la palabra como vino.
           - "correcciones": lista de las palabras que corregiste en la descripción, cada una
             {{"de": como la escribió el usuario, "a": como la dejaste}}. [] si no corregiste nada.
           - "correccion_dudosa": true si alguna palabra parece mal escrita pero no estás seguro
             (y por eso la dejaste como vino); si no, false.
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
            {{ "id": 3, "descripcion": "Venta Usd", "amount": 50, "categoria": "Ahorro e Inversion", "tipo": "Ingreso", "is_investment": true, "operacion": "venta", "tipo_activo": "Dolar Blue", "simbolo": null, "cantidad": null, "precio_unitario": null, "input_currency": "USD", "rate_type": "blue", "explicit_rate": null, "correcciones": [], "correccion_dudosa": false }},
            {{ "id": 4, "descripcion": "Asado", "amount": 2000, "categoria": "Salidas", "tipo": "Gasto", "is_investment": false, "operacion": null, "tipo_activo": null, "simbolo": null, "cantidad": null, "precio_unitario": null, "input_currency": "ARS", "rate_type": null, "explicit_rate": null, "correcciones": [{{"de": "asafo", "a": "asado"}}], "correccion_dudosa": false }}
        ]
        """

        # Si todos los modelos fallan, el error sube con la causa de cada uno y el
        # processor no guarda nada.
        parsed_data = self._generate_json(prompt, tarea="movimientos")
        # None = la respuesta no tiene el formato pedido (falla del modelo); [] = respuesta válida sin movimientos
        return parsed_data if isinstance(parsed_data, list) else None

    def _get_categories_string(self) -> str:
        all_cats = set(self.config.PRIORITY_KEYWORDS.values())
        all_cats.update(self.config.STANDARD_KEYWORDS.values())
        return ", ".join(sorted(list(all_cats)))
    
    def is_active(self) -> bool:
        return self.cadena.activa()

    def parse_goals(self, raw_rows: List[str]) -> List[Dict[str, Any]]:
        if not self.is_active() or not raw_rows:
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
            parsed_data = self._generate_json(prompt, tarea="metas")
            return parsed_data if isinstance(parsed_data, list) else []
        except Exception as e:
            print(f"(!) Error de la IA con las metas: {e}")
            return []
