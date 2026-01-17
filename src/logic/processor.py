import dateparser
import re
from datetime import datetime

class TransactionProcessor:
    def __init__(self, config):
        self.config = config
        self.tz = config.TIMEZONE

    def process_batch(self, raw_rows):
        """
        Procesa un lote de filas crudas del borrador.
        Devuelve una tupla: (filas_limpias, metas_encontradas)
        """
        clean_rows = []
        metas = []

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
            
            # 2. Ignorar instrucciones y Mensajes del Bot (CORRECCIÓN AQUÍ)
            # Filtramos si dice "Pegar aquí" O si dice "DATA PROCESADA"
            if "PEGAR AQUÍ" in first_cell or "DATA PROCESADA" in first_cell: 
                continue
            
            # 3. Procesar Gasto Normal
            clean = self._smart_parse_row(row)
            if clean: clean_rows.append(clean)
            
        return clean_rows, metas

    def _extract_meta(self, row):
        """Busca y extrae la meta en formato: META: Nombre, Monto, Fecha"""
        for cell in row:
            cell_str = str(cell).strip()
            if cell_str.upper().startswith("META:"):
                try:
                    parts = cell_str.split(',')
                    nombre = parts[0].split(':')[1].strip()
                    monto = parts[1].strip()
                    fecha = parts[2].strip() if len(parts) > 2 else ""
                    return [nombre, monto, fecha]
                except: return None
        return None

    def _smart_parse_row(self, row_values):
        parsed = {'fecha': None, 'desc': [], 'monto': None, 'cat': 'Varios', 'tipo': 'Gasto'}
        items = [str(x).strip() for x in row_values if str(x).strip()]

        for item in items:
            # A. Fecha
            if not parsed['fecha']:
                dt = dateparser.parse(item, languages=['es', 'en'])
                if dt and 2000 < dt.year < 2100:
                    parsed['fecha'] = dt
                    continue
            
            # B. Monto
            if parsed['monto'] is None:
                clean = item.replace('$', '').replace('€', '').strip()
                if ',' in clean and '.' in clean: 
                    clean = clean.replace('.', '').replace(',', '.')
                elif ',' in clean: 
                    clean = clean.replace(',', '.')
                try:
                    parsed['monto'] = float(clean)
                    continue
                except: pass
            
            # C. Lógica Híbrida (Texto + Número en la misma celda)
            # Ejemplo: "Uber 4500" o "Cena con amigos 20000"
            if parsed['monto'] is None:
                # Buscamos un número dentro del texto (que no sea fecha como 2025)
                # Regex: Busca digitos, opcionalmente seguidos de punto/coma y mas digitos, al final o inicio
                match = re.search(r'(?:\$)?(\d+(?:[.,]\d+)?)', item)
                if match:
                    try:
                        num_str = match.group(1).replace(',', '.')
                        val = float(num_str)
                        # Filtro anti-fechas (si es 2024, 2025, 2026 prob es año, no monto)
                        if val not in [2024, 2025, 2026]:
                            parsed['monto'] = val
                            # Quitamos el número de la descripción para que quede limpia
                            # Reemplazamos el numero por vacio en el texto
                            item_clean = re.sub(r'(?:\$)?\d+(?:[.,]\d+)?', '', item).strip()
                            if item_clean: parsed['desc'].append(item_clean)
                            continue
                    except: pass

            # D. Descripción (Si no es fecha ni monto puro)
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