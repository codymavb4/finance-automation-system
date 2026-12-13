"""Tests del Registro de Clientes y de la selección de hojas del bot (sin red)."""
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.services.client_registry import ClientRegistry  # noqa: E402


class FakeWS:
    def __init__(self, rows):
        self.rows = rows
        self.appended = []

    def get_all_values(self):
        return self.rows + self.appended

    def append_row(self, row, value_input_option=None):
        self.appended.append(row)


class FakeGC:
    def __init__(self, ws):
        self.ws = ws

    def open_by_key(self, _):
        return types.SimpleNamespace(worksheet=lambda name: self.ws)


ROWS = [
    ["email", "nombre", "sheet_id", "estado", "fecha_alta"],
    ["Juan@Gmail.com ", "Juan", "HOJA_JUAN", "activo", ""],
    ["cliente@gmail.com", "Cliente", "HOJA_CLIENTE", "pausado", ""],
    ["", "Hoja sin email", "HOJA_SIN_EMAIL", "", ""],
    ["vacio@gmail.com", "Sin hoja", "", "activo", ""],
]


def make(rows=ROWS):
    ws = FakeWS([list(r) for r in rows])
    return ClientRegistry(FakeGC(ws), "REG"), ws


def test_busca_hoja_por_email_sin_importar_mayusculas():
    reg, _ = make()
    assert reg.sheet_for("juan@gmail.com") == "HOJA_JUAN"


def test_cliente_pausado_no_tiene_acceso_ni_se_procesa():
    reg, _ = make()
    assert reg.sheet_for("cliente@gmail.com") is None
    assert "HOJA_CLIENTE" not in [r["sheet_id"] for r in reg.active()]


def test_filas_sin_sheet_id_se_ignoran_y_sin_email_se_procesan():
    reg, _ = make()
    ids = [r["sheet_id"] for r in reg.active()]
    assert ids == ["HOJA_JUAN", "HOJA_SIN_EMAIL"]


def test_no_permite_dar_de_alta_dos_veces_el_mismo_email():
    reg, ws = make()
    reg.add("nuevo@gmail.com", "Nuevo", "HOJA_NUEVA")
    assert ws.appended[0][:4] == ["nuevo@gmail.com", "Nuevo", "HOJA_NUEVA", "activo"]
    try:
        reg.add("NUEVO@gmail.com", "Otro", "OTRA")
        assert False, "debería rechazar el duplicado"
    except ValueError:
        pass


def test_bot_omite_plantilla_y_hojas_repetidas(monkeypatch):
    # main.py importa cosas pesadas; las simulamos
    for name in ("gspread", "src.app", "src.settings"):
        mod = types.ModuleType(name)
        mod.FinanceApp = object
        mod.Settings = object
        monkeypatch.setitem(sys.modules, name, mod)
    import importlib
    main = importlib.import_module("main")

    from src.data.sheets import RepositorioSheets

    rows = ROWS + [["otro@gmail.com", "Dup", "HOJA_JUAN", "activo", ""],
                   ["", "Plantilla", "TPL", "activo", ""]]
    reg, _ = make(rows)
    repo = RepositorioSheets(gspread_client=object())
    repo._registry = reg
    ids = [c.sheet_id for c in main.hojas_a_procesar(repo.clientes_activos(), "TPL")]
    assert ids == ["HOJA_JUAN", "HOJA_SIN_EMAIL"]
