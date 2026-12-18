"""Tests de los ajustes para la demo en el celular (formato y avisos). Sin red."""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.data.base import Meta  # noqa: E402
from src.logic.carga import ResultadoCarga, linea_movimiento, mensaje_carga  # noqa: E402
from src.logic.formato import cantidad, dolares, escapar_markdown, pesos, porcentaje  # noqa: E402


NB = "\u00a0"
WJ = "\u2060"  # unidor de palabras después del "−"


def plano(texto):
    """Texto sin los caracteres invisibles que evitan cortes de línea, para comparar."""
    return texto.replace(NB, " ").replace(WJ, "")


def fila(desc, cat, monto, tipo="", cant="", cot="", sim=""):
    return ["2026-12-18 10:00:00", "2026-12-18", desc, cat, monto, "2026-12", tipo, cant, cot, sim, "", ""]


# ---------- Formato de pesos ----------
@pytest.mark.parametrize("valor,dec,esperado", [
    (1500000, 0, "$ 1.500.000"), (-15000, 0, "−$ 15.000"), (0, 0, "$ 0"),
    (1234.5, 2, "$ 1.234,50"), ("-8000.0", 0, "−$ 8.000"), (None, 0, "$ —"), ("abc", 0, "$ —"),
])
def test_pesos_estilo_argentino(valor, dec, esperado):
    assert plano(pesos(valor, dec)) == esperado


def test_el_monto_no_se_corta_en_dos_lineas():
    assert pesos(-15000) == "−\u2060$\u00a015.000"


def test_escapar_markdown_evita_formulas():
    assert escapar_markdown("−$ 15.000 y $ 200") == r"−\$ 15.000 y \$ 200"


# ---------- Aviso después de guardar (punto 1) ----------
def test_un_movimiento_en_una_linea():
    res = ResultadoCarga(movimientos=1, filas=[fila("Super Coto", "Supermercado", -15000.0)])
    assert plano(mensaje_carga(res)) == r"✅ Guardado · Super Coto · Supermercado · −\$ 15.000"


def test_activo_con_cantidad():
    assert plano(linea_movimiento(fila("Compra Usd", "Ahorro e Inversion", -145000, "Dolar Blue", 100, 1450))) == \
        "Compra Usd · Ahorro e Inversion · −$ 145.000 · Dolar Blue: 100"
    assert linea_movimiento(fila("Cedears", "Ahorro e Inversion", -150000, "CEDEAR", 10, 15000, "AAPL")).endswith(
        "CEDEAR AAPL: 10")


def test_varios_movimientos_y_meta_en_lista_corta():
    filas = [fila(f"Gasto {i}", "Varios", -1000 * i) for i in range(1, 6)]
    res = ResultadoCarga(movimientos=5, filas=filas, meta=Meta("Viaje", 2000000.0, "2027-06-30"))
    lineas = plano(mensaje_carga(res)).split("  \n")
    assert lineas[0] == "✅ Guardado:"
    assert lineas[1:4] == [r"• Gasto 1 · Varios · −\$ 1.000", r"• Gasto 2 · Varios · −\$ 2.000",
                           r"• Gasto 3 · Varios · −\$ 3.000"]
    assert lineas[4] == "• y 2 más"
    assert lineas[5] == r"• 🎯 Meta: Viaje · \$ 2.000.000 para el 2027-06-30"


def test_sin_nada_guardado_no_hay_aviso():
    assert mensaje_carga(ResultadoCarga()) == ""


# ---------- Historial (punto 6) ----------
def test_historial_mas_nuevo_primero_y_en_el_mismo_dia_el_ultimo_cargado():
    from src.logic.analytics import FinancialAnalytics

    def mov(desc, fecha, cargado):
        return {"Fecha_Registro": cargado, "Fecha_Movimiento": fecha, "Descripción": desc, "Categoría": "Varios",
                "Monto": "-1000", "Mes_Año": fecha[:7], "Tipo_Activo": "", "Cantidad_Activo": "",
                "Cotizacion_Compra": "", "Simbolo": ""}
    datos = [mov("viejo", "2026-12-10", "2026-12-10 09:00:00"),
             mov("hoy temprano", "2026-12-18", "2026-12-18 09:00:00"),
             mov("recién cargado", "2026-12-18", "2026-12-18 14:30:00"),
             mov("hoy mediodía", "2026-12-18", "2026-12-18 12:00:00")]
    orden = FinancialAnalytics(datos).get_recent_transactions(10)["Descripción"].tolist()
    assert orden == ["recién cargado", "hoy mediodía", "hoy temprano", "viejo"]


# ---------- Tablas y Patrimonio ----------
def test_vacios_se_muestran_con_raya():
    assert plano(pesos(float("nan"))) == "$ —"
    assert plano(pesos(None)) == "$ —"
    assert porcentaje(None) == "—"
    assert cantidad(float("nan")) == "—"


@pytest.mark.parametrize("valor, esperado", [(0.1234, "12,34 %"), (-0.05, "−5,00 %"), (0, "0,00 %"), (12.5, "1.250,00 %")])
def test_porcentaje_estilo_argentino(valor, esperado):
    assert plano(porcentaje(valor)) == esperado


@pytest.mark.parametrize("valor, esperado", [(100, "100"), (0.0125, "0,0125"), (1500, "1.500"), (2.5, "2,5"), (-3, "−3"),
                                             (26.66666667, "26,67"), (0.00012345, "0,00012345"), (1000000, "1.000.000")])
def test_cantidad_sin_ceros_de_mas(valor, esperado):
    assert cantidad(valor) == esperado


@pytest.mark.parametrize("valor, esperado", [(26.66666667, "US$ 26,67"), (1500, "US$ 1.500,00"), (None, "US$ —")])
def test_dolares(valor, esperado):
    assert plano(dolares(valor)) == esperado


def test_tus_dolares_al_oficial():
    """La cuenta de la tarjeta: los dólares que tenés por el oficial venta."""
    assert round(26.66666667 * 1650) == 44000


# ---------- Plazo de la meta ----------
from datetime import date, datetime  # noqa: E402

from src.logic.formato import plazo_meta  # noqa: E402

HOY = date(2026, 12, 19)


@pytest.mark.parametrize("fecha, esperado", [
    (date(2027, 3, 24), "**Días restantes:** 95 (24/03/2027)"),
    (datetime(2027, 3, 24), "**Días restantes:** 95 (24/03/2027)"),
    (date(2026, 12, 19), "**Días restantes:** 0 (19/12/2026)"),
    (date(2026, 3, 24), "**Vencida** el 24/03/2026"),
    (None, "**Sin fecha límite**"),
])
def test_plazo_meta(fecha, esperado):
    assert plazo_meta(fecha, hoy=HOY) == esperado


def test_la_meta_devuelve_su_fecha():
    from src.logic.analytics import FinancialAnalytics
    meta = FinancialAnalytics([], [["Viaje"], ["1000"], ["2027-03-24"]]).calculate_meta_status(0)
    assert meta["fecha_objetivo"].date() == date(2027, 3, 24)
