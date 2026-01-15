import os
import json
import re
import gspread
import pandas as pd
import dateparser
from datetime import datetime
import pytz
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

# --- Configuración Inicial ---
load_dotenv()

# Diccionario de Categorías
CATEGORY_MAP = {
    # --- DEUDAS PRIORITARIAS ---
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
    'rescate': 'Ingresos',

    # --- AHORRO E INVERSION (Patrimonio) ---
    'plazo fijo': 'Ahorro e Inversion',
    'inversion': 'Ahorro e Inversion',
    'dolar': 'Ahorro e Inversion',
    'cedear': 'Ahorro e Inversion',
    'ahorro': 'Ahorro e Inversion',
    'usd': 'Ahorro e Inversion',
    'fondo comun': 'Ahorro e Inversion',
    'fci': 'Ahorro e Inversion',
    'sp500': 'Ahorro e Inversion',
    'usdt': 'Ahorro e Inversion',
    'crypto': 'Ahorro e Inversion',

    # --- FISCAL Y DEDUCIBLES (AFIP) ---
    'monotributo': 'Impuestos - Monotributo',
    'autonomos': 'Impuestos - Responsable Inscripto',
    'vep': 'Impuestos - General',
    'afip': 'Impuestos - General',
    'iibb': 'Impuestos - IIBB',
    'ingresos brutos': 'Impuestos - IIBB',
    'bienes personales': 'Impuestos - Bienes Personales',
    'bbpp': 'Impuestos - Bienes Personales',
    
    'prepaga': 'Deducible - Salud',
    'osde': 'Deducible - Salud',
    'swiss': 'Deducible - Salud',
    'galeno': 'Deducible - Salud',
    'medifé': 'Deducible - Salud',
    'domestica': 'Deducible - Domestica',
    'empleada': 'Deducible - Domestica',
    'casas particulares': 'Deducible - Domestica',
    'donacion': 'Deducible - Donaciones',
    'fundacion': 'Deducible - Donaciones',
    'hipoteca': 'Deducible - Hipoteca',
    'equipamiento': 'Deducible - Equipamiento',

    # --- VIVIENDA Y SERVICIOS ---
    'alquiler': 'Vivienda',
    'expensas': 'Vivienda',
    'limpieza': 'Vivienda',
    'luz': 'Servicios',
    'gas': 'Servicios',
    'agua': 'Servicios',
    'internet': 'Servicios',
    'fibra': 'Servicios',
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
    'peaje': 'Viajes y Turismo',
    'ruta': 'Viajes y Turismo',

    # --- SUPERMERCADO Y HOGAR ---
    'super': 'Supermercado',
    'mercado': 'Supermercado',
    'coto': 'Supermercado',
    'jumbo': 'Supermercado',
    'carrefour': 'Supermercado',
    'dia': 'Supermercado',
    'carniceria': 'Supermercado',
    'verduleria': 'Supermercado',
    'almacen': 'Supermercado',
    'pan': 'Supermercado',
    'ferreteria': 'Hogar',
    'arreglo': 'Hogar',

    # --- TRANSPORTE ---
    'uber': 'Transporte',
    'cabify': 'Transporte',
    'didi': 'Transporte',
    'taxi': 'Transporte',
    'nafta': 'Transporte',
    'combustible': 'Transporte',
    'shell': 'Transporte',
    'ypf': 'Transporte',
    'subte': 'Transporte',
    'colectivo': 'Transporte',
    'sube': 'Transporte',
    'estacionamiento': 'Transporte',
    'lavadero': 'Transporte',
    'mecanico': 'Transporte',

    # --- COMIDA Y SALIDAS ---
    'rappi': 'Delivery',
    'pedidosya': 'Delivery',
    'delivery': 'Delivery',
    'restaurant': 'Salidas',
    'resto': 'Salidas',
    'cena': 'Salidas',
    'almuerzo': 'Salidas',
    'hamburguesa': 'Salidas',
    'mcdonalds': 'Salidas',
    'sushi': 'Salidas',
    'pizza': 'Salidas',
    'cafe': 'Salidas',
    'starbucks': 'Salidas',
    'nespresso': 'Supermercado',
    'helado': 'Gastos Hormiga',
    'grido': 'Gastos Hormiga',
    'kiosco': 'Gastos Hormiga',
    'golosina': 'Gastos Hormiga',
    'chocolate': 'Gastos Hormiga',
    'alfajor': 'Gastos Hormiga',
    'gaseosa': 'Gastos Hormiga',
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
    'juego': 'Entretenimiento',
    'steam': 'Entretenimiento',
    'playstation': 'Entretenimiento',

    # --- SALUD Y CUIDADO PERSONAL ---
    'gym': 'Salud',
    'gimnasio': 'Salud',
    'sportclub': 'Salud',
    'farmacia': 'Salud',
    'remedios': 'Salud',
    'medico': 'Salud',
    'consulta': 'Salud',
    'dentista': 'Salud',
    'corte': 'Cuidado Personal',
    'pelo': 'Cuidado Personal',
    'peluqueria': 'Cuidado Personal',
    'barberia': 'Cuidado Personal',
    'perfume': 'Cuidado Personal',

    # --- COMPRAS Y EDUCACION ---
    'compra': 'Compras',
    'amazon': 'Compras',
    'mercado libre': 'Compras',
    'ropa': 'Ropa',
    'zapatilla': 'Ropa',
    'regalo': 'Regalos',
    'curso': 'Educacion',
    'udemy': 'Educacion',
    'universidad': 'Educacion',
    'facultad': 'Educacion',
    'libro': 'Educacion',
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
    json_creds = os.getenv("GCP_SERVICE_ACCOUNT_JSON")
    if not json_creds:
        raise ValueError("❌ Error: Falta GCP_SERVICE_ACCOUNT_JSON en .env")
    return Credentials.from_service_account_info(
        json.loads(json_creds), 
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    )

def get_client_time():
    """Obtiene la zona horaria del cliente o usa AR por defecto."""
    tz_name = os.getenv("CLIENT_TIMEZONE", "America/Argentina/Buenos_Aires")
    try:
        return pytz.timezone(tz_name)
    except:
        return pytz.timezone("America/Argentina/Buenos_Aires")

def smart_parse_row(row_values):
    """
    Analiza una fila cruda para extraer Fecha, Descripción y Monto 
    usando heurísticas inteligentes y dateparser.
    """
    parsed = {
        'fecha': None,
        'descripcion': [],
        'monto': None,
        'categoria': 'Varios',
        'tipo': 'Gasto'
    }
    text_items = [str(x).strip() for x in row_values if str(x).strip()]
    
    for item in text_items:
        # 1. Intentar detectar Fecha
        if not parsed['fecha']:
            dt = dateparser.parse(item, languages=['es', 'en'])
            if dt and 2000 < dt.year < 2100:
                parsed['fecha'] = dt
                continue
        
        # 2. Intentar detectar Monto
        if parsed['monto'] is None:
            # Limpieza básica de moneda
            clean_item = item.replace('$', '').replace('€', '').strip()
            # Manejo de formatos 1.000,00 vs 1000.00
            if ',' in clean_item and '.' in clean_item:
                 clean_item_num = clean_item.replace('.', '').replace(',', '.')
            elif ',' in clean_item:
                 clean_item_num = clean_item.replace(',', '.')
            else:
                 clean_item_num = clean_item
            
            try:
                val = float(clean_item_num)
                parsed['monto'] = val
                continue
            except ValueError:
                pass
        
        # 3. Si no es fecha ni monto, es descripción
        parsed['descripcion'].append(item)

    # Defaults si falta data
    if not parsed['fecha']: parsed['fecha'] = datetime.now(get_client_time())
    if parsed['monto'] is None: parsed['monto'] = 0.0
    
    # Categorización
    full_desc = " ".join(parsed['descripcion']).lower()
    for keyword, cat in CATEGORY_MAP.items():
        if keyword in full_desc:
            parsed['categoria'] = cat
            break
            
    # Lógica de Signos (Ingreso vs Gasto)
    if parsed['categoria'] == 'Ingresos':
        parsed['tipo'] = 'Ingreso'
        parsed['monto'] = abs(parsed['monto'])
    else:
        parsed['tipo'] = 'Gasto'
        parsed['monto'] = -abs(parsed['monto']) # Se guarda negativo para flujo de caja

    return {
        'Fecha_Registro': datetime.now(get_client_time()).strftime("%Y-%m-%d %H:%M:%S"),
        'Fecha_Movimiento': parsed['fecha'].strftime("%Y-%m-%d"),
        'Descripción': " ".join(parsed['descripcion']).title(),
        'Categoría': parsed['categoria'],
        'Monto': parsed['monto'],
        'Mes_Año': parsed['fecha'].strftime("%Y-%m")
    }

def run_etl_process(sh):
    """
    Proceso ETL: Lee Borrador, detecta Metas Múltiples, parsea gastos,
    guarda históricos y limpia el borrador.
    """
    try:
        ws_borrador = sh.worksheet("Borrador_Finanzas")
    except gspread.exceptions.WorksheetNotFound:
        ws_borrador = sh.add_worksheet("Borrador_Finanzas", 100, 5)
        ws_borrador.update(values=[["Pegar aquí datos (ej: 'META: Disney, 5000' o gastos normales)"]], range_name='A1')

    try:
        ws_historica = sh.worksheet("Base_Datos_Historica")
    except gspread.exceptions.WorksheetNotFound:
        ws_historica = sh.add_worksheet("Base_Datos_Historica", 1000, 10)
        ws_historica.update(values=[['Fecha_Registro', 'Fecha_Movimiento', 'Descripción', 'Categoría', 'Monto', 'Mes_Año']], range_name='A1')

    raw_data = ws_borrador.get_all_values()
    if not raw_data: return False

    clean_rows = []
    metas_buffer = []
    meta_updated = False
    
    print(f"🔄 Procesando {len(raw_data)} filas...")

    for row in raw_data:
        if not any(row): continue
        row_str = str(row[0]).strip()
        
        # --- Lógica de Metas Múltiples ---
        if row_str.upper().startswith("META:"):
            # Formato esperado: META: Nombre, Monto, Fecha(Opcional)
            try:
                # Remove "META:" prefix
                content = row_str[5:].strip()
                parts = content.split(',')
                if len(parts) >= 2:
                    meta_nombre = parts[0].strip()
                    meta_monto = float(parts[1].strip())
                    meta_fecha = parts[2].strip() if len(parts) > 2 else None
                    
                    metas_buffer.append({
                        "name": meta_nombre,
                        "target": meta_monto,
                        "date": meta_fecha
                    })
            except Exception as e:
                print(f"⚠️ Error procesando META '{row_str}': {e}")
            continue 

        if "Pegar aquí" in row_str: continue
        
        # Parseo de Gasto/Ingreso
        parsed = smart_parse_row(row)
        clean_rows.append([
            parsed['Fecha_Registro'],
            parsed['Fecha_Movimiento'],
            parsed['Descripción'],
            parsed['Categoría'],
            parsed['Monto'],
            parsed['Mes_Año']
        ])

    # Persistir Metas si Hubo (JSON en Dashboard Z1)
    if metas_buffer:
        try:
            ws_dash = sh.worksheet("Dashboard")
        except:
            ws_dash = sh.add_worksheet("Dashboard", 100, 20)
        
        # Guardar lista completa de metas como un string JSON
        ws_dash.update(values=[[json.dumps(metas_buffer)]], range_name='Z1')
        print(f"🎯 {len(metas_buffer)} Metas actualizadas en Dashboard (Z1).")
        meta_updated = True
    
    # Salir si no hubo nada relevante
    if not clean_rows and not meta_updated:
        print("ℹ️ No se detectaron datos nuevos.")
        return False
    
    if clean_rows:
        ws_historica.append_rows(clean_rows)
        print(f"✅ Cargados {len(clean_rows)} movimientos históricos.")
    else:
        print("ℹ️ Solo actualización de Metas, sin gastos nuevos.")

    # Limpiar Borrador
    ws_borrador.clear()
    ws_borrador.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')

    return True

def generate_reporting(sh):
    """Genera el Dashboard con Diseño Profesional V3.5 (Bordes y Colores)."""
    try:
        ws_db = sh.worksheet("Base_Datos_Historica")
        data = ws_db.get_all_records()
    except gspread.exceptions.WorksheetNotFound:
        print("⚠️ No existe Base de Datos Histórica.")
        return

    df = pd.DataFrame(data)
    if df.empty: return

    # Limpieza de montos y tipos
    if df['Monto'].dtype == 'O': 
         df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
    df['Monto'] = pd.to_numeric(df['Monto'])

    # --- 0. RECUPERAR METAS (JSON en Z1) ---
    goals = []
    try:
        ws_dash_temp = sh.worksheet("Dashboard")
        json_meta = ws_dash_temp.acell('Z1').value
        if json_meta:
            goals = json.loads(json_meta)
    except:
        pass 
    if not isinstance(goals, list): goals = []

    # --- LÓGICA CONTABLE ---
    total_ingresos = float(df[df['Monto'] > 0]['Monto'].sum())
    df_negativos = df[df['Monto'] < 0].copy()
    
    # Ahorro
    df_ahorro = df_negativos[df_negativos['Categoría'] == 'Ahorro e Inversion']
    total_ahorro = float(df_ahorro['Monto'].abs().sum())

    # Gastos Reales
    df_gastos_reales = df_negativos[df_negativos['Categoría'] != 'Ahorro e Inversion']
    total_gastos_reales = float(df_gastos_reales['Monto'].abs().sum())

    # Balance Líquido
    balance_liquido = total_ingresos - total_gastos_reales - total_ahorro

    # --- PREPARACIÓN DE TABLAS ---
    category_group = df_gastos_reales.groupby('Categoría')['Monto'].sum().abs().sort_values(ascending=False).reset_index()
    
    table_a_rows = [['Categoría', 'Monto']]
    for _, row in category_group.iterrows():
        table_a_rows.append([row['Categoría'], float(row['Monto'])])

    meses = sorted(df['Mes_Año'].unique())
    table_b_rows = [['Mes', 'Ingresos', 'Gastos', 'Ahorro', 'Balance']]
    for mes in meses:
        df_mes = df[df['Mes_Año'] == mes]
        ing = float(df_mes[df_mes['Monto'] > 0]['Monto'].sum())
        gas = float(df_mes[(df_mes['Monto'] < 0) & (df_mes['Categoría'] != 'Ahorro e Inversion')]['Monto'].sum())
        aho = float(df_mes[df_mes['Categoría'] == 'Ahorro e Inversion']['Monto'].sum())
        gas = abs(gas)
        aho = abs(aho)
        neto = ing - gas - aho
        table_b_rows.append([mes, ing, gas, aho, neto])

    # --- ESCRITURA DASHBOARD ---
    try:
        ws_dash = sh.worksheet("Dashboard")
        sheet_id = ws_dash.id
    except gspread.exceptions.WorksheetNotFound:
        ws_dash = sh.add_worksheet("Dashboard", 100, 20)
        sheet_id = ws_dash.id

    # 1. Limpieza de Gráficos Previos
    try:
        ws_dash.clear() # Limpia contenido
        requests = []
        res = sh.client.request('get', f"https://sheets.googleapis.com/v4/spreadsheets/{sh.id}", params={'fields': 'sheets(properties(sheetId),charts(chartId))'}).json()
        for s in res.get('sheets', []):
            if s['properties']['sheetId'] == sheet_id and 'charts' in s:
                for c in s['charts']:
                    requests.append({"deleteEmbeddedObject": {"objectId": c['chartId']}})
        if requests: sh.batch_update({'requests': requests})
    except: pass

    # 2. Restaurar Metas en Z1 (para no perderlas al hacer clear)
    if goals:
        ws_dash.update(values=[[json.dumps(goals)]], range_name='Z1')

    # --- RENDERIZADO DE BLOQUES ---

    # A. Métricas (A1:D2)
    ws_dash.update(values=[["DASHBOARD PATRIMONIAL 2026"]], range_name='A1')
    headers_met = ['Ingresos Totales', 'Gastos Consumo', '💰 Ahorro/Inversión', 'Balance Líquido']
    vals_met = [total_ingresos, total_gastos_reales, total_ahorro, balance_liquido]
    ws_dash.update(values=[headers_met, vals_met], range_name='A2')

    # B. Asesor (A5)
    if total_ingresos > 0:
        savings_rate = (total_ahorro + balance_liquido) / total_ingresos
    else:
        savings_rate = 0
    
    # Insights
    top_cat = category_group.iloc[0]['Categoría'] if not category_group.empty else "N/A"

    if savings_rate < 0.20:
        msg = f"⚠️ ALERTA: Tasa de Ahorro Baja ({savings_rate:.1%}). Mayor Fuga: {top_cat}."
        color_asesor = {"red": 1.0, "green": 0.9, "blue": 0.9} 
    else:
        msg = f"✅ SALUDABLE: Ahorraste el {savings_rate:.1%} de tus ingresos."
        color_asesor = {"red": 0.9, "green": 1.0, "blue": 0.9} 

    ws_dash.update(values=[[msg]], range_name='A5')
    ws_dash.merge_cells("A5:E5")

    # --- C. RENDERIZADO DE METAS (Multi-Goal Rows 7, 10, 13) ---
    ws_dash.update(values=[["🎯 METAS FINANCIERAS"]], range_name='A7')
    
    capital_total = total_ahorro + balance_liquido # Capital real disponible para metas
    
    current_row = 7 # Empezamos en A7 (Titulo va en A6 en realidad, pero usaremos lógica dinámica)
    # Ajuste: Titulo 'METAS' ya ocupa A7? No, gspread A7 es la celda.
    # El usuario pide metas en A7, A10, A13.
    # Usemos A6 para el título "METAS FINANCIERAS"
    ws_dash.update(values=[["🎯 METAS FINANCIERAS"]], range_name='A6')
    
    current_row = 7
    if not goals:
        ws_dash.update(values=[["No hay metas activas."]], range_name=f'A{current_row}')
    
    # Procesar hasta 3 metas
    for i, goal in enumerate(goals[:3]):
        # Cada meta ocupa 3 filas:
        # Row X: Index. Nombre
        # Row X+1: Barra Status
        # Row X+2: Contexto Tiempo
        
        g_name = goal.get("name", "Meta")
        g_target = float(goal.get("target", 0))
        g_date = goal.get("date")
        
        pct = capital_total / g_target if g_target > 0 else 0
        gap = g_target - capital_total
        
        # 1. Header Meta
        header_txt = f"{i+1}. {g_name}"
        ws_dash.update(values=[[header_txt]], range_name=f'A{current_row}')
        
        # 2. Status Bar Line
        status_txt = f"Capital: ${capital_total:,.0f} / Obj: ${g_target:,.0f} ({pct:.1%})"
        ws_dash.update(values=[[status_txt]], range_name=f'A{current_row+1}')
        
        # 3. Time Context Line
        time_txt = ""
        if g_date and gap > 0:
            try:
                dt_target = datetime.strptime(g_date, "%Y-%m-%d")
                days_left = (dt_target - datetime.now()).days
                if days_left > 0:
                    monthly = gap / (days_left/30)
                    time_txt = f"⏳ Faltan {days_left} días. Ahorro sug: ${monthly:,.0f}/mes"
                else:
                    time_txt = "⌛ Fecha alcanzada."
            except: pass
        elif gap <= 0:
            time_txt = f"🎉 ¡OBJETIVO CUBIERTO! Superávit: +${abs(gap):,.0f}"
        
        if time_txt:
            ws_dash.update(values=[[time_txt]], range_name=f'A{current_row+2}')

        # Mergear las celdas para que se vea como tarjeta
        ws_dash.merge_cells(f"A{current_row}:E{current_row}")   # Header
        ws_dash.merge_cells(f"A{current_row+1}:E{current_row+1}") # Status
        ws_dash.merge_cells(f"A{current_row+2}:E{current_row+2}") # Time

        # Avanzar 3 filas para la siguiente meta (7 -> 10 -> 13)
        current_row += 3 


    # --- D. MODULO FISCAL AVANZADO (H2) ---
    fiscal_rows = [['CONCEPTO FISCAL (ANUAL)', 'MONTO']]
    
    # Impuestos
    tax_df = df_negativos[df_negativos['Categoría'].str.contains('Impuestos', na=False)]
    if not tax_df.empty:
        tax_group = tax_df.groupby('Categoría')['Monto'].sum().abs()
        for cat, val in tax_group.items():
            fiscal_rows.append([cat, float(val)])
    else:
        fiscal_rows.append(['Sin Impuestos', 0.0])
    
    total_tax = tax_df['Monto'].abs().sum() if not tax_df.empty else 0
    fiscal_rows.append(['TOTAL IMPUESTOS', float(total_tax)])
    
    # Separador
    fiscal_rows.append(['', ''])
    fiscal_rows.append(['--- DEDUCIBLES ---', ''])
    
    # Deducibles
    ded_df = df_negativos[df_negativos['Categoría'].str.contains('Deducible', na=False)]
    if not ded_df.empty:
        ded_group = ded_df.groupby('Categoría')['Monto'].sum().abs()
        for cat, val in ded_group.items():
            fiscal_rows.append([cat, float(val)])
    else:
        fiscal_rows.append(['Sin Deducibles', 0.0])

    total_ded = ded_df['Monto'].abs().sum() if not ded_df.empty else 0    
    fiscal_rows.append(['TOTAL DEDUCIBLE ANUAL', float(total_ded)])

    # Render en H2
    ws_dash.update(values=fiscal_rows, range_name='H2')
    
    # --- E. TABLAS DE DATOS (Dynamic Layout Row 22+) ---
    START_ROW = 22
    
    ws_dash.update(values=[["GASTOS POR CATEGORÍA"]], range_name=f'A{START_ROW}')
    ws_dash.update(values=table_a_rows, range_name=f'A{START_ROW+1}')
    
    ws_dash.update(values=[["EVOLUCIÓN MENSUAL"]], range_name=f'E{START_ROW}')
    ws_dash.update(values=table_b_rows, range_name=f'E{START_ROW+1}')

    # --- DISEÑO VISUAL (API BATCH UPDATE) ---
    # Colores Solicitados
    BLUE_DARK = {"red": 0.2, "green": 0.3, "blue": 0.5} # #334C80 aprox
    BLUE_LIGHT = {"red": 0.3, "green": 0.5, "blue": 0.7} # #4C80B3 aprox
    GREY_DARK = {"red": 0.4, "green": 0.4, "blue": 0.4} # #666666 aprox
    WHITE = {"red": 1, "green": 1, "blue": 1}

    # Meta Gradients (Verde si cubierto, Naranja si falta)
    def get_meta_color(completed):
        return {"red": 0.5, "green": 0.8, "blue": 0.5} if completed else {"red": 1.0, "green": 0.9, "blue": 0.8}

    fmt_requests = []

    # 1. Estilo Título (A1)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"fontSize": 16, "bold": True}}},
            "fields": "userEnteredFormat(textFormat)"
        }
    })

    # 2. Estilo Métricas (A2:D3)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 0, "endColumnIndex": 4},
            "cell": {"userEnteredFormat": {"backgroundColor": BLUE_DARK, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    # Bordes Métricas
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 3, "startColumnIndex": 0, "endColumnIndex": 4},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })

    # 3. Estilo Asesor (A5)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5, "startColumnIndex": 0, "endColumnIndex": 5},
            "cell": {"userEnteredFormat": {"backgroundColor": color_asesor, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })

    # 4. Estilo Metas (A6 Header)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 5, "endRowIndex": 6, "startColumnIndex": 0, "endColumnIndex": 5},
            "cell": {"userEnteredFormat": {"textFormat": {"fontSize": 11, "bold": True, "foregroundColor": {"blue":0.8}}}},
            "fields": "userEnteredFormat(textFormat)"
        }
    })
    
    # Estilo de las Cartas de Metas (A7 a A16 aprox)
    # Aplicaremos estilo a las 3 posibles tarjetas
    # Tarjeta 1: A7-A9 (Index 6-9)
    # Tarjeta 2: A10-A12 (Index 9-12)
    # Tarjeta 3: A13-A15 (Index 12-15)
    for i in range(3):
        start_r = 6 + (i*3) # 6, 9, 12
        end_r = start_r + 3 
        
        # Color de fondo suave para las tarjetas
        fmt_requests.append({
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": start_r, "endRowIndex": end_r, "startColumnIndex": 0, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"backgroundColor": {"red": 0.98, "green": 0.98, "blue": 0.98}, "horizontalAlignment": "LEFT"}},
                "fields": "userEnteredFormat(backgroundColor,horizontalAlignment)"
            }
        })
        # Borde exterior de cada tarjeta
        fmt_requests.append({
            "updateBorders": {
                "range": {"sheetId": sheet_id, "startRowIndex": start_r, "endRowIndex": end_r, "startColumnIndex": 0, "endColumnIndex": 5},
                "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}
            }
        })

    # 5. Estilo Tablas (Desde A22)
    len_a = len(table_a_rows)
    len_b = len(table_b_rows)
    api_row_idx = START_ROW - 1 # 21

    # Header Tabla A
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+1, "startColumnIndex": 0, "endColumnIndex": 2},
            "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    # Bordes Tabla A
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_a, "startColumnIndex": 0, "endColumnIndex": 2},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })
    
    # Header Tabla B
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+1, "startColumnIndex": 4, "endColumnIndex": 9},
            "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    # Bordes Tabla B
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_b, "startColumnIndex": 4, "endColumnIndex": 9},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })

    # 6. Estilo Fiscal (H2)
    fiscal_len = len(fiscal_rows)
    # Header
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 7, "endColumnIndex": 9},
            "cell": {"userEnteredFormat": {"backgroundColor": GREY_DARK, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    # Bordes Fiscal
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1+fiscal_len, "startColumnIndex": 7, "endColumnIndex": 9},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })
    
    if fmt_requests:
        sh.batch_update({"requests": fmt_requests})

    # 8. GRÁFICOS
    chart_reqs = []
    
    # Torta (Row 22, Col H)
    chart_reqs.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Distribución del Gasto",
                    "pieChart": {
                        "legendPosition": "RIGHT_LEGEND",
                        "threeDimensional": True,
                        "domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_a, "startColumnIndex": 0, "endColumnIndex": 1}]}},
                        "series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_a, "startColumnIndex": 1, "endColumnIndex": 2}]}}
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {"sheetId": sheet_id, "rowIndex": START_ROW, "columnIndex": 7}, 
                        "widthPixels": 450, "heightPixels": 300
                    }
                }
            }
        }
    })

    # Barras (Row 36)
    BAR_ROW = START_ROW + max(len_a, len_b) + 3
    
    chart_reqs.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Ingresos vs Gastos Reales",
                    "basicChart": {
                        "chartType": "COLUMN",
                        "legendPosition": "TOP_LEGEND",
                        "axis": [{"position": "BOTTOM_AXIS", "title": "Mes"}, {"position": "LEFT_AXIS", "title": "Monto"}],
                        "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_b, "startColumnIndex": 4, "endColumnIndex": 5}]}}}], 
                        "series": [
                            {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_b, "startColumnIndex": 5, "endColumnIndex": 6}]}}, "targetAxis": "LEFT_AXIS"},
                            {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": api_row_idx, "endRowIndex": api_row_idx+len_b, "startColumnIndex": 6, "endColumnIndex": 7}]}}, "targetAxis": "LEFT_AXIS"}
                        ]
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {"sheetId": sheet_id, "rowIndex": BAR_ROW, "columnIndex": 0}, 
                        "widthPixels": 650, "heightPixels": 400
                    }
                }
            }
        }
    })

    if len_a > 1 and len_b > 1:
        sh.batch_update({"requests": chart_reqs})
        print("📊 Dashboard Estilizado V3.5 Generado.")

    
def main():
    print("🚀 Iniciando Sistema Financiero V3.5 Final (TZ + Layout Fix)...")
    
    # Check Timezone
    print(f"🕒 Zona Horaria Activa: {get_client_time()}")

    try:
        creds = get_credentials()
        client = gspread.authorize(creds)
        # Busca el nombre en las variables de entorno, si no hay, usa el tuyo por defecto
        TARGET_SHEET = os.getenv("SHEET_NAME", "Finance_Automation_Test")
        print(f"📂 Abriendo hoja de cálculo: {TARGET_SHEET}")
        sh = client.open(TARGET_SHEET)
        
        updated = run_etl_process(sh)
        # Siempre generar reporte si hubo update o si forzamos
        generate_reporting(sh)
        
        print("\n✅ Reporte actualizado con éxito.")
    except Exception as e:
        print(f"\n❌ Error Crítico: {e}")

if __name__ == "__main__":
    main()