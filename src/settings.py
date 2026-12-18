import os
import pytz
import json
import streamlit as st
from dataclasses import dataclass, field
from typing import Dict, List, Tuple
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

from src.logic.private_content import keywords

@dataclass(frozen=True)
class DashboardLayout:
    """Configuración Centralizada del Layout del Dashboard."""
    
    # Header
    TITLE_CELL: str = "A1"
    
    # Métricas (KPIs)
    METRICS_RANGE: str = "A3:D3"
    METRICS_VALUES: str = "A4:D4"
    METRICS_BORDER_RANGE: Tuple[int, int, int, int] = (2, 4, 0, 4)
    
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
    TABLE_START_ROW_IDX: int = 10 
    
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

class Settings:
    def __init__(self):
        load_dotenv()
        self.TIMEZONE = pytz.timezone('America/Argentina/Buenos_Aires')
        self.COUNTRY: str = os.getenv("COUNTRY", "AR")
        self.LAYOUT = DashboardLayout()

        # --- SELECCIÓN DE HOJA ---
        self.SHEET_NAME = None  
        self.CONFIG_SOURCE = "Settings"

        # A) Detectar usuario (Normalizamos a minúsculas)
        try:
            user_email = st.experimental_user.email
            if user_email:
                user_email = user_email.lower().strip() 
        except:
            user_email = None

        # B) CLOUD MODE: Secrets
        has_secrets = False
        try:
            if "clients" in st.secrets:
                has_secrets = True
        except Exception:
            pass

        if has_secrets:
            if user_email:
                clients_dict = {k.lower(): v for k, v in st.secrets["clients"].items()}
                
                if user_email in clients_dict:
                    self.SHEET_NAME = clients_dict[user_email]
                    self.CONFIG_SOURCE = f"Cloud Secret ({user_email})"
                else:
                    self.SHEET_NAME = None 
                    self.CONFIG_SOURCE = f"Cloud Block ({user_email})"
            else:
                # Si hay secrets pero no user_email (ej: script local), NO bloqueamos.
                # Dejamos que pase al check de .env
                pass

        # C) LOCAL MODE: .env (Solo si aún no se definió)
        if not self.SHEET_NAME:
            if os.path.exists(".env") and os.getenv("SHEET_NAME"):
                self.SHEET_NAME = os.getenv("SHEET_NAME")
                self.CONFIG_SOURCE = "Local .env"
            elif not has_secrets:
                # Solo si no hay secrets y tampoco .env
                self.SHEET_NAME = None
                self.CONFIG_SOURCE = "None (Default)"

        # --- CARGA DE CREDENCIALES ---
        # Las de Google solo hacen falta para leer el borrador de la hoja (bot nocturno).
        # Si no están, Settings igual funciona (carga en la app web con DATA_BACKEND=postgres)
        # y el error aparece recién al pedir get_credentials().
        self.creds_dict = None
        from src.services.secrets_helper import get_setting
        self.GOOGLE_API_KEY = get_setting("GOOGLE_API_KEY") or get_setting("GEMINI_API_KEY") or None

        if os.getenv("GCP_SERVICE_ACCOUNT_JSON"):
            try:
                self.creds_dict = json.loads(os.getenv("GCP_SERVICE_ACCOUNT_JSON"))
            except json.JSONDecodeError:
                pass 

        if not self.creds_dict:
            try:
                if "gcp_service_account" in st.secrets:
                    self.creds_dict = dict(st.secrets["gcp_service_account"])
            except Exception:
                pass

    def get_credentials(self) -> Credentials:
        if not self.creds_dict:
            raise ValueError("Falta configuración de credenciales (GCP_SERVICE_ACCOUNT_JSON).")
        return Credentials.from_service_account_info(
            self.creds_dict, 
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )

    # Palabras clave y categorías: contenido privado (ver src/logic/private_content.py).
    # En el repo público solo hay un ejemplo genérico en prompts/keywords.example.json.
    @property
    def PRIORITY_KEYWORDS(self) -> Dict[str, str]:
        return keywords()[0]["priority"]

    @property
    def STANDARD_KEYWORDS(self) -> Dict[str, str]:
        return keywords()[0]["standard"]
