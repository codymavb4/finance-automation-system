"""
Fase 3, Paso 2c: símbolo de cada activo, unidades reales y ventas.
  1. El processor guarda CEDEARs y cripto en UNIDADES y con su símbolo (nunca calculados con el dólar)
  2. Las ventas se guardan con cantidad negativa, monto positivo y la punta "compra"
  3. El patrimonio agrupa por símbolo, resta las ventas a costo promedio y nunca inventa precios
  4. El dashboard no cuenta una venta de activos como ingreso
  5. Hoja y base guardan el símbolo
"""
import os
import sys
from datetime import datetime

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_fase1 import TZ, gasto, make_processor  # noqa: E402
from src.data.base import COLUMNAS_FILA, COLUMNAS_MOVIMIENTO  # noqa: E402
from src.data.postgres import fila_a_parametros, registro_a_movimiento  # noqa: E402
from src.logic.analytics import FinancialAnalytics  # noqa: E402
from src.logic.processor import ErrorProcesamiento, normalizar_simbolo  # noqa: E402
from src.logic import patrimonio  # noqa: E402
from src.services.google_sheets import GoogleSheetClient  # noqa: E402

NOW = datetime(2026, 12, 14, 0, 5, tzinfo=TZ)
TEXTO = [["operación", "2026-12-13 10:00:00"]]


def inversion(tipo_activo, monto=0, moneda="ARS", operacion="compra", simbolo=None, cantidad=None,
              precio_unitario=None, rate_type=None, explicit_rate=None, categoria="Ahorro e Inversion"):
    return {"id": 0, "descripcion": "Operacion", "amount": monto, "categoria": categoria,
            "tipo": "Ingreso" if operacion == "venta" else "Gasto", "is_investment": True,
            "operacion": operacion, "tipo_activo": tipo_activo, "simbolo": simbolo, "cantidad": cantidad,
            "precio_unitario": precio_unitario, "input_currency": moneda, "rate_type": rate_type,
            "explicit_rate": explicit_rate}


def procesar(resultado_ia, current=None):
    p = make_processor([resultado_ia], NOW, current=current)
    rows, _ = p.process_batch(TEXTO)
    return dict(zip(COLUMNAS_FILA, rows[0]))


def con_puntas(p, venta=1500.0, compra=1450.0):
    """El dólar del día con puntas distintas, para ver cuál usa cada operación."""
    p.dolar_service.get_rate_on = lambda day, rate, mode, today=None: {"venta": venta, "compra": compra}[mode]
    return p


# ---------- 1. CEDEARs y cripto en unidades ----------
@pytest.mark.parametrize("valor,esperado", [
    ("aapl", "AAPL"), (" btc ", "BTC"), ("BRK.B", "BRK.B"), (None, ""), ("null", ""),
    ("¿apple?", ""), ("", ""),
])
def test_normalizar_simbolo(valor, esperado):
    assert normalizar_simbolo(valor) == esperado


def test_cedear_con_cantidad_y_total():
    f = procesar(inversion("CEDEAR", monto=150000, simbolo="aapl", cantidad=10))
    assert (f["Tipo_Activo"], f["Simbolo"], f["Cantidad_Activo"]) == ("CEDEAR", "AAPL", 10)
    assert f["Monto"] == -150000 and f["Cotizacion_Compra"] == 15000


def test_cedear_con_precio_unitario_sin_total():
    f = procesar(inversion("CEDEAR", simbolo="KO", cantidad=4, precio_unitario=20000))
    assert f["Monto"] == -80000 and f["Cotizacion_Compra"] == 20000


def test_cedear_sin_cantidad_no_la_calcula_con_el_dolar():
    f = procesar(inversion("CEDEAR", monto=150000, simbolo="AAPL"))
    assert f["Monto"] == -150000
    assert f["Cantidad_Activo"] == "" and f["Cotizacion_Compra"] == ""  # antes: 150000 / dólar


def test_cripto_en_dolares_se_pasa_a_pesos_con_el_dolar_cripto():
    f = procesar(inversion("Crypto", monto=1000, moneda="USD", simbolo="BTC", cantidad=0.01),
                 current={"cripto": 1600})
    assert (f["Tipo_Activo"], f["Simbolo"], f["Cantidad_Activo"]) == ("Crypto", "BTC", 0.01)
    assert f["Monto"] == -1_600_000 and f["Cotizacion_Compra"] == pytest.approx(160_000_000)


def test_cripto_en_dolares_sin_cotizacion_no_se_guarda():
    with pytest.raises(ErrorProcesamiento, match="cotización"):
        procesar(inversion("Crypto", monto=1000, moneda="USD", simbolo="BTC", cantidad=0.01),
                 current={"cripto": 0})


def test_nombre_del_activo_se_normaliza():
    assert procesar(inversion("cripto", monto=5000, simbolo="ETH", cantidad=1))["Tipo_Activo"] == "Crypto"


def test_dolares_no_llevan_simbolo():
    f = procesar(inversion("Dolar Blue", monto=100, moneda="USD", rate_type="blue", simbolo="USD"))
    assert f["Simbolo"] == "" and f["Cantidad_Activo"] == 100


def test_inversion_siempre_va_a_ahorro_e_inversion():
    f = procesar(inversion("CEDEAR", monto=1000, simbolo="AAPL", cantidad=1, categoria="Varios"))
    assert f["Categoría"] == "Ahorro e Inversion"


def test_gasto_comun_sigue_igual():
    f = procesar(gasto(0))
    assert f["Monto"] == -15000 and f["Categoría"] == "Supermercado"
    assert [f[c] for c in ("Tipo_Activo", "Cantidad_Activo", "Cotizacion_Compra", "Simbolo")] == ["", "", "", ""]


# ---------- 2. Ventas ----------
def test_venta_de_dolares_resta_y_cobra_la_punta_compra():
    p = con_puntas(make_processor([inversion("Dolar Blue", monto=50, moneda="USD", operacion="venta",
                                             rate_type="blue")], NOW))
    f = dict(zip(COLUMNAS_FILA, p.process_batch(TEXTO)[0][0]))
    assert f["Cantidad_Activo"] == -50
    assert f["Monto"] == 50 * 1450 and f["Cotizacion_Compra"] == 1450  # te pagan el precio de compra


def test_compra_de_dolares_paga_la_punta_venta():
    p = con_puntas(make_processor([inversion("Dolar Blue", monto=100, moneda="USD", rate_type="blue")], NOW))
    f = dict(zip(COLUMNAS_FILA, p.process_batch(TEXTO)[0][0]))
    assert f["Cantidad_Activo"] == 100 and f["Monto"] == -150000 and f["Cotizacion_Compra"] == 1500


def test_venta_de_cedears():
    f = procesar(inversion("CEDEAR", monto=90000, operacion="venta", simbolo="AAPL", cantidad=5))
    assert f["Cantidad_Activo"] == -5 and f["Monto"] == 90000 and f["Cotizacion_Compra"] == 18000


# ---------- 3. Patrimonio ----------
def mov(tipo, cantidad, monto, simbolo="", fecha="2026-12-01"):
    return {"Fecha_Movimiento": fecha, "Tipo_Activo": tipo, "Cantidad_Activo": cantidad,
            "Monto": monto, "Simbolo": simbolo}


class DolarFijo:
    def __init__(self, precios):
        self.precios = precios

    def get_rate(self, asset_type, mode="compra"):
        return self.precios.get(asset_type, 0)

    def get_update_time(self, asset_type):
        return "13/12 17:00"


def test_venta_resta_a_costo_promedio():
    movs = [mov("Dolar Blue", "100", "-100000"), mov("Dolar Blue", "100", "-140000", fecha="2026-12-02"),
            mov("Dolar Blue", "-50", "70000", fecha="2026-12-03")]
    [t] = patrimonio.calcular_tenencias(movs)
    assert t.cantidad == 150 and t.costo == pytest.approx(240000 * 150 / 200)


def test_venta_total_no_deja_tenencia():
    movs = [mov("Dolar Blue", "100", "-100000"), mov("Dolar Blue", "-100", "120000", fecha="2026-12-02")]
    assert patrimonio.calcular_tenencias(movs) == []


def test_cedears_se_agrupan_por_simbolo():
    movs = [mov("CEDEAR", "10", "-150000", "AAPL"), mov("CEDEAR", "5", "-50000", "KO"),
            mov("CEDEAR", "2", "-31000", "AAPL")]
    tenencias = {t.nombre: t for t in patrimonio.calcular_tenencias(movs)}
    assert tenencias["CEDEAR AAPL"].cantidad == 12 and tenencias["CEDEAR AAPL"].costo == 181000
    assert tenencias["CEDEAR KO"].cantidad == 5


def test_cedear_viejo_sin_simbolo_va_al_costo_sin_cantidad():
    # Antes del Paso 2c la "cantidad" de un CEDEAR estaba en dólares: no se usa como unidades
    [t] = patrimonio.calcular_tenencias([mov("CEDEAR", "100", "-150000")])
    assert t.nombre == "CEDEAR (sin especificar)" and t.incompleta
    [v] = patrimonio.valuar([t], DolarFijo({}))
    assert v.al_costo and v.valor == 150000 and v.rendimiento is None and "símbolo" in v.nota


def test_cedear_con_simbolo_todavia_sin_cotizacion_va_al_costo():
    [v] = patrimonio.valuar(patrimonio.calcular_tenencias([mov("CEDEAR", "10", "-150000", "AAPL")]),
                            DolarFijo({"CEDEAR": 9999}))  # nunca se valúa con el dólar
    assert v.al_costo and v.precio is None and v.valor == 150000


def test_dolares_se_valuan_con_la_punta_compra_y_su_fuente():
    [v] = patrimonio.valuar(patrimonio.calcular_tenencias([mov("Dolar Blue", "100", "-140000")]),
                            DolarFijo({"Dolar Blue": 1450}))
    assert v.valor == 145000 and v.rendimiento == 5000
    assert v.fuente == "DolarApi, Dolar Blue compra, 13/12 17:00"


def test_sin_cotizacion_del_dolar_no_inventa_precio():
    [v] = patrimonio.valuar(patrimonio.calcular_tenencias([mov("Dolar Blue", "100", "-140000")]),
                            DolarFijo({}))
    assert v.al_costo and v.valor == 140000 and v.nota


def test_dolares_en_mano_suma_solo_dolares():
    movs = [mov("Dolar Blue", "100", "-140000"), mov("Dolar MEP", "50", "-70000"),
            mov("CEDEAR", "10", "-150000", "AAPL")]
    assert patrimonio.dolares_en_mano(patrimonio.calcular_tenencias(movs)) == 150


# ---------- 4. Dashboard ----------
def test_venta_de_activos_no_es_ingreso():
    datos = [
        {"Fecha_Movimiento": "2026-12-01", "Mes_Año": "2026-12", "Categoría": "Sueldo", "Monto": "500000", "Tipo_Activo": ""},
        {"Fecha_Movimiento": "2026-12-02", "Mes_Año": "2026-12", "Categoría": "Ahorro e Inversion", "Monto": "-140000", "Tipo_Activo": "Dolar Blue"},
        {"Fecha_Movimiento": "2026-12-03", "Mes_Año": "2026-12", "Categoría": "Ahorro e Inversion", "Monto": "72500", "Tipo_Activo": "Dolar Blue"},
        {"Fecha_Movimiento": "2026-12-04", "Mes_Año": "2026-12", "Categoría": "Supermercado", "Monto": "-30000", "Tipo_Activo": ""},
    ]
    a = FinancialAnalytics(datos)
    m = a.calculate_basic_metrics()
    assert m["ingresos"] == 500000              # la venta de dólares no suma como ingreso
    assert m["invertido"] == 140000 - 72500     # compras menos ventas de activos
    assert m["ahorro"] == 500000 - 30000        # ingresos menos gastos
    assert m["balance"] == 500000 - 30000 - (140000 - 72500)
    assert a.get_fiscal_summary()["total_facturado"] == 500000
    evo = a.get_monthly_evolution_table().iloc[0]
    assert (evo["Ingresos"], evo["Ahorro"]) == (500000, 470000)


def test_dashboard_sin_columna_de_activos_sigue_funcionando():
    datos = [{"Fecha_Movimiento": "2026-12-01", "Mes_Año": "2026-12", "Categoría": "Sueldo", "Monto": "1000"}]
    assert FinancialAnalytics(datos).calculate_basic_metrics()["ingresos"] == 1000


# ---------- 5. Hoja y base ----------
def test_base_guarda_el_simbolo():
    fila = ["2026-12-13 10:00:00", "2026-12-13", "Cedears", "Ahorro e Inversion", -150000, "2026-12",
            "CEDEAR", 10, 15000, "aapl"]
    p = fila_a_parametros(fila)
    assert (p["tipo_activo"], p["simbolo"], p["cantidad"]) == ("CEDEAR", "AAPL", 10)


def test_simbolo_sin_activo_no_se_guarda():
    fila = ["2026-12-13 10:00:00", "2026-12-13", "Super", "Supermercado", -1000, "2026-12", "", "", "", "X"]
    assert fila_a_parametros(fila)["simbolo"] is None


def test_base_devuelve_el_simbolo():
    from datetime import date
    from decimal import Decimal
    r = {"cargado_en": datetime(2026, 12, 13, 13, 0, tzinfo=TZ), "fecha_movimiento": date(2026, 12, 13),
         "descripcion": "Cedears", "categoria": "Ahorro e Inversion", "monto": Decimal("-150000"),
         "tipo_activo": "CEDEAR", "cantidad": Decimal("10"), "cotizacion": Decimal("15000"), "simbolo": "AAPL"}
    assert registro_a_movimiento(r)["Simbolo"] == "AAPL"


class FakeWorksheet:
    def __init__(self, headers, col_count):
        self.headers = headers
        self.col_count = col_count
        self.updates = []

    def row_values(self, n):
        return list(self.headers)

    def add_cols(self, n):
        self.col_count += n

    def update(self, values, range_name):
        self.updates.append((range_name, values))


VIEJOS = COLUMNAS_MOVIMIENTO[:9]


def test_hoja_vieja_suma_simbolo_en_la_columna_j():
    ws = FakeWorksheet(VIEJOS, col_count=9)
    GoogleSheetClient._asegurar_columnas_historico(ws)
    assert ws.col_count == 10 and ws.updates == [("J1", [["Simbolo"]])]


def test_hoja_al_dia_no_se_toca():
    ws = FakeWorksheet(COLUMNAS_MOVIMIENTO, col_count=26)
    GoogleSheetClient._asegurar_columnas_historico(ws)
    assert ws.updates == []


def test_columna_j_ocupada_no_se_pisa():
    ws = FakeWorksheet(VIEJOS + ["Notas"], col_count=26)
    GoogleSheetClient._asegurar_columnas_historico(ws)
    assert ws.updates == []


def test_hoja_sin_columnas_de_activo_recibe_todos_los_encabezados():
    ws = FakeWorksheet(VIEJOS[:6], col_count=26)
    GoogleSheetClient._asegurar_columnas_historico(ws)
    assert ws.updates == [("A1", [COLUMNAS_MOVIMIENTO])]
