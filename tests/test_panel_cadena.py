"""Panel de la cadena de modelos (IA que se repara sola, parte 3), con AppTest y una base falsa."""
import os

from streamlit.testing.v1 import AppTest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

FUENTE = '''
import sys
sys.path.insert(0, __RAIZ__)
from datetime import datetime, timezone
import streamlit as st
from src.data.base import CadenaCambio
from src.logic import cadena_ia, modelos_ia
from src.ui.panel_cadena import render_cadena_ia

AHORA = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
if "filas" not in st.session_state:
    bot, _ = cadena_ia.semilla("bot", ["groq/a", "gemini/b", "openrouter/c:free"], "MODELOS_IA")
    app, _ = cadena_ia.semilla("app", ["groq/a", "gemini/b"], "MODELOS_IA_APP")
    st.session_state.filas = cadena_ia.agregar_candidatos(bot + app, ["bot", "app"], ["groq/cand"])
    st.session_state.historial = []
    st.session_state.olvidos = 0


class Repo:
    soporta_modelos_ia = True

    def modelos_ia(self):
        return list(st.session_state.filas)

    def historial_cambios_ia(self, limite=30):
        return list(reversed(st.session_state.historial))

    def ultimos_chequeos_ia(self, dias=7):
        return [dict(creado_en=AHORA, corrida="1", modo="bot", modelo="groq/a", aprobado=False, aciertos=0,
                     total=8, mediana_ms=None, causa="HTTP 429", reintentado=True)]

    def cambiar_cadena_ia(self, operar, revertir_desde=None):
        filas, cambio = operar(list(st.session_state.filas))
        nuevo = len(st.session_state.historial) + 1
        cambio.id, cambio.creado_en = nuevo, AHORA
        if revertir_desde:
            for c in st.session_state.historial:
                if c.modo == revertir_desde[0] and c.id >= revertir_desde[1] and c.revertido_en is None:
                    c.revertido_en, c.revertido_por = AHORA, nuevo
        st.session_state.filas = filas
        st.session_state.historial.append(cambio)
        return nuevo


def contar():
    st.session_state.olvidos += 1


modelos_ia.olvidar_cadena = contar
render_cadena_ia(Repo(), ahora=AHORA, permitido=lambda m: m.startswith("groq/") or m.endswith(":free"))
'''


def app():
    return AppTest.from_string(FUENTE.replace("__RAIZ__", repr(RAIZ)), default_timeout=60).run()


def orden(at, modo="bot"):
    from src.logic import cadena_ia
    return cadena_ia.orden(at.session_state["filas"], modo)


def en_orden(at):
    """Los elementos de la página en el orden en que se ven: (tipo, clave o texto)."""
    salida = []

    def recorrer(nodo):
        for hijo in getattr(nodo, "children", {}).values():
            tipo = type(hijo).__name__
            if tipo in ("Button", "TextInput", "Success", "Error", "Warning", "Info"):
                salida.append((tipo, getattr(hijo, "key", None) if tipo in ("Button", "TextInput") else hijo.value))
            recorrer(hijo)
    recorrer(at._tree)
    return salida


def posicion(elementos, tipo, clave=None):
    return next(i for i, (t, c) in enumerate(elementos) if t == tipo and (clave is None or c == clave))


def boton(at, clave):
    return next(b for b in at.button if b.key == clave)


def test_muestra_las_dos_cadenas_candidatos_y_chequeos():
    at = app()
    assert not at.exception
    tablas = [t.value for t in at.dataframe]
    assert tablas[0]["Modelo"].tolist() == ["groq/a", "gemini/b", "openrouter/c:free"]      # bot
    assert tablas[1]["Modelo"].tolist() == ["groq/cand"]                                     # candidatos bot
    assert tablas[2]["Modelo"].tolist() == ["groq/a", "gemini/b"]                            # app
    assert "⚠️ HTTP 429" in tablas[-1]["Resultado"].tolist()                                 # últimos chequeos
    assert [s.value for s in at.subheader] == ["Cadena de modelos", "Historial de cambios", "Últimos chequeos"]


def test_nada_se_guarda_sin_confirmar_y_cancelar_no_cambia_nada():
    at = app()
    boton(at, "bajar_bot").click().run()
    assert orden(at) == ["groq/a", "gemini/b", "openrouter/c:free"] and at.session_state["historial"] == []
    previa = " ".join(m.value for m in at.markdown)
    assert "Antes: `groq/a, gemini/b, openrouter/c:free`" in previa and "Después: `gemini/b, groq/a, openrouter/c:free`" in previa
    boton(at, "cancelar_cadena").click().run()
    assert at.session_state["historial"] == [] and not any(b.key == "confirmar_cadena" for b in at.button)


def test_confirmar_guarda_avisa_y_la_app_toma_la_cadena_enseguida():
    at = app()
    boton(at, "bajar_bot").click().run()
    boton(at, "confirmar_cadena").click().run()
    assert not at.exception
    assert orden(at) == ["gemini/b", "groq/a", "openrouter/c:free"]
    c, = at.session_state["historial"]
    assert (c.autor, c.accion, c.motivo) == ("panel", "manual", "bajó al lugar 2 (a mano)")
    assert at.session_state["olvidos"] == 1                                       # borró la memoria de 10 min
    assert at.success[0].value == "Listo: cambio #1 guardado. El bot la usa desde su próxima corrida."


def test_sacar_pide_escribir_el_modo():
    at = app()
    boton(at, "sacar_bot").click().run()
    assert boton(at, "confirmar_cadena").disabled
    at.text_input(key="confirmar_cadena_texto").set_value("app").run()
    assert boton(at, "confirmar_cadena").disabled                                 # otro modo no vale
    at.text_input(key="confirmar_cadena_texto").set_value("bot").run()
    boton(at, "confirmar_cadena").click().run()
    assert orden(at) == ["gemini/b", "openrouter/c:free"]


def test_la_cadena_nunca_queda_vacia():
    at = app()
    at.selectbox(key="modelo_cadena_app").set_value("groq/a").run()
    boton(at, "sacar_app").click().run()
    at.text_input(key="confirmar_cadena_texto").set_value("app").run()
    boton(at, "confirmar_cadena").click().run()
    at.selectbox(key="modelo_cadena_app").set_value("gemini/b").run()
    boton(at, "sacar_app").click().run()
    assert "quedaría sin ningún modelo activo" in at.error[0].value
    assert not any(b.key == "confirmar_cadena" for b in at.button)


def test_volver_atras_deshace_tambien_los_posteriores():
    at = app()
    boton(at, "bajar_bot").click().run()
    boton(at, "confirmar_cadena").click().run()                                   # #1
    at.selectbox(key="modelo_cadena_bot").set_value("openrouter/c:free").run()
    boton(at, "sacar_bot").click().run()
    at.text_input(key="confirmar_cadena_texto").set_value("bot").run()
    boton(at, "confirmar_cadena").click().run()                                   # #2
    assert orden(at) == ["gemini/b", "groq/a"]
    boton(at, "volver_1").click().run()
    assert "Esto también deshace: #2" in at.warning[0].value
    at.text_input(key="confirmar_cadena_texto").set_value("bot").run()
    boton(at, "confirmar_cadena").click().run()
    assert orden(at) == ["groq/a", "gemini/b", "openrouter/c:free"]
    h = at.session_state["historial"]
    assert [(c.id, c.revertido_por) for c in h] == [(1, 3), (2, 3), (3, None)] and h[2].accion == "volver_atras"
    assert not any(b.key in ("volver_1", "volver_2") for b in at.button)          # ya revertidos
    assert "~~" in " ".join(m.value for m in at.markdown)


def test_si_la_cadena_cambio_mientras_mirabas_no_se_guarda():
    from src.logic import cadena_ia
    at = app()
    boton(at, "bajar_bot").click().run()
    filas, _ = cadena_ia.sacar(at.session_state["filas"], "bot", "gemini/b", None)   # "el chequeo" cambió la cadena
    at.session_state["filas"] = filas
    at.run()
    assert "La cadena cambió mientras mirabas" in at.warning[0].value
    assert not any(b.key == "confirmar_cadena" for b in at.button) and at.session_state["historial"] == []


def test_sumar_candidato_pago_no_se_puede():
    at = app()
    at.text_input(key="nuevo_candidato_bot").set_value("openrouter/org/pago").run()
    boton(at, "sumar_bot").click().run()
    assert "Solo se pueden sumar candidatos gratis" in at.error[0].value
    at.text_input(key="nuevo_candidato_bot").set_value("groq/otro").run()
    boton(at, "sumar_bot").click().run()
    boton(at, "confirmar_cadena").click().run()
    assert any(f.modelo == "groq/otro" and f.estado == "candidato" for f in at.session_state["filas"])


def test_sin_base_no_muestra_nada():
    at = AppTest.from_string(f"""
import sys
sys.path.insert(0, {RAIZ!r})
from src.ui.panel_cadena import render_cadena_ia
class Hoja:
    pass
render_cadena_ia(Hoja())
""", default_timeout=60).run()
    assert not at.exception and not at.subheader


def test_los_mensajes_salen_al_lado_de_la_accion():
    at = app()
    boton(at, "bajar_bot").click().run()
    e = en_orden(at)
    assert posicion(e, "Button", "sacar_bot") < posicion(e, "Button", "confirmar_cadena") < posicion(e, "TextInput", "nuevo_candidato_bot")
    boton(at, "confirmar_cadena").click().run()
    e = en_orden(at)                                                  # el resultado, debajo de los botones de bot
    assert posicion(e, "Button", "sacar_bot") < posicion(e, "Success") < posicion(e, "TextInput", "nuevo_candidato_bot")
    at.text_input(key="nuevo_candidato_bot").set_value("openrouter/org/pago").run()
    boton(at, "sumar_bot").click().run()
    e = en_orden(at)                                                  # el error, debajo de Sumar candidato
    assert posicion(e, "Button", "sumar_bot") < posicion(e, "Error") < posicion(e, "Button", "subir_app")
    boton(at, "volver_1").click().run()
    e = en_orden(at)                                                  # volver atrás, debajo de su cambio
    assert posicion(e, "Button", "volver_1") < posicion(e, "Button", "confirmar_cadena")
    assert posicion(e, "Button", "sumar_app") < posicion(e, "Button", "confirmar_cadena")


def test_confirmar_se_habilita_sin_apretar_enter():
    at = app()
    boton(at, "sacar_bot").click().run()
    assert at.text_input(key="confirmar_cadena_texto").proto.live_debounce_ms > 0   # manda lo escrito al dejar de tipear


def test_el_aviso_dice_bot_o_app_segun_la_pestana():
    at = app()
    boton(at, "bajar_app").click().run()
    boton(at, "confirmar_cadena").click().run()
    assert at.success[0].value == "Listo: cambio #1 guardado. La app ya usa la cadena nueva."
    assert at.tabs[1].success and not at.tabs[0].success
