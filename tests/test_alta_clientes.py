"""Tests del alta de clientes por la app web de Apps Script (sin red)."""
import importlib
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def load_admin_service(monkeypatch, settings):
    for name in ("gspread", "google.oauth2.service_account", "googleapiclient.discovery"):
        if name not in sys.modules:
            stub = types.ModuleType(name)
            stub.Credentials = object
            stub.build = lambda *a, **k: None
            stub.exceptions = types.SimpleNamespace(WorksheetNotFound=Exception)
            monkeypatch.setitem(sys.modules, name, stub)
    monkeypatch.setitem(sys.modules, "streamlit", types.SimpleNamespace(secrets={}))
    mod = importlib.import_module("src.services.admin_service")
    monkeypatch.setattr(mod, "get_setting", lambda k: settings.get(k, ""))
    return mod


class FakeResp:
    def __init__(self, payload=None, text_only=False):
        self.payload, self.text_only = payload, text_only

    def json(self):
        if self.text_only:
            raise ValueError("no json")
        return self.payload


def test_alta_usa_la_app_web_y_manda_token_nombre_y_email(monkeypatch):
    mod = load_admin_service(monkeypatch, {"ALTA_WEBAPP_URL": "https://x/exec", "ALTA_TOKEN": "T"})
    enviado = {}

    def fake_post(url, data, headers, timeout):
        enviado.update(url=url, data=data)
        return FakeResp({"success": True, "sheet_id": "NEW", "url": "https://sheet"})

    monkeypatch.setattr(mod.requests, "post", fake_post)
    res = mod.alta_cliente(" Ana ", "ANA@gmail.com ")
    assert res["success"] and res["sheet_id"] == "NEW"
    assert enviado["url"] == "https://x/exec"
    assert '"email": "ana@gmail.com"' in enviado["data"] and '"token": "T"' in enviado["data"]


def test_respuesta_no_json_explica_como_arreglarlo(monkeypatch):
    mod = load_admin_service(monkeypatch, {"ALTA_WEBAPP_URL": "https://x/exec", "ALTA_TOKEN": "T"})
    monkeypatch.setattr(mod.requests, "post", lambda *a, **k: FakeResp(text_only=True))
    res = mod.alta_cliente("Ana", "ana@gmail.com")
    assert not res["success"] and "Cualquier persona" in res["error"]


def test_sin_app_web_y_sin_cuota_da_un_error_claro(monkeypatch):
    mod = load_admin_service(monkeypatch, {})
    monkeypatch.setattr(mod, "clonar_hoja_cliente",
                        lambda *a: {"success": False, "error": "403 Service Accounts do not have storage quota"})
    res = mod.alta_cliente("Ana", "ana@gmail.com", "TPL")
    assert not res["success"] and "ALTA_WEBAPP_URL" in res["error"]
