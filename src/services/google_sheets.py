import gspread
from gspread.exceptions import APIError, SpreadsheetNotFound
from datetime import datetime
from typing import List, Any, Optional

from src.data.base import COLUMNAS_MOVIMIENTO

class GoogleSheetClient:
    def __init__(self, config):
        self.config = config
        self.client = gspread.authorize(config.get_credentials())
        
        caught_exceptions = []
        
        try:
            self.sh = self.client.open_by_key(config.SHEET_NAME)
        except Exception as e_id:
            caught_exceptions.append(f"ID Fail: {e_id}")
            try:
                self.sh = self.client.open(config.SHEET_NAME)
            except Exception as e_name:
                caught_exceptions.append(f"Name Fail: {e_name}")
                raise ValueError(f"❌ No se pudo conectar a '{config.SHEET_NAME}'. Revisar acceso.")

    def get_worksheet(self, name: str, rows: int = 100, cols: int = 5) -> gspread.Worksheet:
        try:
            ws = self.sh.worksheet(name)
            # Check schema compliance for V3.7
            if name == "Base_Datos_Historica":
                self._asegurar_columnas_historico(ws)
            return ws
        except gspread.exceptions.WorksheetNotFound:
            ws = self.sh.add_worksheet(name, rows, cols)
            if name == "Borrador_Finanzas":
                ws.update(values=[["Pegar aquí datos (ej: 'META: Disney, 5000' o gastos normales)"]], range_name='A1')
            elif name == "Base_Datos_Historica":
                self._asegurar_columnas_historico(ws)
            return ws

    @staticmethod
    def _asegurar_columnas_historico(ws: gspread.Worksheet) -> None:
        """
        Encabezados de Base_Datos_Historica al día con COLUMNAS_MOVIMIENTO.
        Solo se escribe la fila 1: los datos no se tocan.
          - Hoja nueva o anterior a v3.7 (sin Tipo_Activo): se escriben todos, como siempre.
          - Hoja anterior al Paso 2c: se agrega "Simbolo" en la columna J, sin tocar el resto.
        """
        headers = ws.row_values(1)
        if "Simbolo" in headers:
            return
        n = len(COLUMNAS_MOVIMIENTO)
        if ws.col_count < n:
            ws.add_cols(n - ws.col_count)
        if "Tipo_Activo" not in headers:
            ws.update(values=[COLUMNAS_MOVIMIENTO], range_name='A1')
            return
        ocupada = headers[n - 1].strip() if len(headers) >= n else ""
        if ocupada:
            # La columna J ya tiene otro encabezado: no se pisa. El símbolo se sigue
            # guardando en J, pero no se va a leer hasta que se arregle a mano.
            print(f"[WARN] Base_Datos_Historica: la columna J dice '{ocupada}', no 'Simbolo'.")
            return
        ws.update(values=[["Simbolo"]], range_name='J1')

    def read_borrador(self) -> tuple[gspread.Worksheet, List[List[Any]]]:
        ws = self.get_worksheet("Borrador_Finanzas")
        return ws, ws.get_all_values()

    def write_historico(self, rows: List[List[Any]]) -> None:
        ws = self.get_worksheet("Base_Datos_Historica", 1000, 10)
        ws.append_rows(rows)
    
    def write_meta(self, meta_data: List[Any]) -> None:
        try:
            ws = self.get_worksheet("App_Config")
        except:
            ws = self.sh.add_worksheet("App_Config", 100, 30)
        
        data_to_write = [[str(x)] for x in meta_data]
        ws.update(values=data_to_write, range_name='A1')

    def clean_borrador(self, ws: gspread.Worksheet) -> None:
        ws.clear()
        ws.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')

    def devolver_al_borrador(self, ws: gspread.Worksheet, textos: List[str]) -> None:
        """Vuelve a escribir en el borrador textos que no se pudieron procesar (ej: metas inválidas)."""
        if textos:
            ws.append_rows([[t] for t in textos], value_input_option="RAW")

    def get_historical_data(self) -> List[dict]:
        ws = self.get_worksheet("Base_Datos_Historica")
        # Use get_all_values and manual parsing to avoid "duplicate header" errors 
        # from gspread when there are empty columns.
        data = ws.get_all_values()
        if not data:
            return []
            
        headers = data[0]
        # Identify valid headers (ignore empty strings)
        valid_indices = {i: h.strip() for i, h in enumerate(headers) if h.strip()}
        
        results = []
        for row in data[1:]:
            item = {}
            # Map only valid columns
            for i, key in valid_indices.items():
                # Safe access in case row is shorter than header length
                val = row[i] if i < len(row) else ""
                item[key] = val
            results.append(item)
            
        return results

    def get_meta_memory(self) -> List[List[str]]:
        try:
            ws = self.get_worksheet("App_Config")
            # Usamos get_all_values por robustez (get_values A1:A3 estaba fallando silenciosamente en la nube)
            data = ws.get_all_values()
            return data
        except Exception as e:
            print(f"DEBUG Meta Error: {e}")
            return []

    def batch_update(self, requests: List[dict]) -> None:
        if not requests: return
        self.sh.batch_update({'requests': requests})

    @property
    def spreadsheet(self) -> gspread.Spreadsheet:
        return self.sh