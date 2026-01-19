import pandas as pd
import gspread
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple, Union
from src.settings import Settings

class DashboardBuilder:
    def __init__(self, sheet_client: Any, config: Settings):
        self.client = sheet_client
        self.config = config
        self.layout = config.LAYOUT
        
        # Intentamos obtener acceso directo al objeto Spreadsheet de gspread
        try:
            self.ss = self.client.spreadsheet
        except AttributeError:
             print("⚠️ Advertencia: No se pudo obtener acceso directo al Spreadsheet.")
             self.ss = None

    def update_visuals(self, new_meta: Optional[List[str]] = None) -> None:
        """
        Orquesta la regeneración completa del Dashboard.
        """
        # 1. Obtener Datos
        raw_data = self.client.get_historical_data()
        if not raw_data: return

        df = pd.DataFrame(raw_data)
        if df.empty: return

        # Limpieza de montos
        if df['Monto'].dtype == 'O': 
             df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
        df['Monto'] = pd.to_numeric(df['Monto'])

        # 2. Cálculos
        metrics = self._calculate_metrics(df)
        
        # 3. Preparar Meta (Prioridad: Nueva > Memoria)
        if new_meta:
            meta_memory = [[str(x)] for x in new_meta]
            print(f"⚡ Usando NUEVA meta detectada: {new_meta}")
        else:
            meta_memory = self.client.get_meta_memory() # Z1:Z3
        
        visual_data = self._prepare_visual_data(metrics, df, meta_memory)

        # 4. NUCLEAR OPTION: Recrear Hoja
        if not self._recreate_dashboard_sheet():
            return

        # 5. Renderizar Valores (Data Entry)
        self._render_values(self.ws, visual_data)

        # 5.1. Restaurar Memoria Meta (Z1)
        if visual_data.get('meta_memory'):
            try:
                self.ws.update(values=visual_data['meta_memory'], range_name='Z1')
            except Exception as e:
                print(f"⚠️ Error restaurando Meta: {e}")

        # 6. Estilos y Gráficos (Batch Update)
        requests = []
        requests.extend(self._generate_style_requests(visual_data))
        requests.extend(self._generate_chart_requests(visual_data))
        
        if requests:
            self.ss.batch_update({'requests': requests})

        print("✅ Dashboard regenerado exitosamente.")

    def _recreate_dashboard_sheet(self) -> bool:
        """Elimina y crea la hoja Dashboard limpia."""
        if not self.ss: return False
        try:
            try:
                old_ws = self.ss.worksheet("Dashboard")
                self.ss.del_worksheet(old_ws)
            except gspread.WorksheetNotFound:
                pass
            
            self.ws = self.ss.add_worksheet(title="Dashboard", rows=100, cols=30)
            self.sheet_id = self.ws.id
            return True
        except Exception as e:
            print(f"❌ Error Crítico recreando hoja: {e}")
            return False

    def _calculate_metrics(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Calcula KPIs financieros."""
        ingresos = df[df['Monto'] > 0]['Monto'].sum()
        df_neg = df[df['Monto'] < 0]
        
        ahorro = df_neg[df_neg['Categoría'] == 'Ahorro e Inversion']['Monto'].abs().sum()
        gastos = df_neg[df_neg['Categoría'] != 'Ahorro e Inversion']['Monto'].abs().sum()
        
        impuestos = df_neg[df_neg['Categoría'].str.contains('Impuestos', na=False)]['Monto'].abs().sum()
        deducibles = df_neg[df_neg['Categoría'].str.contains('Deducible', na=False)]['Monto'].abs().sum()

        cat_group = df_neg[df_neg['Categoría'] != 'Ahorro e Inversion'].groupby('Categoría')['Monto'].sum().abs().sort_values(ascending=False).reset_index()

        return {
            'ingresos': float(ingresos),
            'gastos': float(gastos),
            'ahorro': float(ahorro),
            'balance': float(ingresos - gastos - ahorro),
            'impuestos': float(impuestos),
            'deducibles': float(deducibles),
            'top_categories': cat_group
        }

    def _prepare_visual_data(self, m: Dict[str, Any], df: pd.DataFrame, meta_memory: List[List[str]]) -> Dict[str, Any]:
        """Estructura los datos para las celdas."""
        meta_widget = self._build_meta_widget(meta_memory, m['ahorro'] + m['balance'])
        
        # Tabla A (Top Gastos)
        table_a = [['Categoría', 'Monto']] + m['top_categories'].values.tolist()
        
        # Tabla B (Evolución)
        year = datetime.now(self.config.TIMEZONE).year
        table_b = [['Mes', 'Ingresos', 'Gastos', 'Ahorro', 'Balance']]
        for i in range(1, 13):
            mes = f"{year}-{i:02d}"
            d_mes = df[df['Mes_Año'] == mes]
            if not d_mes.empty:
                v_ing = d_mes[d_mes['Monto']>0]['Monto'].sum()
                v_aho = d_mes[d_mes['Categoría']=='Ahorro e Inversion']['Monto'].abs().sum()
                v_gas = d_mes[(d_mes['Monto']<0) & (d_mes['Categoría']!='Ahorro e Inversion')]['Monto'].abs().sum()
                neto = v_ing - v_gas - v_aho
                table_b.append([mes, float(v_ing), float(v_gas), float(v_aho), float(neto)])
            else:
                table_b.append([mes, 0, 0, 0, 0])

        # Asesor
        rate = (m['ahorro'] + m['balance']) / m['ingresos'] if m['ingresos'] > 0 else 0
        if rate < 0.2:
            adv_msg = f"⚠️ ALERTA: Ahorro bajo ({rate:.1%}). Revisa gastos."
            adv_color = self.layout.COLOR_WHITE # Fallback o específico
            # Lógica de color advisor se maneja en estilos, aquí solo pasamos flag
            adv_status = "ALERTA"
        else:
            adv_msg = f"✅ SALUDABLE: Tasa de ahorro del {rate:.1%}."
            adv_status = "SALUDABLE"

        # Fiscal
        fiscal_list = [
            ['RESUMEN FISCAL (AFIP)', 'Monto'],
            ['Total Facturado', m['ingresos']],
            ['Impuestos Pagados', m['impuestos']]
        ]
        if m['deducibles'] > 0:
            fiscal_list.append(['--- Deducción Ganancias ---', ''])
            fiscal_list.append(['Total Deducible Est.', m['deducibles']])
        elif m['deducibles'] == 0:
             fiscal_list.append(['Potencial Deducción', 0])

        return {
            'meta_memory': meta_memory,
            'metrics_header': ['Ingresos', 'Gastos', 'Ahorro', 'Balance Líquido'],
            'metrics_values': [m['ingresos'], m['gastos'], m['ahorro'], m['balance']],
            'advisor_msg': adv_msg, 
            'advisor_status': adv_status,
            'meta_widget': meta_widget[0:2], 'meta_pct': meta_widget[2],
            'table_a': table_a, 'table_b': table_b, 'fiscal_data': fiscal_list
        }

    def _render_values(self, ws: gspread.Worksheet, data: Dict[str, Any]) -> None:
        """Escribe valores usando constantes del Layout."""
        L = self.layout
        
        ws.update(L.TITLE_CELL, [[f"📊Dashboard EconoTotal {datetime.now(self.config.TIMEZONE).year}"]])
        
        ws.update(L.METRICS_RANGE, [data['metrics_header']])
        ws.update(L.METRICS_VALUES, [data['metrics_values']])
        
        ws.update(L.ADVISOR_CELL, [[data['advisor_msg']]])
        ws.merge_cells(L.ADVISOR_RANGE)
        
        ws.update(L.META_WIDGET_START, [data['meta_widget'][0]]) 
        ws.merge_cells(L.META_RANGE_1) 
        ws.update(range_name=f"A{int(L.META_WIDGET_START[1:])+1}", values=[data['meta_widget'][1]]) # A9 calculation
        ws.merge_cells(L.META_RANGE_2)
        
        # Tablas
        ws.update(L.TABLE_A_HEADER, [["TOP GASTOS"]])
        ws.update(L.TABLE_A_START, data['table_a'])
        
        ws.update(L.TABLE_B_HEADER, [["EVOLUCIÓN MENSUAL"]])
        ws.update(L.TABLE_B_START, data['table_b'])
        
        ws.update(L.FISCAL_DATA_CELL, data['fiscal_data'])

    def _build_meta_widget(self, mem: List[List[str]], cap: float) -> Tuple[List[str], List[str], float]:
        if not mem or len(mem) < 2:
            return ["⚠️ Meta no definida"], ["Registrar en hoja borrador"], 0
        
        name = mem[0][0]
        target = float(mem[1][0])
        goal_date_str = mem[2][0] if len(mem) > 2 else None
        
        # Corrección Lógica: Si el target es 1 (default) o 0, no mostrar barra de progreso rota
        if target <= 1:
             return ["🎯 META: No definida"], ["Define una meta en el Borrador (ej: 'META: Auto, 5000')"], 0

        pct = min(cap / target, 1.0) if target > 0 else 0
        row1 = [f"🎯 META: {name} | ${cap:,.0f} / ${target:,.0f} | Progreso: {pct:.1%}"]

        days_left = None
        if goal_date_str:
            try:
                # Asumimos que Processor ya lo normalizó a YYYY-MM-DD
                target_date = datetime.strptime(goal_date_str, "%Y-%m-%d").date()
                now_date = datetime.now(self.config.TIMEZONE).date()
                days_left = (target_date - now_date).days
            except: pass

        needed = target - cap
        if cap >= target:
             status = f"¡OBJETIVO LOGRADO! Superávit: ${cap-target:,.0f}."
             row2 = [status]
        else:
            if days_left is not None and days_left > 0:
                 monthly = needed / (days_left / 30)
                 row2 = [f"⏳ Faltan {days_left} días. Ahorro necesario: ${monthly:,.0f}/mes."]
            elif days_left is not None and days_left <= 0:
                 row2 = ["⌛ ¡Tiempo agotado! Objetivo no cumplido a tiempo."]
            else:
                 row2 = [f"Falta ${needed:,.0f} para cumplir el objetivo."]
                 
        return row1, row2, pct

    def _generate_style_requests(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        requests = []
        L = self.layout
        sid = self.sheet_id
        
        # Helpers
        def set_bg(s_row, e_row, s_col, e_col, color, bold=False, fg=None):
            fmt = {"backgroundColor": color, "horizontalAlignment": "CENTER"}
            if bold or fg:
                fmt["textFormat"] = {}
                if bold: fmt["textFormat"]["bold"] = True
                if fg: fmt["textFormat"]["foregroundColor"] = fg
            
            requests.append({
                "repeatCell": {
                    "range": {"sheetId": sid, "startRowIndex": s_row, "endRowIndex": e_row, "startColumnIndex": s_col, "endColumnIndex": e_col},
                    "cell": {"userEnteredFormat": fmt}, "fields": "userEnteredFormat"
                }
            })
            
        def add_border(s_row, e_row, s_col, e_col, inner=True):
            style = {"style": "SOLID"}
            b = {"top": style, "bottom": style, "left": style, "right": style}
            if inner:
                b["innerHorizontal"] = style
                b["innerVertical"] = style
            else:
                b["innerHorizontal"] = {"style": "NONE"}
                b["innerVertical"] = {"style": "NONE"}
                
            requests.append({
                "updateBorders": {
                    "range": {"sheetId": sid, "startRowIndex": s_row, "endRowIndex": e_row, "startColumnIndex": s_col, "endColumnIndex": e_col},
                    **b
                }
            })

        # 0. Title
        requests.append({"repeatCell": {
            "range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"fontSize": 16, "bold": True}}}, "fields": "userEnteredFormat(textFormat)"
        }})

        # 1. Metrics
        r = L.METRICS_BORDER_RANGE
        set_bg(r[0], r[0]+1, r[2], r[3], L.COLOR_BLUE_DARK, True, L.COLOR_WHITE)
        add_border(*r)

        # 2. Advisor
        # Logic for color
        adv_color = {"red": 0.9, "green": 1.0, "blue": 0.9} if data['advisor_status'] == "SALUDABLE" else {"red": 1.0, "green": 0.9, "blue": 0.9}
        r_adv = L.ADVISOR_BORDER_IDX
        set_bg(r_adv[0], r_adv[1], r_adv[2], r_adv[3], adv_color, True)
        add_border(*r_adv, inner=False)

        # 3. Meta
        meta_color = {"red": 0.5, "green": 0.8, "blue": 0.5} if data['meta_pct'] >= 1 else {"red": 1.0, "green": 0.9, "blue": 0.8}
        r_met = L.META_BORDER_IDX
        set_bg(r_met[0], r_met[1], r_met[2], r_met[3], meta_color, True)
        add_border(*r_met)

        # 4. Tables
        # Table A Header
        start_row = L.TABLE_START_ROW_IDX
        set_bg(start_row, start_row+2, 0, 2, L.COLOR_BLUE_LIGHT, True, L.COLOR_WHITE)
        add_border(start_row, start_row + 1 + len(data['table_a']), 0, 2)
        
        # Table B Header
        set_bg(start_row, start_row+2, 3, 8, L.COLOR_BLUE_LIGHT, True, L.COLOR_WHITE)
        add_border(start_row, start_row + 14, 3, 8) # Fixed 12 months

        # Fiscal Header
        r_fis = L.FISCAL_BORDER_IDX
        set_bg(r_fis[0], r_fis[0]+1, r_fis[2], r_fis[3], L.COLOR_GREY_DARK, True, L.COLOR_WHITE)
        add_border(*r_fis)

        return requests

    def _generate_chart_requests(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        charts = []
        sid = self.sheet_id
        L = self.layout
        
        START_ROW = L.TABLE_START_ROW_IDX
        len_a = len(data['table_a'])
        len_b = len(data['table_b'])

        # Pie Chart
        charts.append({
            "addChart": {
                "chart": {
                    "spec": {
                        "title": "Distribución del Gasto",
                        "pieChart": {
                            "legendPosition": "RIGHT_LEGEND", "threeDimensional": True,
                            "domain": {"sourceRange": {"sources": [{"sheetId": sid, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_a, "startColumnIndex": 0, "endColumnIndex": 1}]}},
                            "series": {"sourceRange": {"sources": [{"sheetId": sid, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_a, "startColumnIndex": 1, "endColumnIndex": 2}]}}
                        }
                    },
                    "position": {
                        "overlayPosition": {
                            "anchorCell": {"sheetId": sid, "rowIndex": L.PIE_CHART_ROW_IDX, "columnIndex": L.CHART_COL_IDX},
                            "widthPixels": 550, "heightPixels": 320
                        }
                    }
                }
            }
        })
        
        # Bar Chart
        charts.append({
            "addChart": {
                "chart": {
                    "spec": {
                        "title": "Evolución Mensual",
                        "basicChart": {
                            "chartType": "COLUMN", "legendPosition": "TOP_LEGEND",
                            "axis": [{"position": "BOTTOM_AXIS", "title": "Mes"}, {"position": "LEFT_AXIS", "title": "Monto"}],
                            "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": sid, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 3, "endColumnIndex": 4}]}}}], 
                            "series": [
                                {"series": {"sourceRange": {"sources": [{"sheetId": sid, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 4, "endColumnIndex": 5}]}}, "targetAxis": "LEFT_AXIS"},
                                {"series": {"sourceRange": {"sources": [{"sheetId": sid, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 5, "endColumnIndex": 6}]}}, "targetAxis": "LEFT_AXIS"}
                            ]
                        }
                    },
                    "position": {
                        "overlayPosition": {
                            "anchorCell": {"sheetId": sid, "rowIndex": L.BAR_CHART_ROW_IDX, "columnIndex": L.CHART_COL_IDX},
                            "widthPixels": 650, "heightPixels": 350
                        }
                    }
                }
            }
        })
        
        return charts