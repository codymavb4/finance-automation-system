"""Tests de la capa de datos (Fase 3, Paso 2a) con DATA_BACKEND=sheets. Sin red ni credenciales."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import src.data as data  # noqa: E402
from src.data.base import Cliente, Meta, meta_como_filas, meta_desde_lista  # noqa: E402
from src.data.sheets import RepositorioSheets  # noqa: E402
from tests.test_registro_clientes import ROWS, make  # noqa: E402


# ---------- Dobles de prueba ----------
class FakeHoja:
    """Imita a GoogleSheetClient (una hoja de cliente)."""
    def __init__(self, historico=None, meta=None, borrador=None):
        self.historico = historico or []
        self.meta = meta or []
        self.borrador = borrador or []
        self.escritos = []
        self.meta_escrita = None
        self.limpiado = False

    def get_historical_data(self):
        return self.historico

    def write_historico(self, filas):
        self.escritos.extend(filas)

    def get_meta_memory(self):
        return self.meta

    def write_meta(self, valores):
        self.meta_escrita = valores

    def read_borrador(self):
        return "WS", self.borrador

    def clean_borrador(self, ws):
        self.limpiado = True


def repo_con_hojas(hojas, registro=None):
    repo = RepositorioSheets(gspread_client=object(), hoja_factory=lambda sheet_id: hojas[sheet_id])
    repo._registry = registro
    return repo


@pytest.fixture
def sin_secrets(monkeypatch):
    """Que la configuración salga solo de variables de entorno."""
    import src.services.secrets_helper as sh
    monkeypatch.setattr(sh, "_secret", lambda key: None)
    monkeypatch.delenv("DATA_BACKEND", raising=False)


# ---------- Elección de backend ----------
def test_por_defecto_usa_sheets(sin_secrets):
    assert data.backend_configurado() == "sheets"
    assert isinstance(data.obtener_repositorio(gspread_client=object()), RepositorioSheets)


def test_backend_invalido_avisa(sin_secrets, monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "excel")
    with pytest.raises(ValueError, match="DATA_BACKEND"):
        data.obtener_repositorio()


def test_elige_postgres_sin_conectarse_todavia(sin_secrets, monkeypatch):
    from src.data.postgres import RepositorioPostgres
    monkeypatch.setenv("DATA_BACKEND", "Postgres")
    # clientes_legacy (lo pasa el dashboard) se ignora en Postgres
    repo = data.obtener_repositorio(dsn="postgresql://x@localhost/x", clientes_legacy={})
    assert isinstance(repo, RepositorioPostgres)


def test_postgres_sin_database_url_avisa(sin_secrets, monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "postgres")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        data.obtener_repositorio()


# ---------- Clientes ----------
def test_busca_cliente_activo_sin_importar_mayusculas():
    reg, _ = make()
    repo = repo_con_hojas({}, reg)
    cliente = repo.buscar_cliente_activo("  JUAN@gmail.com")
    assert cliente == Cliente(email="juan@gmail.com", nombre="Juan", estado="activo", sheet_id="HOJA_JUAN")


def test_cliente_pausado_o_inexistente_es_freemium():
    reg, _ = make()
    repo = repo_con_hojas({}, reg)
    assert repo.buscar_cliente_activo("cliente@gmail.com") is None
    assert repo.buscar_cliente_activo("nadie@gmail.com") is None
    assert repo.buscar_cliente_activo("") is None


def test_clientes_activos_del_registro():
    reg, _ = make()
    ids = [c.sheet_id for c in repo_con_hojas({}, reg).clientes_activos()]
    assert ids == ["HOJA_JUAN", "HOJA_SIN_EMAIL"]


def test_sin_registro_usa_clients_de_secrets(monkeypatch):
    import src.services.client_registry as cr
    monkeypatch.setattr(cr, "get_registry_id", lambda: "")
    repo = RepositorioSheets(gspread_client=object(), clientes_legacy={"Viejo@Gmail.com": "HOJA_VIEJA"})
    assert repo.buscar_cliente_activo("viejo@gmail.com").sheet_id == "HOJA_VIEJA"
    with pytest.raises(ValueError, match="CLIENTS_REGISTRY_ID"):
        repo.clientes_activos()


def test_agregar_cliente_va_al_registro():
    reg, ws = make()
    repo_con_hojas({}, reg).agregar_cliente("nuevo@gmail.com", "Nuevo", "HOJA_NUEVA")
    assert ws.appended[-1][:4] == ["nuevo@gmail.com", "Nuevo", "HOJA_NUEVA", "activo"]


# ---------- Movimientos y metas ----------
def test_lee_y_guarda_movimientos_en_la_hoja_del_cliente():
    hoja = FakeHoja(historico=[{"Monto": "-100"}])
    repo = repo_con_hojas({"H1": hoja})
    cliente = Cliente(email="a@x.com", sheet_id="H1")
    assert repo.leer_movimientos(cliente) == [{"Monto": "-100"}]
    repo.guardar_movimientos(cliente, [["fila"]])
    repo.guardar_movimientos(cliente, [])  # nada que guardar: no toca la hoja
    assert hoja.escritos == [["fila"]]


def test_cliente_sin_hoja_da_error_claro():
    with pytest.raises(ValueError, match="no tiene hoja"):
        repo_con_hojas({}).leer_movimientos(Cliente(email="a@x.com"))


@pytest.mark.parametrize("filas", [
    [["Viaje"], ["$5,000"], ["2026-12-25"]],   # formato de write_meta (A1:A3)
    [["Viaje", "5000", "2026-12-25"]],         # todo en una fila
    [["", "", "Viaje"], ["5000"], ["2026-12-25"]],
])
def test_lee_meta_en_distintos_formatos(filas):
    repo = repo_con_hojas({"H1": FakeHoja(meta=filas)})
    assert repo.leer_meta(Cliente(email="", sheet_id="H1")) == Meta("Viaje", 5000.0, "2026-12-25")


@pytest.mark.parametrize("filas", [[], [["Viaje"]], [["Viaje"], ["mucho"]]])
def test_meta_incompleta_o_invalida_es_none(filas):
    repo = repo_con_hojas({"H1": FakeHoja(meta=filas)})
    assert repo.leer_meta(Cliente(email="", sheet_id="H1")) is None


def test_guardar_meta_escribe_siempre_tres_celdas():
    hoja = FakeHoja()
    repo = repo_con_hojas({"H1": hoja})
    repo.guardar_meta(Cliente(email="", sheet_id="H1"), Meta("Auto", 8000000.0))
    assert hoja.meta_escrita == ["Auto", 8000000, ""]


def test_meta_normalizada_da_el_mismo_resultado_en_el_dashboard():
    from src.logic.analytics import FinancialAnalytics
    crudo = [["Viaje"], ["$5,000"], ["2030-12-25"]]
    meta = meta_desde_lista([c for f in crudo for c in f])
    antes = FinancialAnalytics([], crudo).calculate_meta_status(1000)
    ahora = FinancialAnalytics([], meta_como_filas(meta)).calculate_meta_status(1000)
    assert antes["nombre"] == ahora["nombre"] == "Viaje"
    assert antes["meta_objetivo"] == ahora["meta_objetivo"] == 5000
    assert antes["dias_restantes"] == ahora["dias_restantes"]


# ---------- Bot: FinanceApp sobre la capa de datos ----------
class FakeProcessor:
    def __init__(self, filas, metas):
        self.filas, self.metas = filas, metas

    def process_batch(self, raw_rows):
        return self.filas, self.metas


def correr_app(borrador, filas, metas):
    from src.app import FinanceApp
    hoja = FakeHoja(borrador=borrador)
    repo = repo_con_hojas({"H1": hoja})
    cliente = Cliente(email="a@x.com", sheet_id="H1")
    FinanceApp(custom_config=SimpleNamespace(SHEET_NAME="H1"), repo=repo, cliente=cliente,
               borrador=hoja, processor=FakeProcessor(filas, metas)).run()
    return hoja


def test_bot_guarda_movimientos_y_la_ultima_meta():
    hoja = correr_app([["súper 15 lucas"]], [["mov"]],
                      [["Vieja", 100, ""], ["Disney", 5000, "2026-12-25"]])
    assert hoja.escritos == [["mov"]]
    assert hoja.meta_escrita == ["Disney", 5000, "2026-12-25"]
    assert hoja.limpiado


def test_bot_con_borrador_vacio_no_toca_nada():
    hoja = correr_app([], [], [])
    assert hoja.escritos == [] and hoja.meta_escrita is None and not hoja.limpiado
