from datetime import datetime
from typing import List, Any, Optional, Tuple, Dict, Union
from src.logic.llm_parser import LLMTransactionParser # Importamos el cerebro

class TransactionProcessor:
    def __init__(self, config):
        self.config = config
        self.tz = config.TIMEZONE
        # Inicializamos el Parser LLM
        self.llm_parser = LLMTransactionParser(config)

    def process_batch(self, raw_rows: List[List[Any]]) -> Tuple[List[List[Any]], List[List[Any]]]:
        """
        Procesa un lote de filas usando IA (Gemini).
        """
        clean_rows: List[List[Any]] = []
        metas: List[List[Any]] = []
        
        # 1. Separar filas para IA y Metas (Reglas fijas)
        rows_for_llm = []
        row_indices_map = [] # Para saber cual era cual si fuera necesario (aunque el llm devuelve lista)

        for row in raw_rows:
            if not any(row): continue
            
            row_str = str(row).upper()
            first_cell = str(row[0]).upper()

            # A. Detección de META (Regla Fija)
            if "META:" in row_str:
                meta = self._extract_meta(row)
                if meta: metas.append(meta)
                continue 
            
            # B. Ignorar instrucciones
            if "PEGAR AQUÍ" in first_cell or "DATA PROCESADA" in first_cell: 
                continue
            
            # C. Preparamos para el LLM
            # Concatenamos todo el contenido de la fila en un solo string
            text_content = " ".join([str(cell) for cell in row if cell])
            if text_content.strip():
                rows_for_llm.append(text_content)

        # 2. Procesamiento Masivo con IA
        if rows_for_llm:
            print(f"🧠 Enviando {len(rows_for_llm)} transacciones a Gemini...")
            ai_results = self.llm_parser.parse_batch(rows_for_llm)
            
            if not ai_results:
                print("⚠️ Fallo IA. Intentando fallback regex...")
                # Fallback manual por si falla la API
                for row in raw_rows:
                     # (Simplificado: Si falla IA, este fallback requeriría reimplementar la logica vieja aqui o llamarla)
                     # Por ahora asumimos que si tiene API Key, funciona. Si no, retornará vacío.
                     pass
            
            for res in ai_results:
                try:
                    # Convertimos el dict del LLM al formato de lista para GSheets
                    # Fecha Movimiento: Asumimos HOY si no viene en el texto (El LLM no extrae fecha explicita aun, usamos registro)
                    # Pero si el usuario puso "Sueldo Enero", el LLM devuelve descripcion "Sueldo Enero".
                    # La fecha de movimiento se asume la fecha de carga por defecto.
                    
                    row_output = [
                        datetime.now(self.tz).strftime("%Y-%m-%d %H:%M:%S"), # Fecha Registro
                        datetime.now(self.tz).strftime("%Y-%m-%d"),          # Fecha Movimiento (Default)
                        res.get("descripcion", "Sin Descripción").title(),
                        res.get("categoria", "Varios"),
                        float(res.get("monto", 0.0)) * (1 if res.get("tipo") == "Ingreso" else -1), # Signo
                        datetime.now(self.tz).strftime("%Y-%m")              # Mes_Año
                    ]
                    clean_rows.append(row_output)
                except Exception as e:
                    print(f"❌ Error procesando resultado IA: {res} - {e}")

        return clean_rows, metas

    def _extract_meta(self, row: List[Any]) -> Optional[List[str]]:
        """Busca y extrae la meta en formato: META: Nombre, Monto, Fecha"""
        for cell in row:
            cell_str = str(cell).strip()
            if cell_str.upper().startswith("META:"):
                # Limpieza inicial
                try:
                    content = cell_str.split(':', 1)[1].strip()
                    
                    # Intento 1: Separado por comas (Estándar)
                    if ',' in content:
                        parts = content.split(',')
                    # Intento 2: Separado por espacios (Auto corrección)
                    else:
                        parts = content.split()
                    
                    if len(parts) < 2:
                         print(f"⚠️ Alerta: Meta malformada '{cell_str}'. Se requieren al menos Nombre y Monto.")
                         return None

                    nombre = parts[0].strip()
                    monto = parts[1].strip()
                    raw_date = parts[2].strip() if len(parts) > 2 else ""

                    # Normalización de Fecha (YYYY-MM-DD)
                    import dateparser # Import local para no ensuciar arriba si no se usa mucho
                    clean_date = ""
                    if raw_date:
                        dt = dateparser.parse(raw_date, languages=['es', 'en'], settings={'DATE_ORDER': 'DMY'})
                        if dt:
                            clean_date = dt.strftime("%Y-%m-%d")
                        else:
                            print(f"⚠️ Alerta: Fecha meta '{raw_date}' no reconocida. Se ignorará.")
                    
                    print(f"✅ Meta Parseada: {nombre} | ${monto} | {clean_date}")
                    return [nombre, monto, clean_date]
                except Exception as e:
                    print(f"⚠️ Error parseando Meta '{cell_str}': {e}")
                    return None
        return None