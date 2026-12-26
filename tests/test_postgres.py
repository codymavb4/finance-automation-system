"""
Tests de la versión Postgres de la capa de datos (Fase 3, Paso 2b).

- Conversión hoja <-> tabla: siempre corren (sin red).
- Contra Supabase: solo con ECONO_TEST_DB=1 y DATABASE_URL. Todo corre en una
  transacción que se deshace al final: no queda nada guardado.

    $env:ECONO_TEST_DB = "1"; & $py -m pytest tests/test_postgres.py -q
"""
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
import pytz

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.data.base import Cliente, Meta, PendienteYaTomada  # noqa: E402
from src.data.postgres import (  # noqa: E402
    RepositorioPostgres, _numero, fila_a_parametros, registro_a_movimiento,
)

TZ = pytz.timezone("America/Argentina/Buenos_Aires")

# Fila tal como la arma processor._build_row
FILA_GASTO = ["2026-12-05 14:30:00", "2026-12-05", "Supermercado Coto", "Supermercado", -15000.0,
              "2026-12", "", "", "", ""]
FILA_DOLARES = ["2026-12-06 10:00:00", "2026-12-06", "Compra Usd", "Ahorro e Inversion", -150000.0,
                "2026-12", "Dolar Blue", 100.0, 1500.0, ""]


# ---------- Conversión (offline) ----------
@pytest.mark.parametrize("texto,esperado", [
    ("-15000", -15000.0), ("1500,5", 1500.5), ("1.234,56", 1234.56), ("$ 200", 200.0),
    (42, 42.0), ("", None), (None, None),
])
def test_numero_de_celda(texto, esperado):
    assert _numero(texto) == esperado


def test_fila_de_gasto_a_columnas():
    p = fila_a_parametros(FILA_GASTO)
    assert p["cargado_en"] == TZ.localize(datetime(2026, 12, 5, 14, 30))
    assert p["fecha_movimiento"] == date(2026, 12, 5)
    assert p["monto"] == -15000.0
    assert p["tipo_activo"] is None and p["cantidad"] is None and p["cotizacion"] is None


def test_fila_de_dolares_a_columnas():
    p = fila_a_parametros(FILA_DOLARES)
    assert (p["tipo_activo"], p["cantidad"], p["cotizacion"]) == ("Dolar Blue", 100.0, 1500.0)


def test_fila_corta_o_fecha_invalida():
    assert fila_a_parametros(FILA_GASTO[:6])["tipo_activo"] is None  # filas viejas sin columnas de activo
    with pytest.raises(ValueError, match="no reconocida"):
        fila_a_parametros(["ayer"] + FILA_GASTO[1:])


def test_registro_vuelve_con_el_formato_de_la_hoja():
    r = {"cargado_en": TZ.localize(datetime(2026, 12, 6, 10, 0)).astimezone(pytz.utc),
         "fecha_movimiento": date(2026, 12, 6), "descripcion": "Compra Usd", "categoria": "Ahorro",
         "monto": Decimal("-150000.00"), "tipo_activo": "Dolar Blue",
         "cantidad": Decimal("100.00000000"), "cotizacion": Decimal("1500.5000")}
    assert registro_a_movimiento(r) == {
        "Fecha_Registro": "2026-12-06 10:00:00", "Fecha_Movimiento": "2026-12-06",
        "Descripción": "Compra Usd", "Categoría": "Ahorro", "Monto": "-150000", "Mes_Año": "2026-12",
        "Tipo_Activo": "Dolar Blue", "Cantidad_Activo": "100", "Cotizacion_Compra": "1500.5", "Simbolo": "",
    }


def test_cliente_sin_id_da_error_claro():
    repo = RepositorioPostgres(dsn="postgresql://x@localhost/x")
    with pytest.raises(ValueError, match="no tiene id"):
        repo.leer_movimientos(Cliente(email="a@x.com"))


def test_meta_sin_monto_no_se_guarda():
    repo = RepositorioPostgres(dsn="postgresql://x@localhost/x")
    with pytest.raises(ValueError, match="monto"):
        repo.guardar_meta(Cliente(email="a@x.com", id=1), Meta("Nada", 0))


# ---------- Contra Supabase (opcional, se deshace) ----------
db = pytest.mark.skipif(
    os.getenv("ECONO_TEST_DB") != "1",
    reason="Prueba contra Supabase: activar con ECONO_TEST_DB=1",
)


@pytest.fixture
def repo():
    import psycopg
    from dotenv import load_dotenv
    load_dotenv()
    conn = psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=20)
    try:
        with conn.transaction(force_rollback=True):
            # ECONO_TEST_MIGRACION=db/migraciones/N.sql: la aplica dentro de esta transacción (se deshace),
            # para probar el código antes de aplicarla de verdad en Supabase
            migracion = os.getenv("ECONO_TEST_MIGRACION")
            if migracion:
                sql = open(migracion, encoding="utf-8").read()
                conn.execute(sql.split("begin;", 1)[1].rsplit("commit;", 1)[0])
            yield RepositorioPostgres(conexion=conn)
    finally:
        conn.close()


@db
def test_clientes_en_la_base(repo):
    repo.agregar_cliente("Prueba-A@Test.com ", "A", "HOJA_A")
    repo.agregar_cliente("prueba-b@test.com", "B", estado="pausado")
    a = repo.buscar_cliente_activo("PRUEBA-A@test.com")
    assert (a.email, a.nombre, a.sheet_id, a.estado) == ("prueba-a@test.com", "A", "HOJA_A", "activo")
    assert a.id is not None
    assert repo.buscar_cliente_activo("prueba-b@test.com") is None  # pausado
    assert [c.email for c in repo.clientes_activos() if c.email.startswith("prueba-")] == ["prueba-a@test.com"]
    with pytest.raises(ValueError, match="ya está"):
        repo.agregar_cliente("prueba-a@test.com", "Otra vez")


@db
def test_movimientos_ida_y_vuelta(repo):
    repo.agregar_cliente("prueba-a@test.com", "A")
    repo.agregar_cliente("prueba-b@test.com", "B")
    a = repo.buscar_cliente_activo("prueba-a@test.com")
    b = repo.buscar_cliente_activo("prueba-b@test.com")
    repo.guardar_movimientos(a, [FILA_DOLARES, FILA_GASTO])
    repo.guardar_movimientos(b, [FILA_GASTO + ["2026-12-05 09:15:00", "súper 15 lucas"]])
    with repo._tx() as cur:
        cur.execute("select cargado_en, texto_original from movimientos where usuario_id = %s", (b.id,))
        r = cur.fetchone()
    assert r["texto_original"] == "súper 15 lucas"
    assert r["cargado_en"].astimezone(TZ).strftime("%Y-%m-%d %H:%M") == "2026-12-05 09:15"
    movs = repo.leer_movimientos(a)
    assert [m["Descripción"] for m in movs] == ["Supermercado Coto", "Compra Usd"]  # por fecha
    assert movs[0]["Monto"] == "-15000" and movs[0]["Tipo_Activo"] == ""
    assert movs[0]["Fecha_Registro"] == "2026-12-05 14:30:00"
    assert (movs[1]["Tipo_Activo"], movs[1]["Cantidad_Activo"], movs[1]["Cotizacion_Compra"]) == \
        ("Dolar Blue", "100", "1500")
    assert len(repo.leer_movimientos(b)) == 1


@db
def test_movimientos_con_error_no_guardan_nada(repo):
    repo.agregar_cliente("prueba-a@test.com", "A")
    a = repo.buscar_cliente_activo("prueba-a@test.com")
    with pytest.raises(ValueError):
        repo.guardar_movimientos(a, [FILA_GASTO, ["ayer"] + FILA_GASTO[1:]])
    assert repo.leer_movimientos(a) == []


@db
def test_meta_nueva_reemplaza_y_deja_historial(repo):
    repo.agregar_cliente("prueba-a@test.com", "A")
    a = repo.buscar_cliente_activo("prueba-a@test.com")
    assert repo.leer_meta(a) is None
    repo.guardar_meta(a, Meta("Viaje", 5000, "2026-12-25"))
    repo.guardar_meta(a, Meta("Auto", 8000000.5))
    assert repo.leer_meta(a) == Meta("Auto", 8000000.5, "")
    with repo._tx() as cur:
        cur.execute("select count(*) as n from metas where usuario_id = %s", (a.id,))
        assert cur.fetchone()["n"] == 2


@db
def test_cedear_con_simbolo_y_venta_en_la_base(repo):
    """Paso 2c: la base guarda el símbolo y la cantidad negativa de una venta, y los devuelve."""
    repo.agregar_cliente("prueba-a@test.com", "A")
    a = repo.buscar_cliente_activo("prueba-a@test.com")
    compra = ["2026-12-10 10:00:00", "2026-12-10", "Cedears Apple", "Ahorro e Inversion", -150000.0,
              "2026-12", "CEDEAR", 10.0, 15000.0, "AAPL"]
    venta = ["2026-12-11 10:00:00", "2026-12-11", "Venta Cedears", "Ahorro e Inversion", 90000.0,
             "2026-12", "CEDEAR", -5.0, 18000.0, "AAPL"]
    repo.guardar_movimientos(a, [compra, venta])
    movs = repo.leer_movimientos(a)
    assert [(m["Simbolo"], m["Cantidad_Activo"], m["Monto"]) for m in movs] == \
        [("AAPL", "10", "-150000"), ("AAPL", "-5", "90000")]


@db
def test_la_base_rechaza_simbolo_sin_activo(repo):
    import psycopg
    repo.agregar_cliente("prueba-a@test.com", "A")
    a = repo.buscar_cliente_activo("prueba-a@test.com")
    with pytest.raises(psycopg.errors.CheckViolation):
        with repo._tx() as cur:
            cur.execute("insert into movimientos (usuario_id, cargado_en, fecha_movimiento, descripcion, "
                        "categoria, monto, simbolo, origen) values (%s, now(), current_date, 'x', 'Varios', "
                        "-1, 'AAPL', 'bot')", (a.id,))


@db
def test_medicion_de_la_ia_y_resumen_por_modelo(repo):
    """Paso 4b: cada intento queda en llamadas_ia y el resumen separa últimas 24 h de los 7 días anteriores."""
    base = dict(proveedor="prueba", modelo="m-test", modo="app", tarea="movimientos")
    repo.registrar_llamada_ia({**base, "intento": 1, "duracion_ms": 4000, "ok": False, "json_valido": False,
                               "error": "503"})
    repo.registrar_llamada_ia({**base, "intento": 2, "duracion_ms": 2000, "ok": True, "json_valido": True})
    with repo._tx() as cur:  # una llamada de hace 3 días
        cur.execute("insert into llamadas_ia (proveedor, modelo, modo, tarea, duracion_ms, ok, creada_en) "
                    "values ('prueba', 'm-test', 'bot', 'metas', 1000, true, now() - interval '3 days')")
    resumen = {f["periodo"]: f for f in repo.resumen_llamadas_ia() if f["proveedor"] == "prueba"}
    hoy, antes = resumen["ultimas_24h"], resumen["previos_7d"]
    assert (hoy["llamadas"], hoy["errores"], hoy["json_invalido"], hoy["mediana_ms"]) == (2, 1, 1, 3000)
    assert (antes["llamadas"], antes["errores"]) == (1, 0)


@db
def test_medicion_guarda_conexion_y_respuesta_por_separado(repo):
    """Ajuste 4b: duración de la conexión y de la respuesta; vacías si no se midieron."""
    base = dict(proveedor="prueba", modelo="m-fases", modo="app", tarea="movimientos", intento=1, ok=True)
    repo.registrar_llamada_ia({**base, "duracion_ms": 4600, "conexion_ms": 1200, "respuesta_ms": 3400})
    repo.registrar_llamada_ia({**base, "duracion_ms": 12000, "ok": False, "error": "tiempo agotado"})  # sin fases
    with repo._tx() as cur:
        cur.execute("select duracion_ms, conexion_ms, respuesta_ms from llamadas_ia "
                    "where modelo = 'm-fases' order by duracion_ms")
        filas = [tuple(f.values()) if isinstance(f, dict) else tuple(f) for f in cur.fetchall()]
    assert filas == [(4600, 1200, 3400), (12000, None, None)]


@db
def test_ultimo_precio_conocido(repo):
    """Paso 7: una fila por símbolo, no se pisa con un precio más viejo y se filtra por antigüedad."""
    from datetime import datetime, timedelta, timezone
    from src.services.precios import Cotizacion
    hoy = datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)
    repo.guardar_precios([Cotizacion("CEDEAR", "ZZTEST", 29520, "data912", "compra", hoy),
                          Cotizacion("Crypto", "ZZBTC", 78618833.5, "CriptoYa", "compra", hoy - timedelta(days=4))])
    repo.guardar_precios([Cotizacion("CEDEAR", "ZZTEST", 1, "BYMA", "compra", hoy - timedelta(hours=1))])  # más viejo
    filas = repo.ultimos_precios([("CEDEAR", "ZZTEST"), ("Crypto", "ZZBTC")], hoy - timedelta(days=3))
    assert [(f["simbolo"], float(f["precio"]), f["fuente"]) for f in filas] == [("ZZTEST", 29520.0, "data912")]
    assert filas[0]["cotizado_en"] == hoy


@db
def test_diccionario_de_jerga(repo):
    """Paso 6: aprende por usuario, activa en 3 días, vence a los 60, compartida con 3 usuarios y acciones del admin."""
    from datetime import date
    from src.logic.jerga import Observacion
    ids = []
    for letra in "abcd":
        repo.agregar_cliente(f"prueba-{letra}@test.com", letra.upper())
        ids.append(repo.buscar_cliente_activo(f"prueba-{letra}@test.com").id)
    obs = Observacion("zzbirra", "Varios", "Gasto", "Birra")
    for uid in ids[:3]:
        repo.aprender_jerga(uid, [obs], "2026-12-01T10:00:00")
        assert repo.buscar_jerga(uid, ["zzbirra"]) == {}                     # candidata: no se usa
        repo.aprender_jerga(uid, [obs], "2026-12-01T22:00:00")              # mismo día: no cuenta
        repo.aprender_jerga(uid, [obs], "2026-12-02T10:00:00")
        assert repo.buscar_jerga(uid, ["zzbirra"]) == {}                     # dos días: todavía candidata
        repo.aprender_jerga(uid, [obs], "2026-12-03T10:00:00")
    entrada = repo.buscar_jerga(ids[0], ["zzbirra"])["zzbirra"]
    assert (entrada["usuario_id"], entrada["estado"], entrada["categoria"]) == (ids[0], "activa", "Varios")
    assert repo.buscar_jerga(ids[0], ["zzbirra"], hoy=date(2026, 12, 20))["zzbirra"]["usuario_id"] == ids[0]
    assert repo.buscar_jerga(ids[0], ["zzbirra"], hoy=date(2027, 3, 1)) == {}  # vencida (sin compartida todavía)
    assert repo.buscar_jerga(ids[3], ["zzbirra"]) == {}                      # otro usuario no la ve

    candidatas = [c for c in repo.jerga_para_compartir() if c["concepto"] == "zzbirra"]
    assert [(c["categoria"], c["usuarios"]) for c in candidatas] == [("Varios", 3)]
    assert repo.compartir_jerga("zzbirra", "Varios", "Gasto") is True
    assert repo.compartir_jerga("zzbirra", "Varios", "Gasto") is False      # ya existe
    assert repo.buscar_jerga(ids[3], ["zzbirra"])["zzbirra"]["usuario_id"] is None

    repo.aprender_jerga(ids[0], [Observacion("zzbirra", "Supermercado", "Gasto", "Birra")], "carga3")
    assert repo.buscar_jerga(ids[0], ["zzbirra"]) == {}                      # en conflicto: ni la compartida
    mia = next(e for e in repo.listar_jerga() if e["concepto"] == "zzbirra" and e["usuario_id"] == ids[0])
    assert (mia["estado"], mia["conflicto"], mia["usuarios"]) == ("en_conflicto", "Supermercado · Gasto", 3)
    assert "usuario" not in mia and "email" not in mia                     # el panel no recibe nombres
    repo.resolver_jerga(mia["id"], "Supermercado", "Gasto")
    resuelta = repo.buscar_jerga(ids[0], ["zzbirra"], hoy=date.today())["zzbirra"]   # desde hoy: no vencida
    assert resuelta["categoria"] == "Supermercado"
    repo.usar_jerga([mia["id"], mia["id"]])
    repo.bloquear_jerga(mia["id"])
    mia = next(e for e in repo.listar_jerga() if e["id"] == mia["id"])
    assert (mia["estado"], mia["usos"]) == ("bloqueada", 2) and mia["ultimo_uso"] is not None
    repo.borrar_jerga(mia["id"])
    assert all(e["id"] != mia["id"] for e in repo.listar_jerga())

    # Depende del monto (6b): la categoría por monto marca el concepto y no se usa
    repo.aprender_jerga(ids[1], [Observacion("zzbirra", "Gastos Hormiga", "Gasto", "Birra", por_monto=True)], "carga4")
    otra = next(e for e in repo.listar_jerga() if e["concepto"] == "zzbirra" and e["usuario_id"] == ids[1])
    assert (otra["estado"], otra["conflicto"]) == ("por_monto", "Gastos Hormiga · Gasto")
    assert repo.buscar_jerga(ids[1], ["zzbirra"]) == {}

    antes = repo.resumen_jerga().get("sombra", {}).get("sombra_aciertos_total", 0)
    hoy = date.today()
    repo.contar_jerga(hoy, "sombra", {"movimientos": 2, "sombra_aciertos": 1})
    repo.contar_jerga(hoy, "sombra", {"movimientos": 1, "sombra_aciertos": 1, "sombra_fallos": 1})
    r = repo.resumen_jerga()["sombra"]
    assert r["sombra_aciertos_total"] - antes == 2 and r["sombra_fallos_7d"] >= 1


@db
def test_clientes_del_panel(repo):
    """Pestaña Clientes: lista con cantidad de movimientos, cambiar nombre y pausar."""
    import pytest
    repo.agregar_cliente("prueba-panel@test.com", "Viejo Nombre")
    c = next(x for x in repo.listar_clientes() if x["email"] == "prueba-panel@test.com")
    assert (c["nombre"], c["estado"], c["movimientos"], c["ultimo_movimiento"]) == ("Viejo Nombre", "activo", 0, None)
    repo.actualizar_cliente(c["id"], " Nuevo ", "pausado")
    c = next(x for x in repo.listar_clientes() if x["id"] == c["id"])
    assert (c["nombre"], c["estado"]) == ("Nuevo", "pausado")
    assert repo.buscar_cliente_activo("prueba-panel@test.com") is None      # pausado: no entra
    with pytest.raises(ValueError):
        repo.actualizar_cliente(c["id"], "", "activo")
    with pytest.raises(ValueError):
        repo.actualizar_cliente(c["id"], "X", "borrado")


# ---------- Cargas pendientes (IA que se repara sola, parte 4a) ----------
def _usuario_pendientes(repo, email="prueba-pend@test.com"):
    repo.agregar_cliente(email, "Pend")
    return repo.buscar_cliente_activo(email)


@db
def test_pendiente_misma_clave_no_duplica_y_mismo_texto_si_entra(repo):
    import uuid
    a = _usuario_pendientes(repo)
    cuando = TZ.localize(datetime(2026, 12, 24, 21, 10))
    clave = str(uuid.uuid4())
    p1 = repo.crear_pendiente(a, "café 3000", cuando, clave)
    assert repo.crear_pendiente(a, "café 3000", cuando, clave) == p1         # doble clic: la misma
    p2 = repo.crear_pendiente(a, "café 3000", cuando, str(uuid.uuid4()))    # dos cafés: dos cargas
    assert p2 != p1
    lista = repo.pendientes_del_usuario(a)
    assert [(x.id, x.estado, x.origen, x.texto) for x in lista] == [(p1, "pendiente", "app", "café 3000"),
                                                                    (p2, "pendiente", "app", "café 3000")]
    assert lista[0].cargado_en == cuando


@db
def test_pendiente_se_toma_una_sola_vez_y_la_trabada_se_retoma(repo):
    import uuid
    a = _usuario_pendientes(repo)
    pid = repo.crear_pendiente(a, "birra 3500", TZ.localize(datetime(2026, 12, 24, 21, 0)), str(uuid.uuid4()))
    tomadas = repo.tomar_pendientes(5, usuario_id=a.id)
    assert [t.id for t in tomadas] == [pid] and tomadas[0].estado == "procesando"
    assert tomadas[0].cliente.email == "prueba-pend@test.com" and tomadas[0].tomada_en is not None
    assert repo.tomar_pendientes(5, usuario_id=a.id) == []                   # nadie más la toma
    with repo._tx() as cur:                                                 # quien la tomó se colgó
        cur.execute("update cargas_pendientes set tomada_en = now() - interval '20 minutes' where id = %s", (pid,))
    retomada = repo.tomar_pendientes(5, usuario_id=a.id)
    assert [t.id for t in retomada] == [pid]
    with pytest.raises(PendienteYaTomada):                                  # el colgado ya no puede guardar
        repo.completar_pendiente(tomadas[0], [FILA_GASTO], None)


@db
def test_completar_pendiente_guarda_todo_junto(repo):
    import uuid
    a = _usuario_pendientes(repo)
    pid = repo.crear_pendiente(a, "súper 15 lucas", TZ.localize(datetime(2026, 12, 5, 14, 30)), str(uuid.uuid4()))
    p, = repo.tomar_pendientes(1, usuario_id=a.id)
    repo.completar_pendiente(p, [FILA_GASTO + ["2026-12-05 14:30:00", "súper 15 lucas"]], Meta("Viaje", 2000000))
    with repo._tx() as cur:
        cur.execute("select origen, texto_original from movimientos where usuario_id = %s", (a.id,))
        assert [tuple(r.values()) for r in cur.fetchall()] == [("app", "súper 15 lucas")]
        cur.execute("select estado, movimientos, procesada_en is not null as ok, avisada, actualizada_en > creada_en "
                    "as tocada from cargas_pendientes where id = %s", (pid,))
        r = cur.fetchone()
    assert (r["estado"], r["movimientos"], r["ok"], r["avisada"]) == ("procesada", 1, True, False)
    assert repo.leer_meta(a).nombre == "Viaje"
    assert [(x.id, x.estado) for x in repo.pendientes_del_usuario(a)] == [(pid, "procesada")]  # falta avisar
    repo.marcar_avisadas(a, [pid])
    assert repo.pendientes_del_usuario(a) == []


@db
def test_completar_pendiente_si_falla_no_guarda_nada(repo):
    import uuid
    a = _usuario_pendientes(repo)
    pid = repo.crear_pendiente(a, "x", TZ.localize(datetime(2026, 12, 5, 14, 30)), str(uuid.uuid4()))
    p, = repo.tomar_pendientes(1, usuario_id=a.id)
    with pytest.raises(ValueError):
        repo.completar_pendiente(p, [FILA_GASTO, ["fecha mala"] + FILA_GASTO[1:]], None)   # la segunda fila rompe
    with repo._tx() as cur:
        cur.execute("select count(*) as n from movimientos where usuario_id = %s", (a.id,))
        assert cur.fetchone()["n"] == 0
        cur.execute("select estado from cargas_pendientes where id = %s", (pid,))
        assert cur.fetchone()["estado"] == "procesando"                     # sigue siendo de quien la tomó


@db
def test_devolver_y_descartar_pendiente(repo):
    import uuid
    a = _usuario_pendientes(repo)
    pid = repo.crear_pendiente(a, "luz 32 lucas", TZ.localize(datetime(2026, 12, 24, 20, 0)), str(uuid.uuid4()))
    p, = repo.tomar_pendientes(1, usuario_id=a.id)
    assert not repo.descartar_pendiente(a, pid)                             # en proceso: no se descarta
    repo.devolver_pendiente(p, "ningún modelo respondió: groq/x HTTP 429", reintentar_en_min=60)
    with repo._tx() as cur:
        cur.execute("select estado, intentos, ultimo_error, tomada_en, proximo_intento > now() as despues "
                    "from cargas_pendientes where id = %s", (pid,))
        r = cur.fetchone()
    assert (r["estado"], r["intentos"], r["tomada_en"], r["despues"]) == ("pendiente", 1, None, True)
    assert r["ultimo_error"] == "ningún modelo respondió: groq/x HTTP 429"
    assert repo.tomar_pendientes(1, usuario_id=a.id, modo="app") == []       # la app: todavía no es su turno
    otro = _usuario_pendientes(repo, "prueba-pend-otro@test.com")
    assert not repo.descartar_pendiente(otro, pid)                          # solo el dueño
    assert repo.descartar_pendiente(a, pid)
    assert repo.pendientes_del_usuario(a) == []


@db
def test_pendiente_de_usuario_pausado_no_se_toma(repo):
    import uuid
    a = _usuario_pendientes(repo)
    repo.crear_pendiente(a, "x 100", TZ.localize(datetime(2026, 12, 24, 20, 0)), str(uuid.uuid4()))
    repo.actualizar_cliente(a.id, "Pend", "pausado")
    assert repo.tomar_pendientes(5, usuario_id=a.id) == []


# ---------- Cargas pendientes, parte 4b ----------
def _crear(repo, usuario, texto="x 100", **k):
    import uuid
    return repo.crear_pendiente(usuario, texto, TZ.localize(datetime(2026, 12, 24, 20, 0)), str(uuid.uuid4()), **k)


@db
def test_4b_la_app_espera_su_turno_y_el_bot_no(repo):
    a = _usuario_pendientes(repo)
    pid = _crear(repo, a, primer_intento_en_min=5)
    assert repo.tomar_pendientes(3, usuario_id=a.id, modo="app") == []        # todavía no pasaron 5 min
    tomada, = repo.tomar_pendientes(3, usuario_id=a.id, modo="bot")           # el bot no mira el turno
    assert tomada.id == pid and tomada.noches == 0 and tomada.motivo is None
    assert repo.devolver_pendiente(tomada, "ningún modelo respondió: groq/x HTTP 429", 0, noche=True) == "pendiente"
    assert repo.tomar_pendientes(3, usuario_id=a.id, modo="bot", excluir=[pid]) == []   # una vez por noche
    otra, = repo.tomar_pendientes(3, usuario_id=a.id, modo="app")                      # turno 0: ya es su hora
    assert (otra.intentos, otra.noches, otra.motivo) == (1, 1, "ningún modelo respondió: groq/x HTTP 429")


@db
def test_4b_la_app_no_pasa_de_3_intentos(repo):
    a = _usuario_pendientes(repo)
    pid = _crear(repo, a)
    for _ in range(3):
        p, = repo.tomar_pendientes(1, usuario_id=a.id, modo="app")
        repo.devolver_pendiente(p, "demora", 0)                                # intento de la app, sin noche
    assert repo.tomar_pendientes(1, usuario_id=a.id, modo="app") == []         # 3 de la app: le toca al bot
    assert [p.id for p in repo.tomar_pendientes(1, usuario_id=a.id, modo="bot")] == [pid]


@db
def test_4b_tres_noches_pasa_a_fallida_y_reintentar_la_vuelve_a_cero(repo):
    a = _usuario_pendientes(repo)
    pid = _crear(repo, a)
    estados = []
    for _ in range(3):
        p, = repo.tomar_pendientes(1, usuario_id=a.id, modo="bot")
        estados.append(repo.devolver_pendiente(p, "demora", 5, noche=True, noches_para_fallida=3))
    assert estados == ["pendiente", "pendiente", "fallida"]
    assert repo.tomar_pendientes(1, usuario_id=a.id, modo="bot") == []         # una fallida no se toma sola
    fallida, = repo.pendientes_del_usuario(a)
    assert (fallida.estado, fallida.noches, fallida.intentos) == ("fallida", 3, 3)
    assert repo.reintentar_fallida(a, pid) and not repo.reintentar_fallida(a, pid)
    p, = repo.tomar_pendientes(1, usuario_id=a.id, modo="app", ids=[pid])
    assert (p.intentos, p.noches, p.motivo) == (0, 0, None)


@db
def test_4b_contenido_pasa_a_fallida_enseguida_y_se_puede_descartar(repo):
    a = _usuario_pendientes(repo)
    pid = _crear(repo, a)
    p, = repo.tomar_pendientes(1, usuario_id=a.id, modo="app")
    repo.marcar_fallida(p, "falta el monto")
    with pytest.raises(PendienteYaTomada):
        repo.marcar_fallida(p, "falta el monto")                               # ya no está en proceso
    f, = repo.pendientes_del_usuario(a)
    assert (f.estado, f.motivo, f.noches) == ("fallida", "falta el monto", 0)
    assert repo.descartar_pendiente(a, pid) and repo.pendientes_del_usuario(a) == []


@db
def test_4b_limite_de_abiertas_por_usuario(repo):
    import uuid
    from src.data.base import LimitePendientes
    a = _usuario_pendientes(repo)
    cuando = TZ.localize(datetime(2026, 12, 24, 20, 0))
    clave = str(uuid.uuid4())
    p1 = repo.crear_pendiente(a, "uno 1", cuando, clave, max_abiertas=2)
    p2 = _crear(repo, a, "dos 2", max_abiertas=2)
    with pytest.raises(LimitePendientes):
        _crear(repo, a, "tres 3", max_abiertas=2)
    assert repo.crear_pendiente(a, "uno 1", cuando, clave, max_abiertas=2) == p1   # el mismo envío no cuenta
    t, = repo.tomar_pendientes(1, usuario_id=a.id, ids=[p2])
    repo.marcar_fallida(t, "falta el monto")
    with pytest.raises(LimitePendientes):                                       # una fallida sigue ocupando lugar
        _crear(repo, a, "tres 3", max_abiertas=2)
    repo.descartar_pendiente(a, p2)
    assert _crear(repo, a, "tres 3", max_abiertas=2)                           # descartada: deja lugar


@db
def test_4b_conteo_y_limpieza(repo):
    a = _usuario_pendientes(repo)
    antes = repo.contar_pendientes()
    vieja = _crear(repo, a, "procesada 1")
    p, = repo.tomar_pendientes(1, usuario_id=a.id, ids=[vieja])
    repo.completar_pendiente(p, [FILA_GASTO], None)
    descartada = _crear(repo, a, "descartada 2")
    repo.descartar_pendiente(a, descartada)
    abierta = _crear(repo, a, "abierta 3")
    despues = repo.contar_pendientes()
    assert despues.get("procesada", 0) == antes.get("procesada", 0) + 1
    assert despues.get("pendiente", 0) == antes.get("pendiente", 0) + 1 and despues["procesadas_7d"] >= 1
    repo.limpiar_pendientes(30)                                                 # son de hoy: no se borran
    with repo._tx() as cur:
        cur.execute("select id from cargas_pendientes where id = any(%s) order by id", ([vieja, descartada, abierta],))
        assert [r["id"] for r in cur.fetchall()] == [vieja, descartada, abierta]
    repo.limpiar_pendientes(-1)                                                 # "más viejas que mañana": todas
    with repo._tx() as cur:
        cur.execute("select id from cargas_pendientes where id = any(%s)", ([vieja, descartada, abierta],))
        assert [r["id"] for r in cur.fetchall()] == [abierta]                   # la abierta nunca se borra


# ---------- Cadena de modelos de IA (parte 2) ----------
@db
def test_cadena_de_modelos_se_guarda_y_se_acomoda_en_la_base(repo):
    from datetime import timezone
    from src.logic import cadena_ia
    from src.logic.chequeo_ia import Resultado
    glm, gemini, groq, c20 = "openrouter/z-ai/glm-5.3:free", "gemini/gemini-3.8-flash", "groq/openai/gpt-oss-120b", \
        cadena_ia.CANDIDATOS[0]
    with repo._tx() as cur:
        cur.execute("delete from modelos_ia")                       # se deshace al terminar
    assert repo.cadena_modelos_ia("bot") == [] and repo.modelos_ia() == []
    ahora = datetime(2026, 12, 27, 3, 30, tzinfo=timezone.utc)
    filas, cambios = cadena_ia.semilla("bot", [glm, gemini, groq], "MODELOS_IA")
    filas = cadena_ia.agregar_candidatos(filas, ["bot"])
    repo.guardar_chequeo_ia("1", filas, [], cambios)
    assert repo.cadena_modelos_ia("bot") == [glm, gemini, groq]

    # GLM falla y entra el candidato en su lugar (mismo lugar que el que falla: no choca con el índice)
    malo = Resultado(glm, "bot", error="HTTP 429", reintentado=True)
    buenos = [Resultado(gemini, "bot", aciertos=8), Resultado(groq, "bot", aciertos=8)]
    filas, cambios, nec = cadena_ia.aplicar_resultados(repo.modelos_ia(), [malo, *buenos], ahora)
    nuevo = Resultado(c20, "bot", aciertos=8, segundos=3.2)
    filas, entradas = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [nuevo], ahora)
    repo.guardar_chequeo_ia("2", filas, [cadena_ia.fila_chequeo(r) for r in [malo, *buenos, nuevo]], cambios + entradas)
    assert repo.cadena_modelos_ia("bot") == [c20, gemini, groq, glm]

    # GLM vuelve: recupera su lugar y el suplente vuelve a candidato (se guardan en el orden correcto)
    filas, cambios, _ = cadena_ia.aplicar_resultados(
        repo.modelos_ia(), [Resultado(m, "bot", aciertos=8) for m in (c20, gemini, groq, glm)], ahora)
    repo.guardar_chequeo_ia("3", filas, [], cambios)
    assert repo.cadena_modelos_ia("bot") == [glm, gemini, groq]
    suplente = next(f for f in repo.modelos_ia() if f.modelo == c20)
    assert (suplente.estado, suplente.posicion, suplente.reemplaza) == ("candidato", None, None)

    with repo._tx() as cur:
        cur.execute("select corrida, accion, modelo, reemplaza from cambios_modelos_ia where corrida in ('2', '3') "
                    "order by id")
        assert [tuple(r.values()) for r in cur.fetchall()] == [
            ("2", "al_final", glm, None), ("2", "entra", c20, glm), ("3", "vuelve", glm, None), ("3", "sale", c20, glm)]
        cur.execute("select modelo, aprobado, causa, mediana_ms, reintentado from chequeos_ia where corrida = '2' "
                    "order by id")
        filas_chequeo = [tuple(r.values()) for r in cur.fetchall()]
    assert filas_chequeo[0] == (glm, False, "HTTP 429", None, True) and filas_chequeo[-1] == (c20, True, "aprobó 8/8", 3200, False)


@db
def test_guardar_chequeo_borra_los_de_mas_de_90_dias(repo):
    with repo._tx() as cur:
        cur.execute("insert into chequeos_ia (creado_en, modo, modelo, aprobado, aciertos, total) values "
                    "(now() - interval '91 days', 'bot', 'groq/x', true, 8, 8), (now(), 'bot', 'groq/y', true, 8, 8) "
                    "returning id")
        viejo, nuevo = [r["id"] for r in cur.fetchall()]
    repo.guardar_chequeo_ia(None, [], [], [])
    with repo._tx() as cur:
        cur.execute("select id from chequeos_ia where id = any(%s)", ([viejo, nuevo],))
        assert [r["id"] for r in cur.fetchall()] == [nuevo]


@db
def test_un_suplente_puede_cambiar_de_lugar_en_la_misma_noche(repo):
    """El titular del lugar 3 vuelve (su suplente pasa a candidato), falla el del lugar 1 y el mismo
    suplente entra en el 1. Escribiendo de a una fila chocaban en el índice de lugares."""
    from datetime import timezone
    from src.data.base import FilaModelo
    from src.logic import cadena_ia
    from src.logic.chequeo_ia import Resultado
    a, b, c, s = "groq/a", "openrouter/b:free", "gemini/c", "groq/s"   # como la real: gemini se escribe antes que groq
    with repo._tx() as cur:
        cur.execute("delete from modelos_ia")
    repo.guardar_chequeo_ia(None, [FilaModelo("bot", a, "activo", 1), FilaModelo("bot", b, "activo", 2),
                                   FilaModelo("bot", c, "fallando", 3),
                                   FilaModelo("bot", s, "activo", 3, reemplaza=c, origen="candidato")], [], [])
    ahora = datetime(2026, 12, 27, 3, 30, tzinfo=timezone.utc)
    rs = [Resultado(a, "bot", error="HTTP 503", reintentado=True), Resultado(b, "bot", aciertos=8),
          Resultado(c, "bot", aciertos=8), Resultado(s, "bot", aciertos=8)]
    filas, cambios, nec = cadena_ia.aplicar_resultados(repo.modelos_ia(), rs, ahora)
    filas, entradas = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [Resultado(s, "bot", aciertos=8)], ahora)
    repo.guardar_chequeo_ia(None, filas, [], cambios + entradas)
    assert repo.cadena_modelos_ia("bot") == [s, b, c, a]
    assert {f.modelo: f.posicion for f in repo.modelos_ia()} == {a: 1, b: 2, c: 3, s: 1}


# ---------- Panel de la cadena (parte 3, migración 11) ----------
def _cadena_de_prueba(repo):
    from src.logic import cadena_ia
    with repo._tx() as cur:
        cur.execute("delete from modelos_ia")
        cur.execute("delete from cambios_modelos_ia")
    filas, cambios = cadena_ia.semilla("bot", ["groq/a", "gemini/b", "openrouter/c:free"], "MODELOS_IA")
    filas += cadena_ia.semilla("app", ["groq/a"], "MODELOS_IA_APP")[0]
    repo.guardar_chequeo_ia(None, filas, [], cambios)
    return cadena_ia


@db
def test_panel_cambia_la_cadena_con_foto_y_fijacion(repo):
    from datetime import timezone
    cadena_ia = _cadena_de_prueba(repo)
    ahora = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    nuevo = repo.cambiar_cadena_ia(lambda filas: cadena_ia.mover(filas, "bot", "openrouter/c:free", True, ahora))
    assert repo.cadena_modelos_ia("bot") == ["groq/a", "openrouter/c:free", "gemini/b"]   # intercambio sin choque
    fijados = {f.modelo: f.fijo_hasta for f in repo.modelos_ia() if f.modo == "bot" and f.fijo_hasta}
    assert set(fijados) == {"openrouter/c:free", "gemini/b"}
    c = repo.historial_cambios_ia(1)[0]
    assert (c.id, c.autor, c.accion) == (nuevo, "panel", "manual")
    assert [x["modelo"] for x in c.cadena_antes] == ["groq/a", "gemini/b", "openrouter/c:free"]
    assert c.cadena_despues[1] == {"modelo": "openrouter/c:free", "estado": "activo", "posicion": 2, "reemplaza": None}
    semilla = repo.historial_cambios_ia(10)[-1]
    assert semilla.autor == "chequeo" and semilla.cadena_antes == []             # los del chequeo también tienen foto


@db
def test_volver_atras_en_la_base_marca_este_y_los_posteriores(repo):
    from datetime import timezone
    cadena_ia = _cadena_de_prueba(repo)
    ahora = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    primero = repo.cambiar_cadena_ia(lambda f: cadena_ia.mover(f, "bot", "groq/a", False, ahora))
    segundo = repo.cambiar_cadena_ia(lambda f: cadena_ia.sacar(f, "bot", "openrouter/c:free", ahora))
    otro_modo = repo.cambiar_cadena_ia(lambda f: cadena_ia.sumar_candidato(f, "app", "groq/x", lambda m: True))
    original = next(c for c in repo.historial_cambios_ia(10) if c.id == primero)
    volver = repo.cambiar_cadena_ia(lambda f: cadena_ia.volver_atras(f, original, ahora)[:2],
                                    revertir_desde=("bot", primero))
    assert repo.cadena_modelos_ia("bot") == ["groq/a", "gemini/b", "openrouter/c:free"]
    marcas = {c.id: c.revertido_por for c in repo.historial_cambios_ia(10)}
    assert marcas[primero] == volver and marcas[segundo] == volver and marcas[volver] is None
    assert marcas[otro_modo] is None                                             # el otro modo no se toca


@db
def test_la_base_no_deja_la_cadena_vacia(repo):
    import psycopg
    _cadena_de_prueba(repo)
    with pytest.raises(psycopg.errors.CheckViolation, match="sin ningún modelo activo"):
        with repo._tx() as cur:
            cur.execute("update modelos_ia set estado = 'fuera', posicion = null, reemplaza = null where modo = 'app'")
            cur.execute("set constraints modelos_ia_nunca_vacia immediate")


@db
def test_el_chequeo_recalcula_con_la_tabla_bloqueada(repo):
    from datetime import timezone
    from src.logic.chequeo_ia import Resultado
    cadena_ia = _cadena_de_prueba(repo)
    ahora = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    vieja = repo.modelos_ia()                                                     # lo que leyó al empezar
    repo.cambiar_cadena_ia(lambda f: cadena_ia.sacar(f, "bot", "gemini/b", ahora))   # el panel, mientras corre
    rs = [Resultado("groq/a", "bot", aciertos=8), Resultado("openrouter/c:free", "bot", error="HTTP 429", reintentado=True)]
    filas_viejas, cambios_viejos, _ = cadena_ia.aplicar_resultados(vieja, rs, ahora)
    repo.guardar_chequeo_ia(None, filas_viejas, [], cambios_viejos,
                            recalcular=lambda frescas: cadena_ia.aplicar_resultados(frescas, rs, ahora)[:2])
    filas = {f.modelo: f.estado for f in repo.modelos_ia() if f.modo == "bot"}
    assert filas["gemini/b"] == "fuera" and filas["openrouter/c:free"] == "fallando"   # no pisó el cambio a mano


# ---------- API (migración 12): usuario por Firebase y seguridad por fila ----------
def _dos_usuarios(repo):
    with repo._tx() as cur:
        ids = []
        for letra in ("a", "b"):
            cur.execute("insert into usuarios (email, nombre, estado) values (%s, %s, 'activo') returning id",
                        (f"api-{letra}@prueba.invalid", letra.upper()))
            ids.append(cur.fetchone()["id"])
        for u, fecha, monto in ((ids[0], "2026-12-20", -15000), (ids[0], "2026-12-21", 400000), (ids[1], "2026-12-20", -99)):
            cur.execute("insert into movimientos (usuario_id, cargado_en, fecha_movimiento, descripcion, categoria, "
                        "monto, origen) values (%s, now(), %s, 'x', 'Varios', %s, 'app')", (u, fecha, monto))
        cur.execute("insert into metas (usuario_id, nombre, monto_objetivo) values (%s, 'Auto', 1000)", (ids[0],))
    return ids


@db
def test_como_usuario_solo_ve_y_lee_lo_propio(repo):
    a, b = _dos_usuarios(repo)
    va, vb = repo.como_usuario(a), repo.como_usuario(b)
    assert [m["monto"] for m in va.movimientos_api()] == [400000, -15000]       # lo último primero
    assert [m["monto"] for m in vb.movimientos_api()] == [-99]
    de_b = vb.movimientos_api()[0]["id"]
    assert va.movimiento_api(de_b) is None and vb.movimiento_api(de_b)["id"] == de_b
    assert va.yo()["id"] == a and vb.yo()["id"] == b
    assert va.meta_api()["nombre"] == "Auto" and vb.meta_api() is None
    assert [m["monto"] for m in va.movimientos_api(tipo="gasto")] == [-15000]
    primero = va.movimientos_api(limite=1)[0]
    siguiente = va.movimientos_api(despues_de=(primero["fecha_movimiento"], primero["id"]))
    assert [m["monto"] for m in siguiente] == [-15000]
    # Afuera de la vista se vuelve a postgres: el sistema ve los de los dos
    with repo._tx() as cur:
        cur.execute("select current_user as rol, count(*) as n from movimientos where usuario_id in (%s, %s)", (a, b))
        assert dict(cur.fetchone()) == {"rol": "postgres", "n": 3}


@db
def test_como_usuario_no_toca_tablas_del_sistema_ni_lo_ajeno(repo):
    import psycopg
    a, b = _dos_usuarios(repo)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with repo.como_usuario(a)._tx() as cur:
            cur.execute("select count(*) from precios")
    with repo.como_usuario(a)._tx() as cur:
        cur.execute("update movimientos set descripcion = 'y' where usuario_id = %s", (b,))
        assert cur.rowcount == 0
    with pytest.raises(RuntimeError, match="como_usuario"):
        repo.movimientos_api()                                                   # sin usuario no se lee nada
    with pytest.raises(ValueError):
        repo.como_usuario(0)


@db
def test_usuario_de_firebase_vincula_una_vez_por_email(repo):
    from src.data.base import UsuarioNoHabilitado
    a, b = _dos_usuarios(repo)
    assert repo.usuario_de_firebase("uid-prueba-a", "API-A@prueba.invalid").id == a     # vincula por email
    assert repo.usuario_de_firebase("uid-prueba-a", "otro@prueba.invalid").id == a      # después, por uid
    with pytest.raises(UsuarioNoHabilitado, match="otra cuenta de Firebase"):
        repo.usuario_de_firebase("uid-recreado", "api-a@prueba.invalid")
    with pytest.raises(UsuarioNoHabilitado, match="no está dado de alta"):
        repo.usuario_de_firebase("uid-nadie", "nadie@prueba.invalid")
    repo.actualizar_cliente(b, "B", "pausado")
    with pytest.raises(UsuarioNoHabilitado, match="cuenta pausado"):
        repo.usuario_de_firebase("uid-prueba-b", "api-b@prueba.invalid")


@db
def test_la_api_contra_la_base_no_mezcla_usuarios(repo):
    from fastapi.testclient import TestClient

    from src.api.main import crear_app
    from tests.test_api import con, token, verificador
    a, b = _dos_usuarios(repo)
    cliente = TestClient(crear_app(repo=repo, verificador=verificador()))
    ra = cliente.get("/movimientos", headers=con(token(sub="uid-api-a", email="api-a@prueba.invalid"))).json()
    rb = cliente.get("/movimientos", headers=con(token(sub="uid-api-b", email="api-b@prueba.invalid"))).json()
    assert [m["monto"] for m in ra["movimientos"]] == [400000, -15000]
    assert [m["monto"] for m in rb["movimientos"]] == [-99]
    assert cliente.get(f"/movimientos/{rb['movimientos'][0]['id']}",
                       headers=con(token(sub="uid-api-a", email="api-a@prueba.invalid"))).status_code == 404
    assert cliente.get("/salud").json()["estado"] == "ok"


# ---------- API, segunda parte: carga, editar, borrar y meta (con seguridad por fila) ----------
FILA_API = ["2026-12-27 10:00:00", "2026-12-27", "Compra BTC", "Ahorro e Inversion", -950000.0, "2026-12", "Crypto",
            0.01, 95000000.0, "BTC", "2026-12-27 10:00:00", "compré 0.01 BTC", "CriptoYa, 10:03",
            "2026-12-27T13:03:00+00:00"]


@db
def test_guardar_carga_con_clave_y_precio_una_sola_vez(repo):
    from uuid import uuid4

    from src.data.base import CargaRepetida, Cliente
    a, b = _dos_usuarios(repo)
    va = repo.como_usuario(a)
    cliente = Cliente("api-a@prueba.invalid", id=a)
    clave = str(uuid4())
    ids = va.guardar_carga(cliente, [FILA_API], None, clave, "compré 0.01 BTC", datetime(2026, 12, 27, 13, tzinfo=timezone.utc))
    m = va.movimiento_api(ids[0])
    assert (m["precio_fuente"], m["origen"], float(m["cantidad"])) == ("CriptoYa, 10:03", "api", 0.01)
    assert va.estado_envio(clave)["estado"] == "procesada"
    with pytest.raises(CargaRepetida):
        va.guardar_carga(cliente, [FILA_API], None, clave, "x", datetime(2026, 12, 27, tzinfo=timezone.utc))
    assert len(va.movimientos_api(tipo="inversion")) == 1
    assert repo.como_usuario(b).estado_envio(clave) is None                       # la clave de A no la ve B


@db
def test_editar_bloquea_la_palabra_y_no_toca_lo_ajeno(repo):
    from src.logic.edicion import editar_con
    a, b = _dos_usuarios(repo)
    va, vb = repo.como_usuario(a), repo.como_usuario(b)
    with repo._tx() as cur:
        cur.execute("update movimientos set texto_original = 'birra 15000', categoria = 'Supermercado' "
                    "where usuario_id = %s and monto < 0", (a,))
    gasto = va.movimientos_api(tipo="gasto")[0]["id"]
    fila = editar_con(va, gasto, {"categoria": "Salidas"}, {"Supermercado", "Salidas"})
    assert fila["categoria"] == "Salidas" and fila["editado_en"] is not None
    with repo._tx() as cur:
        cur.execute("select usuario_id, estado, categoria from jerga where concepto = 'birra' and usuario_id = %s", (a,))
        assert dict(cur.fetchone()) == {"usuario_id": a, "estado": "bloqueada", "categoria": "Salidas"}
    assert editar_con(vb, gasto, {"descripcion": "hackeado"}, set()) is None      # el de A no existe para B
    assert vb.borrar_movimiento(gasto) is False
    assert va.borrar_movimiento(gasto) is True and va.movimiento_api(gasto) is None


@db
def test_meta_por_la_api_y_tablas_del_sistema_desde_la_vista(repo):
    from src.data.base import Meta
    a, b = _dos_usuarios(repo)
    va = repo.como_usuario(a)
    nueva = va.guardar_meta_api(Meta("Viaje", 500000, "2027-06-01"))
    assert nueva["nombre"] == "Viaje" and va.meta_api()["nombre"] == "Viaje"
    with repo._tx() as cur:
        cur.execute("select count(*) as n from metas where usuario_id = %s", (a,))
        assert cur.fetchone()["n"] == 2                                            # la anterior queda de historial
    # Desde la vista del usuario, lo del sistema sigue andando (va como postgres)
    va.registrar_llamada_ia({"proveedor": "groq", "modelo": "x", "modo": "app", "tarea": "parse", "intento": 1,
                             "duracion_ms": 10, "ok": True, "json_valido": True, "error": None})
    assert isinstance(va.cadena_modelos_ia("app"), list)
    va.contar_jerga(date(2026, 12, 27), "sombra", {"movimientos": 1})


@db
def test_cargar_por_la_api_contra_la_base(repo):
    from uuid import uuid4

    from fastapi.testclient import TestClient

    from src.api.main import crear_app
    from tests.test_api import con, token, verificador
    from tests.test_api_carga import Procesador
    a, b = _dos_usuarios(repo)
    cliente = TestClient(crear_app(repo=repo, verificador=verificador(), procesador=lambda: Procesador(filas=[FILA_API])))
    h = con(token(sub="uid-api-a", email="api-a@prueba.invalid"))
    clave = str(uuid4())
    r = cliente.post("/cargas", json={"texto": "compré 0.01 BTC", "clave_envio": clave}, headers=h)
    assert r.status_code == 201, r.text
    nuevo = r.json()["movimientos"][0]
    assert nuevo["precio_fuente"] == "CriptoYa, 10:03"
    assert "monto calculado con el precio de CriptoYa, 10:03" in r.json()["confirmacion"][0]
    assert cliente.post("/cargas", json={"texto": "compré 0.01 BTC", "clave_envio": clave}, headers=h).json()["estado"] == "repetida"
    r = cliente.patch(f"/movimientos/{nuevo['id']}", json={"monto": -1000000}, headers=h)
    assert r.status_code == 200 and r.json()["precio_fuente"] is None and r.json()["cotizacion"] == 100000000
    hb = con(token(sub="uid-api-b", email="api-b@prueba.invalid"))
    assert cliente.delete(f"/movimientos/{nuevo['id']}", headers=hb).status_code == 404
    assert cliente.delete(f"/movimientos/{nuevo['id']}", headers=h).status_code == 204
