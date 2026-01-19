import gspread
from gspread.exceptions import APIError, SpreadsheetNotFound
from datetime import datetime
from typing import List, Any, Optional

class GoogleSheetClient:
    def __init__(self, config):
        self.config = config
        self.client = gspread.authorize(config.get_credentials())
        
        # 🟢 SMART OPEN: Intentar abrir por Clave (ID) primero, luego por Nombre
        # Esto soporta tanto los IDs de main.py como los Nombres de .env legacy
        caught_exceptions = []
        
        try:
            # Intento 1: ID
            self.sh = self.client.open_by_key(config.SHEET_NAME)
            print(f">>> Hoja Conectada por ID: {config.SHEET_NAME}")
        except Exception as e_id:
            caught_exceptions.append(f"ID Fail: {e_id}")
            # Si falla (ej: es un título), intentamos por nombre
            try:
                # Intento 2: Nombre
                self.sh = self.client.open(config.SHEET_NAME)
                print(f">>> Hoja Conectada por Nombre: {config.SHEET_NAME}")
            except Exception as e_name:
                caught_exceptions.append(f"Name Fail: {e_name}")
                error_msg = (
                    f"❌ No se pudo conectar a la hoja '{config.SHEET_NAME}'.\n"
                    f"1. Si es un NOMBRE, verifica que sea exacto.\n"
                    f"2. Si es un ID, verifica que sea correcto.\n"
                    f"3. Verifica haber compartido la hoja con: {self.client.auth.service_account_email}\n"
                    f"Detalles: {caught_exceptions}"
                )
                raise ValueError(error_msg)

    def get_worksheet(self, name: str, rows: int = 100, cols: int = 5) -> gspread.Worksheet:
        """Obtiene una hoja o la crea si no existe."""
        try:
            return self.sh.worksheet(name)
        except gspread.exceptions.WorksheetNotFound:
            # Inicialización de hojas nuevas con headers por defecto
            ws = self.sh.add_worksheet(name, rows, cols)
            if name == "Borrador_Finanzas":
                ws.update(values=[["Pegar aquí datos (ej: 'META: Disney, 5000' o gastos normales)"]], range_name='A1')
            elif name == "Base_Datos_Historica":
                ws.update(values=[['Fecha_Registro', 'Fecha_Movimiento', 'Descripción', 'Categoría', 'Monto', 'Mes_Año']], range_name='A1')
            return ws

    def read_borrador(self) -> tuple[gspread.Worksheet, List[List[Any]]]:
        ws = self.get_worksheet("Borrador_Finanzas")
        return ws, ws.get_all_values()

    def write_historico(self, rows: List[List[Any]]) -> None:
        ws = self.get_worksheet("Base_Datos_Historica", 1000, 10)
        ws.append_rows(rows)
    
    def write_meta(self, meta_data: List[Any]) -> None:
        # meta_data = [nombre, monto, fecha]
        # Aseguramos que existe Dashboard antes de escribir
        try:
            ws = self.get_worksheet("Dashboard")
        except:
             # Fallback si no existe (raro en este flujo)
            ws = self.sh.add_worksheet("Dashboard", 100, 30)
        
        # Escribe en la memoria oculta Z1
        # Convertimos a lista de listas para .update
        data_to_write = [[str(x)] for x in meta_data]
        ws.update(values=data_to_write, range_name='Z1')

    def clean_borrador(self, ws: gspread.Worksheet) -> None:
        ws.clear()
        ws.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')

    def get_historical_data(self) -> List[dict]:
        ws = self.get_worksheet("Base_Datos_Historica")
        return ws.get_all_records()

    def get_meta_memory(self) -> List[List[str]]:
        """Recupera la meta guardada en Z1:Z3"""
        try:
            ws = self.get_worksheet("Dashboard")
            return ws.get_values("Z1:Z3")
        except:
            return []

    def batch_update(self, requests: List[dict]) -> None:
        """Wrapper para ejecutar batch updates en el Spreadsheet."""
        if not requests: return
        self.sh.batch_update({'requests': requests})

    @property
    def spreadsheet(self) -> gspread.Spreadsheet:
        """Exponer el objeto Spreadsheet para operaciones avanzadas (add/del worksheet)."""
        return self.sh