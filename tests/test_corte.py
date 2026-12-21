"""Tests del corte a Supabase (Fase 3, Paso 4): carga en el momento, alta solo en la base y Settings. Sin red."""
import os
import sys
from datetime import datetime

import pytest
import pytz

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.data.base import Cliente, Meta  # noqa: E402
from src.logic.carga import cargar_texto, lineas_a_filas  # noqa: E402
from tests.test_alta_clientes import load_admin_service  # noqa: E402

TZ = pytz.timezone("America/Argentina/Buenos_Aires")
AHORA = TZ.localize(datetime(2026, 12, 24, 10, 30, 5))
CLIENTE = Cliente(email="a@x.com", id=7)


class FakeRepo:
    def __init__(self):
        self.guardados, self.meta, self.clientes = [], None, []

    def guardar_movimientos(self, cliente, filas, origen="bot"):
        self.guardados.append((cliente.id, filas, origen))

    def guardar_meta(self, cliente, meta):
        self.meta = meta

    def agregar_cliente(self, email, nombre, sheet_id=None, estado="activo"):
        if any(c[0] == email for c in self.clientes):
            raise ValueError(f"{email} ya está registrado.")
        self.clientes.append((email, nombre, sheet_id, estado))


class FakeProcessor:
    def __init__(self, filas=(), metas=(), pendientes=(), error=None):
        self.filas, self.metas, self.pendientes, self.error = list(filas), list(metas), list(pendientes), error
        self.recibido = None

    def _now(self):
        return AHORA

    def process_batch(self, raw_rows):
        self.recibido = raw_rows
        self.metas_pendientes = self.pendientes
        if self.error:
            raise self.error
        return self.filas, self.metas


# ---------- Carga en el momento ----------
def test_una_fila_por_linea_con_la_hora_de_carga():
    assert lineas_a_filas("15000 super\n\n  cobré sueldo  \n", AHORA) == [
        ["15000 super", "2026-12-24 10:30:05"], ["cobré sueldo", "2026-12-24 10:30:05"]]


def test_la_marca_de_hora_la_entiende_el_procesador():
    """La hora de carga tiene que ser la del movimiento (no la del corte nocturno)."""
    from src.logic.processor import TransactionProcessor
    p = TransactionProcessor.__new__(TransactionProcessor)
    p.tz = TZ
    texto, ts = p._split_row(lineas_a_filas("15000 super", AHORA)[0])
    assert texto == "15000 super" and ts == AHORA.replace(microsecond=0)


def test_guarda_movimientos_con_origen_app():
    repo, proc = FakeRepo(), FakeProcessor(filas=[["fila1"], ["fila2"]])
    res = cargar_texto(repo, CLIENTE, "a\nb", proc)
    assert res.movimientos == 2 and res.meta is None
    assert repo.guardados == [(7, [["fila1"], ["fila2"]], "app")]
    assert proc.recibido == [["a", "2026-12-24 10:30:05"], ["b", "2026-12-24 10:30:05"]]


def test_guarda_la_ultima_meta_valida():
    repo = FakeRepo()
    res = cargar_texto(repo, CLIENTE, "META: x", FakeProcessor(metas=[["Vieja", 1, ""], ["Viaje", "2000000", ""]]))
    assert res.meta == Meta("Viaje", 2000000.0, "") == repo.meta
    assert repo.guardados == []


def test_meta_sin_monto_no_guarda_y_avisa():
    repo = FakeRepo()
    res = cargar_texto(repo, CLIENTE, "META: viaje", FakeProcessor(pendientes=["META: viaje"]))
    assert res.meta is None and res.metas_sin_monto == ["META: viaje"] and repo.meta is None


def test_si_la_ia_falla_no_se_guarda_nada():
    repo = FakeRepo()
    with pytest.raises(RuntimeError):
        cargar_texto(repo, CLIENTE, "15000 super", FakeProcessor(error=RuntimeError("IA caída")))
    assert repo.guardados == [] and repo.meta is None


def test_texto_vacio_es_error():
    with pytest.raises(ValueError, match="nada para cargar"):
        cargar_texto(FakeRepo(), CLIENTE, "  \n ", FakeProcessor())


# ---------- Alta solo en Supabase ----------
def alta_con_postgres(monkeypatch, repo, settings=None):
    mod = load_admin_service(monkeypatch, settings or {})
    import src.data as data
    monkeypatch.setattr(data, "backend_configurado", lambda: "postgres")
    monkeypatch.setattr(data, "obtener_repositorio", lambda **k: repo)
    return mod


def test_con_postgres_el_alta_anota_solo_en_la_base_activo_y_sin_hoja(monkeypatch):
    repo = FakeRepo()
    # Aunque estén configurados, no se usan ni el Apps Script ni la plantilla
    mod = alta_con_postgres(monkeypatch, repo, {"ALTA_WEBAPP_URL": "https://x/exec", "ALTA_TOKEN": "T"})
    monkeypatch.setattr(mod.requests, "post", lambda *a, **k: pytest.fail("no debe llamar al Apps Script"))
    monkeypatch.setattr(mod, "clonar_hoja_cliente", lambda *a: pytest.fail("no debe copiar la plantilla"))
    res = mod.alta_cliente(" Ana ", " ANA@gmail.com ")
    assert res == {"success": True, "solo_base": True}
    assert repo.clientes == [("ana@gmail.com", "Ana", None, "activo")]


def test_con_postgres_el_alta_duplicada_da_error_claro(monkeypatch):
    repo = FakeRepo()
    mod = alta_con_postgres(monkeypatch, repo)
    assert mod.alta_cliente("Ana", "ana@gmail.com")["success"]
    res = mod.alta_cliente("Ana", "ana@gmail.com")
    assert not res["success"] and "ya está registrado" in res["error"]


def test_con_postgres_el_alta_valida_nombre_y_email(monkeypatch):
    repo = FakeRepo()
    mod = alta_con_postgres(monkeypatch, repo)
    assert not mod.alta_cliente("", "ana@gmail.com")["success"]
    assert not mod.alta_cliente("Ana", "sin-arroba")["success"]
    assert repo.clientes == []


# ---------- Settings ----------
def test_settings_funciona_sin_credenciales_de_google(monkeypatch):
    import streamlit as st
    # Primero los imports: secrets_helper lee el .env al importarse
    import src.services.secrets_helper as sh
    import src.settings as settings_mod
    monkeypatch.setattr(settings_mod, "load_dotenv", lambda *a, **k: False)  # Settings() no relee el .env real
    monkeypatch.delenv("GCP_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(st, "secrets", {}, raising=False)
    monkeypatch.setattr(sh, "_secret", lambda k: None)
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")
    conf = settings_mod.Settings()
    assert conf.GOOGLE_API_KEY == "clave-de-prueba"
    with pytest.raises(ValueError, match="GCP_SERVICE_ACCOUNT_JSON"):
        conf.get_credentials()
