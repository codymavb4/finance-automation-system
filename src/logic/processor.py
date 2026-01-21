from datetime import datetime
import re
from typing import List, Any, Optional, Tuple, Dict
from src.logic.llm_parser import LLMTransactionParser
import dateparser
from src.services.dolar_api import DolarMarketService

class TransactionProcessor:
    def __init__(self, config):
        self.config = config
        self.tz = config.TIMEZONE
        self.llm_parser = LLMTransactionParser(config)
        self.dolar_service = DolarMarketService()

    def process_batch(self, raw_rows: List[List[Any]]) -> Tuple[List[List[Any]], List[List[Any]]]:
        clean_rows: List[List[Any]] = []
        metas: List[List[Any]] = []
        rows_for_llm = []
        goals_for_llm = []

        for row in raw_rows:
            if not any(row): continue
            
            row_str = str(row).upper()
            first_cell = str(row[0]).upper()

            # 🧠 Nueva Lógica Inteligente para Metas
            if "META" in row_str:
                text_content = " ".join([str(cell) for cell in row if cell])
                goals_for_llm.append(text_content)
                continue 
            
            if "PEGAR AQUÍ" in first_cell or "DATA PROCESADA" in first_cell: 
                continue
            
            text_content = " ".join([str(cell) for cell in row if cell])
            if text_content.strip():
                rows_for_llm.append(text_content)

        # --- 1. PROCESAR GASTOS (Normal) ---
        ai_results = []
        if rows_for_llm:
            try:
                print(f"[INFO] Procesando {len(rows_for_llm)} items...")
                if self.llm_parser.is_active():
                    ai_results = self.llm_parser.parse_batch(rows_for_llm)
                else:
                    print("[WARN] LLM Off. Usando Regex.")
            except Exception as e:
                print(f"[ERROR] Error IA: {e}")
            
            if not ai_results:
                for raw_text in rows_for_llm:
                     fallback_row = self._fallback_parse_raw(raw_text)
                     if fallback_row:
                         ai_results.append(fallback_row)

            for res in ai_results:
                try:
                    monto_abs = float(res.get("monto", 0.0))
                    tipo = res.get("tipo", "Gasto")
                    signo = 1 if tipo == "Ingreso" else -1
                    
                    # --- Lógica v3.7 Inversiones ---
                    is_invest = res.get("is_investment", False)
                    tipo_activo = res.get("tipo_activo") 
                    cantidad = 0.0
                    cotizacion = 0.0

                    if is_invest and tipo_activo:
                        # Calcular cantidad basada en cotización del día
                        # Asumimos compra de activo -> Usamos precio Venta del mercado (lo que te cuesta comprar)
                        cotizacion = self.dolar_service.get_rate(tipo_activo, "venta")
                        if cotizacion > 0:
                            cantidad = monto_abs / cotizacion
                        else:
                            # Fallback si no hay cotización (ej: pesos o error api)
                            cantidad = monto_abs
                            cotizacion = 1.0
                    
                    row_output = [
                        datetime.now(self.tz).strftime("%Y-%m-%d %H:%M:%S"),
                        datetime.now(self.tz).strftime("%Y-%m-%d"),
                        res.get("descripcion", "Sin Descripción").title(),
                        res.get("categoria", "Varios"),
                        monto_abs * signo,
                        datetime.now(self.tz).strftime("%Y-%m"),
                        # New Columns
                        tipo_activo if is_invest else "",
                        cantidad if is_invest else "",
                        cotizacion if is_invest else ""
                    ]
                    clean_rows.append(row_output)
                except Exception as e:
                    print(f"❌ Error row: {res} - {e}")

        # --- 2. PROCESAR METAS (Inteligente) ---
        if goals_for_llm and self.llm_parser.is_active():
             print(f"[INFO] Analizando {len(goals_for_llm)} metas con IA...")
             parsed_goals = self.llm_parser.parse_goals(goals_for_llm)
             
             for g in parsed_goals:
                 # [nombre, monto, fecha]
                 metas.append([
                     g.get("nombre", "Meta"),
                     g.get("monto", 0),
                     g.get("fecha", "")
                 ])

        return clean_rows, metas

    def _extract_meta(self, row: List[Any]) -> Optional[List[str]]:
        for cell in row:
            cell_str = str(cell).strip()
            if cell_str.upper().startswith("META:"):
                try:
                    content = cell_str.split(':', 1)[1].strip()
                    parts = content.split(',') if ',' in content else content.split()
                    
                    if len(parts) < 2:
                         return None

                    nombre = parts[0].strip()
                    monto = parts[1].strip()
                    raw_date = parts[2].strip() if len(parts) > 2 else ""

                    clean_date = ""
                    if raw_date:
                        dt = dateparser.parse(raw_date, languages=['es', 'en'], settings={'DATE_ORDER': 'DMY'})
                        if dt:
                            clean_date = dt.strftime("%Y-%m-%d")
                    
                    return [nombre, monto, clean_date]
                except Exception:
                    return None
        return None

    def _fallback_parse_raw(self, text: str) -> Dict[str, Any]:
        try:
            matches = re.finditer(r'(?:\$)?(\d+(?:[.,]\d+)?)', text)
            candidates = []
            
            for match in matches:
                num_str = match.group(1)
                clean_num = num_str.replace('.', '').replace(',', '.') if ',' in num_str and '.' in num_str else num_str.replace(',', '.')
                try:
                    val = float(clean_num)
                    if not (2020 < val < 2030):
                        candidates.append((val, match.group(0)))
                except: pass
            
            if not candidates:
                return {}

            candidates.sort(key=lambda x: x[0], reverse=True)
            best_val, best_str = candidates[0]
            
            desc = text.replace(best_str, '', 1).strip()
            desc = re.sub(r'\s+', ' ', desc).strip()
            if not desc: desc = "Gasto Varios"

            return {
                "descripcion": desc,
                "monto": best_val,
                "categoria": "Varios (Fallback)",
                "tipo": "Gasto"
            }
        except Exception:
            return {}