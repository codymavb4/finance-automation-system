import dateparser
import re
import unicodedata
from datetime import datetime
from typing import List, Any, Optional, Tuple, Dict, Union

class TransactionProcessor:
    def __init__(self, config):
        self.config = config
        self.tz = config.TIMEZONE

    def process_batch(self, raw_rows: List[List[Any]]) -> Tuple[List[List[Any]], List[List[Any]]]:
        """
        Procesa un lote de filas crudas del borrador.
        Devuelve una tupla: (filas_limpias, metas_encontradas)
        """
        clean_rows: List[List[Any]] = []
        metas: List[List[Any]] = []

        for row in raw_rows:
            if not any(row): continue
            
            # Convertimos a mayúsculas para comparar fácil
            row_str = str(row).upper()
            first_cell = str(row[0]).upper()

            # 1. Detección de META
            if "META:" in row_str:
                meta = self._extract_meta(row)
                if meta: metas.append(meta)
                continue 
            
            # 2. Ignorar instrucciones y Mensajes del Bot
            # Filtramos si dice "Pegar aquí" O si dice "DATA PROCESADA"
            if "PEGAR AQUÍ" in first_cell or "DATA PROCESADA" in first_cell: 
                continue
            
            # 3. Procesar Gasto Normal
            clean = self._smart_parse_row(row)
            if clean: clean_rows.append(clean)
            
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

    def _smart_parse_row(self, row_values: List[Any]) -> Optional[List[Any]]:
        parsed: Dict[str, Any] = {'fecha': None, 'desc': [], 'monto': None, 'cat': 'Varios', 'tipo': 'Gasto'}
        items = [str(x).strip() for x in row_values if str(x).strip()]

        for item in items:
            # A. Fecha (Prioridad 1)
            if not parsed['fecha']:
                dt = dateparser.parse(item, languages=['es', 'en'])
                if dt and 2000 < dt.year < 2100:
                    parsed['fecha'] = dt
                    continue
            
            # B. Monto Explícito (Si la celda es SOLO un número)
            if parsed['monto'] is None:
                clean = item.replace('$', '').replace('€', '').strip()
                if ',' in clean and '.' in clean: 
                    clean = clean.replace('.', '').replace(',', '.')
                elif ',' in clean: 
                    clean = clean.replace(',', '.')
                try:
                    val = float(clean)
                    parsed['monto'] = val
                    continue
                except ValueError: pass
            
            # C. Lógica Híbrida MEJORADA (Texto + Número en la misma celda)
            if parsed['monto'] is None:
                # 1. Buscamos TODOS los números en la frase
                matches = re.finditer(r'(?:\$)?(\d+(?:[.,]\d+)?)', item)
                candidates = []
                
                for match in matches:
                    num_str = match.group(1)
                    # Normalizamos formato numérico
                    if ',' in num_str and '.' in num_str:
                         clean_num = num_str.replace('.', '').replace(',', '.')
                    elif ',' in num_str:
                         clean_num = num_str.replace(',', '.')
                    else:
                         clean_num = num_str
                    
                    try:
                        val = float(clean_num)
                        # Filtramos años (2025, 2026...) para no confundirlos con precio
                        if not (2000 < val < 2100):
                            candidates.append((val, match.group(0))) # Guardamos (Valor, TextoOriginal)
                    except ValueError: pass
                
                # 2. Si encontramos candidatos, ELEGIMOS EL MAYOR (Precio)
                if candidates:
                    # Ordenamos por valor numérico descendente (El más caro primero)
                    candidates.sort(key=lambda x: x[0], reverse=True)
                    best_val, best_str = candidates[0]
                    
                    parsed['monto'] = best_val
                    
                    # 3. Quitamos ese número de la descripción
                    # Usamos replace solo 1 vez para quitar el precio exacto encontrado
                    item_clean = item.replace(best_str, '', 1).strip()
                    # Limpiamos espacios dobles o símbolos sueltos
                    item_clean = re.sub(r'\s+', ' ', item_clean).replace('$', '').strip()
                    
                    if item_clean: parsed['desc'].append(item_clean)
                    continue

            # D. Descripción (Resto)
            parsed['desc'].append(item)

        # Defaults
        if not parsed['fecha']: parsed['fecha'] = datetime.now(self.tz)
        if parsed['monto'] is None: parsed['monto'] = 0.0

        # --- CATEGORIZACIÓN ---
        full_desc = " ".join(parsed['desc']).lower()
        found = False

        # 1. Prioridad
        for k, v in self.config.PRIORITY_KEYWORDS.items():
            if k in full_desc:
                parsed['cat'] = v
                found = True
                break
        
        # 2. Estándar
        if not found:
            for k, v in self.config.STANDARD_KEYWORDS.items():
                if k in full_desc:
                    parsed['cat'] = v
                    break
        
        # Signo
        if parsed['cat'] == 'Ingresos':
            parsed['monto'] = abs(parsed['monto'])
        else:
            parsed['monto'] = -abs(parsed['monto'])
            
        # Formato final para Google Sheets
        return [
            datetime.now(self.tz).strftime("%Y-%m-%d %H:%M:%S"), # Fecha Registro
            parsed['fecha'].strftime("%Y-%m-%d"),                # Fecha Movimiento
            " ".join(parsed['desc']).title(),                    # Descripción
            parsed['cat'],                                       # Categoría
            parsed['monto'],                                     # Monto
            parsed['fecha'].strftime("%Y-%m")                    # Mes_Año
        ]