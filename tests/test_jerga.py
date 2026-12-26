"""Paso 6: diccionario de jerga que aprende. Sin red ni IA real; jerga de ejemplo, no la privada."""
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import count

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_fase1 import TZ, FakeConfig, gasto, make_processor  # noqa: E402
from src.data.base import Cliente  # noqa: E402
from src.logic import jerga  # noqa: E402
from src.logic.carga import cargar_texto  # noqa: E402
from src.logic.jerga import Atajo, Diccionario, Observacion, analizar, siguiente_estado  # noqa: E402
from src.logic.processor import ErrorProcesamiento  # noqa: E402

CONF = {"relleno": {"de", "el", "la", "en", "pague", "pesos"}, "multiplicadores": {"mil": 1000.0, "k": 1000.0},
        "a_la_ia": {"fiado"}}
CATS = {"Supermercado", "Varios"}
NOW = datetime(2026, 12, 18, 21, 0, tzinfo=TZ)


@pytest.fixture(autouse=True)
def jerga_de_prueba(monkeypatch):
    """Los tests nunca dependen de private/jerga.json: usan una jerga de ejemplo propia."""
    monkeypatch.setenv("JERGA_JSON", json.dumps({"relleno": sorted(CONF["relleno"]), "multiplicadores": {"mil": 1000, "k": 1000}}))
    jerga.config_jerga.cache_clear()
    yield
    jerga.config_jerga.cache_clear()


# ---------- Atajo: qué textos toma ----------
@pytest.mark.parametrize("texto, esperado", [
    ("birra 3000", Atajo("birra", 3000)),
    ("Pagué el súper 15.000", Atajo("super", 15000)),
    ("$ 2.500,50 de nafta", Atajo("nafta", 2500.5)),
    ("nafta 20 mil", Atajo("nafta", 20000)),
    ("nafta 2,5k", Atajo("nafta", 2500)),
    ("super coto 1.5 mil", Atajo("super coto", 1500)),
    ("Señora limpieza 30000", Atajo("señora limpieza", 30000)),
])
def test_textos_simples(texto, esperado):
    assert analizar(texto, CONF) == esperado


@pytest.mark.parametrize("texto", [
    "compré 100 usd", "100 dólares blue", "10 cedears de apple 150000", "0.01 btc 750000", "u$s 50 al verde",
    "META: auto 5000000", "super 3000 y nafta 2000",    # dos montos
    "luz el 15 3000", "3 cuotas de 20000",              # dos números
    "birra", "3000", "pague 3000",                       # sin monto o sin concepto
    "uno dos tres cuatro cinco 3000",                    # más de 4 palabras
    "2x birra 3000", "birra 15hs", "fiado almacén 3000",  # número raro; palabra privada que va a la IA
])
def test_textos_que_van_siempre_a_la_ia(texto):
    assert analizar(texto, CONF) is None


def test_modo_por_defecto_es_sombra(monkeypatch):
    monkeypatch.delenv("DICCIONARIO_MODO", raising=False)
    assert jerga.modo_diccionario() == "sombra"
    assert jerga.modo_diccionario("ACTIVO ") == "activo"
    assert jerga.modo_diccionario("cualquiera") == "sombra"


# ---------- Aprendizaje ----------
OBS = Observacion("birra", "Varios", "Gasto", "Birra")


def test_candidata_activa_con_tres_dias_y_conflicto():
    e = siguiente_estado(None, OBS, "2026-12-01T10:00:00")
    assert (e["estado"], e["observaciones"]) == ("candidata", 1)
    assert siguiente_estado(e, OBS, "2026-12-01T10:00:00") is None        # la misma carga no cuenta dos veces
    assert siguiente_estado(e, OBS, "2026-12-01T21:30:00") is None        # el mismo día tampoco (dos tipeos seguidos)
    e = siguiente_estado(e, OBS, "2026-12-02T09:00:00")
    assert (e["estado"], e["observaciones"]) == ("candidata", 2)
    e = siguiente_estado(e, OBS, "2026-12-05T09:00:00")
    assert (e["estado"], e["observaciones"]) == ("activa", 3)
    e = siguiente_estado(e, Observacion("birra", "Supermercado", "Gasto", "Birra"), "carga3")
    assert e["estado"] == "en_conflicto" and e["conflicto"] == "Supermercado · Gasto" and e["categoria"] == "Varios"
    assert siguiente_estado(e, OBS, "carga4") is None                     # en conflicto: decide el admin
    assert siguiente_estado({**e, "estado": "bloqueada"}, OBS, "carga5") is None


@pytest.mark.parametrize("cambio", [
    {"amount": 3001}, {"is_investment": True}, {"tipo_activo": "Dolar Blue"}, {"input_currency": "USD"},
    {"explicit_rate": 1500}, {"categoria": "Inventada"}, {"tipo": "Otro"}, {"descripcion": ""},
])
def test_no_aprende_lo_que_no_coincide_o_es_inversion(cambio):
    res = {**gasto(0, "Birra", 3000), "categoria": "Varios", **cambio}
    assert not jerga.aprendible(res, Atajo("birra", 3000), CATS)
    assert jerga.aprendible({**gasto(0, "Birra", 3000), "categoria": "Varios"}, Atajo("birra", 3000), CATS)


def test_vence_a_los_60_dias_sin_actividad_y_vuelve_a_empezar():
    activa = {"categoria": "Varios", "tipo": "Gasto", "descripcion": "Birra", "estado": "activa",
              "observaciones": 3, "ultima_carga": "2026-01-10T10:00:00", "conflicto": None, "ultimo_uso": None}
    assert not jerga.vencida(activa, date(2026, 3, 11))                   # 60 días justos: todavía no
    assert jerga.vencida(activa, date(2026, 3, 12))
    assert not jerga.vencida({**activa, "ultimo_uso": datetime(2026, 3, 1, 12, 0)}, date(2026, 3, 12))  # el atajo la usó
    assert not jerga.vencida({**activa, "estado": "bloqueada"}, date(2027, 1, 1))  # lo que decidió el admin no vence
    e = siguiente_estado(activa, Observacion("birra", "Salidas", "Gasto", "Birra"), "2026-03-12T10:00:00")
    assert (e["estado"], e["observaciones"], e["categoria"]) == ("candidata", 1, "Salidas")  # sin conflicto: de cero


def test_vencida_no_se_usa_y_deja_pasar_la_compartida():
    comp = {"id": 1, "usuario_id": None, "concepto": "birra", "estado": "activa", "categoria": "Varios"}
    pers = {"id": 2, "usuario_id": 7, "concepto": "birra", "estado": "activa", "categoria": "Supermercado",
            "ultima_carga": "2026-01-10T10:00:00", "ultimo_uso": None}
    assert jerga.elegir_entradas([pers], ["birra"], date(2026, 1, 20))["birra"]["id"] == 2
    assert jerga.elegir_entradas([pers], ["birra"], date(2026, 6, 1)) == {}
    assert jerga.elegir_entradas([comp, pers], ["birra"], date(2026, 6, 1))["birra"]["id"] == 1
    assert jerga.elegir_entradas([{**comp, "ultima_carga": "2020-01-01"}], ["birra"], date(2026, 6, 1))["birra"]["id"] == 1


def test_personal_antes_que_compartida():
    comp = {"id": 1, "usuario_id": None, "concepto": "birra", "estado": "activa", "categoria": "Varios"}
    def pers(estado):
        return {"id": 2, "usuario_id": 7, "concepto": "birra", "estado": estado, "categoria": "Supermercado"}
    assert jerga.elegir_entradas([comp], ["birra"])["birra"]["id"] == 1
    assert jerga.elegir_entradas([comp, pers("activa")], ["birra"])["birra"]["id"] == 2
    assert jerga.elegir_entradas([comp, pers("candidata")], ["birra"])["birra"]["id"] == 1
    assert jerga.elegir_entradas([comp, pers("en_conflicto")], ["birra"]) == {}
    assert jerga.elegir_entradas([comp, pers("bloqueada")], ["birra"]) == {}
    assert jerga.elegir_entradas([{**comp, "estado": "bloqueada"}], ["birra"]) == {}


# ---------- Repositorio en memoria (misma lógica que Postgres) ----------
class RepoMem:
    def __init__(self):
        self.filas, self.ids = {}, count(1)
        self.usos, self.diaria, self.movimientos = Counter(), {}, []
        self.falla = False

    def buscar_jerga(self, usuario_id, conceptos, hoy=None):
        if self.falla:
            raise ConnectionError("sin base")
        return jerga.elegir_entradas([f for (u, _), f in self.filas.items() if u in (usuario_id, None)], conceptos, hoy)

    def aprender_jerga(self, usuario_id, observaciones, carga):
        for o in observaciones:
            actual = self.filas.get((usuario_id, o.concepto))
            nuevo = siguiente_estado(actual, o, carga)
            if nuevo:
                base = actual or {"id": next(self.ids), "usuario_id": usuario_id, "concepto": o.concepto}
                self.filas[(usuario_id, o.concepto)] = {**base, **nuevo}

    def usar_jerga(self, ids):
        self.usos.update(ids)

    def contar_jerga(self, fecha, modo, contadores):
        self.diaria.setdefault(modo, Counter()).update(contadores)

    def guardar_movimientos(self, cliente, filas, origen="bot"):
        self.movimientos.extend(filas)

    def guardar_meta(self, cliente, meta):
        pass

    def compartida(self, concepto, categoria="Varios"):
        self.filas[(None, concepto)] = {"id": next(self.ids), "usuario_id": None, "concepto": concepto,
                                        "categoria": categoria, "tipo": "Gasto", "descripcion": concepto.title(),
                                        "estado": "activa"}


BIRRA = {**gasto(0, "Birra", 3000), "categoria": "Varios"}
YO, OTRO = Cliente(email="yo@x.test", id=7), Cliente(email="otro@x.test", id=8)


def cargar(repo, texto, resultados, modo, cliente=YO, now=NOW):
    p = make_processor(resultados, now)
    llamadas = []
    original = p.llm_parser.parse_batch
    p.llm_parser.parse_batch = lambda items: llamadas.append(items) or original(items)
    res = cargar_texto(repo, cliente, texto, p, modo_diccionario=modo)
    return res, llamadas


DIAS_PARA_ACTIVAR = (3, 2, 1)   # tres días distintos, antes de NOW


def activar_birra(repo, modo="sombra", cliente=YO):
    for dias in DIAS_PARA_ACTIVAR:
        cargar(repo, "birra 3000", [BIRRA], modo, cliente, NOW - timedelta(days=dias))


def test_sombra_aprende_pero_siempre_llama_a_la_ia_y_cuenta_aciertos():
    repo = RepoMem()
    activar_birra(repo)
    assert repo.filas[(7, "birra")]["estado"] == "activa"
    res, llamadas = cargar(repo, "birra 4500", [{**BIRRA, "amount": 4500}], "sombra")
    assert len(llamadas) == 1 and res.filas[0][4] == -4500                 # fue a la IA igual
    cargar(repo, "birra 100", [{**BIRRA, "amount": 100, "categoria": "Supermercado"}], "sombra")
    assert repo.diaria["sombra"]["sombra_aciertos"] == 1 and repo.diaria["sombra"]["sombra_fallos"] == 1
    assert repo.filas[(7, "birra")]["estado"] == "en_conflicto"            # la IA lo contradijo
    assert not repo.usos and "activo" not in repo.diaria


def test_activo_resuelve_sin_ia_con_el_monto_del_texto():
    repo = RepoMem()
    activar_birra(repo)
    res, llamadas = cargar(repo, "birra 4.500", [], "activo")
    assert llamadas == []                                                   # cero llamadas a la IA
    assert (res.filas[0][2], res.filas[0][3], res.filas[0][4]) == ("Birra", "Varios", -4500)
    d = repo.diaria["activo"]
    assert (d["resueltos_sin_ia"], d["llamadas_evitadas"], d["movimientos"]) == (1, 1, 1)
    assert repo.usos[repo.filas[(7, "birra")]["id"]] == 1


def test_activo_mixto_manda_a_la_ia_solo_lo_que_falta_en_orden():
    repo = RepoMem()
    activar_birra(repo)
    res, llamadas = cargar(repo, "super 15000\nbirra 2000\nnafta 9000",
                           [gasto(0, "Super", 15000), {**gasto(1, "Nafta", 9000), "categoria": "Varios"}], "activo")
    assert [i["texto"] for i in llamadas[0]] == ["super 15000", "nafta 9000"]
    assert [i["id"] for i in llamadas[0]] == [0, 1]                       # ids 0..n-1, como espera la IA
    assert [f[2] for f in res.filas] == ["Super", "Birra", "Nafta"]       # el orden en que se escribió
    assert repo.diaria["activo"]["llamadas_evitadas"] == 0


def test_candidata_no_se_usa_y_otro_usuario_no_ve_lo_mio():
    repo = RepoMem()
    cargar(repo, "birra 3000", [BIRRA], "activo")                         # una sola vez: candidata
    _, llamadas = cargar(repo, "birra 3000", [BIRRA], "activo", now=NOW.replace(minute=9))
    assert len(llamadas) == 1
    _, llamadas = cargar(repo, "birra 3000", [BIRRA], "activo", OTRO)      # mía, ahora activa: él no la usa
    assert len(llamadas) == 1


def test_compartida_la_usa_cualquiera():
    repo = RepoMem()
    repo.compartida("birra")
    _, llamadas = cargar(repo, "birra 3000", [], "activo", OTRO)
    assert llamadas == []


def test_si_la_ia_falla_no_aprende_nada():
    repo = RepoMem()
    p = make_processor([], NOW)
    with pytest.raises(ErrorProcesamiento):
        cargar_texto(repo, YO, "birra 3000", p, modo_diccionario="sombra")
    assert repo.filas == {} and repo.diaria == {} and repo.movimientos == []


def test_si_la_base_del_diccionario_falla_la_carga_sigue_con_la_ia():
    repo = RepoMem()
    repo.falla = True
    res, llamadas = cargar(repo, "birra 3000", [BIRRA], "activo")
    assert len(llamadas) == 1 and res.movimientos == 1


def test_sin_id_de_usuario_no_hay_diccionario():
    assert jerga.crear_diccionario(RepoMem(), Cliente(email="x@x.test"), make_processor([], NOW)) is None


def test_app_y_bot_dan_lo_mismo(monkeypatch):
    """El mismo texto por la app (cargar_texto) y por el bot (FinanceApp.run): misma fila, mismo aprendizaje."""
    from src.app import FinanceApp

    class Borrador:
        def __init__(self, filas):
            self.filas = filas

        def read_borrador(self):
            return "ws", self.filas

        def clean_borrador(self, ws):
            pass

    monkeypatch.setenv("DICCIONARIO_MODO", "activo")
    app, bot = RepoMem(), RepoMem()
    for dias in DIAS_PARA_ACTIVAR:
        cargar(app, "birra 3000", [BIRRA], "activo", now=NOW - timedelta(days=dias))
        p = make_processor([BIRRA], NOW - timedelta(days=dias))
        FinanceApp(custom_config=FakeConfig(), repo=bot, cliente=YO, borrador=Borrador([["birra 3000"]]),
                   processor=p).run()
    res, llamadas = cargar(app, "birra 4500", [], "activo")
    p = make_processor([], NOW)
    FinanceApp(custom_config=FakeConfig(), repo=bot, cliente=YO, borrador=Borrador([["birra 4500"]]),
               processor=p).run()
    assert llamadas == [] and p.llm_parser.received is None                 # ninguno llamó a la IA
    assert res.filas[0][2:5] == bot.movimientos[-1][2:5] == ["Birra", "Varios", -4500]
    assert app.filas[(7, "birra")]["estado"] == bot.filas[(7, "birra")]["estado"] == "activa"


def test_reglas_privadas_no_salen_en_logs(monkeypatch, capsys):
    monkeypatch.setenv("JERGA_JSON", '{"relleno": ["palabrasecreta"], "multiplicadores": {"zzlucas": 1000}}')
    jerga.config_jerga.cache_clear()
    try:
        assert analizar("birra 3 zzlucas palabrasecreta") == Atajo("birra", 3000)
        repo = RepoMem()
        repo.falla = True
        d = Diccionario(repo, 7, "activo", CATS)
        d.preparar([{"id": 0, "texto": "birra 3 zzlucas"}], "c")
        salida = capsys.readouterr()
        assert "zzlucas" not in salida.out + salida.err and "palabrasecreta" not in salida.out + salida.err
    finally:
        jerga.config_jerga.cache_clear()


def test_cifras_del_panel():
    resumen = {"sombra": {"movimientos_7d": 10, "movimientos_total": 40, "sombra_aciertos_7d": 3, "sombra_fallos_7d": 1,
                          "sombra_aciertos_total": 9, "sombra_fallos_total": 1},
               "activo": {"movimientos_total": 20, "resueltos_sin_ia_total": 5, "llamadas_evitadas_total": 2}}
    c = jerga.cifras_panel(resumen)
    assert (c["7d"]["aciertos"], c["7d"]["fallos"], c["7d"]["acierto_pct"], c["7d"]["comparados_pct"]) == (3, 1, 0.75, 0.4)
    assert (c["total"]["resueltos_sin_ia"], c["total"]["llamadas_evitadas"], c["total"]["resueltos_pct"]) == (5, 2, 0.25)
    assert jerga.cifras_panel({})["7d"]["acierto_pct"] is None            # sin datos: "—", no 0 %


# ---------- Monto mínimo del atajo ----------
def test_debajo_del_monto_minimo_va_siempre_a_la_ia():
    conf = {**CONF, "monto_minimo_atajo": 5000.0}
    assert analizar("birra 1500", conf) is None and analizar("birra 4.999", conf) is None
    assert analizar("birra 5000", conf) == Atajo("birra", 5000) and analizar("birra 5 mil", conf) == Atajo("birra", 5000)
    assert analizar("birra 1500", CONF) == Atajo("birra", 1500)         # sin mínimo (ejemplo genérico): como antes


def test_monto_chico_no_aprende_ni_compara(monkeypatch):
    monkeypatch.setenv("JERGA_JSON", json.dumps({"relleno": [], "multiplicadores": {}, "monto_minimo_atajo": 5000}))
    jerga.config_jerga.cache_clear()
    try:
        repo = RepoMem()
        for dias, monto in zip(DIAS_PARA_ACTIVAR, (6000, 7000, 8000)):
            cargar(repo, f"birra {monto}", [{**BIRRA, "amount": monto}], "sombra", now=NOW - timedelta(days=dias))
        _, llamadas = cargar(repo, "birra 1500", [{**BIRRA, "amount": 1500, "categoria": "Supermercado"}], "sombra")
        assert len(llamadas) == 1
        assert repo.filas[(7, "birra")]["estado"] == "activa"            # el monto chico no la contradice
        assert repo.diaria["sombra"]["sombra_fallos"] == 0 and repo.diaria["sombra"]["sombra_aciertos"] == 0
        _, llamadas = cargar(repo, "birra 1500", [{**BIRRA, "amount": 1500}], "activo")
        assert len(llamadas) == 1                                         # en activo tampoco usa el atajo
    finally:
        jerga.config_jerga.cache_clear()


def test_hora_de_lectura_del_panel_en_argentina():
    from datetime import timezone
    from src.ui.admin_panel import hora_de_lectura
    assert hora_de_lectura(datetime(2026, 12, 18, 20, 35, tzinfo=timezone.utc)) == "17:35"


# ---------- Depende del monto ----------
HORMIGA = Observacion("birra", "Gastos Hormiga", "Gasto", "Birra", por_monto=True)


def test_categoria_por_monto_marca_el_concepto():
    e = siguiente_estado(None, HORMIGA, "c1")
    assert (e["estado"], e["observaciones"]) == ("por_monto", 0)          # nueva: marcada de entrada
    activa = {**siguiente_estado(None, OBS, "c1"), "estado": "activa", "observaciones": 2}
    e = siguiente_estado(activa, HORMIGA, "c2")
    assert (e["estado"], e["categoria"], e["conflicto"]) == ("por_monto", "Varios", "Gastos Hormiga · Gasto")
    assert siguiente_estado(e, OBS, "c3") is None                          # queda marcada: decide el admin
    assert siguiente_estado({**activa, "estado": "bloqueada"}, HORMIGA, "c4") is None
    otra = siguiente_estado(activa, Observacion("birra", "Supermercado", "Gasto", "Birra"), "c5")
    assert otra["estado"] == "en_conflicto"                               # un conflicto real sigue siendo conflicto


def test_por_monto_no_se_usa_ni_deja_pasar_la_compartida():
    comp = {"id": 1, "usuario_id": None, "concepto": "birra", "estado": "activa", "categoria": "Varios"}
    pers = {"id": 2, "usuario_id": 7, "concepto": "birra", "estado": "por_monto", "categoria": "Varios"}
    assert jerga.elegir_entradas([comp, pers], ["birra"]) == {}


def test_sombra_marca_depende_del_monto_y_activo_va_a_la_ia(monkeypatch):
    monkeypatch.setenv("JERGA_JSON", json.dumps({"relleno": [], "multiplicadores": {},
                                                 "categorias_por_monto": ["Supermercado"]}))
    jerga.config_jerga.cache_clear()
    repo = RepoMem()
    activar_birra(repo)
    cargar(repo, "birra 9000", [{**BIRRA, "amount": 9000, "categoria": "Supermercado"}], "sombra")
    assert repo.filas[(7, "birra")]["estado"] == "por_monto"
    assert repo.diaria["sombra"]["sombra_fallos"] == 1                    # el diccionario habría errado
    _, llamadas = cargar(repo, "birra 9000", [BIRRA], "activo")
    assert len(llamadas) == 1                                             # marcado: siempre a la IA
    assert repo.filas[(7, "birra")]["estado"] == "por_monto"


def test_estado_depende_del_monto_en_el_panel():
    assert jerga.ESTADOS["por_monto"] == "Depende del monto"


# ---------- Errores de tipeo ----------
ASADO = {**gasto(0, "Asado", 2000), "categoria": "Varios", "correcciones": [{"de": "asafo", "a": "asado"}],
         "correccion_dudosa": False}


def test_correccion_segura_aprende_la_palabra_corregida_y_guarda_el_original():
    repo = RepoMem()
    res, _ = cargar(repo, "asafo 2000", [ASADO], "sombra")
    from src.data.base import COLUMNAS_FILA
    assert res.filas[0][2] == "Asado" and res.filas[0][COLUMNAS_FILA.index("Texto_Original")] == "asafo 2000"   # descripción corregida, texto como vino
    assert (7, "asado") in repo.filas and (7, "asafo") not in repo.filas


def test_correccion_dudosa_no_aprende():
    repo = RepoMem()
    res, _ = cargar(repo, "asafo 2000", [{**ASADO, "descripcion": "Asafo", "correcciones": [],
                                          "correccion_dudosa": True}], "sombra")
    assert res.filas[0][2] == "Asafo" and repo.filas == {}                  # se guarda igual, no se aprende


@pytest.mark.parametrize("correcciones", [
    "asafo->asado", [{"de": "asafo"}], [{"de": "asafo", "a": 5}], [{"de": "asafo", "a": "asado criollo"}],
    [{"de": "asafo", "a": "as4do"}], [["asafo", "asado"]], [{"de": "asafo", "a": "dolar"}],
])
def test_correccion_mal_formada_no_aprende(correcciones):
    repo = RepoMem()
    cargar(repo, "asafo 2000", [{**ASADO, "correcciones": correcciones}], "sombra")
    assert repo.filas == {}


def test_correccion_de_una_palabra_de_relleno_no_cambia_el_concepto():
    repo = RepoMem()
    cargar(repo, "pague el super 15000", [{**gasto(0, "Super", 15000), "categoria": "Supermercado",
                                           "correcciones": [{"de": "pague", "a": "pagué"}]}], "sombra")
    assert list(repo.filas) == [(7, "super")]


def test_sin_campos_de_correccion_aprende_como_antes():
    assert jerga.concepto_corregido("birra", {}) == "birra"
    assert jerga.concepto_corregido("birra", {"correcciones": None, "correccion_dudosa": None}) == "birra"
    assert jerga.concepto_corregido("super coto", {"correcciones": [{"de": "Cotó", "a": "Coto"}]}) == "super coto"
    assert jerga.concepto_corregido("asafo", {"correccion_dudosa": "true"}) is None


def test_la_palabra_corregida_se_reconoce_y_la_mal_escrita_va_a_la_ia():
    repo = RepoMem()
    for dias in DIAS_PARA_ACTIVAR:
        cargar(repo, "asafo 2000", [ASADO], "activo", now=NOW - timedelta(days=dias))
    assert repo.filas[(7, "asado")]["estado"] == "activa"
    res, llamadas = cargar(repo, "asado 3000", [], "activo")
    assert llamadas == [] and res.filas[0][2:5] == ["Asado", "Varios", -3000]
    _, llamadas = cargar(repo, "asafo 3000", [{**ASADO, "amount": 3000}], "activo")
    assert len(llamadas) == 1

