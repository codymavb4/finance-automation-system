"""
Correcciones antes de la migración (Fase 3):
  1. Si la IA falla, no se guarda nada y el borrador queda intacto (sin plan B por regex)
  2. Tipo_Activo guarda el activo real, no "USD"
  3. Metas inválidas: no se guardan y el texto vuelve al borrador
  4. Hora real de carga hasta la base
  5. Texto original hasta la base
"""
import os
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_fase1 import TZ, FakeConfig, gasto, make_processor  # noqa: E402
from src.logic.processor import ErrorProcesamiento, TransactionProcessor  # noqa: E402
from src.data.base import COLUMNAS_FILA, Cliente, meta_desde_lista  # noqa: E402
from src.data.postgres import fila_a_parametros  # noqa: E402
from src.data.sheets import RepositorioSheets  # noqa: E402
from tests.test_capa_datos import FakeHoja  # noqa: E402

NOW = datetime(2026, 12, 6, 0, 5, tzinfo=TZ)


def compra(id_, tipo_activo, rate_type, monto=100, moneda="USD"):
    return {"id": id_, "descripcion": "Compra", "amount": monto, "categoria": "Ahorro e Inversion",
            "tipo": "Gasto", "is_investment": True, "tipo_activo": tipo_activo,
            "input_currency": moneda, "rate_type": rate_type, "explicit_rate": None}


# ---------- 1. Sin datos inventados ----------
def test_sin_api_key_no_procesa():
    p = TransactionProcessor(FakeConfig())  # GOOGLE_API_KEY = None
    with pytest.raises(ErrorProcesamiento, match="GEMINI_API_KEY"):
        p.process_batch([["súper 15 lucas"]])


def test_ia_sin_respuesta_no_guarda_nada():
    p = make_processor([], NOW)
    with pytest.raises(ErrorProcesamiento, match="ningún movimiento"):   # respuesta válida vacía: contenido
        p.process_batch([["súper 15 lucas"]])


def test_ia_con_error_no_guarda_nada():
    p = make_processor([], NOW)
    p.llm_parser.parse_batch = lambda items: (_ for _ in ()).throw(RuntimeError("503"))
    with pytest.raises(ErrorProcesamiento, match="503"):
        p.process_batch([["súper 15 lucas"]])


def test_ia_que_se_saltea_un_movimiento_no_guarda_nada():
    p = make_processor([gasto(0)], NOW)
    with pytest.raises(ErrorProcesamiento, match="1 de 2"):
        p.process_batch([["súper 15 lucas"], ["nafta 20 lucas"]])


def test_ia_que_inventa_un_id_no_guarda_nada():
    p = make_processor([gasto(0), gasto(7)], NOW)
    with pytest.raises(ErrorProcesamiento, match="no existe"):
        p.process_batch([["súper 15 lucas"]])


def test_un_texto_puede_dar_dos_movimientos():
    p = make_processor([gasto(0, "Super"), gasto(0, "Nafta")], NOW)
    rows, _ = p.process_batch([["súper 15 lucas y nafta 20"]])
    assert [r[2] for r in rows] == ["Super", "Nafta"]


def test_sin_cotizacion_no_guarda_la_compra_a_1_peso():
    p = make_processor([compra(0, "Dolar Blue", "blue")], NOW, current={"blue": 0})
    with pytest.raises(ErrorProcesamiento, match="cotización"):
        p.process_batch([["compré 100 dólares blue", "2026-12-05 10:00:00"]])


def test_bot_con_error_de_ia_no_borra_el_borrador():
    from src.app import FinanceApp
    hoja = FakeHoja(borrador=[["súper 15 lucas"]])
    repo = RepositorioSheets(gspread_client=object(), hoja_factory=lambda _: hoja)
    with pytest.raises(ErrorProcesamiento):
        FinanceApp(custom_config=SimpleNamespace(SHEET_NAME="H1"), repo=repo,
                   cliente=Cliente(email="a@x.com", sheet_id="H1"), borrador=hoja,
                   processor=make_processor([], NOW)).run()
    assert hoja.escritos == [] and not hoja.limpiado


# ---------- 2. Activo real ----------
@pytest.mark.parametrize("tipo_activo,rate", [("Dolar Oficial", "oficial"), ("Dolar MEP", "mep"),
                                              ("Dolar Blue", "blue"), ("CEDEAR", None)])
def test_tipo_activo_es_el_real(tipo_activo, rate):
    p = make_processor([compra(0, tipo_activo, rate)], NOW)
    rows, _ = p.process_batch([["compra", "2026-12-05 10:00:00"]])
    assert rows[0][6] == tipo_activo


def test_gasto_comun_no_tiene_activo():
    rows, _ = make_processor([gasto(0)], NOW).process_batch([["súper 15 lucas"]])
    assert rows[0][6:9] == ["", "", ""]


def test_inversion_sin_activo_no_inventa_cantidad():
    sin_activo = compra(0, None, None, monto=5000, moneda="ARS")
    rows, _ = make_processor([sin_activo], NOW).process_batch([["invertí 5000"]])
    assert rows[0][6:9] == ["", "", ""]


# ---------- 3. Metas ----------
@pytest.mark.parametrize("valores", [["Auto", 0, ""], ["Auto", "mucho", ""], ["", 100, ""], ["Auto"]])
def test_meta_invalida_es_none(valores):
    assert meta_desde_lista(valores) is None


def procesador_con_metas(metas_ia, movimientos=None):
    p = make_processor(movimientos or [gasto(0)], NOW)
    p.llm_parser.parse_goals = lambda rows: metas_ia
    return p


def test_meta_sin_monto_queda_pendiente():
    p = procesador_con_metas([{"nombre": "Auto", "monto": 0, "fecha": ""}])
    rows, metas = p.process_batch([["súper 15 lucas"], ["META: auto nuevo"]])
    assert len(rows) == 1 and metas == []
    assert p.metas_pendientes == ["META: auto nuevo"]


def test_meta_valida_no_queda_pendiente():
    p = procesador_con_metas([{"nombre": "Auto", "monto": 100, "fecha": "2027-01-01"}])
    _, metas = p.process_batch([["META: auto, 100, enero"]])
    assert metas == [["Auto", 100, "2027-01-01"]] and p.metas_pendientes == []


def test_bot_devuelve_al_borrador_la_meta_invalida():
    from src.app import FinanceApp

    class Hoja(FakeHoja):
        devueltos = None

        def devolver_al_borrador(self, ws, textos):
            self.devueltos = textos

    hoja = Hoja(borrador=[["súper 15 lucas"], ["META: auto nuevo"]])
    repo = RepositorioSheets(gspread_client=object(), hoja_factory=lambda _: hoja)
    FinanceApp(custom_config=SimpleNamespace(SHEET_NAME="H1"), repo=repo,
               cliente=Cliente(email="a@x.com", sheet_id="H1"), borrador=hoja,
               processor=procesador_con_metas([{"nombre": "", "monto": 0}])).run()
    assert len(hoja.escritos) == 1 and hoja.limpiado
    assert hoja.devueltos == ["META: auto nuevo"] and hoja.meta_escrita is None


# ---------- 4 y 5. Hora real y texto original ----------
def test_fila_lleva_hora_real_y_texto():
    p = make_processor([gasto(0)], NOW)
    rows, _ = p.process_batch([["súper 15 lucas", "2026-12-05 18:30:00"]])
    fila = dict(zip(COLUMNAS_FILA, rows[0]))
    assert fila["Fecha_Registro"] == "2026-12-06 00:05:00"   # hora del bot
    assert fila["Cargado_En"] == "2026-12-05 18:30:00"       # hora en que lo escribió el usuario
    assert fila["Texto_Original"] == "súper 15 lucas"


def test_sin_marca_de_hora_no_inventa_hora_de_carga():
    rows, _ = make_processor([gasto(0)], NOW).process_batch([["súper 15 lucas"]])
    assert dict(zip(COLUMNAS_FILA, rows[0]))["Cargado_En"] == ""


def test_texto_correcto_con_ids_desordenados():
    p = make_processor([gasto(1, "Nafta"), gasto(0, "Super")], NOW)
    rows, _ = p.process_batch([["super 10k", "2026-12-03 10:00:00"], ["nafta 20k", "2026-12-05 21:00:00"]])
    filas = [dict(zip(COLUMNAS_FILA, r)) for r in rows]
    textos = {f["Descripción"]: (f["Cargado_En"], f["Texto_Original"]) for f in filas}
    assert textos == {"Nafta": ("2026-12-05 21:00:00", "nafta 20k"),
                      "Super": ("2026-12-03 10:00:00", "super 10k")}


def test_la_base_usa_la_hora_real_y_el_texto():
    p = make_processor([gasto(0)], NOW)
    rows, _ = p.process_batch([["súper 15 lucas", "2026-12-05 18:30:00"]])
    params = fila_a_parametros(rows[0])
    assert params["cargado_en"].strftime("%Y-%m-%d %H:%M %z") == "2026-12-05 18:30 -0300"
    assert params["texto_original"] == "súper 15 lucas"


def test_fila_vieja_sin_hora_real_usa_la_de_proceso():
    vieja = ["2026-12-06 00:05:00", "2026-12-05", "Super", "Supermercado", -15000, "2026-12", "", "", ""]
    params = fila_a_parametros(vieja)
    assert params["cargado_en"].strftime("%Y-%m-%d %H:%M") == "2026-12-06 00:05"
    assert params["texto_original"] is None


def test_la_hoja_guarda_solo_sus_10_columnas():
    hoja = FakeHoja()
    repo = RepositorioSheets(gspread_client=object(), hoja_factory=lambda _: hoja)
    rows, _ = make_processor([gasto(0)], NOW).process_batch([["súper 15 lucas", "2026-12-05 18:30:00"]])
    repo.guardar_movimientos(Cliente(email="", sheet_id="H1"), rows)
    assert len(hoja.escritos[0]) == 10  # hasta Simbolo; sin hora de carga ni texto original
