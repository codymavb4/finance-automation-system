"""API, segunda parte: compra sin monto, carga, cargas pendientes, editar, borrar y meta. Sin red ni base."""
import logging
import os
from dataclasses import replace
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402

from src.api.main import crear_app  # noqa: E402
from src.data.base import COLUMNAS_FILA, CargaPendiente, CargaRepetida, LimitePendientes  # noqa: E402
from src.logic import edicion, precio_momento  # noqa: E402
from src.logic.edicion import EdicionInvalida  # noqa: E402
from src.logic.precio_momento import PrecioMomento, TZ  # noqa: E402
from src.logic.processor import ContenidoInvalido, ServicioNoDisponible  # noqa: E402
from src.services.precios import Cotizacion, ResultadoPrecios  # noqa: E402
from tests.test_api import Repo, con, token, verificador  # noqa: E402
from tests.test_paso2c import NOW, inversion, make_processor  # noqa: E402

# 26/12/2026 es sábado
SABADO = TZ.localize(datetime(2026, 12, 26, 15, 0))
MARTES_RUEDA = TZ.localize(datetime(2026, 12, 29, 14, 0))
MARTES_TEMPRANO = TZ.localize(datetime(2026, 12, 29, 9, 0))


class Servicio:
    def __init__(self, hora=None, precio=100.0, falla=False):
        self.hora, self.precio, self.falla, self.pedidos = hora, precio, falla, []

    def precios(self, claves):
        self.pedidos.append(list(claves))
        if self.falla:
            raise ConnectionError("sin red")
        r = ResultadoPrecios()
        if self.hora is not None:
            for clase, simbolo in claves:
                r.cotizaciones[(clase, simbolo)] = Cotizacion(clase, simbolo, self.precio, "Fuente", "compra",
                                                              self.hora.astimezone(timezone.utc))
        return r


# ---------- Rueda y precio del momento ----------
def test_rueda_y_ultima_rueda():
    assert not precio_momento.rueda_abierta(SABADO)
    assert precio_momento.rueda_abierta(MARTES_RUEDA)
    assert not precio_momento.rueda_abierta(MARTES_TEMPRANO)
    assert precio_momento.ultima_rueda(SABADO) == date(2026, 12, 25)            # viernes
    assert precio_momento.ultima_rueda(MARTES_TEMPRANO) == date(2026, 12, 28)   # lunes
    assert precio_momento.ultima_rueda(TZ.localize(datetime(2026, 12, 28, 9))) == date(2026, 12, 25)
    assert precio_momento.ultima_rueda(TZ.localize(datetime(2026, 12, 29, 18))) == date(2026, 12, 29)


def test_cripto_con_precio_fresco():
    p = precio_momento.precio_para_compra(Servicio(SABADO - timedelta(minutes=5)), "Crypto", "BTC", SABADO, SABADO)
    assert p.precio == 100.0 and p.fuente == "Fuente, 14:55"


@pytest.mark.parametrize("hora_precio", [timedelta(minutes=31), timedelta(days=1)])
def test_cripto_con_precio_viejo_no_se_calcula(hora_precio):
    assert precio_momento.precio_para_compra(Servicio(SABADO - hora_precio), "Crypto", "BTC", SABADO, SABADO) is None


def test_cedear_con_la_rueda_abierta_pide_precio_fresco():
    ahora = MARTES_RUEDA
    assert precio_momento.precio_para_compra(Servicio(ahora - timedelta(minutes=10)), "CEDEAR", "AAPL", ahora, ahora)
    assert precio_momento.precio_para_compra(Servicio(ahora - timedelta(hours=2)), "CEDEAR", "AAPL", ahora, ahora) is None


def test_cedear_con_la_rueda_cerrada_usa_el_cierre_y_lo_dice():
    viernes_tarde = TZ.localize(datetime(2026, 12, 25, 17, 5))
    p = precio_momento.precio_para_compra(Servicio(viernes_tarde), "CEDEAR", "AAPL", SABADO, SABADO)
    assert p.fuente == "Fuente, cierre del viernes 25/12"
    p = precio_momento.precio_para_compra(Servicio(SABADO), "CEDEAR", "AAPL", SABADO, SABADO)   # pedido hoy: también
    assert p.fuente == "Fuente, cierre del viernes 25/12"
    hoy_tarde = TZ.localize(datetime(2026, 12, 29, 18, 0))
    p = precio_momento.precio_para_compra(Servicio(hoy_tarde), "CEDEAR", "AAPL", hoy_tarde, hoy_tarde)
    assert p.fuente == "Fuente, cierre de hoy"


NAVIDAD = {date(2026, 12, 25), date(2026, 12, 8), date(2026, 12, 7)}


def feriados_2026(anio):
    return NAVIDAD if anio == 2026 else set()


def test_un_feriado_no_es_rueda_y_la_confirmacion_dice_el_dia_real():
    # Sábado 26/12: el viernes 25 fue Navidad, la última rueda fue el jueves 24
    assert precio_momento.ultima_rueda(SABADO, feriados_2026) == date(2026, 12, 24)
    jueves_tarde = TZ.localize(datetime(2026, 12, 24, 17, 5))
    p = precio_momento.precio_para_compra(Servicio(jueves_tarde), "CEDEAR", "AAPL", SABADO, SABADO, feriados_2026)
    assert p.fuente == "Fuente, cierre del jueves 24/12"
    # El mismo feriado a las 14: la rueda está cerrada, no pide precio "de las 14:00"
    navidad = TZ.localize(datetime(2026, 12, 25, 14, 0))
    assert not precio_momento.rueda_abierta(navidad, feriados_2026)
    p = precio_momento.precio_para_compra(Servicio(navidad), "CEDEAR", "AAPL", navidad, navidad, feriados_2026)
    assert p.fuente == "Fuente, cierre del jueves 24/12"
    # Lunes 7 (puente) y martes 8 (feriado): la del miércoles 9 a las 10 mira el viernes 4
    assert precio_momento.ultima_rueda(TZ.localize(datetime(2026, 12, 9, 10)), feriados_2026) == date(2026, 12, 4)


def test_con_el_año_anterior():
    # 2 de enero a las 9: la rueda de hoy no empezó, el 1 es feriado: la última es el 31/12
    feriados = lambda anio: {date(2027, 1, 1)} if anio == 2027 else NAVIDAD
    assert precio_momento.ultima_rueda(TZ.localize(datetime(2027, 1, 4, 9)), feriados) == date(2026, 12, 31)


def test_sin_feriados_el_cedear_sin_monto_no_se_calcula_pero_la_cripto_si():
    from src.services.feriados import SinFeriados

    def sin(anio):
        raise SinFeriados(str(anio))
    assert precio_momento.precio_para_compra(Servicio(SABADO), "CEDEAR", "AAPL", SABADO, SABADO, sin) is None
    assert precio_momento.precio_para_compra(Servicio(SABADO), "Crypto", "BTC", SABADO, SABADO, sin) is not None


def test_feriados_una_vez_por_año_y_reintento_a_los_10_minutos():
    from src.services.feriados import Feriados, SinFeriados
    pedidos, reloj = [], [0.0]

    def pedir(anio):
        pedidos.append(anio)
        if len(pedidos) == 1:
            raise ConnectionError("caída")
        return NAVIDAD
    f = Feriados(pedir, reloj=lambda: reloj[0])
    with pytest.raises(SinFeriados):
        f(2026)
    with pytest.raises(SinFeriados):
        f(2026)                                   # no vuelve a pedir enseguida
    reloj[0] = 601
    assert f(2026) == NAVIDAD and f(2026) == NAVIDAD
    assert pedidos == [2026, 2026]


def test_feriados_de_argentinadatos(monkeypatch):
    from src.services import feriados

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"fecha": "2026-12-25", "tipo": "inamovible", "nombre": "Navidad"},
                    {"fecha": "2026-12-07", "tipo": "puente", "nombre": "Puente"}]
    monkeypatch.setattr(feriados.requests, "get", lambda url, timeout: R())
    assert feriados.pedir_feriados(2026) == {date(2026, 12, 25), date(2026, 12, 7)}


def test_cedear_con_un_precio_de_antes_de_la_ultima_rueda_no_sirve():
    jueves = TZ.localize(datetime(2026, 12, 24, 16, 0))
    assert precio_momento.precio_para_compra(Servicio(jueves), "CEDEAR", "AAPL", SABADO, SABADO) is None


def test_carga_vieja_sin_precio_o_fuente_caida_no_se_calcula():
    fresco = Servicio(SABADO)
    assert precio_momento.precio_para_compra(fresco, "Crypto", "BTC", SABADO - timedelta(minutes=31), SABADO) is None
    assert precio_momento.precio_para_compra(fresco, "Crypto", "BTC", None, SABADO) is None
    assert precio_momento.precio_para_compra(Servicio(None), "Crypto", "BTC", SABADO, SABADO) is None
    assert precio_momento.precio_para_compra(Servicio(SABADO, falla=True), "Crypto", "BTC", SABADO, SABADO) is None
    assert fresco.pedidos == []                                    # la carga vieja ni pregunta el precio


# ---------- El procesador ----------
def _procesar(resultado, precio=None, hora="2026-12-14 00:00:00"):
    p = make_processor([resultado], NOW)
    if precio is not None:
        p.precio_al_momento = lambda clase, simbolo, hora_carga: precio
    filas, _ = p.process_batch([["compré 0.01 BTC", hora]])
    return dict(zip(COLUMNAS_FILA, filas[0]))


PRECIO = PrecioMomento(95_000_000.0, "CriptoYa, 00:03", datetime(2026, 12, 14, 3, 3, tzinfo=timezone.utc))


def test_compra_sin_monto_con_precio_del_momento():
    m = _procesar(inversion("Crypto", simbolo="BTC", cantidad=0.01), PRECIO)
    assert m["Monto"] == pytest.approx(-950_000) and m["Cotizacion_Compra"] == pytest.approx(95_000_000)
    assert m["Precio_Fuente"] == "CriptoYa, 00:03" and m["Precio_Cotizado_En"].startswith("2026-12-14T03:03")


def test_venta_sin_monto_tambien_y_la_confirmacion_lo_dice():
    from src.logic.carga import linea_movimiento
    m = _procesar(inversion("Crypto", simbolo="BTC", cantidad=0.01, operacion="venta"), PRECIO)
    assert m["Monto"] == pytest.approx(950_000) and m["Cantidad_Activo"] == pytest.approx(-0.01)
    linea = linea_movimiento([m[c] for c in COLUMNAS_FILA])
    assert "monto calculado con el precio de CriptoYa, 00:03; si cobraste otro, editalo" in linea


def test_compra_sin_monto_y_sin_precio_falta_el_monto():
    with pytest.raises(ContenidoInvalido):
        _procesar(inversion("Crypto", simbolo="BTC", cantidad=0.01))              # el bot: sin función de precio
    p = make_processor([inversion("Crypto", simbolo="BTC", cantidad=0.01)], NOW)
    p.precio_al_momento = lambda *a: None
    with pytest.raises(ContenidoInvalido):
        p.process_batch([["compré 0.01 BTC", "2026-12-14 00:00:00"]])


def test_con_monto_no_se_pide_precio():
    pedidos = []
    p = make_processor([inversion("CEDEAR", monto=140000, simbolo="AAPL", cantidad=5)], NOW)
    p.precio_al_momento = lambda *a: pedidos.append(a)
    filas, _ = p.process_batch([["compré 5 cedears de Apple por 140 lucas", "2026-12-14 00:00:00"]])
    m = dict(zip(COLUMNAS_FILA, filas[0]))
    assert pedidos == [] and m["Precio_Fuente"] == "" and m["Monto"] == -140000


def test_la_base_guarda_la_fuente_del_precio():
    from src.data.postgres import fila_a_parametros
    m = _procesar(inversion("Crypto", simbolo="BTC", cantidad=0.01), PRECIO)
    p = fila_a_parametros([m[c] for c in COLUMNAS_FILA])
    assert p["precio_fuente"] == "CriptoYa, 00:03" and p["precio_cotizado_en"] == PRECIO.cotizado_en
    sin = fila_a_parametros(["2026-12-14 00:05:00", "2026-12-14", "Super", "Supermercado", -15000, "2026-12"])
    assert sin["precio_fuente"] is None and sin["precio_cotizado_en"] is None


# ---------- Reglas de edición ----------
GASTO = dict(id=1, descripcion="Asado", categoria="Supermercado", monto=Decimal("-15000"), tipo_activo=None,
             simbolo=None, cantidad=None, cotizacion=None, texto_original="birra 15000",
             fecha_movimiento=date(2026, 12, 20), precio_fuente=None, precio_cotizado_en=None)
BTC = dict(GASTO, descripcion="Compra BTC", categoria="Ahorro e Inversion", monto=Decimal("-950000"),
           tipo_activo="Crypto", simbolo="BTC", cantidad=Decimal("0.01"), cotizacion=Decimal("95000000"),
           texto_original="compré 0.01 BTC", precio_fuente="CriptoYa, 14:03",
           precio_cotizado_en=datetime(2026, 12, 20, tzinfo=timezone.utc))
CATS = {"Supermercado", "Salidas", "Ingresos", "Varios"}
HOY = date(2026, 12, 27)


def calc(actual, **pedido):
    return edicion.calcular(actual, pedido, CATS, HOY, concepto_de=edicion.concepto_del_texto)


def test_cambiar_la_categoria_bloquea_la_palabra():
    cambios, bloqueo = calc(GASTO, categoria="Salidas")
    assert cambios == {"categoria": "Salidas"}
    assert bloqueo == {"concepto": "birra", "categoria": "Salidas", "tipo": "Gasto", "descripcion": "Asado"}


def test_pasar_de_gasto_a_ingreso_tambien_bloquea():
    cambios, bloqueo = calc(GASTO, monto=15000, categoria="Ingresos")
    assert cambios["monto"] == 15000 and bloqueo["tipo"] == "Ingreso"


def test_cambiar_solo_el_monto_o_la_descripcion_no_bloquea():
    assert calc(GASTO, monto=-16000)[1] is None
    assert calc(GASTO, descripcion="Asado del domingo") == ({"descripcion": "Asado del domingo"}, None)
    assert calc(GASTO, descripcion="Asado", monto=-15000) == ({}, None)                 # nada cambió


def test_texto_largo_no_tiene_palabra_para_bloquear():
    _, bloqueo = calc(dict(GASTO, texto_original="pagué la cena con mis amigos 15000 y 3000 de propina"),
                      categoria="Salidas")
    assert bloqueo is None


def test_editar_el_monto_de_un_activo_recalcula_la_cotizacion_y_deja_de_ser_calculado():
    cambios, bloqueo = calc(BTC, monto=-1_000_000)
    assert cambios["cotizacion"] == pytest.approx(100_000_000) and bloqueo is None
    assert cambios["precio_fuente"] is None and cambios["precio_cotizado_en"] is None
    cambios, _ = calc(BTC, cantidad=0.02)
    assert cambios == {"cantidad": 0.02, "cotizacion": pytest.approx(47_500_000)}


def test_el_tipo_y_la_categoria_tienen_que_coincidir():
    with pytest.raises(EdicionInvalida, match="Un ingreso va en una categoría de ingresos"):
        calc(GASTO, monto=2000)                                       # café de Gasto a Ingreso, en "Supermercado"
    with pytest.raises(EdicionInvalida, match="Un gasto no puede ir en «Ingresos»"):
        calc(GASTO, categoria="Ingresos")
    sueldo = dict(GASTO, descripcion="Sueldo", categoria="Ingresos", monto=Decimal("400000"))
    with pytest.raises(EdicionInvalida, match="Un ingreso"):
        calc(sueldo, categoria="Salidas")
    assert calc(sueldo, monto=450000)[0]["monto"] == 450000
    mal = dict(GASTO, categoria="Compras", monto=Decimal("2000"))  # uno que ya quedó mal: se puede corregir
    assert calc(mal, categoria="Ingresos")[0] == {"categoria": "Ingresos"}
    assert calc(mal, descripcion="Café")[0] == {"descripcion": "Café"}   # sin tocar tipo ni categoría, no se frena


def test_categorias_para_cada_tipo():
    assert edicion.categorias_para("Ingreso", CATS) == ["Ingresos"]
    assert edicion.categorias_para("Gasto", CATS | {"Ahorro e Inversion"}) == ["Salidas", "Supermercado", "Varios"]


@pytest.mark.parametrize("actual, pedido, error", [
    (GASTO, {"monto": 0}, "distinto de 0"),
    (GASTO, {"monto": "mucho"}, "número"),
    (GASTO, {"categoria": "Inventada"}, "Categoría desconocida"),
    (GASTO, {"descripcion": "  "}, "entre 1 y 120"),
    (GASTO, {"fecha_movimiento": "2027-02-01"}, "futura"),
    (GASTO, {"fecha_movimiento": "1999-12-31"}, "futura ni anterior"),
    (GASTO, {"fecha_movimiento": "31/12/2026"}, "Fecha inválida"),
    (GASTO, {"cantidad": 2}, "Solo los activos"),
    (GASTO, {"simbolo": "AAPL"}, "Solo los CEDEARs"),
    (GASTO, {"texto_original": "x"}, "No se puede editar"),
    (BTC, {"monto": 950000}, "no se puede pasar a venta"),
    (BTC, {"categoria": "Salidas"}, "siempre va"),
    (BTC, {"simbolo": "no vale!"}, "Símbolo inválido"),
    (BTC, {"cantidad": 0}, "mayor que 0"),
])
def test_ediciones_que_no_se_pueden(actual, pedido, error):
    with pytest.raises(EdicionInvalida, match=error):
        edicion.calcular(actual, pedido, CATS, HOY)


# ---------- Endpoints, con base y procesador falsos ----------
FILA = ["2026-12-27 10:00:00", "2026-12-27", "Supermercado", "Supermercado", -15000.0, "2026-12", "", "", "", "",
        "2026-12-27 10:00:00", "súper 15 lucas", "", ""]


class Config:
    PRIORITY_KEYWORDS = {"super": "Supermercado"}
    STANDARD_KEYWORDS = {"birra": "Salidas"}


class Procesador:
    """Responde como el procesador real: filas en el orden de COLUMNAS_FILA y metas."""
    config = Config()

    def __init__(self, error=None, filas=None):
        self.error, self.filas, self.textos = error, filas or [FILA], []
        self.metas_pendientes = []

    def _now(self):
        return TZ.localize(datetime(2026, 12, 27, 10, 0))

    def process_batch(self, filas, diccionario=None):
        self.textos.append([f[0] for f in filas])
        if self.error:
            raise self.error
        return [list(f) for f in self.filas], []


class RepoCarga(Repo):
    soporta_pendientes = True

    def __init__(self):
        super().__init__()
        self.envios, self.pendientes, self.guardados, self.metas, self.bloqueos = {}, {}, [], [], []
        self.limite = None

    def estado_envio(self, clave):
        return self.envios.get(clave)

    def guardar_carga(self, cliente, filas, meta, clave, texto, cargado_en, origen="api"):
        assert self.usuario == cliente.id and origen == "api"
        if clave in self.envios:
            raise CargaRepetida()
        ids = list(range(100 + len(self.guardados), 100 + len(self.guardados) + len(filas)))
        self.guardados += filas
        self.envios[clave] = {"id": 1, "estado": "procesada", "movimientos": len(filas), "ultimo_error": None}
        return ids

    def crear_pendiente(self, cliente, texto, cargado_en, clave, origen="app", primer_intento_en_min=0,
                        max_abiertas=None):
        if self.limite:
            raise LimitePendientes("lleno")
        self.envios[clave] = {"id": 7, "estado": "pendiente", "movimientos": None, "ultimo_error": None}
        self.pendientes[7] = CargaPendiente(id=7, usuario_id=cliente.id, texto=texto, cargado_en=cargado_en,
                                            origen=origen)
        return 7

    def pendientes_del_usuario(self, cliente):
        return [p for p in self.pendientes.values() if p.usuario_id == self.usuario]

    def reintentar_fallida(self, cliente, ident):
        p = self.pendientes.get(ident)
        if p and p.usuario_id == self.usuario and p.estado == "fallida":
            self.pendientes[ident] = replace(p, estado="pendiente")
            return True
        return False

    def descartar_pendiente(self, cliente, ident):
        p = self.pendientes.get(ident)
        if p and p.usuario_id == self.usuario and p.estado in ("pendiente", "fallida"):
            self.pendientes[ident] = replace(p, estado="descartada")
            return True
        return False

    def editar_movimiento(self, ident, operar):
        m = next((x for x in self._mios() if x["id"] == ident), None)
        if m is None:
            return None
        cambios, bloqueo = operar({k: v for k, v in m.items() if k != "usuario_id"})
        m.update(cambios)
        if bloqueo:
            self.bloqueos.append(bloqueo)
        return {k: v for k, v in m.items() if k != "usuario_id"}

    def borrar_movimiento(self, ident):
        antes = len(self.movs)
        self.movs[:] = [m for m in self.movs if not (m["id"] == ident and m["usuario_id"] == self.usuario)]
        return len(self.movs) < antes

    def guardar_meta_api(self, meta):
        self.metas.append((self.usuario, meta))
        return dict(nombre=meta.nombre, monto_objetivo=meta.monto, fecha_objetivo=meta.fecha or None, creada_en=None)

    def como_usuario(self, ident):
        vista = super().como_usuario(ident)
        vista.__dict__ = self.__dict__.copy()     # mismas listas: lo que guarda la vista lo ve el test
        vista.usuario = ident
        return vista


def armar(procesador=None, repo=None):
    repo = repo or RepoCarga()
    app = crear_app(repo=repo, verificador=verificador(), procesador=lambda: procesador or Procesador())
    return TestClient(app), repo


def cargar(cliente, texto="súper 15 lucas", clave=None, sub="uid-a"):
    return cliente.post("/cargas", json={"texto": texto, "clave_envio": clave or str(uuid4())},
                        headers=con(token(sub=sub)))


def test_cargar_guarda_y_confirma():
    cliente, repo = armar()
    r = cargar(cliente)
    assert r.status_code == 201
    j = r.json()
    assert j["estado"] == "guardada" and j["movimientos"][0]["id"] == 100 and j["movimientos"][0]["monto"] == -15000
    assert j["confirmacion"] == ["Supermercado · Supermercado · −\u2060$\u00a015.000"]
    assert len(repo.guardados) == 1


def test_la_misma_clave_dos_veces_no_guarda_dos_veces():
    cliente, repo = armar()
    clave = str(uuid4())
    assert cargar(cliente, clave=clave).status_code == 201
    r = cargar(cliente, clave=clave)
    assert r.status_code == 200 and r.json()["estado"] == "repetida" and len(repo.guardados) == 1


def test_carrera_con_la_misma_clave_tambien_es_repetida():
    cliente, repo = armar()
    clave = str(uuid4())
    original = repo.estado_envio
    repo.estado_envio = lambda c: None if not repo.guardados else original(c)   # el chequeo previo no lo vio
    repo.envios[clave] = {"id": 1, "estado": "procesada", "movimientos": 1, "ultimo_error": None}
    r = cargar(cliente, clave=clave)
    assert r.status_code == 200 and r.json()["estado"] == "repetida" and repo.guardados == []


def test_sin_ia_queda_pendiente_y_se_puede_descartar():
    cliente, repo = armar(Procesador(error=ServicioNoDisponible("sin IA")))
    r = cargar(cliente)
    assert r.status_code == 202 and r.json()["pendiente_id"] == 7
    lista = cliente.get("/cargas/pendientes", headers=con(token())).json()
    assert [(p["id"], p["estado"], p["texto"]) for p in lista] == [(7, "pendiente", "súper 15 lucas")]
    assert cliente.get("/cargas/pendientes", headers=con(token(sub="uid-b"))).json() == []   # de otro: no la ve
    assert cliente.delete("/cargas/7", headers=con(token(sub="uid-b"))).status_code == 404
    assert cliente.delete("/cargas/7", headers=con(token())).status_code == 204
    assert cliente.delete("/cargas/7", headers=con(token())).status_code == 404               # ya descartada


def test_reintentar_solo_las_fallidas():
    cliente, repo = armar()
    repo.pendientes[9] = CargaPendiente(id=9, usuario_id=1, texto="x", cargado_en=datetime.now(timezone.utc),
                                        estado="fallida")
    assert cliente.post("/cargas/9/reintentar", headers=con(token())).status_code == 204
    assert repo.pendientes[9].estado == "pendiente"
    assert cliente.post("/cargas/9/reintentar", headers=con(token())).status_code == 404


@pytest.mark.parametrize("error, codigo", [
    (ContenidoInvalido("Falta el monto en uno de los movimientos"), 422),
])
def test_falta_el_monto_es_422_y_no_guarda(error, codigo):
    cliente, repo = armar(Procesador(error=error))
    r = cargar(cliente, texto="súper")
    assert r.status_code == codigo and "Falta el monto" in r.json()["detail"] and repo.guardados == []


def test_limite_de_pendientes_es_429():
    repo = RepoCarga()
    repo.limite = True
    cliente, _ = armar(Procesador(error=ServicioNoDisponible("sin IA")), repo)
    assert cargar(cliente).status_code == 429


def test_pedido_de_carga_invalido():
    cliente, _ = armar()
    h = con(token())
    assert cliente.post("/cargas", json={"texto": "", "clave_envio": str(uuid4())}, headers=h).status_code == 422
    assert cliente.post("/cargas", json={"texto": "x", "clave_envio": "no-uuid"}, headers=h).status_code == 422
    assert cliente.post("/cargas", json={"texto": "x" * 5001, "clave_envio": str(uuid4())}, headers=h).status_code == 422
    assert cliente.post("/cargas", json={"texto": "x", "clave_envio": str(uuid4())}).status_code == 401


def test_editar_y_borrar_solo_lo_propio():
    cliente, repo = armar()
    h = con(token())
    r = cliente.patch("/movimientos/10", json={"categoria": "Salidas"}, headers=h)
    assert r.status_code == 200 and r.json()["categoria"] == "Salidas"
    assert repo.bloqueos and repo.bloqueos[0]["categoria"] == "Salidas"            # "súper 15 lucas" -> súper
    assert cliente.patch("/movimientos/12", json={"descripcion": "x"}, headers=h).status_code == 404   # de B
    assert cliente.patch("/movimientos/10", json={"categoria": "Inventada"}, headers=h).status_code == 422
    r = cliente.patch("/movimientos/10", json={"monto": 2000}, headers=h)            # a ingreso, en "Salidas"
    assert r.status_code == 422 and "Un ingreso va en una categoría de ingresos" in r.json()["detail"]
    assert cliente.patch("/movimientos/10", json={"monto": 2000, "categoria": "Ingresos"}, headers=h).status_code == 200
    assert cliente.patch("/movimientos/10", json={}, headers=h).status_code == 422
    assert cliente.delete("/movimientos/12", headers=h).status_code == 404
    assert cliente.delete("/movimientos/10", headers=h).status_code == 204
    assert cliente.get("/movimientos/10", headers=h).status_code == 404


def test_cambiar_la_meta():
    cliente, repo = armar()
    r = cliente.put("/metas/actual", json={"nombre": "Auto", "monto_objetivo": 8000000, "fecha_objetivo": "2027-12-01"},
                    headers=con(token()))
    assert r.status_code == 200 and r.json()["nombre"] == "Auto" and repo.metas[0][0] == 1
    assert cliente.put("/metas/actual", json={"nombre": "", "monto_objetivo": 1}, headers=con(token())).status_code == 422
    assert cliente.put("/metas/actual", json={"nombre": "x", "monto_objetivo": 0}, headers=con(token())).status_code == 422


def test_cada_pedido_sale_una_sola_vez_en_la_terminal():
    import logging.config

    from uvicorn.config import LOGGING_CONFIG
    logging.config.dictConfig(LOGGING_CONFIG)
    import streamlit.logger as sl
    sl._loggers.pop("uvicorn.access", None)         # como si Streamlit se importara recién ahora
    sl.get_logger("uvicorn.access")
    assert len(logging.getLogger("uvicorn.access").handlers) == 2
    crear_app(repo=RepoCarga())
    assert len(logging.getLogger("uvicorn.access").handlers) == 1
    import streamlit as st_mod
    st_mod._update_logger()                         # Streamlit lee su configuración: no lo vuelve a poner
    assert len(logging.getLogger("uvicorn.access").handlers) == 1
    error = logging.getLogger("uvicorn.error")
    assert error.propagate and not hasattr(error, "streamlit_console_handler")   # "Started server" sigue saliendo
