"""La caja de carga: un solo lugar fijo para el aviso (sin copia gris ni salto mientras procesa la IA)."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from streamlit.testing.v1 import AppTest  # noqa: E402


RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def correr(modo):
    """La caja real de web_app, con la carga reemplazada (sin IA ni base): escribe y aprieta Guardar."""
    at = AppTest.from_string(_fuente({"RAIZ": RAIZ, "MODO": modo}), default_timeout=60).run()
    at.text_area[0].input("birra 3500")
    at.button[0].click().run()
    return at


def _fuente(glob):
    return f'''
import sys
sys.path.insert(0, {glob["RAIZ"]!r})
import streamlit as st
import src.ui.web_app as w
from src.logic.carga import ResultadoCarga
MODO = {glob["MODO"]!r}
def falsa(repo, cliente, texto, processor, **k):
    if MODO == "error":
        raise RuntimeError("la IA no respondió")
    fila = ["2026-12-18 21:00:00", "2026-12-18", "Birra", "Salidas", -3500, "2026-12", "", "", "", "", "", texto]
    return ResultadoCarga(movimientos=1, filas=[fila], metas_sin_monto=["META viaje"] if MODO == "meta" else [])
w.cargar_texto = falsa
w.get_repositorio = w.get_processor = lambda: None
w.get_setting = lambda k: ""
w._load_data_cached.clear = lambda: None
st.markdown("arriba")
w.render_carga(None)
st.markdown("abajo")
'''


def test_guardado_aparece_debajo_del_boton_en_la_caja():
    at = correr("ok")
    assert not at.exception
    assert len(at.text_area) == 1                                   # una sola caja
    assert "Birra" in at.success[0].value and "Salidas" in at.success[0].value
    assert [m.value for m in at.markdown] == ["arriba", "abajo"]   # nada se agrega fuera de la caja


def test_error_queda_en_el_mismo_lugar_y_no_se_guarda():
    at = correr("error")
    assert not at.exception and len(at.text_area) == 1
    assert "No se guardó nada" in at.error[0].value and not at.success


def test_meta_sin_monto_avisa_y_el_movimiento_se_guarda():
    at = correr("meta")
    assert not at.exception
    assert "Birra" in at.success[0].value                           # después del rerun: el guardado
    assert "monto de la meta" in at.warning[0].value                # y el aviso de la meta no se pierde
