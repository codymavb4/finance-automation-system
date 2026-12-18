"""Paso 7: precios de CEDEARs y cripto. Sin red: fuentes simuladas con la forma de las respuestas reales (18/12/2026)."""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import patrimonio  # noqa: E402
from src.services import precios as P  # noqa: E402
from src.services.precios import CEDEAR, CRYPTO, Cotizacion, ServicioPrecios  # noqa: E402

AHORA = datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)


# ---------- Respuestas reales, recortadas ----------
DATA912 = [
    {"symbol": "AAPL", "c": 29560.0, "px_bid": 29520.0, "px_ask": 29560.0, "v": 50484.0, "pct_change": 3.14},
    {"symbol": "AAPLD", "c": 17.9, "px_bid": 17.84, "px_ask": 17.87, "v": 4457.0, "pct_change": 2.87},
    {"symbol": "KO", "c": 32680.0, "px_bid": 0, "px_ask": 0, "v": 0, "pct_change": 0.8},       # sin punta compradora
    {"symbol": "XYZ", "c": 0, "px_bid": 0, "px_ask": 0, "v": 0, "pct_change": 0},              # sin ningún precio
]
BYMA = {"data": [{"symbol": "AAPL", "settlementType": "2", "bidPrice": 29540.0, "offerPrice": 29560.0, "trade": 29560.0},
                 {"symbol": "MELI", "settlementType": "2", "bidPrice": 0, "offerPrice": 0, "trade": 21250.0}]}
CRIPTOYA_BTC = {"ripio": {"ask": 81095065.25, "totalAsk": 81095065.25, "bid": 75690051.44, "totalBid": 75690051.44, "time": 1797620796},
                "satoshitango": {"ask": 81092280.89, "totalAsk": 81497742.3, "bid": 78524004.12, "totalBid": 78131384.1, "time": 1797620795},
                "cerrado": {"ask": 0, "totalAsk": 0, "bid": 0, "totalBid": 0, "time": 1797620000}}
COINGECKO = {"bitcoin": {"ars": 74454764, "last_updated_at": 1797621026}}


class Resp:
    def __init__(self, datos, status=200):
        self.datos, self.status_code = datos, status

    def json(self):
        return self.datos

    def raise_for_status(self):
        if self.status_code >= 400:
            raise P.requests.HTTPError(str(self.status_code))


def test_data912_precio_de_compra_y_ultimo_operado(monkeypatch):
    monkeypatch.setattr(P.requests, "get", lambda url, **k: Resp(DATA912))
    r = P.data912_cedears()
    assert (r["AAPL"].precio, r["AAPL"].punta) == (29520.0, "compra")
    assert (r["KO"].precio, r["KO"].punta) == (32680.0, "último operado")   # mercado sin compradores
    assert "XYZ" not in r                                                      # sin ningún precio: no se inventa


def test_byma_de_respaldo(monkeypatch):
    monkeypatch.setattr(P.requests, "post", lambda url, **k: Resp(BYMA))
    r = P.byma_cedears()
    assert (r["AAPL"].precio, r["AAPL"].fuente) == (29540.0, "BYMA")
    assert r["MELI"].punta == "último operado"


def test_criptoya_mediana_de_lo_que_pagan_los_exchanges(monkeypatch):
    monkeypatch.setattr(P.requests, "get", lambda url, **k: Resp(CRIPTOYA_BTC) if "/BTC/" in url
                        else Resp({"error": "Invalid pair"}, 404))
    r = P.criptoya({"BTC", "XYZ"})
    assert r["BTC"].precio == pytest.approx((75690051.44 + 78131384.1) / 2)   # el exchange en 0 no cuenta
    assert r["BTC"].hora == datetime.fromtimestamp(1797620796, timezone.utc)
    assert "XYZ" not in r


def test_coingecko_un_pedido_para_todas_y_clave_opcional(monkeypatch):
    pedidos = []
    monkeypatch.setattr(P.requests, "get", lambda url, **k: pedidos.append(k) or Resp(COINGECKO))
    r = P.coingecko({"BTC", "NOEXISTE"}, clave="demo")
    assert (r["BTC"].precio, r["BTC"].punta) == (74454764, "promedio")
    assert len(pedidos) == 1 and pedidos[0]["params"]["ids"] == "bitcoin"
    assert pedidos[0]["headers"] == {"x-cg-demo-api-key": "demo"}
    assert P.coingecko({"NOEXISTE"}) == {}


# ---------- Servicio: carrera con prioridad, caché, último conocido ----------
def cot(clase, simbolo, precio, fuente):
    return Cotizacion(clase, simbolo, precio, fuente, "compra", AHORA)


class Fuente:
    """Fuente simulada: tarda `demora` segundos (reloj real), falla si `error`, cuenta los pedidos."""
    def __init__(self, nombre, clase, precios, demora=0.0, error=False):
        self.nombre, self.clase, self.precios, self.demora, self.error = nombre, clase, precios, demora, error
        self.pedidos = 0

    def __call__(self, simbolos):
        self.pedidos += 1
        time.sleep(self.demora)
        if self.error:
            raise P.requests.ConnectionError("caída")
        return {s: cot(self.clase, s, p, self.nombre) for s, p in self.precios.items()}


class Almacen:
    def __init__(self, filas=()):
        self.filas, self.guardadas = list(filas), []

    def guardar_precios(self, cotizaciones):
        self.guardadas.extend(cotizaciones)

    def ultimos_precios(self, claves, desde):
        return [f for f in self.filas if (f["clase"], f["simbolo"]) in claves and f["cotizado_en"] >= desde]


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def servicio(cedears, cripto, almacen=None, reloj=None, espera=1.0):
    return ServicioPrecios(almacen=almacen, fuentes={CEDEAR: [(f.nombre, f) for f in cedears],
                                                     CRYPTO: [(f.nombre, f) for f in cripto]},
                           reloj=reloj or Reloj(), ahora=lambda: AHORA, espera=espera)


CLAVES = [(CEDEAR, "AAPL"), (CRYPTO, "BTC")]


def test_cedears_y_cripto_en_paralelo_sin_esperar_al_respaldo_lento():
    data912 = Fuente("data912", CEDEAR, {"AAPL": 29520}, demora=0.3)
    byma = Fuente("BYMA", CEDEAR, {"AAPL": 29540}, demora=0.9)          # respaldo lento: no se lo espera
    criptoya = Fuente("CriptoYa", CRYPTO, {"BTC": 76910717}, demora=0.3)
    coingecko = Fuente("CoinGecko", CRYPTO, {"BTC": 74454764}, demora=0.9)
    s = servicio([data912, byma], [criptoya, coingecko])
    t0 = time.monotonic()
    r = s.precios(CLAVES)
    assert time.monotonic() - t0 < 0.55          # ~0,3 s: lo que tardan las principales, a la vez
    assert r.de(CEDEAR, "AAPL").fuente == "data912" and r.de(CRYPTO, "BTC").fuente == "CriptoYa"


def test_si_la_principal_se_cae_usa_el_respaldo():
    s = servicio([Fuente("data912", CEDEAR, {}, error=True), Fuente("BYMA", CEDEAR, {"AAPL": 29540})],
                 [Fuente("CriptoYa", CRYPTO, {}, error=True), Fuente("CoinGecko", CRYPTO, {"BTC": 74454764})])
    r = s.precios(CLAVES)
    assert (r.de(CEDEAR, "AAPL").fuente, r.de(CRYPTO, "BTC").fuente) == ("BYMA", "CoinGecko")


def test_nada_espera_mas_que_el_limite():
    lentas = [Fuente("data912", CEDEAR, {"AAPL": 1}, demora=3), Fuente("BYMA", CEDEAR, {"AAPL": 1}, demora=3)]
    s = servicio(lentas, [Fuente("CriptoYa", CRYPTO, {"BTC": 1}, demora=3)], espera=0.4)
    t0 = time.monotonic()
    r = s.precios(CLAVES)
    assert time.monotonic() - t0 < 0.65
    assert not r.cotizaciones and r.motivos == {k: "sin_datos" for k in CLAVES}   # sin precio: nunca inventado


def test_simbolo_que_ninguna_fuente_conoce():
    s = servicio([Fuente("data912", CEDEAR, {"AAPL": 1}), Fuente("BYMA", CEDEAR, {})],
                 [Fuente("CriptoYa", CRYPTO, {}), Fuente("CoinGecko", CRYPTO, {})])
    r = s.precios([(CEDEAR, "AAPLE"), (CRYPTO, "XYZ")])
    assert r.motivos == {(CEDEAR, "AAPLE"): "desconocido", (CRYPTO, "XYZ"): "desconocido"}


def test_cache_10_min_cedears_y_5_min_cripto():
    reloj = Reloj()
    data912, criptoya = Fuente("data912", CEDEAR, {"AAPL": 1}), Fuente("CriptoYa", CRYPTO, {"BTC": 1})
    s = servicio([data912], [criptoya], reloj=reloj)
    s.precios(CLAVES)
    reloj.t = 299
    s.precios(CLAVES)
    assert (data912.pedidos, criptoya.pedidos) == (1, 1)
    reloj.t = 301                                   # venció cripto, CEDEARs no
    s.precios(CLAVES)
    assert (data912.pedidos, criptoya.pedidos) == (1, 2)
    reloj.t = 601
    s.precios(CLAVES)
    assert data912.pedidos == 2


def test_guarda_lo_que_consiguio_y_si_se_caen_usa_el_ultimo_conocido_hasta_3_dias():
    almacen = Almacen()
    servicio([Fuente("data912", CEDEAR, {"AAPL": 29520})], [Fuente("CriptoYa", CRYPTO, {"BTC": 76910717})],
             almacen=almacen).precios(CLAVES)
    assert {(c.simbolo, c.precio) for c in almacen.guardadas} == {("AAPL", 29520), ("BTC", 76910717)}

    filas = [dict(clase=CEDEAR, simbolo="AAPL", precio=29520, fuente="data912", punta="compra",
                  cotizado_en=AHORA - timedelta(days=2)),
             dict(clase=CRYPTO, simbolo="BTC", precio=70000000, fuente="CriptoYa", punta="compra",
                  cotizado_en=AHORA - timedelta(days=3, minutes=1))]          # más de 3 días: no sirve
    caidas = servicio([Fuente("data912", CEDEAR, {}, error=True)], [Fuente("CriptoYa", CRYPTO, {}, error=True)],
                      almacen=Almacen(filas))
    r = caidas.precios(CLAVES)
    aapl = r.de(CEDEAR, "AAPL")
    assert aapl.guardada and aapl.precio == 29520 and aapl.hora == AHORA - timedelta(days=2)
    assert r.de(CRYPTO, "BTC") is None and r.motivos[(CRYPTO, "BTC")] == "sin_datos"


def test_si_la_base_falla_los_precios_se_muestran_igual():
    class Roto:
        def guardar_precios(self, _):
            raise RuntimeError("sin tabla")

        def ultimos_precios(self, *_):
            raise RuntimeError("sin tabla")
    r = servicio([Fuente("data912", CEDEAR, {"AAPL": 1})], [Fuente("CriptoYa", CRYPTO, {}, error=True)],
                 almacen=Roto()).precios(CLAVES)
    assert r.de(CEDEAR, "AAPL").precio == 1 and r.motivos[(CRYPTO, "BTC")] == "sin_datos"


# ---------- Patrimonio con precios ----------
def mov(tipo, cant, monto, simbolo=""):
    return {"Fecha_Movimiento": "2026-12-14", "Mes_Año": "2026-12", "Descripción": "x", "Categoría": "Ahorro e Inversion",
            "Monto": monto, "Tipo_Activo": tipo, "Cantidad_Activo": cant, "Cotizacion_Compra": "", "Simbolo": simbolo}


class Dolar:
    def get_rate(self, casa, modo="compra"):
        return 1600.0

    def get_update_time(self, casa):
        return None


def test_valuar_cedear_y_btc_con_precio_real():
    tenencias = patrimonio.calcular_tenencias([mov("CEDEAR", "10", "-280000", "AAPL"),
                                               mov("Crypto", "0.01", "-750000", "BTC")])
    assert patrimonio.claves_de_precio(tenencias) == [(CEDEAR, "AAPL"), (CRYPTO, "BTC")]
    r = P.ResultadoPrecios(cotizaciones={(CEDEAR, "AAPL"): cot(CEDEAR, "AAPL", 29520, "data912"),
                                         (CRYPTO, "BTC"): cot(CRYPTO, "BTC", 76910717, "CriptoYa")})
    vals = {v.tenencia.simbolo: v for v in patrimonio.valuar(tenencias, Dolar(), r)}
    assert vals["AAPL"].valor == 295200 and vals["AAPL"].rendimiento == 15200
    assert vals["AAPL"].fuente == "data912, compra, 18/12 15:30"                # hora de Argentina
    assert vals["BTC"].valor == pytest.approx(769107.17)


def test_valuar_sin_precio_sigue_al_costo_con_su_motivo():
    tenencias = patrimonio.calcular_tenencias([mov("CEDEAR", "10", "-280000", "AAPLE"),
                                               mov("Crypto", "0.01", "-750000", "BTC"),
                                               mov("CEDEAR", "", "-100000", "KO")])           # sin cantidad
    r = P.ResultadoPrecios(cotizaciones={(CEDEAR, "KO"): cot(CEDEAR, "KO", 32680, "data912")},
                           motivos={(CEDEAR, "AAPLE"): "desconocido", (CRYPTO, "BTC"): "sin_datos"})
    vals = {v.tenencia.simbolo: v for v in patrimonio.valuar(tenencias, Dolar(), r)}
    assert all(v.al_costo for v in vals.values())                                # nunca se inventa un precio
    assert "No encontramos AAPLE como CEDEAR" in vals["AAPLE"].nota
    assert vals["BTC"].nota == "Sin cotización en este momento"
    assert "cantidad" in vals["KO"].nota                                          # incompleta: al costo aunque haya precio


def test_ultimo_precio_conocido_se_aclara_con_su_hora():
    tenencias = patrimonio.calcular_tenencias([mov("CEDEAR", "10", "-280000", "AAPL")])
    guardada = Cotizacion(CEDEAR, "AAPL", 29520, "data912", "compra", AHORA - timedelta(days=1), guardada=True)
    v = patrimonio.valuar(tenencias, Dolar(), P.ResultadoPrecios(cotizaciones={(CEDEAR, "AAPL"): guardada}))[0]
    assert v.fuente == "Último precio conocido: data912, compra, 17/12 15:30"


def test_sin_streamlit_sirve_igual_para_app_bot_y_api():
    """La lógica y el servicio no dependen de Streamlit: el bot o la API los llaman igual que la app."""
    import subprocess
    codigo = ("import sys; from src.services import precios; from src.logic import patrimonio; "
              "sys.exit(1 if 'streamlit' in sys.modules else 0)")
    raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    assert subprocess.run([sys.executable, "-c", codigo], cwd=raiz).returncode == 0


@pytest.mark.skipif(not os.environ.get("ECONO_TEST_RED"), reason="contra las fuentes reales: ECONO_TEST_RED=1")
def test_fuentes_reales_siguen_con_el_mismo_formato():
    r = ServicioPrecios().precios(CLAVES)
    assert r.de(CEDEAR, "AAPL") and r.de(CRYPTO, "BTC"), r.motivos
