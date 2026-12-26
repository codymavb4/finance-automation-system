"""API (FastAPI), primera parte: token de Firebase, usuario y lectura. Sin red ni base."""
import time
from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from src.api.auth import TokenInvalido, VerificadorFirebase
from src.api.main import crear_app
from src.data.base import Cliente, UsuarioNoHabilitado

PROYECTO = "proyecto-de-prueba"


def _par():
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "prueba")])
    ahora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(clave.public_key())
            .serial_number(1).not_valid_before(ahora - timedelta(days=1)).not_valid_after(ahora + timedelta(days=1))
            .sign(clave, hashes.SHA256()))
    return clave, cert.public_bytes(serialization.Encoding.PEM).decode()


CLAVE, PEM = _par()
OTRA_CLAVE, _ = _par()


def token(clave=CLAVE, kid="k1", **cambios):
    ahora = int(time.time())
    datos = {"iss": f"https://securetoken.google.com/{PROYECTO}", "aud": PROYECTO, "sub": "uid-a",
             "iat": ahora - 10, "auth_time": ahora - 10, "exp": ahora + 3600,
             "email": "A@Prueba.invalid", "email_verified": True}
    datos.update(cambios)
    datos = {k: v for k, v in datos.items() if v is not None}
    return jwt.encode(datos, clave, algorithm="RS256", headers={"kid": kid})


class Claves:
    def __init__(self):
        self.pedidos = 0

    def __call__(self):
        self.pedidos += 1
        return {"k1": PEM}, 3600.0


def verificador():
    return VerificadorFirebase(PROYECTO, obtener_claves=Claves())


# ---------- Token ----------
def test_un_token_valido_da_uid_y_email():
    ident = verificador().verificar(token())
    assert (ident.uid, ident.email) == ("uid-a", "a@prueba.invalid")


@pytest.mark.parametrize("crudo, motivo", [
    (None, "falta el token"),
    ("no-es-un-token", "token mal formado"),
    (token(exp=int(time.time()) - 3600), "token vencido"),
    (token(aud="otro-proyecto"), "token de otro proyecto"),
    (token(iss="https://securetoken.google.com/otro"), "token de otro emisor"),
    (token(email_verified=False), "email sin verificar"),
    (token(email_verified=None), "email sin verificar"),
    (token(sub=""), "token sin usuario"),
    (token(clave=OTRA_CLAVE), "token inválido"),                       # firma que no coincide
    (token(kid="desconocida"), "firmado con una clave desconocida"),
    (token(iat=int(time.time()) + 3600), "token inválido"),            # emitido en el futuro
])
def test_tokens_que_no_sirven(crudo, motivo):
    with pytest.raises(TokenInvalido) as e:
        verificador().verificar(crudo)
    assert e.value.motivo == motivo


def test_no_acepta_tokens_sin_firma_rs256():
    falso = jwt.encode({"sub": "uid-a", "aud": PROYECTO}, "un-secreto-de-prueba-de-32-bytes-o-mas", algorithm="HS256", headers={"kid": "k1"})  # noqa
    with pytest.raises(TokenInvalido, match="mal firmado"):
        verificador().verificar(falso)


def test_las_claves_de_google_se_guardan_en_memoria():
    claves = Claves()
    v = VerificadorFirebase(PROYECTO, obtener_claves=claves)
    for _ in range(3):
        v.verificar(token())
    assert claves.pedidos == 1


def test_si_google_no_responde_sirven_las_claves_que_ya_habia():
    reloj = [0.0]
    pedidos = []

    def obtener():
        pedidos.append(1)
        if len(pedidos) > 1:
            raise ConnectionError("sin red")
        return {"k1": PEM}, 10.0
    v = VerificadorFirebase(PROYECTO, obtener_claves=obtener, reloj=lambda: reloj[0] + time.time())
    v.verificar(token())
    reloj[0] = 100.0                                   # vencieron
    v.verificar(token())
    assert len(pedidos) == 2


def test_sin_proyecto_no_arranca():
    with pytest.raises(ValueError, match="FIREBASE_PROJECT_ID"):
        VerificadorFirebase("")


# ---------- Endpoints, con una base falsa ----------
MOV = dict(cargado_en=datetime(2026, 12, 20, 15, tzinfo=timezone.utc), fecha_movimiento=date(2026, 12, 20),
           descripcion="Supermercado", categoria="Supermercado", tipo_activo=None, simbolo=None, cantidad=None,
           cotizacion=None, texto_original="súper 15 lucas", origen="app", precio_fuente=None,
           precio_cotizado_en=None, editado_en=None)


class Repo:
    """Dos usuarios: uid-a (id 1) y uid-b (id 2). La vista por usuario solo ve lo suyo, como la RLS."""

    def __init__(self):
        from decimal import Decimal
        self.usuarios = {1: Cliente("a@prueba.invalid", "A", id=1), 2: Cliente("b@prueba.invalid", "B", id=2)}
        self.uids = {"uid-a": 1, "uid-b": 2}
        self.movs = [dict(MOV, id=10, usuario_id=1, monto=Decimal("-15000")),
                     dict(MOV, id=11, usuario_id=1, monto=Decimal("400000"), categoria="Ingresos",
                          fecha_movimiento=date(2026, 12, 21)),
                     dict(MOV, id=12, usuario_id=2, monto=Decimal("-99"))]
        self.usuario = None

    def usuario_de_firebase(self, uid, email):
        if uid not in self.uids:
            raise UsuarioNoHabilitado("no está dado de alta")
        return self.usuarios[self.uids[uid]]

    def como_usuario(self, ident):
        vista = type(self).__new__(type(self))
        vista.__dict__ = dict(self.__dict__, usuario=ident)
        return vista

    def esta_viva(self):
        return True

    def _mios(self):
        assert self.usuario is not None, "se leyó sin como_usuario"
        return [m for m in self.movs if m["usuario_id"] == self.usuario]

    def yo(self):
        c = self.usuarios[self.usuario]
        return dict(id=c.id, nombre=c.nombre, email=c.email, estado=c.estado, fecha_alta=None)

    def movimientos_api(self, desde=None, hasta=None, categoria=None, tipo=None, limite=50, despues_de=None):
        filas = sorted(self._mios(), key=lambda m: (m["fecha_movimiento"], m["id"]), reverse=True)
        if categoria:
            filas = [m for m in filas if m["categoria"] == categoria]
        if tipo == "gasto":
            filas = [m for m in filas if m["monto"] < 0]
        if despues_de:
            filas = [m for m in filas if (m["fecha_movimiento"], m["id"]) < despues_de]
        return [{k: v for k, v in m.items() if k != "usuario_id"} for m in filas[:limite]]

    def movimiento_api(self, ident):
        return next(({k: v for k, v in m.items() if k != "usuario_id"} for m in self._mios() if m["id"] == ident), None)

    def meta_api(self):
        return dict(nombre="Auto", monto_objetivo=8000000, fecha_objetivo=date(2027, 12, 1), creada_en=None) \
            if self.usuario == 1 else None

    def leer_movimientos(self, cliente):
        assert cliente.id == self.usuario
        return [{"Fecha_Movimiento": "2026-12-14", "Tipo_Activo": "CEDEAR", "Simbolo": "AAPL", "Monto": "-140000",
                 "Cantidad_Activo": "5"}] if self.usuario == 1 else []


class Dolar:
    def get_rate(self, *_):
        return 1000.0

    def get_update_time(self, *_):
        return None


class Precios:
    def precios(self, claves):
        from src.services.precios import Cotizacion, ResultadoPrecios
        r = ResultadoPrecios()
        for clase, simbolo in claves:
            r.cotizaciones[(clase, simbolo)] = Cotizacion(clase, simbolo, 30000.0, "data912", "compra",
                                                          datetime(2026, 12, 26, 15, tzinfo=timezone.utc))
        return r


@pytest.fixture
def cliente():
    app = crear_app(repo=Repo(), verificador=verificador(), servicio_precios=Precios, servicio_dolar=Dolar)
    return TestClient(app)


def con(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_salud_sin_token(cliente):
    from src.api.main import VERSION
    assert cliente.get("/salud").json() == {"estado": "ok", "version": VERSION}


@pytest.mark.parametrize("ruta", ["/yo", "/movimientos", "/movimientos/10", "/metas/actual", "/patrimonio"])
def test_todo_lo_demas_pide_token(cliente, ruta):
    r = cliente.get(ruta)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    r = cliente.get(ruta, headers=con(token(exp=int(time.time()) - 3600)))
    assert r.status_code == 401 and r.json()["detail"] == "Token inválido: token vencido"


def test_cuenta_no_dada_de_alta_es_403(cliente):
    r = cliente.get("/yo", headers=con(token(sub="uid-x")))
    assert r.status_code == 403 and "no está dado de alta" in r.json()["detail"]


def test_yo(cliente):
    assert cliente.get("/yo", headers=con(token())).json()["nombre"] == "A"


def test_movimientos_solo_los_propios_con_lo_ultimo_primero(cliente):
    r = cliente.get("/movimientos", headers=con(token())).json()
    assert [m["id"] for m in r["movimientos"]] == [11, 10] and r["siguiente"] is None
    assert r["movimientos"][1]["monto"] == -15000.0 and r["movimientos"][1]["texto_original"] == "súper 15 lucas"
    otro = cliente.get("/movimientos", headers=con(token(sub="uid-b"))).json()
    assert [m["id"] for m in otro["movimientos"]] == [12]


def test_movimientos_paginados_y_filtrados(cliente):
    h = con(token())
    p1 = cliente.get("/movimientos?limite=1", headers=h).json()
    assert [m["id"] for m in p1["movimientos"]] == [11] and p1["siguiente"] == "2026-12-21.11"
    p2 = cliente.get(f"/movimientos?limite=1&despues_de={p1['siguiente']}", headers=h).json()
    assert [m["id"] for m in p2["movimientos"]] == [10] and p2["siguiente"] is None
    assert [m["id"] for m in cliente.get("/movimientos?tipo=gasto", headers=h).json()["movimientos"]] == [10]
    assert cliente.get("/movimientos?tipo=otro", headers=h).status_code == 422
    assert cliente.get("/movimientos?limite=500", headers=h).status_code == 422
    assert cliente.get("/movimientos?despues_de=basura", headers=h).status_code == 422


def test_el_movimiento_de_otro_usuario_no_existe(cliente):
    assert cliente.get("/movimientos/10", headers=con(token())).status_code == 200
    assert cliente.get("/movimientos/12", headers=con(token())).status_code == 404   # es de B
    assert cliente.get("/movimientos/10", headers=con(token(sub="uid-b"))).status_code == 404


def test_meta_actual(cliente):
    assert cliente.get("/metas/actual", headers=con(token())).json()["monto_objetivo"] == 8000000
    r = cliente.get("/metas/actual", headers=con(token(sub="uid-b")))
    assert r.status_code == 200 and r.json() is None


def test_patrimonio_a_precio_real(cliente):
    r = cliente.get("/patrimonio", headers=con(token())).json()
    t, = r["tenencias"]
    assert (t["nombre"], t["cantidad"], t["costo"], t["valor"], t["al_costo"]) == ("CEDEAR AAPL", 5, 140000, 150000, False)
    assert t["fuente"].startswith("data912") and r["valor_total"] == 150000
    assert cliente.get("/patrimonio", headers=con(token(sub="uid-b"))).json()["tenencias"] == []


def test_un_error_inesperado_no_muestra_detalles(cliente):
    class Roto(Repo):
        def movimientos_api(self, **_):
            raise RuntimeError("datos privados")
    app = crear_app(repo=Roto(), verificador=verificador())
    r = TestClient(app, raise_server_exceptions=False).get("/movimientos", headers=con(token()))
    assert r.status_code == 500 and r.json() == {"detail": "Error interno"} and "privados" not in r.text


def test_salud_sin_base():
    class SinBase(Repo):
        def esta_viva(self):
            raise ConnectionError("x")
    assert TestClient(crear_app(repo=SinBase())).get("/salud").json()["estado"] == "sin_base"
