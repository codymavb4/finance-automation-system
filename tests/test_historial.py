"""Historial con editar y borrar (src/ui/historial.py), con AppTest y una base falsa."""
import os
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from src.ui.historial import BORRAR, EDITAR, accion_de_click, texto_si_difiere

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

FUENTE = '''
import sys
sys.path.insert(0, __RAIZ__)
from datetime import date
from decimal import Decimal
import streamlit as st
from src.data.base import Cliente
from src.ui.historial import render_historial

if "movs" not in st.session_state:
    base = dict(tipo_activo=None, simbolo=None, cantidad=None, cotizacion=None, precio_fuente=None,
                precio_cotizado_en=None, cargado_en=None, origen="app", editado_en=None)
    st.session_state.movs = [
        dict(base, id=10, fecha_movimiento=date(2026, 12, 20), descripcion="Asado", categoria="Supermercado",
             monto=Decimal("-15000"), texto_original="asafo 15000"),
        dict(base, id=11, fecha_movimiento=date(2026, 12, 21), descripcion="Sueldo", categoria="Ingresos",
             monto=Decimal("400000"), texto_original="sueldo 400000"),
        dict(base, id=12, fecha_movimiento=date(2026, 12, 22), descripcion="Compra BTC", categoria="Ahorro e Inversion",
             monto=Decimal("-950000"), tipo_activo="Crypto", simbolo="BTC", cantidad=Decimal("0.01"),
             cotizacion=Decimal("95000000"), texto_original="compré 0.01 BTC", precio_fuente="CriptoYa, 14:03"),
    ]
    st.session_state.bloqueos, st.session_state.cambios = [], 0


class Repo:
    def como_usuario(self, ident):
        assert ident == 77
        return self

    def movimientos_api(self, limite=50):
        return sorted(st.session_state.movs, key=lambda m: (m["fecha_movimiento"], m["id"]), reverse=True)

    def editar_movimiento(self, ident, operar):
        m = next((x for x in st.session_state.movs if x["id"] == ident), None)
        if m is None:
            return None
        cambios, bloqueo = operar(dict(m))
        m.update(cambios)
        if bloqueo:
            st.session_state.bloqueos.append(bloqueo)
        return dict(m)

    def borrar_movimiento(self, ident):
        antes = len(st.session_state.movs)
        st.session_state.movs = [m for m in st.session_state.movs if m["id"] != ident]
        return len(st.session_state.movs) < antes


def avisar():
    st.session_state.cambios += 1


render_historial(Repo(), Cliente("a@prueba.invalid", id=77), {"Supermercado", "Salidas", "Ingresos", "Varios"},
                 al_cambiar=avisar)
'''


def app(accion=None):
    at = AppTest.from_string(FUENTE.replace("__RAIZ__", repr(RAIZ)), default_timeout=60)
    if accion:
        at.session_state["historial_accion"] = accion
    return at.run()


def boton(at, etiqueta):
    return next(b for b in at.button if b.label == etiqueta)


def mov(at, ident):
    return next(m for m in at.session_state["movs"] if m["id"] == ident)


def test_click_en_la_tabla():
    ids = [12, 11, 10]
    assert accion_de_click(SimpleNamespace(row=2, label=EDITAR), ids) == {"tipo": "editar", "id": 10}
    assert accion_de_click(SimpleNamespace(row=0, label=BORRAR), ids) == {"tipo": "borrar", "id": 12}
    assert accion_de_click(SimpleNamespace(row=5, label=EDITAR), ids) is None
    assert accion_de_click(None, ids) is None


def test_texto_original_solo_si_difiere():
    assert texto_si_difiere({"texto_original": "asafo 15000", "descripcion": "Asado"}) == "asafo 15000"
    assert texto_si_difiere({"texto_original": "Súper", "descripcion": "super"}) == ""
    assert texto_si_difiere({"texto_original": None, "descripcion": "x"}) == ""


def test_la_tabla_con_lo_ultimo_primero_y_el_texto_original():
    at = app()
    assert not at.exception
    t = at.dataframe[0].value
    assert t["Descripción"].tolist() == ["Compra BTC", "Sueldo", "Asado"]
    assert t["Lo que escribiste"].tolist() == ["compré 0.01 BTC", "sueldo 400000", "asafo 15000"]
    assert list(t["Acciones"].tolist()[0]) == [EDITAR, BORRAR]


def test_editar_la_categoria_guarda_avisa_y_bloquea_la_palabra():
    at = app({"tipo": "editar", "id": 10})
    assert "asafo 15000" in " ".join(c.value for c in at.caption)
    at.selectbox[0].set_value("Salidas")
    boton(at, "Guardar").click().run()
    assert not at.exception
    assert mov(at, 10)["categoria"] == "Salidas" and at.session_state["cambios"] == 1
    assert at.session_state["bloqueos"][0]["concepto"] == "asafo"
    assert "Listo: guardado «Asado»" in at.success[0].value
    assert not [b for b in at.button if b.label == "Guardar"]                     # se cerró el formulario


def test_las_categorias_siguen_al_tipo():
    at = app({"tipo": "editar", "id": 10})
    assert at.selectbox[0].options == ["Salidas", "Supermercado", "Varios"]       # gasto: sin "Ingresos"
    at.segmented_control[0].set_value("Ingreso").run()
    assert at.selectbox[0].options == ["Ingresos"] and at.selectbox[0].value == "Ingresos"
    at.segmented_control[0].set_value("Gasto").run()
    assert "Ingresos" not in at.selectbox[0].options


def test_pasar_un_gasto_a_ingreso():
    at = app({"tipo": "editar", "id": 10})
    at.segmented_control[0].set_value("Ingreso").run()
    boton(at, "Guardar").click().run()
    m = mov(at, 10)
    assert float(m["monto"]) == 15000 and m["categoria"] == "Ingresos"


def test_un_ingreso_que_quedo_mal_se_corrige_al_guardar():
    at = app({"tipo": "editar", "id": 11})
    at.session_state["movs"][1]["categoria"] = "Compras"          # como el café de la prueba
    at.run()
    assert at.selectbox[0].value == "Ingresos"
    boton(at, "Guardar").click().run()
    assert mov(at, 11)["categoria"] == "Ingresos" and not at.error


def test_editar_un_activo_mantiene_compra_y_recalcula():
    at = app({"tipo": "editar", "id": 12})
    assert not at.selectbox and not at.segmented_control                          # categoría fija
    assert "CriptoYa, 14:03" in " ".join(c.value for c in at.caption)
    at.number_input[0].set_value(1_000_000.0)
    boton(at, "Guardar").click().run()
    m = mov(at, 12)
    assert float(m["monto"]) == -1_000_000 and float(m["cotizacion"]) == 100_000_000 and m["precio_fuente"] is None


def test_cancelar_no_cambia_nada():
    at = app({"tipo": "editar", "id": 10})
    at.selectbox[0].set_value("Salidas")
    boton(at, "Cancelar").click().run()
    assert mov(at, 10)["categoria"] == "Supermercado" and at.session_state["cambios"] == 0


def test_borrar_pide_confirmar():
    at = app({"tipo": "borrar", "id": 11})
    assert "¿Borrar este movimiento?" in " ".join(m.value for m in at.markdown)
    boton(at, "Cancelar").click().run()
    assert len(at.session_state["movs"]) == 3
    at = app({"tipo": "borrar", "id": 11})
    boton(at, "Borrar").click().run()
    assert [m["id"] for m in at.session_state["movs"]] == [10, 12] and "Listo: borrado «Sueldo»" in at.success[0].value
