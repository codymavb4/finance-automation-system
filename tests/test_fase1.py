"""
Tests de la Fase 1: fechas de los movimientos, cotización por fecha y plantilla limpia.
No usan red ni credenciales: Gemini, DolarApi y Google Sheets están simulados.

Correr con:  python -m pytest tests/ -q
"""
import os
import sys
import types
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# --- Stubs de dependencias externas (por si no están instaladas) ---
try:
    import dateparser  # noqa: F401
except Exception:
    sys.modules["dateparser"] = types.ModuleType("dateparser")

try:
    from google import genai  # noqa: F401
    from google.genai import types as _genai_types  # noqa: F401
except Exception:
    google = sys.modules.get("google") or types.ModuleType("google")
    genai_stub = types.ModuleType("google.genai")
    genai_types = types.ModuleType("google.genai.types")
    genai_stub.Client = lambda **k: None
    genai_types.GenerateContentConfig = lambda **k: k
    genai_stub.types = genai_types
    google.genai = genai_stub
    sys.modules.update({"google": google, "google.genai": genai_stub, "google.genai.types": genai_types})

from src.logic.processor import TransactionProcessor  # noqa: E402
from src.services.dolar_api import DolarMarketService  # noqa: E402

TZ = ZoneInfo("America/Argentina/Buenos_Aires")


class FakeConfig:
    TIMEZONE = TZ
    GOOGLE_API_KEY = None
    PRIORITY_KEYWORDS = {"x": "Varios"}
    STANDARD_KEYWORDS = {"super": "Supermercado"}


class FakeLLM:
    def __init__(self, results):
        self.results = results
        self.received = None

    def is_active(self):
        return True

    def parse_batch(self, items):
        self.received = items
        return self.results

    def parse_goals(self, rows):
        return [{"nombre": "Auto", "monto": 100, "fecha": "2027-01-01"}]


class FakeDolar(DolarMarketService):
    """Cotización actual fija + históricas simuladas."""
    def __init__(self, current, historical):
        super().__init__()
        self.current = current          # {"blue": 1400, "oficial": 1000, ...}
        self.historical = historical    # {("blue", date): 1300, ...}

    def get_rate(self, asset_type, mode="compra"):
        return float(self.current.get(self.normalize(asset_type), 0))

    def _fetch_historical(self, casa, day):
        v = self.historical.get((casa, day))
        return {"venta": v, "compra": v} if v else None


def make_processor(llm_results, now, current=None, historical=None):
    p = TransactionProcessor(FakeConfig())
    p.llm_parser = FakeLLM(llm_results)
    p.dolar_service = FakeDolar(current or {"blue": 1400, "oficial": 1000, "bolsa": 1300}, historical or {})
    p._now = lambda: now
    return p


def gasto(id_, desc="Super", monto=15000):
    return {"id": id_, "descripcion": desc, "amount": monto, "categoria": "Supermercado", "tipo": "Gasto"}


# ---------- Fechas ----------

def test_usa_marca_de_hora_de_la_columna_b():
    now = datetime(2026, 12, 6, 0, 5, tzinfo=TZ)
    p = make_processor([gasto(0)], now)
    rows, _ = p.process_batch([["Pegar aquí datos"], ["Super 15 lucas", "2026-12-04 18:30:00"]])
    assert rows[0][1] == "2026-12-04"   # Fecha_Movimiento
    assert rows[0][5] == "2026-12"      # Mes_Año
    assert p.llm_parser.received == [{"id": 0, "texto": "Super 15 lucas"}]  # la hora no va a la IA


def test_sin_marca_corrida_de_medianoche_usa_el_dia_anterior():
    now = datetime(2026, 12, 1, 0, 10, tzinfo=TZ)  # primer día del mes
    p = make_processor([gasto(0)], now)
    rows, _ = p.process_batch([["Super 15 lucas"]])
    assert rows[0][1] == "2026-11-30"
    assert rows[0][5] == "2026-11"      # no se pasa al mes siguiente


def test_sin_marca_corrida_de_dia_usa_hoy():
    now = datetime(2026, 12, 6, 15, 0, tzinfo=TZ)
    p = make_processor([gasto(0)], now)
    rows, _ = p.process_batch([["Super 15 lucas"]])
    assert rows[0][1] == "2026-12-06"


def test_ids_desordenados_respetan_la_fecha_de_cada_fila():
    now = datetime(2026, 12, 6, 0, 5, tzinfo=TZ)
    p = make_processor([gasto(1, "Nafta"), gasto(0, "Super")], now)
    rows, _ = p.process_batch([
        ["Super 10k", "2026-12-03 10:00:00"],
        ["Nafta 20k", "2026-12-05 21:00:00"],
    ])
    fechas = {r[2]: r[1] for r in rows}
    assert fechas == {"Nafta": "2026-12-05", "Super": "2026-12-03"}


def test_formato_regional_dd_mm_aaaa():
    now = datetime(2026, 12, 6, 0, 5, tzinfo=TZ)
    p = make_processor([gasto(0)], now)
    rows, _ = p.process_batch([["Super 15 lucas", "4/12/2026 18:30:00"]])
    assert rows[0][1] == "2026-12-04"


# ---------- Cotización ----------

def test_compra_de_dolares_usa_la_cotizacion_del_dia_del_movimiento():
    now = datetime(2026, 12, 6, 0, 5, tzinfo=TZ)
    compra = {"id": 0, "descripcion": "Compra Usd", "amount": 100, "categoria": "Ahorro e Inversion",
              "tipo": "Gasto", "is_investment": True, "tipo_activo": "Dolar Blue",
              "input_currency": "USD", "rate_type": "blue", "explicit_rate": None}
    p = make_processor([compra], now, historical={("blue", date(2026, 12, 2)): 1250})
    rows, _ = p.process_batch([["Compré 100 dólares blue", "2026-12-02 11:00:00"]])
    assert rows[0][8] == 1250            # Cotizacion_Compra histórica, no la actual (1400)
    assert rows[0][4] == -125000


def test_dolar_oficial_ya_no_devuelve_el_blue():
    s = DolarMarketService()
    assert s.normalize("oficial") == "oficial"
    assert s.normalize("bolsa") == "bolsa"
    assert s.normalize("mep") == "bolsa"
    assert s.normalize("Dolar Blue") == "blue"


def test_fin_de_semana_retrocede_al_ultimo_dia_habil():
    s = FakeDolar({"blue": 1400}, {("blue", date(2026, 11, 27)): 1200})  # viernes
    assert s.get_rate_on(date(2026, 11, 29), "blue", today=date(2026, 12, 6)) == 1200  # domingo


def test_ayer_sin_historica_publicada_usa_la_actual():
    s = FakeDolar({"blue": 1400}, {})
    assert s.get_rate_on(date(2026, 12, 5), "blue", today=date(2026, 12, 6)) == 1400


# ---------- Metas ----------

def test_metalurgica_no_es_una_meta():
    now = datetime(2026, 12, 6, 15, 0, tzinfo=TZ)
    p = make_processor([gasto(0, "Metalurgica")], now)
    rows, metas = p.process_batch([["Pagué a la metalúrgica 20k"], ["META: Auto, 100, enero"]])
    assert len(rows) == 1 and len(metas) == 1


# ---------- Plantilla ----------

def test_plantilla_con_datos_no_se_clona():
    gspread_stub = types.ModuleType("gspread")

    class WorksheetNotFound(Exception):
        pass

    gspread_stub.exceptions = types.SimpleNamespace(WorksheetNotFound=WorksheetNotFound)
    sys.modules.setdefault("gspread", gspread_stub)
    for name in ("google.oauth2.service_account", "googleapiclient.discovery"):
        stub = types.ModuleType(name)
        stub.Credentials = object
        stub.build = lambda *a, **k: None
        sys.modules.setdefault(name, stub)
    sys.modules.setdefault("streamlit", types.SimpleNamespace(secrets={}))

    import importlib
    admin_service = importlib.import_module("src.services.admin_service")
    admin_service.gspread = gspread_stub

    class WS:
        def __init__(self, n):
            self.n = n

        def col_values(self, _):
            return ["x"] * self.n

    class SH:
        def __init__(self, tabs):
            self.tabs = tabs

        def worksheet(self, name):
            if name not in self.tabs:
                raise WorksheetNotFound(name)
            return WS(self.tabs[name])

    class Client:
        def __init__(self, tabs):
            self.tabs = tabs

        def open_by_key(self, _):
            return SH(self.tabs)

    con_datos = Client({"Base_Datos_Historica": 250, "Borrador_Finanzas": 1})
    vacia = Client({"Base_Datos_Historica": 1, "Borrador_Finanzas": 1})

    assert "249 fila(s)" in admin_service.verificar_plantilla_limpia(con_datos, "id")
    assert admin_service.verificar_plantilla_limpia(vacia, "id") is None
