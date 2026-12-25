"""La caja de carga con cargas pendientes (parte 4a): la caja real de web_app, sin IA ni base."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from streamlit.testing.v1 import AppTest  # noqa: E402

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

FUENTE = '''
import sys
sys.path.insert(0, {raiz!r})
from datetime import datetime, timezone
import streamlit as st
import src.ui.web_app as w
from src.data.base import CargaPendiente, Cliente
from src.logic.carga import ResultadoCarga

MODO = {modo!r}
CARGADO = datetime(2026, 12, 25, 0, 10, tzinfo=timezone.utc)   # 24/12 21:10 en Argentina
st.session_state.setdefault("llamadas", [])
st.session_state.setdefault("descartadas", [])
st.session_state.setdefault("avisadas", [])
st.session_state.setdefault("reintentadas", [])
st.session_state.setdefault("procesos", [])

class Repo:
    soporta_pendientes = True
    def pendientes_del_usuario(self, cliente):
        lista = []
        if MODO in ("repetida", "lista", "fallida_mixta"):
            lista.append(CargaPendiente(7, 5, "birra 3500", CARGADO))
            lista.append(CargaPendiente(8, 5, "nafta 20k", CARGADO, estado="procesando"))
        if MODO == "procesada":
            lista.append(CargaPendiente(9, 5, "café 3000", CARGADO, estado="procesada", movimientos=1))
        if MODO.startswith("fallida") and 11 not in st.session_state["reintentadas"]:
            lista.append(CargaPendiente(11, 5, "hola", CARGADO, estado="fallida", motivo="no se encontró ningún movimiento"))
        return [p for p in lista if p.id not in st.session_state["descartadas"]
                and p.id not in st.session_state["avisadas"]]
    def descartar_pendiente(self, cliente, pid):
        st.session_state["descartadas"].append(pid)
        return True
    def marcar_avisadas(self, cliente, ids):
        st.session_state["avisadas"].extend(ids)
    def reintentar_fallida(self, cliente, pid):
        st.session_state["reintentadas"].append(pid)
        return True

def procesar(repo, processor, limite, usuario_id=None, modo="bot", ids=None, **k):
    from src.logic.pendientes import ResumenPendientes
    st.session_state["procesos"].append(dict(limite=limite, usuario=usuario_id, modo=modo, ids=ids))
    if MODO == "fallida_otra_vez":
        return ResumenPendientes(fallidas=1)
    if MODO == "fallida_sigue":
        return ResumenPendientes(siguen=1, cortado=True)
    return ResumenPendientes(procesadas=1 if MODO == "abrir_procesa" else 0)

def falsa(repo, cliente, texto, processor, clave_envio=None, **k):
    st.session_state["llamadas"].append((texto, clave_envio))
    if MODO == "pendiente":
        return ResultadoCarga(pendiente_id=41, cargado_en=CARGADO)
    if MODO == "error":
        raise RuntimeError("la IA no entendió")
    if MODO == "sin_monto":
        from src.logic.processor import ErrorProcesamiento, MENSAJE_SIN_MONTO
        raise ErrorProcesamiento(MENSAJE_SIN_MONTO)
    fila = ["2026-12-18 21:00:00", "2026-12-18", "Birra", "Salidas", -3500, "2026-12", "", "", "", "", "", texto]
    return ResultadoCarga(movimientos=1, filas=[fila])

REPO = Repo()
w.cargar_texto = falsa
w.get_repositorio = lambda: REPO
w.get_processor = lambda: None
w.get_setting = lambda k: ""
w._load_data_cached.clear = lambda: None
w.procesar_pendientes = procesar
w.render_carga(Cliente(email="a@b.c", id=5))
if MODO.startswith("abrir"):
    st.markdown("dashboard")
    w.reintentar_pendientes_al_abrir(Cliente(email="a@b.c", id=5))
'''


def app(modo):
    return AppTest.from_string(FUENTE.format(raiz=RAIZ, modo=modo), default_timeout=60).run()


def guardar(at, texto="birra 3500"):
    at.text_area(key="texto_carga").input(texto)
    at.button[0].click().run()          # el primer botón es Guardar (el del formulario)
    return at


def test_ia_caida_muestra_el_aviso_amarillo_y_no_el_error():
    at = guardar(app("pendiente"))
    assert not at.exception and not at.error
    assert "Guardamos tu carga" in at.warning[0].value and "24/12 21:10" in at.warning[0].value
    texto, clave = at.session_state["llamadas"][0]
    assert texto == "birra 3500" and len(clave) == 36           # una clave de envío (uuid) por carga


def test_si_no_se_guardo_nada_el_texto_vuelve_a_la_caja():
    at = guardar(app("error"))
    assert not at.exception
    assert "No se guardó nada" in at.error[0].value
    assert at.text_area(key="texto_carga").value == "birra 3500"


def test_sin_monto_no_se_guarda_y_el_texto_vuelve_a_la_caja():
    at = guardar(app("sin_monto"), "asdf")
    assert not at.exception and not at.success and not at.warning
    assert "No se guardó nada: Falta el monto" in at.error[0].value
    assert at.text_area(key="texto_carga").value == "asdf"


def test_cada_envio_tiene_su_propia_clave():
    at = guardar(app("pendiente"))
    guardar(at)
    claves = [c for _, c in at.session_state["llamadas"]]
    assert len(claves) == 2 and claves[0] != claves[1]             # dos cafés a propósito: dos cargas


def test_recuadro_de_pendientes_con_descartar():
    at = app("lista")
    assert not at.exception
    textos = " ".join(m.value for m in at.markdown)
    assert "Pendientes (2)" in textos and "birra 3500" in textos and "nafta 20k" in textos
    descartar = [b for b in at.button if b.label == "Descartar"]
    assert len(descartar) == 1                                     # la que se está procesando no se descarta
    descartar[0].click().run()
    assert at.session_state["descartadas"] == [7]
    assert "descartada" in at.info[0].value and "Pendientes (1)" in " ".join(m.value for m in at.markdown)


def test_texto_igual_a_una_pendiente_pregunta_antes_de_guardar():
    at = guardar(app("repetida"), "Birra  3500")
    assert not at.exception
    assert "Ya tenés esta carga pendiente. ¿Es otra?" in at.warning[0].value
    assert at.session_state["llamadas"] == []                      # todavía no se cargó nada
    [b for b in at.button if b.label == "Sí, es otra"][0].click().run()
    assert [t for t, _ in at.session_state["llamadas"]] == ["Birra  3500"]


def test_si_no_es_otra_no_se_carga():
    at = guardar(app("repetida"))
    [b for b in at.button if b.label == "No, cancelar"][0].click().run()
    assert at.session_state["llamadas"] == [] and "No se volvió a cargar" in at.info[0].value


def test_procesada_avisa_una_sola_vez():
    at = app("procesada")
    assert not at.exception
    assert "Se procesó tu carga pendiente del 24/12 21:10: 1 movimiento guardado." in at.success[0].value
    assert at.session_state["avisadas"] == [9]
    at.run()
    assert not at.success                                          # en la siguiente corrida ya no aparece


# ---------- Parte 4b ----------
def test_fallida_con_reintentar_y_descartar():
    at = app("fallida")
    assert not at.exception
    textos = " ".join(m.value for m in at.markdown)
    assert "hola" in textos and "no se encontró ningún movimiento" in textos
    assert "Cargas que no se pudieron procesar (1)" in textos and "Pendientes" not in textos
    leyendas = " ".join(c.value for c in at.caption)
    assert "corregilas" in leyendas and "Se procesan solas cuando vuelva la IA" not in leyendas
    assert [b.label for b in at.button if b.label in ("Reintentar", "Descartar")] == ["Reintentar", "Descartar"]
    [b for b in at.button if b.label == "Descartar"][0].click().run()
    assert at.session_state["descartadas"] == [11]


def test_reintentar_la_procesa_en_ese_momento_en_modo_app():
    at = app("fallida")
    [b for b in at.button if b.label == "Reintentar"][0].click().run()
    assert not at.exception and at.session_state["reintentadas"] == [11]
    assert at.session_state["procesos"] == [{"limite": 1, "usuario": 5, "modo": "app", "ids": [11]}]


def test_reintentar_que_vuelve_a_fallar_o_sigue_sin_ia_avisa():
    at = app("fallida_otra_vez")
    [b for b in at.button if b.label == "Reintentar"][0].click().run()
    assert "Volvió a fallar" in at.info[0].value
    at = app("fallida_sigue")
    [b for b in at.button if b.label == "Reintentar"][0].click().run()
    assert "quedó pendiente" in at.info[0].value


def test_al_abrir_reintenta_despues_del_dashboard_una_vez_por_sesion():
    at = app("abrir")
    assert not at.exception
    assert at.session_state["procesos"] == [{"limite": 3, "usuario": 5, "modo": "app", "ids": None}]
    at.run()                                                     # otra recarga de Streamlit en la misma sesión
    guardar(at)
    assert len(at.session_state["procesos"]) == 1                 # no se repite


def test_al_abrir_si_proceso_alguna_recarga_para_mostrar_el_aviso():
    at = app("abrir_procesa")
    assert not at.exception and len(at.session_state["procesos"]) == 1
    assert "dashboard" in [m.value for m in at.markdown]


def _panel(conteo):
    fuente = f"""
import sys
sys.path.insert(0, {RAIZ!r})
from src.ui.admin_panel import render_cargas_pendientes
class Repo:
    soporta_pendientes = True
    def contar_pendientes(self):
        return {conteo!r}
render_cargas_pendientes(Repo())
"""
    return AppTest.from_string(fuente, default_timeout=60).run()


def test_panel_cuenta_pendientes_y_fallidas():
    at = _panel({"pendiente": 4, "procesando": 1, "fallida": 2, "procesada": 9, "procesadas_7d": 3})
    assert not at.exception
    assert [(m.label, m.value) for m in at.metric] == [("Pendientes", "4"), ("En proceso", "1"),
                                                       ("Fallidas", "2"), ("Procesadas (7 días)", "3")]
    assert "2 carga(s) fallida(s)" in at.warning[0].value


def test_panel_sin_fallidas_no_avisa():
    at = _panel({"pendiente": 1})
    assert not at.exception and not at.warning and at.metric[2].value == "0"


def test_solo_pendientes_no_habla_de_fallidas():
    at = app("lista")
    textos = " ".join(m.value for m in at.markdown)
    assert "Pendientes (2)" in textos and "no se pudieron procesar" not in textos


def test_pendientes_y_fallidas_se_distinguen():
    at = app("fallida_mixta")
    assert not at.exception
    textos = [m.value for m in at.markdown]
    titulo_p = next(i for i, t in enumerate(textos) if "Pendientes (2)" in t)
    titulo_f = next(i for i, t in enumerate(textos) if "Cargas que no se pudieron procesar (1)" in t)
    birra = next(i for i, t in enumerate(textos) if "birra 3500" in t)
    hola = next(i for i, t in enumerate(textos) if "hola" in t and "·" in t)
    assert titulo_p < birra < titulo_f < hola                      # cada carga bajo su título
    leyendas = " ".join(c.value for c in at.caption)
    assert "Se procesan solas" in leyendas and "corregilas" in leyendas
