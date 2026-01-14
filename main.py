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
CATEGORY_MAP = {
    'sueldo': 'Ingresos',
    'nomina': 'Ingresos',
    'deposito': 'Ingresos',
    'venta': 'Ingresos',
    'cobro': 'Ingresos',
    'transferencia': 'Ingresos', # Cuidado, puede ser gasto transferido
    'uber': 'Transporte',
    'cabify': 'Transporte',
    'nafta': 'Transporte',
    'gasolina': 'Transporte',
    'subte': 'Transporte',
    'colectivo': 'Transporte',
    'super': 'Alimentacion',
    'mercado': 'Alimentacion',
    'coto': 'Alimentacion',
    'carrefour': 'Alimentacion',
    'pan': 'Alimentacion',
    'rappi': 'Comida',
    'pedidosya': 'Comida',
    'restaurant': 'Comida',
    'cena': 'Comida',
    'almuerzo': 'Comida',
    'lomit': 'Comida',
    'luz': 'Servicios',
    'agua': 'Servicios',
    'gas': 'Servicios',
    'internet': 'Servicios',
    'telefono': 'Servicios',
    'celular': 'Servicios',
    'seguro': 'Servicios',
    'arreglo': 'Servicios',
    'cine': 'Entretenimiento',
    'netflix': 'Entretenimiento',
    'suscripcion': 'Entretenimiento',
    'spotify': 'Entretenimiento',
    'gym': 'Salud',
    'farmacia': 'Salud'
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
    """Genera el Dashboard basado en Base_Datos_Historica."""
    ws_db = sh.worksheet("Base_Datos_Historica")
    data = ws_db.get_all_records()
    df = pd.DataFrame(data)
    
    if df.empty:
        print("⚠️ Base de datos vacía. Saltando Dashboard.")
        return

    # Convertir Monto a numérico
    df['Monto'] = pd.to_numeric(df['Monto'])
    
    # --- Agregaciones ---
    # Balance Total
    total_balance = df['Monto'].sum()
    
    # Evolución Mes a Mes
    # Pivot: Index=Mes_Año, Columns=Tipo(Inferido de signo), Values=Monto
    # Como ya tenemos signo negativo para gastos:
    # Ingresos = sum(Monto > 0)
    # Gastos = sum(Monto < 0)
    
    monthly_stats = df.groupby('Mes_Año')['Monto'].agg(
        Ingresos=lambda x: x[x>0].sum(),
        Gastos=lambda x: x[x<0].sum(), # Esto dará negativo, visualmente quizás queramos positivo
        Neto='sum'
    ).reset_index()
    
    # Formatear para GSpread
    report_rows = [["Mes", "Ingresos", "Gastos", "Balance Neto"]]
    for _, row in monthly_stats.iterrows():
        report_rows.append([
            row['Mes_Año'],
            row['Ingresos'],
            row['Gastos'], # Se mantiene el signo negativo para claridad contable
            row['Neto']
        ])
        
    # --- OUTPUT DASHBOARD ---
    try:
        ws_dash = sh.worksheet("Dashboard")
        ws_dash.clear()
    except gspread.exceptions.WorksheetNotFound:
        ws_dash = sh.add_worksheet("Dashboard", 100, 10)
    
    # Escribir
    ws_dash.update(values=[["BALANCE GENERAL TOTAL", float(total_balance)]], range_name='A1')
    ws_dash.update(values=[["EVOLUCIÓN MENSUAL"]], range_name='A4')
    ws_dash.update(values=report_rows, range_name='A5')
    
    print("📊 Dashboard Actualizado.")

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