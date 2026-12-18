"""Ahorro con un solo criterio: ahorro = ingresos - gastos, en tarjeta, tasa, meta y tabla mensual.
Datos: los movimientos de la cuenta de prueba Finance_Automation_Test (18/12/2026)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic.analytics import FinancialAnalytics  # noqa: E402


def mov(fecha, desc, cat, monto, tipo=""):
    return {"Fecha_Movimiento": fecha, "Mes_Año": fecha[:7], "Descripción": desc, "Categoría": cat,
            "Monto": str(monto), "Tipo_Activo": tipo}


DATOS = [
    mov("2026-01-21", "Pago Spotify", "Suscripciones", -4000),
    mov("2026-01-21", "Sueldo Enero", "Ingresos", 400000),
    mov("2026-01-21", "Compras Super", "Supermercado", -30000),
    mov("2026-01-21", "Compra Dolares Oficial", "Ahorro e Inversion", -40000, "Dolar Oficial"),
    mov("2026-01-21", "Venta Auto Control Remoto", "Ingresos", 10000),
    mov("2026-01-24", "Pago Netflix", "Suscripciones", -12000),
    mov("2026-01-25", "Compra Coca Kiosco", "Gastos Hormiga", -5000),
    mov("2026-12-14", "Compra Cedears Apple", "Ahorro e Inversion", -150000, "CEDEAR"),
    mov("2026-12-18", "Supermercado", "Supermercado", -15000),
]
META = [["Compra pc gamer"], ["500000"], ["2027-03-24"]]


@pytest.fixture
def a():
    return FinancialAnalytics(DATOS, META)


def test_tarjetas(a):
    m = a.calculate_basic_metrics()
    assert m == {"ingresos": 410000, "gastos": 66000, "ahorro": 344000, "invertido": 190000, "balance": 154000}


def test_ahorro_es_invertido_mas_liquido(a):
    m = a.calculate_basic_metrics()
    assert m["ahorro"] == m["ingresos"] - m["gastos"] == m["invertido"] + m["balance"]


def test_tasa_usa_el_mismo_ahorro_que_la_tarjeta(a):
    m = a.calculate_basic_metrics()
    pct, estado, _ = a.calculate_health_kpi(m["ingresos"], m["ahorro"])
    assert round(pct, 1) == 83.9 and estado == "SALUDABLE"


def test_meta_avanza_con_el_mismo_ahorro_que_la_tarjeta(a):
    meta = a.calculate_meta_status(a.calculate_basic_metrics()["ahorro"])
    assert meta["monto_faltante"] == 500000 - 344000
    assert meta["dias_restantes"] > 0 and meta["ahorro_mensual_necesario"] > 0


def test_tabla_mensual_suma_lo_mismo_que_las_tarjetas(a):
    evo = a.get_monthly_evolution_table()
    m = a.calculate_basic_metrics()
    assert list(evo["Mes"]) == ["2026-01", "2026-12"]
    assert evo["Ahorro"].sum() == m["ahorro"]
    assert evo["Balance"].sum() == m["balance"]
    enero = evo.iloc[0]
    assert (enero["Ingresos"], enero["Gastos"], enero["Ahorro"], enero["Balance"]) == (410000, 51000, 359000, 319000)


def test_sin_movimientos():
    a = FinancialAnalytics([])
    assert a.calculate_basic_metrics()["ahorro"] == 0
    assert a.get_monthly_evolution_table().empty


def test_tasa_en_formato_argentino(a):
    m = a.calculate_basic_metrics()
    _, _, mensaje = a.calculate_health_kpi(m["ingresos"], m["ahorro"])
    assert "83,9\u00a0%" in mensaje
