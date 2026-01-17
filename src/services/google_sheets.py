import gspread
from datetime import datetime

class GoogleSheetClient:
    def __init__(self, config):
        self.config = config
        self.client = gspread.authorize(config.get_credentials())
        self.sh = self.client.open(config.SHEET_NAME)
        print(f"📂 Hoja Conectada: {config.SHEET_NAME}")

    def get_worksheet(self, name, rows=100, cols=5):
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

    def read_borrador(self):
        ws = self.get_worksheet("Borrador_Finanzas")
        return ws, ws.get_all_values()

    def write_historico(self, rows):
        ws = self.get_worksheet("Base_Datos_Historica", 1000, 10)
        ws.append_rows(rows)
    
    def write_meta(self, meta_data):
        # meta_data = [nombre, monto, fecha]
        try:
            ws = self.get_worksheet("Dashboard")
        except:
            ws = self.sh.add_worksheet("Dashboard", 100, 20)
        
        # Escribe en la memoria oculta Z1
        ws.update(values=[[str(x)] for x in meta_data], range_name='Z1')

    def clean_borrador(self, ws):
        ws.clear()
        ws.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')

    def get_historical_data(self):
        ws = self.get_worksheet("Base_Datos_Historica")
        return ws.get_all_records()

    def get_meta_memory(self):
        """Recupera la meta guardada en Z1:Z3"""
        try:
            ws = self.get_worksheet("Dashboard")
            return ws.get_values("Z1:Z3")
        except:
            return []

    def update_dashboard_visuals(self, data_dict, format_requests, chart_requests):
        """
        Realiza todas las actualizaciones visuales en el Dashboard de una sola vez.
        """
        ws = self.get_worksheet("Dashboard", 100, 20)
        sheet_id = ws.id
        
        # 1. Limpieza (Datos y Gráficos)
        ws.clear()
        self._clear_charts(ws)

        # 2. Restaurar Meta en memoria (Z1) si existe
        if data_dict.get('meta_memory'):
             ws.update(values=data_dict['meta_memory'], range_name='Z1')

        # 3. Escribir Datos
        year = datetime.now(self.config.TIMEZONE).year
        ws.update(values=[[f"📊 DASHBOARD PATRIMONIAL {year}"]], range_name='A1')
        ws.update(values=[data_dict['metrics_header'], data_dict['metrics_values']], range_name='A2')
        ws.update(values=[[data_dict['advisor_msg']]], range_name='A5')
        ws.merge_cells("A5:E5")
        
        ws.update(values=data_dict['meta_widget'], range_name='A7')
        ws.merge_cells("A7:E7"); ws.merge_cells("A8:E8")
        
        ws.update(values=data_dict['table_a'], range_name='A11')
        ws.update(values=data_dict['table_b'], range_name='E11')
        ws.update(values=data_dict['fiscal_data'], range_name='H2')

        # 4. Aplicar Estilos (Batch Update)
        if format_requests:
            # Inyectar el ID de la hoja Dashboard a todos los requests
            for req in format_requests:
                if 'repeatCell' in req: req['repeatCell']['range']['sheetId'] = sheet_id
                if 'updateBorders' in req: req['updateBorders']['range']['sheetId'] = sheet_id
            
            self.sh.batch_update({"requests": format_requests})

        # 5. Agregar Gráficos
        if chart_requests:
             self.sh.batch_update({"requests": chart_requests})

    def _clear_charts(self, ws):
        try:
            reqs = []
            # Obtenemos los gráficos actuales
            res = self.client.request('get', f"https://sheets.googleapis.com/v4/spreadsheets/{self.sh.id}", params={'fields': 'sheets(charts(chartId))'}).json()
            # Buscamos si hay charts para borrar (Simplificado: borra todos los que encuentre en el barrido)
            # En producción idealmente filtras por sheetId, pero esto funciona para limpiar.
            for s in res.get('sheets', []):
                 if s.get('charts'):
                    for c in s['charts']:
                        reqs.append({"deleteEmbeddedObject": {"objectId": c['chartId']}})
            
            if reqs:
                self.sh.batch_update({'requests': reqs})
        except: pass