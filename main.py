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
# IMPORTANTE: El orden de definición importa. 
# Las categorías más específicas (Fiscal, Deudas) deben ir PRIMERO.
# La categoría 'Ingresos' debe ir DESPUÉS de las deducciones para evitar que "Sueldo Domestica" sea Ingreso.
CATEGORY_MAP = {
    # --- 1. FISCAL Y DEDUCIBLES (Prioridad Alta - AFIP) ---
    'monotributo': 'Impuestos - Monotributo',
    'autonomos': 'Impuestos - Responsable Inscripto',
    'vep': 'Impuestos - General',
    'afip': 'Impuestos - General',
    'iibb': 'Impuestos - IIBB',
    'ingresos brutos': 'Impuestos - IIBB',
    'bienes personales': 'Impuestos - Bienes Personales',
    'bbpp': 'Impuestos - Bienes Personales',
    'tasas': 'Impuestos - Tasas Municipales',
    'abl': 'Impuestos - Tasas Municipales',
    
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

    # --- 2. DEUDAS PRIORITARIAS ---
    'tarjeta': 'Tarjetas/Deudas',
    'visa': 'Tarjetas/Deudas',
    'master': 'Tarjetas/Deudas',
    'amex': 'Tarjetas/Deudas',
    'credito': 'Tarjetas/Deudas',
    'resumen': 'Tarjetas/Deudas',
    'cierre': 'Tarjetas/Deudas',
    'pago tc': 'Tarjetas/Deudas',

    # --- 3. INGRESOS (Generic terms check strictly AFTER specific Deductibles) ---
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

    # --- 4. AHORRO E INVERSION (Patrimonio) ---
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

    # --- 5. VIVIENDA Y SERVICIOS ---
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

    # --- 6. VIAJES Y TURISMO ---
    'hotel': 'Viajes y Turismo',
    'viaje': 'Viajes y Turismo',
    'turismo': 'Viajes y Turismo',
    'pasaje': 'Viajes y Turismo',
    'despegar': 'Viajes y Turismo',
    'airbnb': 'Viajes y Turismo',
    'escapada': 'Viajes y Turismo',
    'peaje': 'Viajes y Turismo',
    'ruta': 'Viajes y Turismo',

    # --- 7. SUPERMERCADO Y HOGAR ---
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

    # --- 8. TRANSPORTE ---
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

    # --- 9. COMIDA Y SALIDAS ---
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

    # --- 10. ENTRETENIMIENTO Y SUSCRIPCIONES ---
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

    # --- 11. SALUD Y CUIDADO PERSONAL ---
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

    # --- 12. COMPRAS Y EDUCACION ---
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

    # --- 13. OTROS ---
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
    """Devuelve la hora local del cliente (Argentina por defecto)"""
    try:
        return pytz.timezone('America/Argentina/Buenos_Aires')
    except:
        return pytz.UTC

def smart_parse_row(row_values):
    """
    Analiza una fila cruda para extraer Fecha, Descripción y Monto.
    Prioriza categorías Fiscal/Deudas antes que Ingresos.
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
        # 1. Fecha
        if not parsed['fecha']:
            dt = dateparser.parse(item, languages=['es', 'en'])
            if dt and 2000 < dt.year < 2100:
                parsed['fecha'] = dt
                continue
        
        # 2. Monto
        if parsed['monto'] is None:
            clean_item = item.replace('$', '').replace('€', '').strip()
            # Formatos numéricos variados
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
        
        # 3. Descripción
        parsed['descripcion'].append(item)

    # Defaults (Usa Hora Local)
    tz = get_client_time()
    if not parsed['fecha']: parsed['fecha'] = datetime.now(tz)
    if parsed['monto'] is None: parsed['monto'] = 0.0
    
    # Categorización Strict Order
    full_desc = " ".join(parsed['descripcion']).lower()
    for keyword, cat in CATEGORY_MAP.items():
        if keyword in full_desc:
            parsed['categoria'] = cat
            break
            
    # Asignación de Signo
    if parsed['categoria'] == 'Ingresos':
        parsed['tipo'] = 'Ingreso'
        parsed['monto'] = abs(parsed['monto'])
    else:
        parsed['tipo'] = 'Gasto'
        parsed['monto'] = -abs(parsed['monto']) # Se guarda negativo para flujo de caja

    return {
        'Fecha_Registro': datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S"),
        'Fecha_Movimiento': parsed['fecha'].strftime("%Y-%m-%d"),
        'Descripción': " ".join(parsed['descripcion']).title(),
        'Categoría': parsed['categoria'],
        'Monto': parsed['monto'],
        'Mes_Año': parsed['fecha'].strftime("%Y-%m")
    }

def run_etl_process(sh):
    """
    ETL Estable V3.5
    - Detecta META (Z1:Z3 Mode)
    - Procesa Gastos
    - Limpia Borrador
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
    meta_updated = False
    print(f"🔄 Procesando {len(raw_data)} filas...")
    
    for row in raw_data:
        if not any(row): continue
        
        # --- Lógica de Metas (Single Goal Logic preserved) ---
        meta_found_in_row = False
        for cell in row:
            cell_str = str(cell).strip()
            if cell_str.upper().startswith("META:"):
                # Formato: META: Nombre, Monto, Fecha
                try:
                    parts = cell_str.split(',')
                    meta_nombre = parts[0].split(':')[1].strip()
                    meta_monto = parts[1].strip()
                    meta_fecha = parts[2].strip() if len(parts) > 2 else ""
                    
                    # Persistir en Dashboard (Z1:Z3)
                    try:
                        ws_dash = sh.worksheet("Dashboard")
                    except:
                        ws_dash = sh.add_worksheet("Dashboard", 100, 20)
                    
                    ws_dash.update(values=[[meta_nombre], [meta_monto], [meta_fecha]], range_name='Z1')
                    print(f"🎯 Meta detectada y actualizada: {meta_nombre}")
                    meta_updated = True
                    meta_found_in_row = True
                    break 
                except Exception as e:
                    print(f"⚠️ Error procesando formato META: {e}")
        
        if meta_found_in_row:
            continue 

        if "Pegar aquí" in str(row[0]): continue
        parsed = smart_parse_row(row)

        clean_rows.append([
            parsed['Fecha_Registro'],
            parsed['Fecha_Movimiento'],
            parsed['Descripción'],
            parsed['Categoría'],
            parsed['Monto'],
            parsed['Mes_Año']
        ])

    # Si NO hay gastos Y NO se actualizó meta, salimos.
    if not clean_rows and not meta_updated:
        return False
    
    if clean_rows:
        ws_historica.append_rows(clean_rows)
        print(f"✅ Cargados {len(clean_rows)} movimientos.")
    else:
        print("ℹ️ No hubo gastos nuevos, solo actualización de Metas.")

    ws_borrador.clear()
    ws_borrador.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')
    return True

def generate_reporting(sh):
    """Genera el Dashboard V3.5 con Módulo Fiscal Avanzado (AFIP)."""
    try:
        ws_db = sh.worksheet("Base_Datos_Historica")
        data = ws_db.get_all_records()
    except gspread.exceptions.WorksheetNotFound:
        print("⚠️ No existe Base de Datos Histórica.")
        return

    df = pd.DataFrame(data)
    if df.empty: return

    if df['Monto'].dtype == 'O': 
         df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
    df['Monto'] = pd.to_numeric(df['Monto'])

    # --- 0. RESCATAR MEMORIA (META Z1:Z3) ---
    saved_meta_values = []
    try:
        ws_dash_temp = sh.worksheet("Dashboard")
        saved_meta_values = ws_dash_temp.get_values("Z1:Z3")
    except:
        pass 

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

    # 1. LIMPIEZA
    try:
        ws_dash.clear()
        requests = []
        res = sh.client.request('get', f"https://sheets.googleapis.com/v4/spreadsheets/{sh.id}", params={'fields': 'sheets(properties(sheetId),charts(chartId))'}).json()
        for s in res.get('sheets', []):
            if s['properties']['sheetId'] == sheet_id and 'charts' in s:
                for c in s['charts']:
                    requests.append({"deleteEmbeddedObject": {"objectId": c['chartId']}})
        if requests: sh.batch_update({'requests': requests})
    except: pass

    # 2. RESTAURAR MEMORIA
    if saved_meta_values:
        ws_dash.update(values=saved_meta_values, range_name='Z1')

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

    if not category_group.empty:
        top_cat = category_group.iloc[0]['Categoría']
        top_val = float(category_group.iloc[0]['Monto'])
    else:
        top_cat = "N/A"
        top_val = 0.0

    if savings_rate < 0.20:
        msg = f"⚠️ ALERTA: Tasa de Ahorro Baja ({savings_rate:.1%}). Fuga: {top_cat}."
        color_asesor = {"red": 1.0, "green": 0.9, "blue": 0.9} 
    else:
        msg = f"✅ SALUDABLE: Ahorraste el {savings_rate:.1%} de tus ingresos."
        color_asesor = {"red": 0.9, "green": 1.0, "blue": 0.9} 

    ws_dash.update(values=[[msg]], range_name='A5')
    ws_dash.merge_cells("A5:E5")

    # C. Metas (A7) - Single Goal Logic
    progress_pct = 0
    if saved_meta_values and len(saved_meta_values) >= 2:
        try:
            goal_name = saved_meta_values[0][0]
            goal_target = float(saved_meta_values[1][0])
            goal_date_str = saved_meta_values[2][0] if len(saved_meta_values) > 2 else None
            
            current_savings = total_ahorro + balance_liquido
            progress_pct = current_savings / goal_target if goal_target > 0 else 0
            
            msg_goal = f"🎯 Objetivo: {goal_name} | Acumulado: ${current_savings:,.0f} / ${goal_target:,.0f} ({progress_pct:.1%})"
            
            needed = goal_target - current_savings
            msg_sub = ""
            if goal_date_str:
                try:
                    # Timezone aware logic for deadline
                    tz = get_client_time()
                    target_dt = datetime.strptime(goal_date_str, "%Y-%m-%d").replace(tzinfo=None) # naive for diff
                    now_naive = datetime.now(tz).replace(tzinfo=None)
                    
                    days_left = (target_dt - now_naive).days
                    if needed > 0:
                        if days_left > 0:
                            monthly = needed / (days_left / 30)
                            msg_sub = f"⏳ Faltan {days_left} días. Meta: ${monthly:,.0f}/mes."
                        else:
                            msg_sub = "⌛ ¡Tiempo agotado!"
                    else:
                        surplus = abs(needed)
                        msg_sub = f"🚀 Superávit: +${surplus:,.0f} (Excedente)."
                except: pass
            
            ws_dash.update(values=[[msg_goal], [msg_sub]], range_name='A7')
            ws_dash.merge_cells("A7:E7")
            ws_dash.merge_cells("A8:E8")
        except: pass

    # D. Tablas de Datos (Dinámicas - Start Row 11 normally, check if fiscal pushes it)
    START_ROW = 11
    ws_dash.update(values=table_a_rows, range_name=f'A{START_ROW}') 
    ws_dash.update(values=table_b_rows, range_name=f'E{START_ROW}') 

    # E. Módulo Fiscal Avanzado (H2)
    # Categorías clave
    impuestos_pagados = float(df_negativos[df_negativos['Categoría'].str.contains('Impuestos', na=False)]['Monto'].abs().sum())
    deducibles = float(df_negativos[df_negativos['Categoría'].str.contains('Deducible', na=False)]['Monto'].abs().sum())
    
    fiscal_data = [
        ['RESUMEN FISCAL (AFIP)', 'Monto'],
        ['Total Facturado', total_ingresos],
        ['Impuestos Pagados', abs(impuestos_pagados)]
    ]
    
    # Desglose de Deducibles
    ganancias_df = df_negativos[df_negativos['Categoría'].str.contains('Deducible', na=False)]
    if not ganancias_df.empty:
         fiscal_data.append(['--- Potencial Deducción Ganancias ---', ''])
         fiscal_data.append(['Total Deducible Est.', abs(deducibles)])
         
    ws_dash.update(values=fiscal_data, range_name='H2')

    # --- DISEÑO VISUAL (API BATCH UPDATE) ---
    BLUE_DARK = {"red": 0.2, "green": 0.3, "blue": 0.5} 
    BLUE_LIGHT = {"red": 0.3, "green": 0.5, "blue": 0.7}
    GREY_DARK = {"red": 0.4, "green": 0.4, "blue": 0.4}
    WHITE = {"red": 1, "green": 1, "blue": 1}

    if progress_pct >= 1.0:
        META_BG = {"red": 0.5, "green": 0.8, "blue": 0.5} 
    else:
        META_BG = {"red": 1.0, "green": 0.9, "blue": 0.8} 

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
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5, "startColumnIndex": 0, "endColumnIndex": 5},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}
        }
    })

    # 4. Estilo Meta (A7:E8)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 6, "endRowIndex": 8, "startColumnIndex": 0, "endColumnIndex": 5},
            "cell": {"userEnteredFormat": {"backgroundColor": META_BG, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment)"
        }
    })
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 6, "endRowIndex": 8, "startColumnIndex": 0, "endColumnIndex": 5},
            "top": {"style": "SOLID_MEDIUM"}, "bottom": {"style": "SOLID_MEDIUM"}, "left": {"style": "SOLID_MEDIUM"}, "right": {"style": "SOLID_MEDIUM"}
        }
    })

    # 5. Estilo Tablas de Datos (Desde A11)
    len_a = len(table_a_rows)
    len_b = len(table_b_rows)
    row_idx = START_ROW - 1 # 10

    # Header Tabla A (Gastos)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+1, "startColumnIndex": 0, "endColumnIndex": 2},
            "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_a, "startColumnIndex": 0, "endColumnIndex": 2},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })

    # Header Tabla B (Evolución)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+1, "startColumnIndex": 4, "endColumnIndex": 9},
            "cell": {"userEnteredFormat": {"backgroundColor": BLUE_LIGHT, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_b, "startColumnIndex": 4, "endColumnIndex": 9},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })

    # 6. Estilo Fiscal (H2)
    len_fiscal = len(fiscal_data)
    fmt_requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 7, "endColumnIndex": 9},
            "cell": {"userEnteredFormat": {"backgroundColor": GREY_DARK, "textFormat": {"bold": True, "foregroundColor": WHITE}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
        }
    })
    fmt_requests.append({
        "updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1+len_fiscal, "startColumnIndex": 7, "endColumnIndex": 9},
            "top": {"style": "SOLID"}, "bottom": {"style": "SOLID"}, "left": {"style": "SOLID"}, "right": {"style": "SOLID"}, "innerHorizontal": {"style": "SOLID"}, "innerVertical": {"style": "SOLID"}
        }
    })

    if fmt_requests:
        sh.batch_update({"requests": fmt_requests})

    # 8. GRÁFICOS
    chart_reqs = []
    
    # Torta
    chart_reqs.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Distribución del Gasto (Sin Ahorros)",
                    "pieChart": {
                        "legendPosition": "RIGHT_LEGEND",
                        "threeDimensional": True,
                        "domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_a, "startColumnIndex": 0, "endColumnIndex": 1}]}},
                        "series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_a, "startColumnIndex": 1, "endColumnIndex": 2}]}}
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {"sheetId": sheet_id, "rowIndex": 7, "columnIndex": 10}, 
                        "widthPixels": 450, "heightPixels": 350
                    }
                }
            }
        }
    })

    # Barras
    chart_reqs.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Ingresos vs Gastos Reales (Evolución)",
                    "basicChart": {
                        "chartType": "COLUMN",
                        "legendPosition": "TOP_LEGEND",
                        "axis": [{"position": "BOTTOM_AXIS", "title": "Mes"}, {"position": "LEFT_AXIS", "title": "Monto"}],
                        "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_b, "startColumnIndex": 4, "endColumnIndex": 5}]}}}], 
                        "series": [
                            {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_b, "startColumnIndex": 5, "endColumnIndex": 6}]}}, "targetAxis": "LEFT_AXIS"},
                            {"series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": row_idx, "endRowIndex": row_idx+len_b, "startColumnIndex": 6, "endColumnIndex": 7}]}}, "targetAxis": "LEFT_AXIS"}
                        ]
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {"sheetId": sheet_id, "rowIndex": 22, "columnIndex": 10}, 
                        "widthPixels": 650, "heightPixels": 400
                    }
                }
            }
        }
    })

    if len_a > 1 and len_b > 1:
        sh.batch_update({"requests": chart_reqs})
        print("📊 Dashboard Estilizado Generado.")
    
def main():
    print("🚀 Iniciando Sistema Financiero V3.5 (Timezone + Fiscal)...")
    try:
        creds = get_credentials()
        client = gspread.authorize(creds)
        TARGET_SHEET = os.getenv("SHEET_NAME", "Finance_Automation_Test")
        print(f"📂 Abriendo hoja de cálculo: {TARGET_SHEET}")
        sh = client.open(TARGET_SHEET)
        
        run_etl_process(sh)
        generate_reporting(sh)
        
        print("\n✅ Reporte actualizado con éxito.")
    except Exception as e:
        print(f"\n❌ Error: {e}")

if __name__ == "__main__":
    main()