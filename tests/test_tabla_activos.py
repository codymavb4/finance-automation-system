"""Tabla de activos de Patrimonio: 5 columnas cortas, sin decimales de más."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import patrimonio  # noqa: E402
from src.ui.tabla_activos import COLUMNAS, tabla_activos  # noqa: E402


def Dolar():
    """El servicio real con cotizaciones fijas (no llama a la API)."""
    from src.services.dolar_api import DolarMarketService
    srv = DolarMarketService()
    srv._cache = {"oficial": {"compra": 1600, "venta": 1650}, "blue": {"compra": 1670, "venta": 1690}}
    srv._last_update = 10**12
    return srv


def mov(tipo, cant, monto, simbolo=""):
    return {"Fecha_Movimiento": "2026-01-21", "Mes_Año": "2026-01", "Descripción": "x", "Categoría": "Ahorro e Inversion",
            "Monto": monto, "Tipo_Activo": tipo, "Cantidad_Activo": cant, "Cotizacion_Compra": "", "Simbolo": simbolo}


def test_tabla_de_la_cuenta_de_prueba():
    movs = [mov("Dolar Oficial", "26.66666667", "-40000"), mov("CEDEAR", "10", "-150000", "AAPL")]
    vals = patrimonio.valuar(patrimonio.calcular_tenencias(movs), Dolar())
    tabla, notas = tabla_activos(vals)
    assert list(tabla.columns) == COLUMNAS == ["Activo", "Cant.", "Precio", "Valor", "Rend."]
    filas = [[c.replace("\u00a0", " ").replace("\u2060", "") for c in fila] for fila in tabla.values.tolist()]
    dolar = next(f for f in filas if f[0] == "Dolar Oficial")
    assert dolar == ["Dolar Oficial", "26,67", "$ 1.600", "$ 42.667", "6,7 %"]   # sin ",00" ni 8 decimales
    cedear = next(f for f in filas if f[0] != "Dolar Oficial")
    assert cedear[1:] == ["10", "—", "$ 150.000", "—"]                            # sin cotización: rayas
    assert len(notas) == 1 and notas[0].startswith(cedear[0] + ": ")              # la nota va debajo


def test_tus_dolares_al_oficial_usa_la_compra_como_la_tabla():
    movs = [mov("Dolar Oficial", "26.66666667", "-40000"), mov("CEDEAR", "10", "-150000", "AAPL")]
    tenencias = patrimonio.calcular_tenencias(movs)
    srv = Dolar()
    usd, cotizacion, en_pesos = patrimonio.dolares_al_oficial(tenencias, srv)
    assert (round(usd, 2), cotizacion, round(en_pesos)) == (26.67, 1600, 42667)   # compra, no venta (1650)
    fila_dolar = next(v for v in patrimonio.valuar(tenencias, srv) if v.tenencia.nombre == "Dolar Oficial")
    assert round(fila_dolar.valor) == round(en_pesos)                              # tarjeta y tabla, mismo número


# ---------- Paso 7: precios por símbolo en la tabla ----------
def test_precio_corto_y_linea_de_fuentes():
    from datetime import datetime, timezone
    from src.logic.formato import pesos_corto
    from src.services.precios import Cotizacion, ResultadoPrecios
    from src.ui.tabla_activos import linea_fuentes
    plano = lambda t: t.replace("\u00a0", " ").replace("\u2060", "")  # noqa: E731
    assert plano(pesos_corto(78618833)) == "$ 78,6 M" and plano(pesos_corto(29520)) == "$ 29.520"
    hora = datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)
    r = ResultadoPrecios(cotizaciones={
        ("CEDEAR", "AAPL"): Cotizacion("CEDEAR", "AAPL", 29520, "data912", "compra", hora),
        ("Crypto", "BTC"): Cotizacion("Crypto", "BTC", 78618833, "CriptoYa", "compra", hora.replace(minute=32)),
        ("CEDEAR", "KO"): Cotizacion("CEDEAR", "KO", 1, "BYMA", "compra", hora, guardada=True)})  # guardada: no va
    assert linea_fuentes(r) == "Precios: CriptoYa 15:32 · data912 (con demora) 15:30"
    assert linea_fuentes(ResultadoPrecios()) == "" and linea_fuentes(None) == ""
