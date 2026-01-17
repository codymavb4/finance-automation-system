import os
import pytz
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
import json

class Config:
    def __init__(self):
        load_dotenv()
        self.SHEET_NAME = os.getenv("SHEET_NAME", "Finance_Automation_Test")
        self.CREDS_JSON = os.getenv("GCP_SERVICE_ACCOUNT_JSON")
        self.TIMEZONE = pytz.timezone('America/Argentina/Buenos_Aires')
        self.COUNTRY = os.getenv("COUNTRY", "AR")

        if not self.CREDS_JSON:
            raise ValueError("❌ Falta GCP_SERVICE_ACCOUNT_JSON en .env")

    def get_credentials(self):
        return Credentials.from_service_account_info(
            json.loads(self.CREDS_JSON), 
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )

    @property
    # --- CONFIGURACIÓN DE JERARQUÍA ---
    # 1. PRIORITY_KEYWORDS: Se evalúan PRIMERO.
    # Contiene Impuestos, Deducibles y Deudas que deben detectarse antes que categorías genéricas.
    def PRIORITY_KEYWORDS(self):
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
            'donacion': 'Deducible - Donaciones',
            'fundacion': 'Deducible - Donaciones',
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
    # 2. STANDARD_KEYWORDS: Se evalúan DESPUÉS.
    # Contiene Ingresos y Gastos Generales.
    def STANDARD_KEYWORDS(self):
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