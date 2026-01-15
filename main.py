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
# IMPORTANTE: El orden importa. Las categorías más específicas (Fiscal, Deudas) 
# deben ir ANTES que las genéricas (Ingresos, Supermercado) para evitar falsos positivos.
# Ejemplo: "Sueldo Domestica" debe matchear "Domestica" antes que "Sueldo".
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

    # --- 3. INGRESOS (Generic terms like 'Sueldo' come after specific Deductibles) ---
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

    # --- 4. AHORRO E INVERSION ---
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
    """Obtiene la zona horaria del cliente o usa AR por defecto."""
    tz_name = os.getenv("CLIENT_TIMEZONE", "America/Argentina/Buenos_Aires")
    try:
        return pytz.timezone(tz_name)
    except:
        return pytz.timezone("America/Argentina/Buenos_Aires")

def smart_parse_row(row_values):
    """
    Analiza una fila cruda para extraer Fecha, Descripción y Monto.
    Utiliza el CATEGORY_MAP ordenado para priorizar keywords específicas.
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

    # Defaults
    if not parsed['fecha']: parsed['fecha'] = datetime.now(get_client_time())
    if parsed['monto'] is None: parsed['monto'] = 0.0
    
    # Categorización (Recorre el Dict en orden - Python 3.7+ respeta orden de inserción)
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
        parsed['monto'] = -abs(parsed['monto'])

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
    ETL con Corrección de Persistencia de Metas:
    Lee Z1, agrega nuevas metas (sin pisar las viejas), guarda y limpia.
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

    # Para Metas, necesitamos acceso al Dashboard donde se persisten (Z1)
    try:
        ws_dash = sh.worksheet("Dashboard")
    except:
        ws_dash = sh.add_worksheet("Dashboard", 100, 20)

    raw_data = ws_borrador.get_all_values()
    if not raw_data: return False

    clean_rows = []
    new_goals = []
    meta_updated = False
    
    print(f"🔄 Procesando {len(raw_data)} filas...")

    for row in raw_data:
        if not any(row): continue
        row_str = str(row[0]).strip()
        
        # --- Lógica de Metas ---
        if row_str.upper().startswith("META:"):
            try:
                content = row_str[5:].strip()
                parts = content.split(',')
                if len(parts) >= 2:
                    meta_nombre = parts[0].strip()
                    meta_monto = float(parts[1].strip())
                    meta_fecha = parts[2].strip() if len(parts) > 2 else None
                    
                    new_goals.append({
                        "name": meta_nombre,
                        "target": meta_monto,
                        "date": meta_fecha
                    })
            except Exception as e:
                print(f"⚠️ Error parsing META: {e}")
            continue 

        if "Pegar aquí" in row_str: continue
        
        parsed = smart_parse_row(row)
        clean_rows.append([
            parsed['Fecha_Registro'],
            parsed['Fecha_Movimiento'],
            parsed['Descripción'],
            parsed['Categoría'],
            parsed['Monto'],
            parsed['Mes_Año']
        ])

    # --- Persistencia Inteligente de Metas (Acumulativa) ---
    if new_goals:
        # 1. Leer metas existentes
        current_goals = []
        try:
            val = ws_dash.acell('Z1').value
            if val:
                current_goals = json.loads(val)
        except:
            pass
        
        if not isinstance(current_goals, list): current_goals = []

        # 2. Agregar nuevas (Update or Append)
        # Estrategia: Si el nombre coincide, actualizamos. Si no, agregamos.
        for ng in new_goals:
            found = False
            for i, cg in enumerate(current_goals):
                if cg.get('name', '').lower() == ng['name'].lower():
                    current_goals[i] = ng # Update existing
                    found = True
                    break
            if not found:
                current_goals.append(ng)
        
        # 3. Guardar todo de vuelta
        ws_dash.update(values=[[json.dumps(current_goals)]], range_name='Z1')
        print(f"🎯 Metas actualizadas. Total activas: {len(current_goals)}")
        meta_updated = True
    
    # --- Guardado de Gastos ---
    if not clean_rows and not meta_updated:
        print("ℹ️ Sin cambios.")
        return False
    
    if clean_rows:
        ws_historica.append_rows(clean_rows)
        print(f"✅ Gastos cargados: {len(clean_rows)}")
    
    # Limpiar Borrador
    ws_borrador.clear()
    ws_borrador.update(values=[["DATA PROCESADA - Pegar nuevos datos aquí..."]], range_name='A1')

    return True

def generate_reporting(sh):
    """Genera el Dashboard V3.5 con Layout Dinámico (Fila 22)."""
    try:
        ws_db = sh.worksheet("Base_Datos_Historica")
        data = ws_db.get_all_records()
    except:
        return

    df = pd.DataFrame(data)
    if df.empty: return

    if df['Monto'].dtype == 'O': 
         df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
    df['Monto'] = pd.to_numeric(df['Monto'])

    # --- Metas ---
    try:
        ws_dash = sh.worksheet("Dashboard")
        json_meta = ws_dash.acell('Z1').value
        goals = json.loads(json_meta) if json_meta else []
    except:
        goals = []
        try:
            ws_dash = sh.add_worksheet("Dashboard", 100, 20)
        except: pass

    # --- Cálculos ---
    total_ingresos = float(df[df['Monto'] > 0]['Monto'].sum())
    df_negativos = df[df['Monto'] < 0]
    
    df_ahorro = df_negativos[df_negativos['Categoría'] == 'Ahorro e Inversion']
    total_ahorro = float(df_ahorro['Monto'].abs().sum())

    df_gastos_reales = df_negativos[df_negativos['Categoría'] != 'Ahorro e Inversion']
    total_gastos_reales = float(df_gastos_reales['Monto'].abs().sum())

    balance_liquido = total_ingresos - total_gastos_reales - total_ahorro

    # --- Tablas Data ---
    cat_grp = df_gastos_reales.groupby('Categoría')['Monto'].sum().abs().sort_values(ascending=False).reset_index()
    table_a = [['Categoría', 'Monto']] + cat_grp[['Categoría', 'Monto']].values.tolist()

    meses = sorted(df['Mes_Año'].unique())
    table_b = [['Mes', 'Ingresos', 'Gastos', 'Ahorro', 'Balance']]
    for m in meses:
        d = df[df['Mes_Año'] == m]
        i = float(d[d['Monto']>0]['Monto'].sum())
        g = abs(float(d[(d['Monto']<0) & (d['Categoría']!='Ahorro e Inversion')]['Monto'].sum()))
        a = abs(float(d[d['Categoría']=='Ahorro e Inversion']['Monto'].sum()))
        table_b.append([m, i, g, a, i-g-a])

    # --- Render ---
    sheet_id = ws_dash.id
    ws_dash.clear()
    
    # 1. Recuperar Metas (Si Clear borró Z1)
    if goals:
        ws_dash.update(values=[[json.dumps(goals)]], range_name='Z1')

    # 2. Métricas
    ws_dash.update(values=[["DASHBOARD PATRIMONIAL 2026"]], range_name='A1')
    ws_dash.update(values=[['Ingresos', 'Gastos', 'Ahorro Total', 'Balance'], 
                           [total_ingresos, total_gastos_reales, total_ahorro, balance_liquido]], range_name='A2')

    # 3. Asesor
    sav_rate = (total_ahorro + balance_liquido)/total_ingresos if total_ingresos else 0
    top_c = cat_grp.iloc[0]['Categoría'] if not cat_grp.empty else "-"
    msg = f"⚠️ ALERTA: Ahorro bajo ({sav_rate:.1%}). Fuga en: {top_c}" if sav_rate < 0.2 else f"✅ SALUDABLE: Ahorro del {sav_rate:.1%}."
    color_asesor = {"red": 1, "green": 0.9, "blue": 0.9} if sav_rate < 0.2 else {"red": 0.9, "green": 1, "blue": 0.9}
    ws_dash.update(values=[[msg]], range_name='A5')
    ws_dash.merge_cells("A5:E5")

    # 4. Metas Loop
    ws_dash.update(values=[["🎯 METAS (Detalle)"]], range_name='A6')
    cap_avail = total_ahorro + balance_liquido
    cur_row = 7
    if not goals:
         ws_dash.update(values=[["Sin metas activas."]], range_name='A7')
    
    for i, g in enumerate(goals[:3]): # Max 3 widgets
        vals = []
        name = g.get('name', 'Meta')
        target = float(g.get('target', 1))
        
        pct = cap_avail / target
        rem = target - cap_avail
        
        vals.append([f"{i+1}. {name}"])
        vals.append([f"Progreso: ${cap_avail:,.0f} / ${target:,.0f} ({pct:.1%})"])
        
        extra = ""
        if g.get('date'):
            try:
                days = (datetime.strptime(g['date'], "%Y-%m-%d") - datetime.now()).days
                if days > 0 and rem > 0:
                    extra = f"Faltan {days} días. Ahorra ${rem/days*30:,.0f}/mes"
                elif rem <= 0:
                    extra = "¡Completada!"
            except: pass
        
        vals.append([extra])
        ws_dash.update(values=vals, range_name=f'A{cur_row}')
        ws_dash.merge_cells(f"A{cur_row}:E{cur_row}")
        ws_dash.merge_cells(f"A{cur_row+1}:E{cur_row+1}")
        ws_dash.merge_cells(f"A{cur_row+2}:E{cur_row+2}")
        cur_row += 4

    # 5. Fiscal (H2)
    fisc_data = [['FISCAL (AFIP)', 'Monto']]
    tax = df_negativos[df_negativos['Categoría'].str.contains('Impuestos', na=False)]['Monto'].abs().sum()
    ded = df_negativos[df_negativos['Categoría'].str.contains('Deducible', na=False)]['Monto'].abs().sum()
    
    fisc_data.append(['Total Impuestos', tax])
    fisc_data.append(['Total Deducibles', ded])
    
    # Desglose items
    if not df_negativos.empty:
        sub = df_negativos[df_negativos['Categoría'].str.contains('Impuestos|Deducible', regex=True)]
        grp = sub.groupby('Categoría')['Monto'].sum().abs()
        for c, v in grp.items():
            fisc_data.append([f"  > {c}", float(v)])
            
    ws_dash.update(values=fisc_data, range_name='H2')

    # 6. Tablas Layout (Row 22)
    START_ROW = 22
    ws_dash.update(values=[["GASTOS POR CATEGORÍA"]], range_name=f'A{START_ROW}')
    ws_dash.update(values=table_a, range_name=f'A{START_ROW+1}')
    
    ws_dash.update(values=[["EVOLUCIÓN"]], range_name=f'E{START_ROW}')
    ws_dash.update(values=table_b, range_name=f'E{START_ROW+1}')
    
    # 7. Batch Update Styles (Summarized for brevity/robustness)
    reqs = []
    # Title
    reqs.append({"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex":0, "endColumnIndex":1}, "cell": {"userEnteredFormat": {"textFormat": {"fontSize": 14, "bold": True}}}, "fields": "userEnteredFormat(textFormat)"}})
    # Headers Metrics
    reqs.append({"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex":0, "endColumnIndex":4}, "cell": {"userEnteredFormat": {"backgroundColor": {"red": 0.2, "green": 0.3, "blue": 0.5}, "textFormat": {"foregroundColor": {"red":1,"green":1,"blue":1}, "bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"}})
    # Asesor
    reqs.append({"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5, "startColumnIndex":0, "endColumnIndex":5}, "cell": {"userEnteredFormat": {"backgroundColor": color_asesor, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"}})
    # Table Headers A & E
    r_idx = START_ROW - 1 + 1 # Row index for table headers (A23 -> index 22) 
    # Actually Title is A22 (Index 21), Header is A23 (Index 22).
    # Wait, update values A{START_ROW} is Title. A{START_ROW+1} is Table (Header inside).
    # So header is at START_ROW + 0 (if table_a includes header).
    # Correct: table_a has headers.
    t_idx = START_ROW # Index for table start (row 23 in 1-based is index 22)
    
    reqs.append({"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": t_idx, "endRowIndex": t_idx+1, "startColumnIndex":0, "endColumnIndex":2}, "cell": {"userEnteredFormat": {"backgroundColor": {"red": 0.3, "green": 0.5, "blue": 0.7}, "textFormat": {"foregroundColor": {"red":1,"green":1,"blue":1}, "bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"}})
    reqs.append({"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": t_idx, "endRowIndex": t_idx+1, "startColumnIndex":4, "endColumnIndex":9}, "cell": {"userEnteredFormat": {"backgroundColor": {"red": 0.3, "green": 0.5, "blue": 0.7}, "textFormat": {"foregroundColor": {"red":1,"green":1,"blue":1}, "bold": True}, "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat"}})
    
    sh.batch_update({"requests": reqs})

    # 8. Charts
    creqs = []
    # Pie
    creqs.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "Distribución",
                    "pieChart": {
                        "legendPosition": "RIGHT_LEGEND",
                        "domain": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": t_idx, "endRowIndex": t_idx+len(table_a), "startColumnIndex": 0, "endColumnIndex": 1}]}},
                        "series": {"sourceRange": {"sources": [{"sheetId": sheet_id, "startRowIndex": t_idx, "endRowIndex": t_idx+len(table_a), "startColumnIndex": 1, "endColumnIndex": 2}]}}
                    }
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {"sheetId": sheet_id, "rowIndex": START_ROW, "columnIndex": 7}, # H22
                        "widthPixels": 400, "heightPixels": 300
                    }
                }
            }
        }
    })
    try:
        sh.batch_update({"requests": creqs})
    except: pass
    
    print("📊 Reporte Finalizado.")

def main():
    print("🚀 Iniciando Bot Financiero V3.5 (Critical Fixes)...")
    try:
        creds = get_credentials()
        client = gspread.authorize(creds)
        sh_name = os.getenv("SHEET_NAME", "Finance_Automation_Test")
        sh = client.open(sh_name)
        
        run_etl_process(sh)
        generate_reporting(sh)
        
        print(f"✅ Proceso completado en: {sh_name}")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    main()