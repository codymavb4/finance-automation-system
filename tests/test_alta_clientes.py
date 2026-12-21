"""Tests del alta de clientes: solo en la base de datos (sin red)."""
import importlib
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def load_admin_service(monkeypatch, backend="postgres", repo=None):
    import src.data as data
    monkeypatch.setattr(data, "backend_configurado", lambda: backend)
    if repo is not None:
        monkeypatch.setattr(data, "obtener_repositorio", lambda **k: repo)
    return importlib.import_module("src.services.admin_service")


def test_con_sheets_el_alta_da_error_claro_y_no_anota_nada(monkeypatch):
    import src.data as data
    monkeypatch.setattr(data, "obtener_repositorio", lambda **k: (_ for _ in ()).throw(AssertionError("no debe anotar")))
    mod = load_admin_service(monkeypatch, backend="sheets")
    res = mod.alta_cliente("Ana", "ana@gmail.com")
    assert not res["success"] and "DATA_BACKEND=postgres" in res["error"]


def test_ya_no_quedan_la_plantilla_ni_la_app_web_de_alta():
    mod = importlib.import_module("src.services.admin_service")
    for viejo in ("clonar_hoja_cliente", "verificar_plantilla_limpia", "alta_por_webapp_configurada",
                  "obtener_estado_almacenamiento", "vaciar_papelera_nuclear"):
        assert not hasattr(mod, viejo)
