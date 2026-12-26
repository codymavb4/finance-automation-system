"""
Panel de la cadena de modelos (IA que se repara sola, parte 3), en la pestaña Salud de la IA del admin.

- La cadena de bot y de app, los candidatos y los que están fuera.
- Cambios a mano: subir, bajar, sacar, devolver a su lugar, meter en la cadena, sumar candidato.
- Historial de cambios con "Volver atrás" (deshace también los posteriores de ese modo).
- Resultados de los últimos chequeos.

Nada se guarda con un clic: cada acción muestra antes/después y pide Confirmar. Sacar y Volver atrás
piden además escribir el modo. Si la cadena cambió mientras se miraba, no se guarda nada.
La vista previa y el resultado salen al lado de la acción ("lugar"): debajo de los botones del modo,
debajo de Sumar candidato o debajo del cambio que se vuelve atrás.
Al confirmar se borra la memoria de la cadena (olvidar_cadena): la app la usa enseguida.
"""
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

import streamlit as st

from src.data.base import CadenaCambio, CambioModelo, FilaModelo
from src.logic import cadena_ia
from src.logic.cadena_ia import CambioInvalido

MODOS = (("bot", "Bot"), ("app", "App"))
ESCRIBIR_MODO = ("sacar", "volver_atras")     # las que más cambian la cadena: piden escribir el modo
EFECTO = {"bot": "El bot la usa desde su próxima corrida.", "app": "La app ya usa la cadena nueva."}
ACCIONES = {"semilla": "lista inicial", "al_final": "pasó al final", "vuelve": "volvió a su lugar",
            "entra": "entró", "sale": "salió", "manual": "a mano", "volver_atras": "volver atrás"}
_TZ = "America/Argentina/Buenos_Aires"


def _hora(momento: Optional[datetime]) -> str:
    if momento is None:
        return "—"
    import pytz
    return momento.astimezone(pytz.timezone(_TZ)).strftime("%d/%m %H:%M")


# ---------- Tablas (lógica pura) ----------
def tabla_cadena(filas: Sequence[FilaModelo], modo: str, ahora: datetime) -> List[Dict[str, Any]]:
    idx = {f.modelo: f for f in filas if f.modo == modo}
    activos = 0
    salida = []
    for nombre in cadena_ia.orden(filas, modo):
        f = idx[nombre]
        if f.estado == "activo":
            activos += 1
        salida.append({
            "Lugar": activos if f.estado == "activo" else "al final",
            "Modelo": f.modelo,
            "Estado": "✅ activo" if f.estado == "activo" else "⏬ fallando",
            "Reemplaza a": f.reemplaza or "",
            "Último chequeo": f"{f.ultimo_resultado or 'sin chequeo'} · {_hora(f.ultimo_chequeo)}",
            "Fijado": f"📌 hasta {_hora(f.fijo_hasta)}" if cadena_ia.fijado(f, ahora) else "",
        })
    return salida


def tabla_otros(filas: Sequence[FilaModelo], modo: str) -> List[Dict[str, Any]]:
    otros = sorted((f for f in filas if f.modo == modo and f.estado in ("candidato", "fuera")),
                   key=lambda f: (f.estado != "candidato", f.modelo))
    return [{"Modelo": f.modelo, "Estado": f.estado,
             "Último chequeo": f"{f.ultimo_resultado or 'sin chequeo'} · {_hora(f.ultimo_chequeo)}"} for f in otros]


def tabla_chequeos(chequeos: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"Fecha": _hora(c["creado_en"]), "Modo": c["modo"], "Modelo": c["modelo"],
             "Resultado": "✅ aprobado" if c["aprobado"] else f"⚠️ {c.get('causa') or 'falló'}",
             "Aciertos": f"{c['aciertos']}/{c['total']}",
             "Tiempo (s)": None if c.get("mediana_ms") is None else round(c["mediana_ms"] / 1000, 1),
             "Reintento": "sí" if c.get("reintentado") else ""} for c in chequeos]


def linea_cambio(c: CambioModelo) -> str:
    texto = (f"**#{c.id}** · {_hora(c.creado_en)} · {c.modo} · {ACCIONES.get(c.accion, c.accion)} · "
             f"`{c.modelo}` — {c.motivo} · {'panel' if c.autor == 'panel' else 'chequeo'}")
    if c.revertido_en is not None:
        return f"~~{texto}~~ (revertido por #{c.revertido_por})"
    return texto


def operacion(accion: Dict[str, Any], ahora: datetime, historial: Sequence[CambioModelo],
              permitido: Callable[[str], bool]) -> Callable[[List[FilaModelo]], Any]:
    """La función que hace el cambio sobre la cadena: la misma para la vista previa y para guardar."""
    tipo, modo, modelo = accion["tipo"], accion["modo"], accion.get("modelo")
    if tipo in ("subir", "bajar"):
        return lambda filas: cadena_ia.mover(filas, modo, modelo, tipo == "subir", ahora)
    if tipo == "sacar":
        return lambda filas: cadena_ia.sacar(filas, modo, modelo, ahora)
    if tipo == "devolver":
        return lambda filas: cadena_ia.devolver(filas, modo, modelo, ahora)
    if tipo == "meter":
        return lambda filas: cadena_ia.meter(filas, modo, modelo, ahora)
    if tipo == "sumar":
        return lambda filas: cadena_ia.sumar_candidato(filas, modo, modelo, permitido)
    if tipo == "volver_atras":
        cambio = next((c for c in historial if c.id == accion["cambio_id"]), None)
        if cambio is None:
            raise CambioInvalido(f"No se encontró el cambio #{accion['cambio_id']}.")
        return lambda filas: cadena_ia.volver_atras(filas, cambio, ahora)[:2]
    raise CambioInvalido(f"Acción desconocida: {tipo}.")


# ---------- Interfaz ----------
def _pedir(tipo: str, modo: str, filas: Sequence[FilaModelo], lugar: str, **datos) -> None:
    st.session_state["accion_cadena"] = {"tipo": tipo, "modo": modo, "lugar": lugar,
                                         "firma": cadena_ia.firma(filas, modo), **datos}
    st.session_state.pop("confirmar_cadena_texto", None)
    st.session_state.pop("aviso_cadena", None)


def _cancelar() -> None:
    st.session_state.pop("accion_cadena", None)
    st.session_state.pop("confirmar_cadena_texto", None)


def _zona(lugar, repo, filas, historial, ahora, permitido) -> None:
    """El resultado del último cambio y la vista previa del pendiente, si son de este lugar."""
    aviso = st.session_state.get("aviso_cadena")
    if aviso and aviso[0] == lugar:
        del st.session_state["aviso_cadena"]
        getattr(st, aviso[1])(aviso[2])
    accion = st.session_state.get("accion_cadena")
    if accion and accion.get("lugar") == lugar:
        _vista_previa(accion, repo, filas, historial, ahora, permitido)


def _vista_previa(accion, repo, filas, historial, ahora, permitido) -> None:
    modo = accion["modo"]
    with st.container(border=True, key="vista_previa_cadena"):
        st.markdown(f"**Confirmar cambio en la cadena {modo}**")
        if cadena_ia.firma(filas, modo) != accion["firma"]:
            st.warning("La cadena cambió mientras mirabas (otro cambio o el chequeo). Volvé a elegir la acción.")
            st.button("Cancelar", key="cancelar_cadena", on_click=_cancelar)
            return
        try:
            op = operacion(accion, ahora, historial, permitido)
            _, cambio = op(list(filas))
        except CambioInvalido as e:
            st.error(str(e))
            st.button("Cancelar", key="cancelar_cadena", on_click=_cancelar)
            return
        st.markdown(f"{cambio.motivo}  \nAntes: `{cambio.lista_antes or '(vacía)'}`  \n"
                    f"Después: `{cambio.lista_despues or '(vacía)'}`")
        revertir = None
        if accion["tipo"] == "volver_atras":
            original = next(c for c in historial if c.id == accion["cambio_id"])
            revertir = (modo, original.id)
            despues = cadena_ia.posteriores(historial, original)
            if despues:
                st.warning("Esto también deshace: " + "; ".join(
                    f"#{c.id} {ACCIONES.get(c.accion, c.accion)} {c.modelo}" for c in despues))
            for aviso in cadena_ia.volver_atras(list(filas), original, ahora)[2]:
                st.info(aviso)
        listo = True
        if accion["tipo"] in ESCRIBIR_MODO:
            # live: Confirmar se habilita al dejar de escribir, sin apretar Enter
            texto = st.text_input(f"Escribí {modo} para confirmar", key="confirmar_cadena_texto", live=True)
            listo = texto.strip().lower() == modo
        with st.container(horizontal=True):
            confirmar = st.button("Confirmar", key="confirmar_cadena", type="primary", disabled=not listo)
            st.button("Cancelar", key="cancelar_cadena", on_click=_cancelar)
        if confirmar:
            _guardar(repo, accion, op, revertir)


def _guardar(repo, accion, op, revertir) -> None:
    from src.logic.modelos_ia import olvidar_cadena
    modo, firma_vista, lugar = accion["modo"], accion["firma"], accion["lugar"]

    def operar(frescas):
        if cadena_ia.firma(frescas, modo) != firma_vista:
            raise CadenaCambio()
        return op(frescas)
    try:
        nuevo = repo.cambiar_cadena_ia(operar, revertir_desde=revertir)
    except CadenaCambio:
        st.session_state["aviso_cadena"] = (lugar, "warning", "La cadena cambió mientras mirabas: no se guardó nada. "
                                                       "Volvé a elegir la acción.")
    except CambioInvalido as e:
        st.session_state["aviso_cadena"] = (lugar, "error", str(e))
    except Exception as e:
        st.session_state["aviso_cadena"] = (lugar, "error", f"La base rechazó el cambio ({type(e).__name__}): "
                                                     "no se guardó nada.")
    else:
        olvidar_cadena()   # la próxima carga de cualquier usuario ya usa la cadena nueva
        st.session_state["aviso_cadena"] = (lugar, "success", f"Listo: cambio #{nuevo} guardado. {EFECTO[modo]}")
    _cancelar()
    st.rerun()


def _controles(filas: Sequence[FilaModelo], modo: str, zona: Callable[[str], None]) -> None:
    del_modo = [f for f in filas if f.modo == modo]
    if not del_modo:
        return
    opciones = cadena_ia.orden(filas, modo) + [f.modelo for f in del_modo if f.estado in ("candidato", "fuera")]
    elegido = st.selectbox("Modelo", opciones, key=f"modelo_cadena_{modo}")
    f = next(g for g in del_modo if g.modelo == elegido)
    with st.container(horizontal=True):
        st.button("Subir", key=f"subir_{modo}", icon=":material/arrow_upward:", disabled=f.estado != "activo",
                  on_click=_pedir, args=("subir", modo, filas, f"botones_{modo}"), kwargs={"modelo": elegido})
        st.button("Bajar", key=f"bajar_{modo}", icon=":material/arrow_downward:", disabled=f.estado != "activo",
                  on_click=_pedir, args=("bajar", modo, filas, f"botones_{modo}"), kwargs={"modelo": elegido})
        st.button("Devolver a su lugar", key=f"devolver_{modo}", disabled=f.estado != "fallando",
                  on_click=_pedir, args=("devolver", modo, filas, f"botones_{modo}"), kwargs={"modelo": elegido})
        st.button("Meter en la cadena", key=f"meter_{modo}", disabled=f.estado not in ("candidato", "fuera"),
                  on_click=_pedir, args=("meter", modo, filas, f"botones_{modo}"), kwargs={"modelo": elegido})
        st.button("Sacar", key=f"sacar_{modo}", icon=":material/remove_circle:",
                  disabled=f.estado not in ("activo", "fallando"),
                  on_click=_pedir, args=("sacar", modo, filas, f"botones_{modo}"), kwargs={"modelo": elegido})
    zona(f"botones_{modo}")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.text_input("Sumar candidato (proveedor/modelo)", key=f"nuevo_candidato_{modo}",
                      placeholder="groq/openai/gpt-oss-20b")
        st.button("Sumar", key=f"sumar_{modo}", on_click=lambda: _pedir(
            "sumar", modo, filas, f"sumar_{modo}", modelo=st.session_state.get(f"nuevo_candidato_{modo}", "")))
    zona(f"sumar_{modo}")


def render_cadena_ia(repo, ahora: Optional[datetime] = None, permitido: Optional[Callable[[str], bool]] = None) -> None:
    if not getattr(repo, "soporta_modelos_ia", False):
        return
    ahora = ahora or datetime.now(timezone.utc)
    if permitido is None:
        from src.logic.candidatos_ia import permitido_con
        permitido = permitido_con()
    try:
        filas = repo.modelos_ia()
        historial = repo.historial_cambios_ia(30)
        chequeos = repo.ultimos_chequeos_ia(7)
    except Exception as e:
        st.error(f"No se pudo leer la cadena de modelos: {type(e).__name__}")
        return

    st.subheader("Cadena de modelos")

    def zona(lugar):
        _zona(lugar, repo, filas, historial, ahora, permitido)

    for (modo, etiqueta), tab in zip(MODOS, st.tabs([e for _, e in MODOS])):
        with tab:
            cadena = tabla_cadena(filas, modo, ahora)
            if cadena:
                st.dataframe(cadena, hide_index=True)
            else:
                st.caption("Sin cadena en la base: se usa la variable de respaldo.")
            otros = tabla_otros(filas, modo)
            if otros:
                st.caption("Candidatos y fuera de la cadena")
                st.dataframe(otros, hide_index=True)
            _controles(filas, modo, zona)

    st.subheader("Historial de cambios")
    if not historial:
        st.caption("Todavía no hay cambios.")
    for c in historial:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(linea_cambio(c))
            if c.revertido_en is None and c.cadena_antes is not None and c.id is not None:
                st.button("Volver atrás", key=f"volver_{c.id}", on_click=_pedir,
                          args=("volver_atras", c.modo, filas, f"volver_{c.id}"), kwargs={"cambio_id": c.id})
        zona(f"volver_{c.id}")

    st.subheader("Últimos chequeos")
    if chequeos:
        st.dataframe(tabla_chequeos(chequeos), hide_index=True)
    else:
        st.caption("Sin chequeos en los últimos 7 días.")
    st.divider()
