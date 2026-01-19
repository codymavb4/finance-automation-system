from datetime import datetime
import re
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
            
        # 2. Procesamiento Masivo con IA
        ai_results = []
        if rows_for_llm:
            try:
                print(f"🧠 Enviando {len(rows_for_llm)} transacciones a Gemini...")
                if self.llm_parser.is_active():
                    ai_results = self.llm_parser.parse_batch(rows_for_llm)
                else:
                    print("⚠️ LLM Inactivo (Sin Key). Saltando a fallback manual.")
            except Exception as e:
                print(f"⚠️ Error Crítico en IA: {e}")
            
            # --- FALLBACK SYSTEM ---
            if not ai_results:
                print("⚠️ Activando Protocolo de Emergencia (Regex Fallback)...")
                # Si falló la IA o no hay Key, usamos regex básico para no perder datos
                for raw_text in rows_for_llm:
                     fallback_row = self._fallback_parse_raw(raw_text)
                     if fallback_row:
                         # Formato compatible con el bucle de abajo
                         ai_results.append(fallback_row)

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

    def _fallback_parse_raw(self, text: str) -> Dict[str, Any]:
        """
        Extracción de emergencia basada en RegEx simple.
        Busca el número más grande y lo toma como monto.
        """
        try:
            # 1. Buscar todos los numeros
            matches = re.finditer(r'(?:\$)?(\d+(?:[.,]\d+)?)', text)
            candidates = []
            
            for match in matches:
                num_str = match.group(1)
                # Normalizar "1.000,50" -> 1000.50
                clean_num = num_str.replace('.', '').replace(',', '.') if ',' in num_str and '.' in num_str else num_str.replace(',', '.')
                try:
                    val = float(clean_num)
                    # Filtramos años 
                    if not (2020 < val < 2030):
                        candidates.append((val, match.group(0)))
                except: pass
            
            if not candidates:
                return {} # No se encontró monto

            # 2. Elegir el mayor (asumimos que es el precio)
            candidates.sort(key=lambda x: x[0], reverse=True)
            best_val, best_str = candidates[0]
            
            # 3. Limpiar descripción
            desc = text.replace(best_str, '', 1).strip()
            desc = re.sub(r'\s+', ' ', desc).strip()
            if not desc: desc = "Gasto Varios"

            return {
                "descripcion": desc,
                "monto": best_val,
                "categoria": "Varios (Fallback)",
                "tipo": "Gasto"
            }
        except Exception as e:
            print(f"Error Fallback Regex: {e}")
            return {}