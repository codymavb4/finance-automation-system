"""
Historial con editar y borrar (pestaña Historial del dashboard).

- La tabla tiene, por fila, los botones Editar y Borrar. Al tocar uno, debajo de la tabla aparece
  el formulario (o la confirmación) de ese movimiento; nada se guarda sin Guardar o Borrar.
- "Lo que escribiste" muestra el texto original cuando no coincide con la descripción.
- Se lee y se guarda con repo.como_usuario(id): la seguridad por fila de la base solo deja tocar
  los movimientos propios. Las reglas de edición son las mismas que en la API (src/logic/edicion.py).
"""
import unicodedata
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Optional

import pandas as pd
import streamlit as st

from src.logic.formato import pesos
from src.logic.processor import activo_por_simbolo

EDITAR, BORRAR = ":material/edit: Editar", ":material/delete: Borrar"
LIMITE = 500


def _plano(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(base.split())


def texto_si_difiere(m: Dict[str, Any]) -> str:
    """El texto original solo si dice algo distinto de la descripción ("asafo 2000" vs "Asado")."""
    original = (m.get("texto_original") or "").strip()
    return original if original and _plano(original) != _plano(m.get("descripcion")) else ""


def tabla(movimientos: List[Dict[str, Any]]) -> pd.DataFrame:
    filas = []
    for m in movimientos:
        cantidad = m.get("cantidad")
        filas.append({
            "Fecha": m["fecha_movimiento"], "Descripción": m["descripcion"], "Monto": pesos(m["monto"]),
            "Categoría": m["categoria"], "Activo": " ".join(x for x in (m.get("tipo_activo"), m.get("simbolo")) if x),
            "Cantidad": "" if cantidad is None else f"{float(cantidad):g}",
            "Lo que escribiste": texto_si_difiere(m),
            "Acciones": [EDITAR, BORRAR],
        })
    return pd.DataFrame(filas, columns=["Fecha", "Descripción", "Monto", "Categoría", "Activo", "Cantidad",
                                        "Lo que escribiste", "Acciones"])


def accion_de_click(click, ids: List[int]) -> Optional[Dict[str, Any]]:
    """El botón tocado en la tabla (fila y etiqueta) -> qué hacer y con qué movimiento."""
    if click is None or not 0 <= click.row < len(ids) or click.label not in (EDITAR, BORRAR):
        return None
    return {"tipo": "editar" if click.label == EDITAR else "borrar", "id": ids[click.row]}


def _elegir():
    accion = accion_de_click(st.session_state.get("historial_click"), st.session_state.get("historial_ids", []))
    if accion:
        st.session_state["historial_accion"] = accion
        st.session_state.pop("historial_aviso", None)


def _cerrar():
    st.session_state.pop("historial_accion", None)


def _hecho(aviso, al_cambiar: Optional[Callable[[], None]]):
    st.session_state["historial_aviso"] = aviso
    _cerrar()
    if al_cambiar:
        al_cambiar()        # que el dashboard ya lo muestre
    st.rerun()


def _form_editar(repo_usuario, m: Dict[str, Any], categorias: Iterable[str], al_cambiar) -> None:
    from src.logic.edicion import EdicionInvalida, categorias_para, editar_con
    activo = m.get("tipo_activo")
    por_simbolo = activo_por_simbolo(activo) if activo else None
    monto = float(m["monto"])
    caja = st.container(border=True, key=f"edicion_{m['id']}")
    with caja:
        st.markdown(f"**Editar movimiento** · {m['fecha_movimiento']:%d/%m/%Y}")
        if m.get("texto_original"):
            st.caption(f"Lo que escribiste: «{m['texto_original']}»")
        if m.get("precio_fuente"):
            st.caption(f"Monto calculado con el precio de {m['precio_fuente']}. Si cambiás el monto, queda el tuyo.")
        tipo = None
        if activo:
            st.caption(f"{activo}{' ' + m['simbolo'] if m.get('simbolo') else ''} · va siempre a «{m['categoria']}»")
        else:
            # Fuera del formulario: al cambiar el tipo, la lista de categorías cambia en el momento
            tipo = st.segmented_control("Tipo", ["Gasto", "Ingreso"], default="Ingreso" if monto > 0 else "Gasto",
                                        required=True, key=f"historial_tipo_{m['id']}")
    with caja, st.form(key=f"editar_{m['id']}", border=False):
        descripcion = st.text_input("Descripción", value=m["descripcion"], max_chars=120)
        if activo:
            categoria = m["categoria"]
        else:
            opciones = categorias_para(tipo, categorias) or ["Varios"]
            elegida = m["categoria"] if m["categoria"] in opciones else opciones[0]
            categoria = st.selectbox(f"Categoría ({'de ingresos' if tipo == 'Ingreso' else 'de gastos'})", opciones,
                                     index=opciones.index(elegida), key=f"historial_categoria_{m['id']}_{tipo}")
        valor = st.number_input("Monto ($)", min_value=0.01, value=max(abs(monto), 0.01), step=1000.0, format="%.2f")
        fecha = st.date_input("Fecha", value=m["fecha_movimiento"], format="DD/MM/YYYY")
        cantidad = simbolo = None
        if activo:
            actual = abs(float(m["cantidad"])) if m.get("cantidad") is not None else 0.0
            cantidad = st.number_input("Cantidad", min_value=0.0, value=actual, format="%.8g")
        if por_simbolo:
            simbolo = st.text_input("Símbolo", value=m.get("simbolo") or "", max_chars=12)
        with st.container(horizontal=True):
            guardar = st.form_submit_button("Guardar", type="primary")
            cancelar = st.form_submit_button("Cancelar")
    if cancelar:
        _cerrar()
        st.rerun()
    if not guardar:
        return
    signo = (1 if monto > 0 else -1) if activo else (1 if tipo == "Ingreso" else -1)
    pedido = {"descripcion": descripcion, "categoria": categoria, "monto": signo * valor, "fecha_movimiento": fecha}
    if activo and cantidad:
        pedido["cantidad"] = cantidad
    if por_simbolo and simbolo:
        pedido["simbolo"] = simbolo
    try:
        fila = editar_con(repo_usuario, m["id"], pedido, categorias)
    except EdicionInvalida as e:
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"No se pudo guardar ({type(e).__name__}): no se cambió nada.")
        return
    if fila is None:
        _hecho(("warning", "Ese movimiento ya no existe."), al_cambiar)
    _hecho(("success", f"Listo: guardado «{fila['descripcion']}» · {pesos(fila['monto'])}."), al_cambiar)


def _confirmar_borrar(repo_usuario, m: Dict[str, Any], al_cambiar) -> None:
    with st.container(border=True, key=f"borrar_{m['id']}"):
        st.markdown(f"**¿Borrar este movimiento?** {m['fecha_movimiento']:%d/%m/%Y} · {m['descripcion']} · "
                    f"{pesos(m['monto'])}  \nNo se puede deshacer.")
        with st.container(horizontal=True):
            borrar = st.button("Borrar", key="historial_borrar", type="primary", icon=":material/delete:")
            st.button("Cancelar", key="historial_cancelar", on_click=_cerrar)
    if borrar:
        try:
            ok = repo_usuario.borrar_movimiento(m["id"])
        except Exception as e:
            st.error(f"No se pudo borrar ({type(e).__name__}).")
            return
        _hecho(("success", f"Listo: borrado «{m['descripcion']}».") if ok else ("warning", "Ese movimiento ya no existe."),
               al_cambiar)


def render_historial(repo, cliente, categorias: Iterable[str], al_cambiar: Optional[Callable[[], None]] = None) -> None:
    repo_usuario = repo.como_usuario(cliente.id)
    try:
        movimientos = repo_usuario.movimientos_api(limite=LIMITE)
    except Exception as e:
        st.error(f"No se pudo leer el historial ({type(e).__name__}).")
        return
    if not movimientos:
        st.info("Todavía no hay movimientos.")
        return
    st.session_state["historial_ids"] = [m["id"] for m in movimientos]
    st.dataframe(
        tabla(movimientos), width="stretch", hide_index=True, key="historial_tabla",
        column_config={
            "Fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YY", width="small"),
            "Descripción": st.column_config.TextColumn("Descripción", width="medium"),
            "Monto": st.column_config.TextColumn("Monto", width="small"),
            "Lo que escribiste": st.column_config.TextColumn("Lo que escribiste",
                                                             help="El texto original, cuando no coincide con la descripción"),
            "Acciones": st.column_config.ButtonColumn("Acciones", on_click=_elegir, key="historial_click"),
        },
    )
    aviso = st.session_state.pop("historial_aviso", None)
    if aviso:
        getattr(st, aviso[0])(aviso[1])
    accion = st.session_state.get("historial_accion")
    if not accion:
        return
    m = next((x for x in movimientos if x["id"] == accion["id"]), None)
    if m is None:
        _cerrar()
        return
    if accion["tipo"] == "editar":
        _form_editar(repo_usuario, m, categorias, al_cambiar)
    else:
        _confirmar_borrar(repo_usuario, m, al_cambiar)
