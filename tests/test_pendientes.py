"""Cargas pendientes, parte 4a (sin red ni base: repositorio en memoria y processor con IA simulada)."""
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_fase1 import TZ, gasto, make_processor  # noqa: E402
from src.data.base import COLUMNAS_FILA, CargaPendiente, Cliente, PendienteYaTomada  # noqa: E402
from src.logic import pendientes as pend  # noqa: E402
from src.logic.carga import cargar_texto  # noqa: E402
from src.logic.processor import ErrorProcesamiento, ServicioNoDisponible  # noqa: E402

CLIENTE = Cliente(email="a@b.c", nombre="Ana", id=5)
TEXTO = "súper 15 lucas"
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=TZ)
CARGADO = datetime(2026, 12, 24, 21, 10, 33, tzinfo=TZ)        # la hora original (ayer a la noche)
ERROR_CADENA = ('Ningún modelo respondió. groq/openai/gpt-oss-120b (intento 1): groq HTTP 429: "súper 15 lucas" | '
                'gemini/gemini-3.8-flash (intento 1): gemini: ServerError: 504 DEADLINE_EXCEEDED 15000 | '
                'openrouter/z-ai/glm-5.3:free (intento 2): openrouter: tiempo agotado (300 s)')


class RepoMemoria:
    """Lo mínimo de RepositorioPostgres para las pendientes, en memoria."""
    soporta_pendientes = True

    def __init__(self, pendientes=()):
        self.cola = list(pendientes)
        self.creadas, self.completadas, self.devueltas, self.guardados = [], [], [], []
        self.ya_tomada = set()

    def crear_pendiente(self, cliente, texto, cargado_en, clave_envio, origen="app"):
        self.creadas.append((cliente.id, texto, cargado_en, clave_envio, origen))
        return 41

    def tomar_pendientes(self, limite, usuario_id=None):
        tomadas, self.cola = self.cola[:limite], self.cola[limite:]
        return [CargaPendiente(**{**p.__dict__, "estado": "procesando", "tomada_en": NOW}) for p in tomadas]

    def completar_pendiente(self, p, filas, meta):
        if p.id in self.ya_tomada:
            raise PendienteYaTomada("otro")
        self.completadas.append((p.id, filas, meta))

    def devolver_pendiente(self, p, motivo, reintentar_en_min=0):
        self.devueltas.append((p.id, motivo, reintentar_en_min))

    def guardar_movimientos(self, cliente, filas, origen="bot"):
        self.guardados.append(filas)

    def guardar_meta(self, cliente, meta):
        pass


def pendiente(id_=1, texto=TEXTO):
    return CargaPendiente(id=id_, usuario_id=CLIENTE.id, texto=texto, cargado_en=CARGADO.astimezone(timezone.utc),
                          cliente=CLIENTE)


def processor_que_falla(error):
    p = make_processor([], NOW)
    p.llm_parser.parse_batch = lambda items: (_ for _ in ()).throw(error)
    return p


# ---------- Qué errores dejan la carga pendiente ----------
def test_ia_caida_o_sin_respuesta_es_servicio_no_disponible():
    with pytest.raises(ServicioNoDisponible):
        processor_que_falla(RuntimeError(ERROR_CADENA)).process_batch([[TEXTO]])
    with pytest.raises(ServicioNoDisponible):
        make_processor([], NOW).process_batch([[TEXTO]])            # no devolvió resultados


def test_sin_cotizacion_es_servicio_no_disponible():
    from tests.test_correcciones import compra
    p = make_processor([compra(0, "Dolar Blue", "blue")], NOW, current={"blue": 0})
    with pytest.raises(ServicioNoDisponible, match="cotización"):
        p.process_batch([["compré 100 dólares blue", "2026-12-25 09:00:00"]])


def test_si_la_ia_respondio_pero_no_entendio_no_es_pendiente():
    with pytest.raises(ErrorProcesamiento) as e:
        make_processor([gasto(0)], NOW).process_batch([[TEXTO], ["nafta 20 lucas"]])   # se salteó una
    assert not isinstance(e.value, ServicioNoDisponible)


# ---------- La app: si la IA no está, queda pendiente ----------
def test_carga_con_ia_caida_queda_pendiente_con_su_hora_y_clave():
    repo = RepoMemoria()
    res = cargar_texto(repo, CLIENTE, TEXTO, processor_que_falla(RuntimeError(ERROR_CADENA)), clave_envio="k-1")
    assert res.pendiente_id == 41 and res.cargado_en == NOW and res.movimientos == 0
    assert repo.creadas == [(5, TEXTO, NOW, "k-1", "app")] and repo.guardados == []


def test_sin_clave_de_envio_o_sin_base_no_hay_pendiente():
    with pytest.raises(ServicioNoDisponible):
        cargar_texto(RepoMemoria(), CLIENTE, TEXTO, processor_que_falla(RuntimeError("x")))
    repo = RepoMemoria()
    repo.soporta_pendientes = False                                  # Sheets
    with pytest.raises(ServicioNoDisponible):
        cargar_texto(repo, CLIENTE, TEXTO, processor_que_falla(RuntimeError("x")), clave_envio="k")


def test_ia_que_no_entendio_no_crea_pendiente():
    repo = RepoMemoria()
    with pytest.raises(ErrorProcesamiento):
        cargar_texto(repo, CLIENTE, f"{TEXTO}\nnafta 20 lucas", make_processor([gasto(0)], NOW), clave_envio="k")
    assert repo.creadas == []


def test_si_tampoco_se_puede_guardar_la_pendiente_avisa():
    repo = RepoMemoria()
    repo.crear_pendiente = lambda *a, **k: (_ for _ in ()).throw(OSError("base caída"))
    with pytest.raises(RuntimeError, match="no se pudo guardar la carga para más tarde"):
        cargar_texto(repo, CLIENTE, TEXTO, processor_que_falla(RuntimeError("x")), clave_envio="k")


def test_carga_normal_sigue_igual():
    repo = RepoMemoria()
    res = cargar_texto(repo, CLIENTE, TEXTO, make_processor([gasto(0)], NOW), clave_envio="k")
    assert res.movimientos == 1 and res.pendiente_id is None and repo.creadas == []


# ---------- El bot procesa las pendientes ----------
def test_procesa_con_la_hora_original():
    repo = RepoMemoria([pendiente()])
    proc = make_processor([gasto(0)], NOW)
    res = pend.procesar_pendientes(repo, proc, 10, log=lambda l: None)
    assert (res.procesadas, res.siguen, res.errores) == (1, 0, 0)
    (pid, filas, meta), = repo.completadas
    assert pid == 1 and meta is None
    fila = dict(zip(COLUMNAS_FILA, filas[0]))
    assert fila["Fecha_Movimiento"] == "2026-12-24"                    # el día en que lo cargó, no el de hoy
    assert str(fila["Cargado_En"]).startswith("2026-12-24 21:10:33")  # y la hora original
    assert proc.llm_parser.received == [{"id": 0, "texto": TEXTO}]


def test_procesada_otro_dia_usa_la_cotizacion_del_dia_en_que_se_cargo():
    """Cargada el 24/12, procesada el 25/12 (NOW): el dólar es el del 24/12, no el de hoy."""
    from datetime import date
    from tests.test_correcciones import compra
    repo = RepoMemoria([pendiente(1, "compré 100 dólares blue")])
    proc = make_processor([compra(0, "Dolar Blue", "blue")], NOW,
                          current={"blue": 1600},                                  # hoy, 25/12
                          historical={("blue", date(2026, 12, 24)): 1450,          # el día de la carga
                                      ("blue", date(2026, 12, 25)): 1600})
    assert pend.procesar_pendientes(repo, proc, 10, log=lambda l: None).procesadas == 1
    fila = dict(zip(COLUMNAS_FILA, repo.completadas[0][1][0]))
    assert fila["Fecha_Movimiento"] == "2026-12-24"
    assert fila["Cotizacion_Compra"] == 1450 and fila["Cantidad_Activo"] == 100
    assert fila["Monto"] == -145000                                                # 100 × 1450, no × 1600


def test_si_la_ia_sigue_caida_la_devuelve_y_corta():
    repo = RepoMemoria([pendiente(1), pendiente(2)])
    res = pend.procesar_pendientes(repo, processor_que_falla(RuntimeError(ERROR_CADENA)), 10,
                                   reintentar_en_min=60, log=lambda l: None)
    assert res.cortado and (res.procesadas, res.siguen) == (0, 1)
    assert [d[0] for d in repo.devueltas] == [1] and repo.devueltas[0][2] == 60
    assert [p.id for p in repo.cola] == [2]                          # la segunda ni se tomó


def test_si_la_ia_no_entendio_la_devuelve_y_sigue_con_la_proxima():
    repo = RepoMemoria([pendiente(1), pendiente(2, "nafta 20 lucas")])
    proc = make_processor([], NOW)
    respuestas = iter([[gasto(5)], [gasto(0)]])                      # la primera devuelve un id que no existe
    proc.llm_parser.parse_batch = lambda items: next(respuestas)
    res = pend.procesar_pendientes(repo, proc, 10, log=lambda l: None)
    assert (res.procesadas, res.siguen, res.cortado) == (1, 1, False)
    assert repo.devueltas[0][:2] == (1, "la IA no entendió la carga") and repo.completadas[0][0] == 2


def test_si_otro_proceso_la_termino_no_se_guarda_dos_veces():
    repo = RepoMemoria([pendiente(1)])
    repo.ya_tomada = {1}
    res = pend.procesar_pendientes(repo, make_processor([gasto(0)], NOW), 10, log=lambda l: None)
    assert (res.procesadas, res.siguen, res.errores) == (0, 0, 0) and repo.completadas == []


def test_respeta_el_limite():
    repo = RepoMemoria([pendiente(i) for i in range(1, 6)])
    proc = make_processor([gasto(0)], NOW)
    assert pend.procesar_pendientes(repo, proc, 3, log=lambda l: None).procesadas == 3
    assert len(repo.cola) == 2


def test_error_inesperado_cuenta_como_error_y_la_devuelve():
    repo = RepoMemoria([pendiente(1)])
    repo.completar_pendiente = lambda *a: (_ for _ in ()).throw(OSError("se cortó la conexión"))
    res = pend.procesar_pendientes(repo, make_processor([gasto(0)], NOW), 10, log=lambda l: None)
    assert res.errores == 1 and repo.devueltas[0][:2] == (1, "OSError")


# ---------- Los logs nunca muestran el texto ni el monto ----------
def test_el_log_no_muestra_el_texto_ni_el_monto():
    lineas = []
    repo = RepoMemoria([pendiente(1, "súper coto 15 lucas"), pendiente(2, "nafta 20000")])
    proc = make_processor([], NOW)
    resultados = iter([[gasto(0, "Super Coto", 15000)], RuntimeError(ERROR_CADENA)])

    def ia(items):
        print(f"[DEBUG] la IA recibió: {items[0]['texto']}")      # aunque algo imprima el texto, se tapa
        r = next(resultados)
        if isinstance(r, Exception):
            raise r
        return r
    proc.llm_parser.parse_batch = ia
    pend.procesar_pendientes(repo, proc, 10, log=lineas.append)
    log = "\n".join(lineas) + "\n" + "\n".join(d[1] for d in repo.devueltas)
    for prohibido in ("súper coto 15 lucas", "nafta 20000", "15 lucas", "15000", "20000", "Super Coto"):
        assert prohibido not in log
    assert "#1" in log and "#2" in log and pend.TAPADO in log


def test_motivo_seguro_solo_dice_modelos_y_causas():
    motivo = pend.motivo_seguro(ServicioNoDisponible("Error de la IA: " + ERROR_CADENA))
    assert motivo == ("ningún modelo respondió: groq/openai/gpt-oss-120b HTTP 429; "
                      "gemini/gemini-3.8-flash HTTP 504; openrouter/z-ai/glm-5.3:free demora")
    assert "lucas" not in motivo and "15000" not in motivo


@pytest.mark.parametrize("error,esperado", [
    (ServicioNoDisponible("No hay ningún modelo de IA con clave configurada (GEMINI_API_KEY)."),
     "sin claves de IA configuradas"),
    (ServicioNoDisponible("Sin cotización (no hay cotización 'blue' para el 2026-12-24): no se guarda nada."),
     "sin cotización del día"),
    (ServicioNoDisponible("La IA no devolvió resultados (¿caída o límite de uso?)."), "la IA no devolvió resultados"),
    (ErrorProcesamiento("Resultado de la IA inválido (súper 15 lucas): no se guarda nada."),
     "la IA no entendió la carga"),
    (KeyError("súper 15 lucas"), "KeyError"),
])
def test_motivo_seguro_con_vocabulario_fijo(error, esperado):
    assert pend.motivo_seguro(error) == esperado


# ---------- Textos para el usuario ----------
def test_texto_igual_a_una_pendiente():
    lista = [pendiente(1, "Súper  15 lucas\n"), CargaPendiente(2, 5, "café 3000", CARGADO, estado="procesada")]
    assert pend.pendiente_igual("súper 15 lucas", lista).id == 1
    assert pend.pendiente_igual("café 3000", lista) is None              # la procesada ya no cuenta
    assert pend.pendiente_igual("súper 16 lucas", lista) is None


def test_mensajes_con_la_hora_argentina():
    utc = CARGADO.astimezone(timezone.utc)
    assert "(24/12 21:10)" in pend.mensaje_pendiente(utc) and "Guardamos tu carga" in pend.mensaje_pendiente(utc)
    p = CargaPendiente(1, 5, TEXTO, utc, estado="procesada", movimientos=2)
    assert pend.mensaje_procesada(p) == "✅ Se procesó tu carga pendiente del 24/12 21:10: 2 movimientos guardados."


# ---------- Bot ----------
def test_bot_sin_base_no_procesa_pendientes():
    import main
    assert main.procesar_cargas_pendientes(object()) == 0


# ---------- Sin monto no se guarda nada ("asdf" se guardó como "$ 0") ----------
def sin_monto(amount, id_=0):
    r = gasto(id_, "Asdf")
    r.update({"amount": amount, "categoria": "Gastos Hormiga"})
    return r


@pytest.mark.parametrize("amount", [0, 0.0, None, "", "asdf", "0"])
def test_movimiento_sin_monto_no_se_guarda(amount):
    from src.logic.processor import MENSAJE_SIN_MONTO
    with pytest.raises(ErrorProcesamiento) as e:
        make_processor([sin_monto(amount)], NOW).process_batch([["asdf"]])
    assert str(e.value) == MENSAJE_SIN_MONTO
    assert not isinstance(e.value, ServicioNoDisponible)            # no queda pendiente: la IA respondió


def test_si_una_linea_no_tiene_monto_no_se_guarda_ninguna():
    with pytest.raises(ErrorProcesamiento, match="Falta el monto"):
        make_processor([gasto(0), sin_monto(0, id_=1)], NOW).process_batch([[TEXTO], ["asdf"]])


def test_cedear_sin_monto_ni_precio_no_se_guarda():
    from tests.test_correcciones import compra
    r = {**compra(0, "CEDEAR", None, monto=0, moneda="ARS"), "simbolo": "AAPL", "cantidad": 10}
    with pytest.raises(ErrorProcesamiento, match="Falta el monto"):
        make_processor([r], NOW).process_batch([["compré 10 cedears de apple"]])


def test_en_la_app_sin_monto_no_guarda_ni_deja_pendiente():
    repo = RepoMemoria()
    with pytest.raises(ErrorProcesamiento, match="Falta el monto"):
        cargar_texto(repo, CLIENTE, "asdf", make_processor([sin_monto(0)], NOW), clave_envio="k")
    assert repo.guardados == [] and repo.creadas == []


def test_en_la_app_sin_monto_el_diccionario_no_anota_nada():
    from tests.test_jerga import RepoMem, YO
    repo = RepoMem()
    with pytest.raises(ErrorProcesamiento):
        cargar_texto(repo, YO, "asdf", make_processor([sin_monto(0)], NOW), modo_diccionario="sombra")
    assert repo.filas == {} and repo.diaria == {} and repo.movimientos == []


def test_pendiente_sin_monto_no_se_completa():
    repo = RepoMemoria([pendiente(1, "asdf")])
    res = pend.procesar_pendientes(repo, make_processor([sin_monto(0)], NOW), 10, log=lambda l: None)
    assert repo.completadas == [] and repo.devueltas[0][:2] == (1, "falta el monto") and res.siguen == 1


def test_bot_sin_monto_no_borra_el_borrador():
    from types import SimpleNamespace
    from src.app import FinanceApp
    from src.data.sheets import RepositorioSheets
    from tests.test_capa_datos import FakeHoja
    hoja = FakeHoja(borrador=[["asdf"]])
    repo = RepositorioSheets(gspread_client=object(), hoja_factory=lambda _: hoja)
    with pytest.raises(ErrorProcesamiento, match="Falta el monto"):
        FinanceApp(custom_config=SimpleNamespace(SHEET_NAME="H1"), repo=repo,
                   cliente=Cliente(email="a@x.com", sheet_id="H1"), borrador=hoja,
                   processor=make_processor([sin_monto(0)], NOW)).run()
    assert hoja.escritos == [] and not hoja.limpiado


@pytest.mark.parametrize("monto", [0, "", None, "0,00"])
def test_la_base_tampoco_guarda_un_movimiento_sin_monto(monto):
    from src.data.postgres import RepositorioPostgres

    class Cursor:
        llamado = False

        def executemany(self, *a):
            Cursor.llamado = True
    fila = ["2026-12-25 18:22:59", "2026-12-25", "Asdf", "Gastos Hormiga", monto, "2026-12", "", "", "", ""]
    with pytest.raises(ValueError, match="sin monto"):
        RepositorioPostgres._insertar_movimientos(Cursor(), 5, [fila], "app")
    assert not Cursor.llamado


# ---------- main.py --solo-pendientes ----------
class RepoBot:
    soporta_pendientes = True

    def clientes_activos(self):
        pytest.fail("con --solo-pendientes no se lee la lista de clientes con hoja")


def bot(monkeypatch, repo, errores_pendientes=0):
    import main
    llamadas = []
    monkeypatch.setattr(main, "obtener_repositorio", lambda: repo)
    monkeypatch.setattr(main, "FinanceApp", lambda *a, **k: pytest.fail("no se tocan hojas ni borradores"))
    monkeypatch.setattr(main, "procesar_cargas_pendientes", lambda r: llamadas.append(r) or errores_pendientes)
    return main, llamadas


def test_solo_pendientes_no_toca_hojas_ni_borradores(monkeypatch):
    repo = RepoBot()
    main, llamadas = bot(monkeypatch, repo)
    assert main.run_automation(["--solo-pendientes"]) == 0
    assert llamadas == [repo]


def test_solo_pendientes_con_error_sale_con_error(monkeypatch):
    main, _ = bot(monkeypatch, RepoBot(), errores_pendientes=1)
    assert main.run_automation(["--solo-pendientes"]) == 1


def test_solo_pendientes_sin_base_avisa_y_sale_con_error(monkeypatch, capsys):
    repo = RepoBot()
    repo.soporta_pendientes = False
    main, llamadas = bot(monkeypatch, repo)
    assert main.run_automation(["--solo-pendientes"]) == 1 and llamadas == []
    assert "DATA_BACKEND=postgres" in capsys.readouterr().out


def test_sin_opcion_procesa_hojas_y_despues_pendientes(monkeypatch):
    import main
    orden = []

    class Repo(RepoBot):
        def clientes_activos(self):
            return [Cliente(email="h@x.com", sheet_id="HOJA1")]

    class App:
        def __init__(self, *a, **k):
            pass

        def run(self):
            orden.append("hoja")
    monkeypatch.setattr(main, "obtener_repositorio", lambda: Repo())
    monkeypatch.setattr(main, "FinanceApp", App)
    monkeypatch.setattr(main, "Settings", lambda: type("S", (), {})())
    monkeypatch.setattr(main, "procesar_cargas_pendientes", lambda r: orden.append("pendientes") or 0)
    assert main.run_automation([]) == 0 and orden == ["hoja", "pendientes"]
