import pandas as pd
from datetime import datetime

class DashboardBuilder:
    def __init__(self, sheet_client, config):
        self.client = sheet_client
        self.config = config
        # Intentamos obtener el ID del Dashboard para armar los estilos
        try:
            self.sheet_id = self.client.get_worksheet("Dashboard").id
        except:
            self.sheet_id = 0 

    def update_visuals(self):
        # 1. Obtener Datos Históricos
        raw_data = self.client.get_historical_data()
        if not raw_data: return

        df = pd.DataFrame(raw_data)
        if df.empty: return

        # Limpieza de montos (coma por punto)
        if df['Monto'].dtype == 'O': 
             df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
        df['Monto'] = pd.to_numeric(df['Monto'])

        # 2. Cálculos Financieros
        metrics = self._calculate_metrics(df)
        
        # 3. Preparar Datos para visualización
        meta_memory = self.client.get_meta_memory() # Z1:Z3
        visual_data = self._prepare_visual_data(metrics, df, meta_memory)

        # 4. Generar instrucciones de estilo (Colores/Bordes)
        styles = self._generate_style_requests(visual_data)
        charts = self._generate_chart_requests(visual_data) # (Simplificado)

        # 5. Enviar todo al cliente de Google Sheets
        self.client.update_dashboard_visuals(visual_data, styles, charts)

    def _calculate_metrics(self, df):
        ingresos = df[df['Monto'] > 0]['Monto'].sum()
        df_neg = df[df['Monto'] < 0]
        
        ahorro = df_neg[df_neg['Categoría'] == 'Ahorro e Inversion']['Monto'].abs().sum()
        gastos = df_neg[df_neg['Categoría'] != 'Ahorro e Inversion']['Monto'].abs().sum()
        
        # Lógica Fiscal (AFIP)
        impuestos = df_neg[df_neg['Categoría'].str.contains('Impuestos', na=False)]['Monto'].abs().sum()
        deducibles = df_neg[df_neg['Categoría'].str.contains('Deducible', na=False)]['Monto'].abs().sum()

        # Top Categorías para Tabla A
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

    def _prepare_visual_data(self, m, df, meta_memory):
        meta_widget = self._build_meta_widget(meta_memory, m['ahorro'] + m['balance'])
        
        # Tabla A
        table_a = [['Categoría', 'Monto']] + m['top_categories'].values.tolist()
        
        # Tabla B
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

        rate = (m['ahorro'] + m['balance']) / m['ingresos'] if m['ingresos'] > 0 else 0
        if rate < 0.2:
            adv_msg = f"⚠️ ALERTA: Ahorro bajo ({rate:.1%}). Revisa gastos."
            adv_color = {"red": 1.0, "green": 0.9, "blue": 0.9}
        else:
            adv_msg = f"✅ SALUDABLE: Tasa de ahorro del {rate:.1%}."
            adv_color = {"red": 0.9, "green": 1.0, "blue": 0.9}

        # Fiscal Data Dinámica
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
            'advisor_msg': adv_msg, 'advisor_color': adv_color,
            'meta_widget': meta_widget[0:2], 'meta_pct': meta_widget[2],
            'table_a': table_a, 'table_b': table_b, 'fiscal_data': fiscal_list
        }

    def _build_meta_widget(self, mem, cap):
        # Lógica exacta v3.5
        if not mem or len(mem) < 2:
            return [["Sin Meta"], ["Configura una meta en el Borrador"]], 0
        #1. Extracción de Datos
        name = mem[0][0]
        target = float(mem[1][0])
        # La fecha suele estar en el indice 2 (Z3 en la hoja)
        goal_date_str = mem[2][0] if len(mem) > 2 else None

        #2. Cálculos Básicos
        pct = min(cap / target, 1.0) if target > 0 else 0
        row1 = [f"🎯 META: {name} | Progreso: {pct:.1%}"]

        #3. Cálculo de Tiempo (Days Left)
        days_left = None
        if goal_date_str:
            try:
                # Usamos la Timezone de la configuración
                tz = self.config.TIMEZONE
                today = datetime.now(self.config.TIMEZONE)
                target_dt = datetime.strptime(goal_date_str, "%Y-%m-%d").replace(tzinfo=None)
                now_naive = datetime.now(tz).replace(tzinfo=None)
                days_left = (target_dt - now_naive).days
            except: 
                days_left = None

        #4 Construcción del Mensaje Secundario (row2)
        row2 = [""]
        needed = target - cap
        
        # ESCENARIO A: Objetivo Logrado
        if cap >= target:
            surplus = cap - target
            txt_status = "¡OBJETIVO LOGRADO!"
            if days_left is not None and days_left > 0:
                txt_status += f" ¡{days_left} DÍAS ANTES!"
            
            row2 = [f"{txt_status} Superávit: ${surplus:,.0f}."]
        
        # ESCENARIO B: En Proceso
        else:
            if days_left is not None:
                if days_left > 0:
                    # Cálculo de cuota mensual para llegar
                    monthly = needed / (days_left / 30)
                    row2 = [f"⏳ Faltan {days_left} días. Ahorro necesario: ${monthly:,.0f}/mes."]
                else:
                    row2 = ["⌛ ¡Tiempo agotado! Objetivo no cumplido a tiempo."]
            else:
                row2 = [f"Falta ${needed:,.0f} para cumplir el objetivo."]
        
        return row1, row2, pct

    def _generate_style_requests(self, data):
        """Genera JSONs para bordes y colores completos."""
        reqs = []
        sheet_id = self.sheet_id
        
        # Colores
        BLUE_DARK = {"red": 0.2, "green": 0.3, "blue": 0.5}
        BLUE_LIGHT = {"red": 0.3, "green": 0.5, "blue": 0.7}
        GREY_DARK = {"red": 0.4, "green": 0.4, "blue": 0.4}
        WHITE = {"red": 1, "green": 1, "blue": 1}
        META_BG = {"red": 0.5, "green": 0.8, "blue": 0.5} if data['meta_pct'] >= 1 else {"red": 1.0, "green": 0.9, "blue": 0.8}

        # Color dinámico de Meta
        META_BG = {"red": 0.5, "green": 0.8, "blue": 0.5} if data['meta_pct'] >= 1 else {"red": 1.0, "green": 0.9, "blue": 0.8}

        # Helper para bordes estándar (Tablas normales)
        def add_borders(s_row, e_row, s_col, e_col):
            reqs.append({
                "updateBorders": {
                    "range": {"sheetId": sheet_id, "startRowIndex": s_row, "endRowIndex": e_row, "startColumnIndex": s_col, "endColumnIndex": e_col},
                    "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"},
                    "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
                }
            })

        # --- 0. TÍTULO PRINCIPAL (A1) ---
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {"fontSize": 16, "bold": True} # <--- AQUÍ ESTÁ LA NEGRITA Y TAMAÑO
                    }
                },
                "fields": "userEnteredFormat(textFormat)"
            }
        })

        # 1. HEADER MÉTRICAS (A2:D2)
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 0, "endColumnIndex": 4},
                "cell": {"userEnteredFormat": {"backgroundColor": BLUE_DARK, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        add_borders(1, 3, 0, 4) # Bordes métricas

        # 2. ASESOR (A5)
        reqs.append({
             "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5, "startColumnIndex": 0, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"backgroundColor": data['advisor_color'], "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        add_borders(4, 5, 0, 5)

        # 3. META (A7:E8)
        reqs.append({
             "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 6, "endRowIndex": 8, "startColumnIndex": 0, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"backgroundColor": META_BG, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        
        # B. Bordes Unificados (Sin linea al medio)
        # Usamos updateBorders manual para poner 'innerHorizontal': 'NONE'
        reqs.append({
            "updateBorders": {
                "range": {"sheetId": sheet_id, "startRowIndex": 6, "endRowIndex": 8, "startColumnIndex": 0, "endColumnIndex": 5},
                "top": {"style": "SOLID"}, 
                "bottom": {"style": "SOLID"}, 
                "left": {"style": "SOLID"}, 
                "right": {"style": "SOLID"},
                "innerHorizontal": {"style": "NONE"}, # <--- ESTO QUITA LA LÍNEA DEL MEDIO
                "innerVertical": {"style": "NONE"}
            }
        })

        # --- TABLAS INFERIORES ---
        # Definimos donde empieza la cabecera (Fila 11 = Index 10)
        START_IDX = 10 
        len_a = len(data['table_a'])
        len_b = len(data['table_b'])
        len_fiscal = len(data['fiscal_data'])

        # 4. TABLA A (Categorías) - A11
        # Cabecera Azul
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": START_IDX, "endRowIndex": START_IDX+1, "startColumnIndex": 0, "endColumnIndex": 2},
                "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        # Bordes completos
        add_borders(START_IDX, START_IDX + len_a, 0, 2)

        # 5. TABLA B (Mensual) - E11
        # Cabecera Azul
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": START_IDX, "endRowIndex": START_IDX+1, "startColumnIndex": 4, "endColumnIndex": 9},
                "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        # Bordes completos
        add_borders(START_IDX, START_IDX + len_b, 4, 9)

        # 6. TABLA FISCAL (AFIP) - H2
        # Cabecera Gris (H2:I2 -> Index 1:2)
        reqs.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 7, "endColumnIndex": 9},
                "cell": {"userEnteredFormat": {"backgroundColor": GREY_DARK, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"
            }
        })
        # Bordes completos
        add_borders(1, 1 + len_fiscal, 7, 9)

        return reqs

    def _generate_chart_requests(self, data):
        """Genera los gráficos anclados en Columna K (Index 10)."""
        chart_reqs = []
        sheet_id = self.sheet_id
        
        # Índices clave para los datos
        START_ROW = 10 # Fila 11 (donde empiezan las tablas de datos)
        len_a = len(data['table_a'])
        len_b = len(data['table_b'])
        
        # 1. GRÁFICO TORTA (Gastos)
        # Posición: K1 -> rowIndex: 0, columnIndex: 10
        chart_reqs.append({
            "addChart": {
                "chart": {
                    "spec": {
                        "title": "Distribución del Gasto (Sin Ahorros)",
                        "pieChart": {
                            "legendPosition": "RIGHT_LEGEND",
                            "threeDimensional": True,
                            "domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_a, "startColumnIndex": 0, "endColumnIndex": 1}]}},
                            "series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_a, "startColumnIndex": 1, "endColumnIndex": 2}]}}
                        }
                    },
                    "position": {
                        "overlayPosition": {
                            "anchorCell": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 10}, # K1
                            "widthPixels": 450, "heightPixels": 320
                        }
                    }
                }
            }
        })

        # 2. GRÁFICO BARRAS (Evolución)
        # Posición: K16 -> rowIndex: 15, columnIndex: 10
        chart_reqs.append({
            "addChart": {
                "chart": {
                    "spec": {
                        "title": "Ingresos vs Gastos Reales (Evolución)",
                        "basicChart": {
                            "chartType": "COLUMN",
                            "legendPosition": "TOP_LEGEND",
                            "axis": [{"position": "BOTTOM_AXIS", "title": "Mes"}, {"position": "LEFT_AXIS", "title": "Monto"}],
                            "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 4, "endColumnIndex": 5}]}}}], 
                            "series": [
                                {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 5, "endColumnIndex": 6}]}}, "targetAxis": "LEFT_AXIS"}, # Ingresos
                                {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": START_ROW, "endRowIndex": START_ROW+len_b, "startColumnIndex": 6, "endColumnIndex": 7}]}}, "targetAxis": "LEFT_AXIS"}  # Gastos
                            ]
                        }
                    },
                    "position": {
                        "overlayPosition": {
                            "anchorCell": {"sheetId": sheet_id, "rowIndex": 15, "columnIndex": 10}, # K16
                            "widthPixels": 600, "heightPixels": 350
                        }
                    }
                }
            }
        })

        return chart_reqs