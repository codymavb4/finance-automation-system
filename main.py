import os
import json
import re
import gspread
import pandas as pd
import dateparser
from datetime import datetime
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

# --- Configuración Inicial ---
load_dotenv()

# Diccionario de Categorías (Keywords -> Categoría)
# El script buscará estas palabras clave en la descripción (en orden).
CATEGORY_MAP = {
    # --- DEUDAS PRIORITARIAS (Check First) ---
    'tarjeta': 'Tarjetas/Deudas',
    'visa': 'Tarjetas/Deudas',
    'master': 'Tarjetas/Deudas',
    'amex': 'Tarjetas/Deudas',
    'credito': 'Tarjetas/Deudas',
    'resumen': 'Tarjetas/Deudas',
    'cierre': 'Tarjetas/Deudas',
    'pago tc': 'Tarjetas/Deudas',

    # --- INGRESOS ---
    'sueldo': 'Ingresos',
    'nomina': 'Ingresos',
    'haberes': 'Ingresos',
    'honorarios': 'Ingresos',
    'deposito': 'Ingresos',
    'venta': 'Ingresos',
    'cobro': 'Ingresos',
    'factura emitida': 'Ingresos',
    'transferencia recibida': 'Ingresos',
    'devolucion': 'Ingresos',
    'intereses': 'Ingresos',
    'rendimiento': 'Ingresos',
    'bono': 'Ingresos',
    'freelance': 'Ingresos',
    'changa': 'Ingresos',
    'aguinaldo': 'Ingresos',
    'rescate': 'Ingresos', # Para inversiones que vuelven líquidos

    # --- AHORRO E INVERSION (Priority 3) ---
    'plazo fijo': 'Ahorro e Inversion',
    'inversion': 'Ahorro e Inversion',
    'dolar': 'Ahorro e Inversion',
    'cedear': 'Ahorro e Inversion',
    'ahorro': 'Ahorro e Inversion',
    'usd': 'Ahorro e Inversion',
    'fondo comun': 'Ahorro e Inversion',
    'fci': 'Ahorro e Inversion',



    # --- VIVIENDA Y SERVICIOS ---
    'alquiler': 'Vivienda',
    'expensas': 'Vivienda',
    'limpieza': 'Vivienda',
    'luz': 'Servicios',
    'edenor': 'Servicios',
    'edesur': 'Servicios',
    'gas': 'Servicios',
    'metrogas': 'Servicios',
    'agua': 'Servicios',
    'aysa': 'Servicios',
    'internet': 'Servicios',
    'fibra': 'Servicios',
    'wifi': 'Servicios',
    'telefono': 'Servicios',
    'celular': 'Servicios',
    'movistar': 'Servicios',
    'personal': 'Servicios',
    'claro': 'Servicios',
    'seguro': 'Servicios',
    'patente': 'Servicios',
    'hosting': 'Servicios',
    'dominio': 'Servicios',

    # --- VIAJES Y TURISMO ---
    'hotel': 'Viajes y Turismo',
    'viaje': 'Viajes y Turismo',
    'turismo': 'Viajes y Turismo',
    'pasaje': 'Viajes y Turismo',
    'despegar': 'Viajes y Turismo',
    'airbnb': 'Viajes y Turismo',
    'escapada': 'Viajes y Turismo',
    'peaje': 'Viajes y Turismo', # Movido desde Transporte
    'ruta': 'Viajes y Turismo',


    # --- SUPERMERCADO Y HOGAR ---
    'super': 'Supermercado',
    'mercado': 'Supermercado',
    'coto': 'Supermercado',
    'jumbo': 'Supermercado',
    'carrefour': 'Supermercado',
    'dia': 'Supermercado',
    'disco': 'Supermercado',
    'vea': 'Supermercado',
    'changomas': 'Supermercado',
    'carniceria': 'Supermercado',
    'verduleria': 'Supermercado',
    'almacen': 'Supermercado',
    'chino': 'Supermercado',
    'pan': 'Supermercado',
    'panaderia': 'Supermercado',
    'carbon': 'Supermercado',
    'leña': 'Supermercado',
    'ferreteria': 'Hogar',
    'arreglo': 'Hogar',

    # --- TRANSPORTE Y AUTO ---
    'uber': 'Transporte',
    'cabify': 'Transporte',
    'didi': 'Transporte',
    'taxi': 'Transporte',
    'nafta': 'Transporte',
    'combustible': 'Transporte',
    'gasolina': 'Transporte',
    'shell': 'Transporte',
    'ypf': 'Transporte',
    'axion': 'Transporte',
    'subte': 'Transporte',
    'colectivo': 'Transporte',
    'tren': 'Transporte',
    'sube': 'Transporte',
    # 'peaje' movido a Viajes
    'estacionamiento': 'Transporte',
    'lavadero': 'Transporte',
    'mantenimiento auto': 'Transporte',
    'aceite': 'Transporte',
    'mecanico': 'Transporte',

    # --- COMIDA Y SALIDAS ---
    'rappi': 'Delivery',
    'pedidosya': 'Delivery',
    'delivery': 'Delivery',
    'restaurant': 'Salidas',
    'resto': 'Salidas',
    'cena': 'Salidas',
    'almuerzo': 'Salidas',
    'lomito': 'Salidas',
    'hamburguesa': 'Salidas',
    'mcdonalds': 'Salidas',
    'burger': 'Salidas',
    'mostaza': 'Salidas',
    'sushi': 'Salidas',
    'pizza': 'Salidas',
    'cafe': 'Salidas',
    'starbucks': 'Salidas',
    'nespresso': 'Supermercado', # Capsulas suelen ser compra de super
    'capsulas': 'Supermercado',
    'helado': 'Gastos Hormiga',
    'grido': 'Gastos Hormiga',
    'kiosco': 'Gastos Hormiga',
    'golosina': 'Gastos Hormiga',
    'chocolate': 'Gastos Hormiga',
    'alfajor': 'Gastos Hormiga',
    'gaseosa': 'Gastos Hormiga',
    'chicles': 'Gastos Hormiga',
    'bebida': 'Gastos Hormiga',
    'propina': 'Salidas',
    'cerveza': 'Salidas',
    'tragos': 'Salidas',
    'boliche': 'Salidas',
    'entrada': 'Salidas',

    # --- ENTRETENIMIENTO Y SUSCRIPCIONES ---
    'cine': 'Entretenimiento',
    'netflix': 'Suscripciones',
    'suscripcion': 'Suscripciones',
    'spotify': 'Suscripciones',
    'youtube': 'Suscripciones',
    'disney': 'Suscripciones',
    'hbo': 'Suscripciones',
    'prime': 'Suscripciones',
    'adobe': 'Suscripciones',
    'icloud': 'Suscripciones',
    'google': 'Suscripciones',
    'juego': 'Entretenimiento',
    'steam': 'Entretenimiento',
    'playstation': 'Entretenimiento',

    # --- SALUD Y CUIDADO PERSONAL ---
    'gym': 'Salud',
    'gimnasio': 'Salud',
    'sportclub': 'Salud',
    'megatlon': 'Salud',
    'farmacia': 'Salud',
    'remedios': 'Salud',
    'medicamento': 'Salud',
    'medico': 'Salud',
    'consulta': 'Salud',
    'dentista': 'Salud',
    'corte': 'Cuidado Personal',
    'pelo': 'Cuidado Personal',
    'peluqueria': 'Cuidado Personal',
    'barberia': 'Cuidado Personal',
    'perfume': 'Cuidado Personal',
    'cosmetica': 'Cuidado Personal',

    # --- COMPRAS Y EDUCACION ---
    'compra': 'Compras',
    'amazon': 'Compras',
    'mercado libre': 'Compras',
    'ropa': 'Ropa',
    'zapatilla': 'Ropa',
    'indumentaria': 'Ropa',
    'regalo': 'Regalos',
    'presente': 'Regalos',
    'donacion': 'Donaciones',
    'curso': 'Educacion',
    'udemy': 'Educacion',
    'platzi': 'Educacion',
    'universidad': 'Educacion',
    'facultad': 'Educacion',
    'libro': 'Educacion',
    'kindle': 'Educacion',
    'hardware': 'Tecnologia',
    'mouse': 'Tecnologia',
    'teclado': 'Tecnologia',

    # --- OTROS ---
    'veterinaria': 'Mascotas',
    'alimento mascota': 'Mascotas',
    'perro': 'Mascotas',
    'gato': 'Mascotas'
}

def get_credentials():
    """Obtiene credenciales de GCP."""
    json_creds = os.getenv("GCP_SERVICE_ACCOUNT_JSON")
    if not json_creds:
        raise ValueError("❌ Error: Falta GCP_SERVICE_ACCOUNT_JSON en .env")
    return Credentials.from_service_account_info(
        json.loads(json_creds), 
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    )

def smart_parse_row(row_values):
    """
    Analiza una lista de valores (fila) y extrae:
    Fecha, Descripción, Monto, Categoría.
    """
    parsed = {
        'fecha': None,
        'descripcion': [],
        'monto': None,
        'categoria': 'Varios', # Default
        'tipo': 'Gasto' # Asumimos gasto por defecto
    }

    # Unir todo el texto para análisis simple
    text_items = [str(x).strip() for x in row_values if str(x).strip()]
    
    for item in text_items:
        # 1. Detección de Fecha
        if not parsed['fecha']:
            dt = dateparser.parse(item, languages=['es', 'en'])
            # Filtro básico antiruido: año debe ser razonable (evita que 8500 sea año 8500)
            if dt and 2000 < dt.year < 2100:
                parsed['fecha'] = dt
                continue # Consumido
        
        # 2. Detección de Monto (Regex)
        # Busca números, opcionalmente con signos negativos y moneda
        # Ej: $1500, -500, 10.50, 1.200
        if parsed['monto'] is None:
            # Limpiar simbolos moneda
            # Asumimos formato LATAM: puntos mil separadores, coma decimal (si la hay)
            clean_item = item.replace('$', '').replace('€', '')
            # Eliminamos puntos (miles) y reemplazamos coma por punto (decimal python)
            clean_item_num = clean_item.replace('.', '').replace(',', '.')
            
            try:
                # Intento directo float
                val = float(clean_item_num)
                parsed['monto'] = val
                continue
            except ValueError:
                pass
        
        # 3. Descripción (si no es fecha ni monto)
        parsed['descripcion'].append(item)

    # --- Post-Procesamiento ---
    
    # Fecha Default
    if not parsed['fecha']:
        parsed['fecha'] = datetime.now()
    
    # Monto Default y Signo
    if parsed['monto'] is None:
        parsed['monto'] = 0.0
    
    # Inferencia de Categoría y Tipo
    full_desc = " ".join(parsed['descripcion']).lower()
    
    found_cat = False
    for keyword, cat in CATEGORY_MAP.items():
        if keyword in full_desc:
            parsed['categoria'] = cat
            found_cat = True
            break
            
    # Lógica de Tipo (Ingreso vs Gasto)
    # Si es explícitamente negativo en el input -> Gasto (ej: -500)
    # Si la categoria es Ingresos -> Ingreso
    # Si no es Ingreso y el monto es positivo -> Lo tratamos como Gasto (convención usuario escribe 'Uber 500')
    
    if parsed['categoria'] == 'Ingresos':
        parsed['tipo'] = 'Ingreso'
        parsed['monto'] = abs(parsed['monto']) # Asegurar positivo
    else:
        # Si no es ingreso, es gasto. 
        # Si el usuario puso "-500", es gasto de 500.
        # Si puso "500", es gasto de 500.
        parsed['tipo'] = 'Gasto'
        parsed['monto'] = -abs(parsed['monto']) # Asegurar negativo para matemáticas

    return {
        'Fecha_Registro': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        'Fecha_Movimiento': parsed['fecha'].strftime("%Y-%m-%d"),
        'Descripción': " ".join(parsed['descripcion']).title(),
        'Categoría': parsed['categoria'],
        'Monto': parsed['monto'],
        'Mes_Año': parsed['fecha'].strftime("%Y-%m")
    }

def run_etl_process(sh):
    """Ejecuta el ciclo Extract-Transform-Load."""
    
    # --- 1. SETUP SHEETS ---
    # Smart Switch: Crear si no existen
    try:
        ws_borrador = sh.worksheet("Borrador_Finanzas")
    except gspread.exceptions.WorksheetNotFound:
        ws_borrador = sh.add_worksheet("Borrador_Finanzas", 100, 5)
        ws_borrador.update(values=[["Pegar aquí datos desordenados (ej: 'Uber 15.50 ayer')"]], range_name='A1')
        print("⚠️ Creada hoja 'Borrador_Finanzas'.")

    try:
        ws_historica = sh.worksheet("Base_Datos_Historica")
    except gspread.exceptions.WorksheetNotFound:
        ws_historica = sh.add_worksheet("Base_Datos_Historica", 1000, 10)
        # Headers Obligatorios
        headers = ['Fecha_Registro', 'Fecha_Movimiento', 'Descripción', 'Categoría', 'Monto', 'Mes_Año']
        ws_historica.update(values=[headers], range_name='A1')
        print("⚠️ Creada hoja 'Base_Datos_Historica'.")

    # --- 2. EXTRACT (Staging) ---
    raw_data = ws_borrador.get_all_values()
    
    # Validar si hay datos (más allá de header opcional)
    if not raw_data:
        print("ℹ️ Borrador vacío. Nada que procesar.")
        return False
        
    # Asumimos que si la fila 1 tiene headers explica, la ignoramos si no parece dato?
    # El prompt dice "usuario puede ingresar datos sin orden estricto".
    # Vamos a procesar TODAS las filas que tengan contenido.
    
    clean_rows = []
    
    print(f"🔄 Procesando {len(raw_data)} filas de Borrador...")
    
    for row in raw_data:
        if not any(row): continue # Skip filas vacías
        
        # Skip header de instrucciones si es obvio
        if "Pegar aquí" in str(row[0]): continue
        
        parsed_data = smart_parse_row(row)
        clean_rows.append([
            parsed_data['Fecha_Registro'],
            parsed_data['Fecha_Movimiento'],
            parsed_data['Descripción'],
            parsed_data['Categoría'],
            parsed_data['Monto'],
            parsed_data['Mes_Año']
        ])

    if not clean_rows:
        print("ℹ️ No se extrajeron filas válidas.")
        return False

    # --- 3. LOAD (Warehouse) ---
    ws_historica.append_rows(clean_rows)
    print(f"✅ Se agregaron {len(clean_rows)} movimientos a la Base Histórica.")

    # --- 4. CLEANUP ---
    ws_borrador.clear()
    # Restaurar instrucción
    ws_borrador.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')
    return True

def generate_reporting(sh):
    """Genera el Dashboard con Tablas y Gráficos Nativos (Fixed)."""
    ws_db = sh.worksheet("Base_Datos_Historica")
    data = ws_db.get_all_records()
    df = pd.DataFrame(data)
    
    if df.empty:
        print("⚠️ Base de datos vacía. Saltando Dashboard.")
        return

    # Convertir Monto
    df['Monto'] = pd.to_numeric(df['Monto'])

    # --- Pre-Cálculo de Tablas ---

    # 1. Separación de Flujos (Accounting Refactor)
    # Ingresos
    df_ingresos = df[df['Monto'] > 0]
    total_ingresos = df_ingresos['Monto'].sum()

    # Egresos Totales (incluye Ahorro como negativo)
    df_egresos = df[df['Monto'] < 0].copy()
    
    # Separar Ahorro vs Gastos Reales
    df_ahorro = df_egresos[df_egresos['Categoría'] == 'Ahorro e Inversion']
    total_ahorro = df_ahorro['Monto'].abs().sum()

    df_gastos_reales = df_egresos[df_egresos['Categoría'] != 'Ahorro e Inversion']
    total_gastos_reales = df_gastos_reales['Monto'].abs().sum()

    # Balance Neto
    total_balance = total_ingresos - total_gastos_reales - total_ahorro

    # Tabla A: Distribución Categorías (Para Torta - Sigue incluyendo Ahorro para visual)
    gastos_for_chart = df_egresos.copy()
    gastos_for_chart['Monto'] = gastos_for_chart['Monto'].abs() 
    category_group = gastos_for_chart.groupby('Categoría')['Monto'].sum().sort_values(ascending=False).reset_index()
    
    table_a_rows = [['Categoría', 'Total']]
    for _, row in category_group.iterrows():
        table_a_rows.append([row['Categoría'], float(row['Monto'])])

    # Tabla B: Evolución Mensual 
    monthly_stats = df.groupby('Mes_Año')['Monto'].agg(
        Ingresos=lambda x: x[x>0].sum(),
        Gastos=lambda x: x[x<0].sum(), 
        Neto='sum'
    ).reset_index()
    monthly_stats = monthly_stats.sort_values('Mes_Año')

    table_b_rows = [['Mes', 'Ingresos', 'Gastos (Incl. Ahorro)', 'Balance']]
    for _, row in monthly_stats.iterrows():
        table_b_rows.append([
            row['Mes_Año'], 
            float(row['Ingresos']), 
            float(row['Gastos']), 
            float(row['Neto'])
        ])

    # --- OUTPUT DASHBOARD ---
    try:
        ws_dash = sh.worksheet("Dashboard")
        sheet_exists = True
    except gspread.exceptions.WorksheetNotFound:
        ws_dash = sh.add_worksheet("Dashboard", 100, 20)
        sheet_exists = False
    
    sheet_id = ws_dash.id 

    # --- 0. CLEANUP CHARTS ---
    if sheet_exists:
        try:
            url = f"https://sheets.googleapis.com/v4/spreadsheets/{sh.id}"
            params = {'fields': 'sheets(properties(sheetId),charts(chartId))'}
            res = sh.client.request('get', url, params=params).json()
            
            delete_requests = []
            if 'sheets' in res:
                for sheet in res['sheets']:
                    if sheet['properties']['sheetId'] == sheet_id and 'charts' in sheet:
                        for chart in sheet['charts']:
                            delete_requests.append({
                                "deleteEmbeddedObject": {"objectId": chart['chartId']}
                            })
            
            if delete_requests:
                sh.batch_update({'requests': delete_requests})
        except Exception as e:
            print(f"⚠️ Error limpiando gráficos: {e}")
        
        ws_dash.clear() 

    # --- 1. DASHBOARD LAYOUT & METRICS ---
    
    # Título Principal
    ws_dash.update(values=[[f"DASHBOARD FINANCIERO"]], range_name='A1')
    ws_dash.format("A1", {"textFormat": {"bold": True, "fontSize": 16}})

    # Tabla Métricas Clave (A2:D3)
    metrics_header = ['Ingresos Totales', 'Gastos Reales', 'Ahorro Invertido', 'Balance Neto']
    metrics_values = [total_ingresos, total_gastos_reales, total_ahorro, total_balance]
    # Formato moneda para valores
    
    ws_dash.update(values=[metrics_header, metrics_values], range_name='A2')
    ws_dash.format("A2:D2", {"textFormat": {"bold": True}, "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.9}})
    # No podemos formatear moneda facilmente via gspread raw, pero el usuario lo verá numerico.

    # --- 1.1 ANALISIS DE SALUD FINANCIERA (BI) ---
    
    # Cálculo Ratio Real = (Ahorro + (Ingresos-Gastos-Ahorro)) / Ingresos
    # Simplificado: (Ahorro + Balance) / Ingresos -> Cuánto te sobró para tu futuro
    
    if total_ingresos > 0:
        # Saving Capacity = (Ahorro Invertido + Sobrante Liquido) / Ingresos
        real_saving_capacity = (total_ahorro + total_balance) / total_ingresos
    else:
        real_saving_capacity = 0.0

    # Top Gasto (excluyendo Ahorro para el mensaje de alerta "Fugitivo")
    # Filtramos ya gastos_reales
    if not df_gastos_reales.empty:
        # Group real expenses
        top_group = df_gastos_reales.groupby('Categoría')['Monto'].sum().abs().sort_values(ascending=False)
        top_cat = top_group.index[0]
        top_amt = top_group.iloc[0]
    else:
        top_cat = "N/A"
        top_amt = 0.0

    # Lógica del Mensaje
    # Criterio: Si guardas < 20% -> Alerta
    if (real_saving_capacity < 0.20):
        msg_text = f"⚠️ ALERTA: Capacidad de Ahorro Baja ({real_saving_capacity:.1%}). Mayor gasto: {top_cat} ($ {top_amt:,.0f}). ¡Optimiza!"
        msg_color = {"red": 1.0, "green": 0.0, "blue": 0.0}
    else:
        msg_text = f"✅ Salud Financiera Sólida. Ahorraste el {real_saving_capacity:.1%} de tus ingresos. ¡Sigue así!"
        msg_color = {"red": 0.0, "green": 0.5, "blue": 0.0}

    # Escribir Mensaje en D2 -> No, D2 está ocupado por métricas. Usamos A5?
    # User pidió metrics "arriba a la izquierda". A2:D3 usé.
    # Usemos E2 (al lado de metricas) o debajo.
    # Pongamoslo debajo de las metricas para visibilidad: A5
    ws_dash.update(values=[[msg_text]], range_name='A5')
    ws_dash.merge_cells("A5:E5") # Merge para visibilidad
    ws_dash.format("A5", {
        "textFormat": {
            "bold": True, 
            "fontSize": 12,
            "foregroundColor": msg_color
        },
        "horizontalAlignment": "CENTER"
    })

    # Tablas de Datos (Bajamos un poco)
    ws_dash.update(values=[["GASTOS POR CATEGORÍA"]], range_name='A7')
    ws_dash.format("A7", {"textFormat": {"bold": True}})
    ws_dash.update(values=table_a_rows, range_name='A8')
    
    ws_dash.update(values=[["EVOLUCIÓN MENSUAL"]], range_name='E7')
    ws_dash.format("E7", {"textFormat": {"bold": True}})
    ws_dash.update(values=table_b_rows, range_name='E8')

    # 2. Generar Gráficos
    
    requests = []
    # Adjust Row Indexes for new positions
    # Table A Header Row 8 (Index 7). Data start Row 9 (Index 8).
    
    len_a = len(table_a_rows) 
    
    # --- CHART 1: PIE ---
    requests.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Distribución de Gastos (Incluye Ahorro)",
                    "pieChart": {
                        "legendPosition": "RIGHT_LEGEND",
                        "threeDimensional": True,
                        "domain": {
                            "sourceRange": {
                                "sources": [{
                                    "sheetId": sheet_id,
                                    "startRowIndex": 8, # Row 9
                                    "endRowIndex": 7 + len_a,
                                    "startColumnIndex": 0, 
                                    "endColumnIndex": 1
                                }]
                            }
                        },
                        "series": {
                            "sourceRange": {
                                "sources": [{
                                    "sheetId": sheet_id,
                                    "startRowIndex": 8,
                                    "endRowIndex": 7 + len_a,
                                    "startColumnIndex": 1, 
                                    "endColumnIndex": 2 
                                }]
                            }
                        }
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {
                            "sheetId": sheet_id, 
                            "rowIndex": 7, # Row 8 (Next to table)
                            "columnIndex": 10 # Col K
                        }, 
                        "widthPixels": 400,
                        "heightPixels": 300
                    }
                }
            }
        }
    })

    # Table B Header Row 8 (Index 7). Data start Row 9 (Index 8).
    len_b = len(table_b_rows)

    # --- CHART 2: COLUMN ---
    requests.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Evolución Mensual",
                    "basicChart": {
                        "chartType": "COLUMN",
                        "legendPosition": "RIGHT_LEGEND",
                        "axis": [
                            {"position": "BOTTOM_AXIS", "title": "Mes"},
                            {"position": "LEFT_AXIS", "title": "Monto"}
                        ],
                        "domains": [{
                            "domain": {
                                "sourceRange": {
                                    "sources": [{
                                        "sheetId": sheet_id,
                                        "startRowIndex": 7, 
                                        "endRowIndex": 7 + len_b,
                                        "startColumnIndex": 4, # E
                                        "endColumnIndex": 5    # F
                                    }]
                                }
                            }
                        }],
                        "series": [
                            {
                                "series": {
                                    "sourceRange": {
                                        # Ingresos (F)
                                        "sources": [{
                                            "sheetId": sheet_id,
                                            "startRowIndex": 7,
                                            "endRowIndex": 7 + len_b,
                                            "startColumnIndex": 5, 
                                            "endColumnIndex": 6
                                        }]
                                    }
                                },
                                "targetAxis": "LEFT_AXIS"
                            },
                            {
                                "series": {
                                    "sourceRange": {
                                        # Gastos (G)
                                        "sources": [{
                                            "sheetId": sheet_id,
                                            "startRowIndex": 7,
                                            "endRowIndex": 7 + len_b,
                                            "startColumnIndex": 6, 
                                            "endColumnIndex": 7
                                        }]
                                    }
                                },
                                "targetAxis": "LEFT_AXIS"
                            }
                        ]
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {
                            "sheetId": sheet_id, 
                            "rowIndex": 22, 
                            "columnIndex": 10 
                        },
                        "widthPixels": 600,
                        "heightPixels": 350
                    }
                }
            }
        }
    })

    if len_a > 1 and len_b > 1:
        sh.batch_update({"requests": requests})
        print("📊 Gráficos creados exitosamente.")
    else:
        print("ℹ️ Datos insuficientes para gráficos.")

def main():
    print("🚀 Iniciando Motor ETL Financiero Inteligente...")
    try:
        creds = get_credentials()
        client = gspread.authorize(creds)
        
        # Abrir Spreadsheet
        SHEET_NAME = "Finance_Automation_Test"
        try:
            sh = client.open(SHEET_NAME)
        except gspread.exceptions.SpreadsheetNotFound:
            print(f"⚠️ Creando hoja '{SHEET_NAME}'...")
            sh = client.create(SHEET_NAME)
            # sh.share('email@example.com', perm_type='user', role='owner')

        # 1. Ejecutar ETL
        processed = run_etl_process(sh)
        
        # 2. Actualizar Dashboard (si hubo cambios o siempre?)
        # Siempre, para reflejar estado actual
        generate_reporting(sh)
        
        print("\n✅ Proceso completado exitosamente.")
        
    except Exception as e:
        print(f"\n❌ CRASH: {e}")

if __name__ == "__main__":
    main()