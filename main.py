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

    # Tabla A: Gastos por Categoría (Para Torta)
    gastos_df = df[df['Monto'] < 0].copy()
    gastos_df['Monto'] = gastos_df['Monto'].abs() 
    category_group = gastos_df.groupby('Categoría')['Monto'].sum().sort_values(ascending=False).reset_index()
    
    table_a_rows = [['Categoría', 'Total Gastado']]
    for _, row in category_group.iterrows():
        table_a_rows.append([row['Categoría'], float(row['Monto'])])

    # Tabla B: Evolución Mensual (Para Columnas)
    monthly_stats = df.groupby('Mes_Año')['Monto'].agg(
        Ingresos=lambda x: x[x>0].sum(),
        Gastos=lambda x: x[x<0].sum(), 
        Neto='sum'
    ).reset_index()
    monthly_stats = monthly_stats.sort_values('Mes_Año')

    table_b_rows = [['Mes', 'Ingresos', 'Gastos', 'Balance']]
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
    
    # ⚠️ CRITICO: Capturar ID numérico de la hoja
    sheet_id = ws_dash.id 

    # --- 0. CLEANUP CHARTS (Evitar duplicados) ---
    if sheet_exists:
        print("🧹 Buscando gráficos antiguos para eliminar...")
        try:
            # Construir URL API V4
            url = f"https://sheets.googleapis.com/v4/spreadsheets/{sh.id}"
            params = {'fields': 'sheets(properties(sheetId),charts(chartId))'}
            
            # Request autenticado via gspread client
            res = sh.client.request('get', url, params=params).json()
            
            delete_requests = []
            if 'sheets' in res:
                for sheet in res['sheets']:
                    # Filtrar por el ID de nuestra hoja Dashboard
                    if sheet['properties']['sheetId'] == sheet_id and 'charts' in sheet:
                        for chart in sheet['charts']:
                            chart_id = chart['chartId']
                            delete_requests.append({
                                "deleteEmbeddedObject": {
                                    "objectId": chart_id
                                }
                            })
            
            if delete_requests:
                sh.batch_update({'requests': delete_requests})
                print(f"🗑️ Se eliminaron {len(delete_requests)} gráficos antiguos.")
            else:
                print("✨ No se encontraron gráficos antiguos.")
                
        except Exception as e:
            print(f"⚠️ Error limpiando gráficos: {e}")
        
        # Limpiar celdas despues de eliminar objetos
        ws_dash.clear() 

    # 1. Escribir Datos
    total_balance = df['Monto'].sum()
    ws_dash.update(values=[[f"DASHBOARD FINANCIERO - Balance Total: ${total_balance:,.2f}"]], range_name='A1')
    ws_dash.format("A1", {"textFormat": {"bold": True, "fontSize": 14}})

    # --- 1.1 ANALISIS DE SALUD FINANCIERA (BI) ---
    # Calcular métricas para mensaje
    total_ingresos = df[df['Monto'] > 0]['Monto'].sum()
    
    # Evitar division por cero
    if total_ingresos > 0:
        saving_ratio = total_balance / total_ingresos
    else:
        saving_ratio = 0 # O lógica fallback if no income

    # Top Gasto
    if not category_group.empty:
        top_cat = category_group.iloc[0]['Categoría']
        top_amt = float(category_group.iloc[0]['Monto'])
    else:
        top_cat = "N/A"
        top_amt = 0.0

    # Lógica del Mensaje
    # SI (Balance < 20% de Ingresos) O (Balance < 0)
    if (saving_ratio < 0.20) or (total_balance < 0):
        # Alerta
        msg_text = f"⚠️ ALERTA: Presupuesto Crítico. Estás gastando demasiado. El mayor fugitivo de dinero es {top_cat} con ${top_amt:,.2f}. ¡Reduce gastos aquí!"
        msg_color = {"red": 1.0, "green": 0.0, "blue": 0.0}
    else:
        # OK
        msg_text = f"✅ Salud Financiera Estable. Buen manejo. Tu mayor gasto controlado es {top_cat}."
        msg_color = {"red": 0.0, "green": 0.5, "blue": 0.0} # Dark Green approx

    # Escribir en D2
    ws_dash.update(values=[[msg_text]], range_name='D2')
    # Formato Prominente
    ws_dash.format("D2", {
        "textFormat": {
            "bold": True, 
            "fontSize": 11,
            "foregroundColor": msg_color
        },
        "wrapStrategy": "WRAP"
    })


    ws_dash.update(values=[["GASTOS POR CATEGORÍA"]], range_name='A4')
    ws_dash.format("A4", {"textFormat": {"bold": True}})
    ws_dash.update(values=table_a_rows, range_name='A5')
    
    ws_dash.update(values=[["EVOLUCIÓN MENSUAL"]], range_name='E4')
    ws_dash.format("E4", {"textFormat": {"bold": True}})
    ws_dash.update(values=table_b_rows, range_name='E5')

    # 2. Generar Gráficos
    print("🎨 Generando Gráficos Nativos (Fixed)...")
    
    requests = []

    # Datos Tabla A (Pie)
    # Header: Row 4 (0-index), Data start: Row 5. 
    # Escribimos en A5 (GSpread 1-based) -> Row Index 4 (Header), 5 (Data start)
    # Wait: gspread update range_name='A5'. 
    # Row 1=0. Row 5=4.
    # So Header is at index 4. Data starts at index 5.
    
    len_a = len(table_a_rows) # Header + N filas
    # Data Range (Values): Start Row 5. End Row 5 + (len_a - 1). 
    # Example: 1 header + 1 data. len_a=2. data is row 5. end row 6.
    
    # --- CHART 1: PIE (Distribución Gastos) ---
    requests.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Distribución de Gastos",
                    "pieChart": {
                        "legendPosition": "RIGHT_LEGEND",
                        "threeDimensional": True,
                        "domain": {
                            "sourceRange": {
                                "sources": [{
                                    "sheetId": sheet_id,
                                    "startRowIndex": 5,
                                    "endRowIndex": 4 + len_a, # hasta final de tabla
                                    "startColumnIndex": 0, # A
                                    "endColumnIndex": 1    # B (exclusivo) -> A
                                }]
                            }
                        },
                        "series": {
                            "sourceRange": {
                                "sources": [{
                                    "sheetId": sheet_id,
                                    "startRowIndex": 5,
                                    "endRowIndex": 4 + len_a,
                                    "startColumnIndex": 1, # B
                                    "endColumnIndex": 2    # C (exclusivo) -> B
                                }]
                            }
                        }
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {
                            "sheetId": sheet_id, # CRITICO: ID VINCULADO
                            "rowIndex": 4, # Row 5
                            "columnIndex": 10 # Col K (Index 10) - Moved to avoid overlap
                        }, 
                        "widthPixels": 450,
                        "heightPixels": 300
                    }
                }
            }
        }
    })

    # Datos Tabla B (Column)
    # Header en E5 -> Index 4. Data start Index 5.
    len_b = len(table_b_rows)
    
    # --- CHART 2: COLUMN (Ingresos vs Gastos) ---
    requests.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Balance Mensual y Acumulado",
                    "basicChart": {
                        "chartType": "COLUMN",
                        "legendPosition": "RIGHT_LEGEND", # Updated as requested
                        "axis": [
                            {"position": "BOTTOM_AXIS", "title": "Mes"},
                            {"position": "LEFT_AXIS", "title": "Monto"}
                        ],
                        "domains": [{
                            "domain": {
                                "sourceRange": {
                                    "sources": [{
                                        "sheetId": sheet_id,
                                        "startRowIndex": 4, # Include Header (Row 5)
                                        "endRowIndex": 4 + len_b,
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
                                        # Ingresos (F) - Include Header
                                        "sources": [{
                                            "sheetId": sheet_id,
                                            "startRowIndex": 4, # Include Header (Row 5 corresponds to 'Ingresos')
                                            "endRowIndex": 4 + len_b,
                                            "startColumnIndex": 5, # F
                                            "endColumnIndex": 6
                                        }]
                                    }
                                },
                                "targetAxis": "LEFT_AXIS"
                            },
                            {
                                "series": {
                                    "sourceRange": {
                                        # Gastos (G) - Include Header
                                        "sources": [{
                                            "sheetId": sheet_id,
                                            "startRowIndex": 4, # Include Header (Row 5 corresponds to 'Gastos')
                                            "endRowIndex": 4 + len_b,
                                            "startColumnIndex": 6, # G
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
                            "rowIndex": 21, 
                            "columnIndex": 10 # Col K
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