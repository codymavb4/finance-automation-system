import os
import pytz
import json
import streamlit as st
from dataclasses import dataclass, field
from typing import Dict, List, Tuple
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

@dataclass(frozen=True)
class DashboardLayout:
    """Configuración Centralizada del Layout del Dashboard."""
    # --- COORDENADAS (1-based para gspread, 0-based para API) ---
    
    # Header
    TITLE_CELL: str = "A1"
    
    # Métricas (KPIs)
    METRICS_RANGE: str = "A3:D3" # Headers
    METRICS_VALUES: str = "A4:D4" # Values
    METRICS_BORDER_RANGE: Tuple[int, int, int, int] = (2, 4, 0, 4) # Index 0-based: RowStart, RowEnd, ColStart, ColEnd
    
    # Asesor
    ADVISOR_CELL: str = "A6"
    ADVISOR_RANGE: str = "A6:E6"
    ADVISOR_BORDER_IDX: Tuple[int, int, int, int] = (5, 6, 0, 5)
    
    # Meta
    META_WIDGET_START: str = "A8"
    META_RANGE_1: str = "A8:E8"
    META_RANGE_2: str = "A9:E9"
    META_BORDER_IDX: Tuple[int, int, int, int] = (7, 9, 0, 5)
    
    # Tablas
    TABLE_START_ROW_IDX: int = 10 # Fila 11 (0-based index)
    
    TABLE_A_HEADER: str = "A11"
    TABLE_A_START: str = "A12"
    TABLE_A_COLS: int = 2
    
    TABLE_B_HEADER: str = "D11"
    TABLE_B_START: str = "D12"
    TABLE_B_COLS: int = 5
    TABLE_B_MONTHS: int = 12
    
    FISCAL_DATA_CELL: str = "G2"
    FISCAL_BORDER_IDX: Tuple[int, int, int, int] = (1, 6, 6, 8)

    # Gráficos (Column Index J = 9)
    CHART_COL_IDX: int = 9 
    PIE_CHART_ROW_IDX: int = 0
    BAR_CHART_ROW_IDX: int = 15

    # --- COLORES RGB (0-1) ---
    COLOR_BLUE_DARK: dict = field(default_factory=lambda: {"red": 0.2, "green": 0.3, "blue": 0.5})
    COLOR_BLUE_LIGHT: dict = field(default_factory=lambda: {"red": 0.3, "green": 0.5, "blue": 0.7})
    COLOR_GREY_DARK: dict = field(default_factory=lambda: {"red": 0.4, "green": 0.4, "blue": 0.4})
    COLOR_WHITE: dict = field(default_factory=lambda: {"red": 1, "green": 1, "blue": 1})

class Settings: # Renamed from Config
    def __init__(self):
        load_dotenv()
        self.TIMEZONE = pytz.timezone('America/Argentina/Buenos_Aires')
        self.COUNTRY: str = os.getenv("COUNTRY", "AR")
        self.LAYOUT = DashboardLayout()

        # --- 1. LÓGICA DE SELECCIÓN DE HOJA (Routing Estricto v3 - Settings) ---
        self.SHEET_NAME = None  
        self.CONFIG_SOURCE = "Settings (New Module)" # Induplicable

        # A) Detectar usuario (Normalizamos a minúsculas)
        try:
            user_email = st.experimental_user.email
            if user_email:
                user_email = user_email.lower().strip() 
        except:
            user_email = None

        # B) CLOUD MODE: Si existen secretos de clientes, USARLOS EXCLUSIVAMENTE
        # Validamos acceso a secrets para evitar crashes en Headless/GitHub Actions
        has_secrets = False
        try:
            if "clients" in st.secrets:
                has_secrets = True
        except Exception:
            pass # No secrets file, running in headless mode

        if has_secrets:
            if user_email:
                clients_dict = {k.lower(): v for k, v in st.secrets["clients"].items()}
                
                if user_email in clients_dict:
                    self.SHEET_NAME = clients_dict[user_email]
                    self.CONFIG_SOURCE = f"Cloud Secret ({user_email})"
                    print(f">>> Acceso Cliente: {user_email} -> {self.SHEET_NAME}")
                else:
                    # Usuario detectado pero MALA SUERTE (No autorizado) -> BLOQUEO
                    print(f"!!! Acceso Denegado: {user_email} no está en lista.")
                    self.SHEET_NAME = None 
                    self.CONFIG_SOURCE = f"Cloud Block ({user_email})"
            else:
                # No hay usuario detectado en Cloud -> BLOQUEO TOTAL
                # Ignoramos cualquier .env local que se haya subido por error
                self.SHEET_NAME = None 
                self.CONFIG_SOURCE = "Cloud Block (No User)"
        
        # C) LOCAL MODE: Fallback a .env SOLO si NO estamos en Cloud
        # Para saber si estamos en cloud, confiamos en la ausencia de st.secrets['clients']
        elif os.path.exists(".env") and os.getenv("SHEET_NAME"):
            self.SHEET_NAME = os.getenv("SHEET_NAME")
            self.CONFIG_SOURCE = "Local .env"
            print(f"--- Modo Local. Hoja: {self.SHEET_NAME}")
            
        else:
            # Ni Cloud ni Local -> Nada.
            self.SHEET_NAME = None
            self.CONFIG_SOURCE = "None (Default)"

        # --- 2. CARGA DE CREDENCIALES ---
        self.creds_dict = None
        self.GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") # Nueva Key para LLM
        
        # Intentamos obtener credenciales de ENV VAR (GitHub Actions / Docker) primero
        if os.getenv("GCP_SERVICE_ACCOUNT_JSON"):
            try:
                self.creds_dict = json.loads(os.getenv("GCP_SERVICE_ACCOUNT_JSON"))
                print(">>> Usando credenciales de entorno (ENV).")
            except json.JSONDecodeError:
                print("!!! Error decodificando GCP_SERVICE_ACCOUNT_JSON del entorno.")

        # Si no hay ENV, intentamos Streamlit Secrets (Cloud / Local)
        if not self.creds_dict:
            try:
                # Acceder a st.secrets lanzará error si no existe secrets.toml
                if "gcp_service_account" in st.secrets:
                    self.creds_dict = dict(st.secrets["gcp_service_account"])
                    print(">>> Usando credenciales de Streamlit Secrets.")
            except Exception:
                # Silenciosamente ignoramos el error de secrets para permitir funcionamiento headless
                pass

        if not self.creds_dict:
            raise ValueError("❌ Falta configuración de credenciales. Asegúrate de tener GCP_SERVICE_ACCOUNT_JSON en las variables de entorno o secrets.toml")

    def get_credentials(self) -> Credentials:
        # Ya tenemos el diccionario listo, no hace falta json.loads
        return Credentials.from_service_account_info(
            self.creds_dict, 
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )

    @property
    def PRIORITY_KEYWORDS(self) -> Dict[str, str]:
        # Palabras clave de alta prioridad (Fiscales, Deudas, Deducibles)
        return {
            # --- FISCAL Y DEDUCIBLES (Prioridad Alta) ---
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
            'donación': 'Deducible - Donaciones',
            'fundación': 'Deducible - Donaciones',
            'hipoteca': 'Deducible - Hipoteca',
            'equipamiento': 'Deducible - Equipamiento',

            # --- DEUDAS ---
            'tarjeta': 'Tarjetas/Deudas',
            'visa': 'Tarjetas/Deudas',
            'master': 'Tarjetas/Deudas',
            'amex': 'Tarjetas/Deudas',
            'credito': 'Tarjetas/Deudas',
            'resumen': 'Tarjetas/Deudas',
            'cierre': 'Tarjetas/Deudas',
            'pago tc': 'Tarjetas/Deudas'
        }

    @property
    def STANDARD_KEYWORDS(self) -> Dict[str, str]:
        # Palabras clave estándar
        return {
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
            # --- AHORRO E INVERSION ---
            'fondo': 'Ahorro e Inversion',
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
            # --- VIVIENDA Y SERVICIOS ---
            'alquiler': 'Vivienda',
            'expensas': 'Vivienda',
            'limpieza': 'Vivienda',
            'luz': 'Servicios',
            'edesur': 'Servicios',
            'edenor': 'Servicios',
            'gas': 'Servicios',
            'metrogas': 'Servicios',
            'naturgy': 'Servicios',
            'agua': 'Servicios',
            'aysa': 'Servicios',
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
            'gato': 'Mascotas',
            'mantenimiento': 'Mantenimiento',
            'service': 'Mantenimiento'
        }
