import streamlit as st
import sys
import os

# Ajuste de ruta para importar módulos desde el root del proyecto
current_dir = os.path.dirname(os.path.abspath(__file__))
root_path = os.path.abspath(os.path.join(current_dir, "../../"))
if root_path not in sys.path:
    sys.path.insert(0, root_path)

import pandas as pd
from src.services.secrets_helper import is_admin
from src.services.admin_service import alta_cliente, alta_solo_en_base

import importlib
import src.services.admin_service
# FORZAR RECARGA: Para evitar problemas de caché en Streamlit Cloud
importlib.reload(src.services.admin_service)

def render_salud_ia():
    """Paso 4b: cómo vienen los modelos de IA (últimas 24 h contra los 7 días anteriores)."""
    from src.data import obtener_repositorio
    from src.logic import salud_ia

    st.header("🤖 Salud de la IA")
    try:
        resumen = obtener_repositorio().resumen_llamadas_ia()
    except Exception as e:
        st.error(f"No se pudo leer la medición de la IA: {e}")
        return
    if not resumen:
        st.caption("Todavía no hay llamadas medidas (se miden con DATA_BACKEND=postgres).")
        return

    for aviso in salud_ia.avisos(resumen):
        st.warning(f"⚠️ {aviso}")

    filas = []
    for m in salud_ia.tabla_por_modelo(resumen):
        for periodo, etiqueta in (("ultimas_24h", "Últimas 24 h"), ("previos_7d", "7 días anteriores")):
            f = m[periodo]
            if f:
                filas.append({"Modelo": m["modelo"], "Período": etiqueta, "Llamadas": f["llamadas"],
                              "Errores": f["errores"], "JSON inválido": f["json_invalido"],
                              "Mediana (s)": round((f["mediana_ms"] or 0) / 1000, 1)})
    st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)


def render_diccionario():
    """Paso 6: diccionario de jerga. En modo sombra, cuánto hubiera acertado contra la IA."""
    from src.data import obtener_repositorio
    from src.logic import jerga
    from src.logic.formato import escapar_markdown, porcentaje
    from src.services.secrets_helper import get_setting

    modo = jerga.modo_diccionario(get_setting("DICCIONARIO_MODO"))
    st.header("📖 Diccionario de jerga")
    st.caption("Modo **sombra**: todo va a la IA; el diccionario aprende y se compara con ella."
               if modo == "sombra" else "Modo **activo**: lo conocido se resuelve sin llamar a la IA.")
    repo = obtener_repositorio()
    try:
        cifras = jerga.cifras_panel(repo.resumen_jerga())
        entradas = repo.listar_jerga()
        para_compartir = repo.jerga_para_compartir()
    except Exception as e:
        st.error(f"No se pudo leer el diccionario: {type(e).__name__}")
        return

    # Streamlit no refresca solo: si las cargas se hacen en otra pestaña, esta pantalla queda vieja
    col_hora, col_boton = st.columns([3, 1])
    col_hora.caption(f"Datos leídos a las {hora_de_lectura()}")
    if col_boton.button("🔄 Actualizar", key="jerga_actualizar", width="stretch"):
        st.rerun()

    def pct(valor):
        return "—" if valor is None else porcentaje(valor, 1)

    for etiqueta, clave in (("Últimos 7 días", "7d"), ("Total", "total")):
        c = cifras[clave]
        st.markdown(f"**{etiqueta}**")
        col1, col2, col3 = st.columns(3)
        col1.metric("Hubiera acertado (sombra)", f"{c['aciertos']} de {c['aciertos'] + c['fallos']}",
                    delta=pct(c["acierto_pct"]) if c["acierto_pct"] is not None else None,
                    delta_color="off", delta_arrow="off",
                    help="Movimientos con concepto conocido: el diccionario daba la misma categoría, tipo y monto que la IA.")
        col2.metric("Resueltos sin IA (activo)", c["resueltos_sin_ia"],
                    delta=pct(c["resueltos_pct"]) if c["resueltos_pct"] is not None else None,
                    delta_color="off", delta_arrow="off")
        col3.metric("Llamadas a la IA ahorradas", c["llamadas_evitadas"],
                    help="Cargas en las que no hizo falta llamar a la IA.")

    if para_compartir:
        st.subheader("Para compartir (3 usuarios o más)")
        for c in para_compartir:
            col_t, col_b = st.columns([3, 1])
            col_t.markdown(f"**{escapar_markdown(c['concepto'])}** → {escapar_markdown(c['categoria'])} · "
                           f"{c['tipo']} ({c['usuarios']} usuarios)")
            if col_b.button("Compartir", key=f"jerga_compartir_{c['concepto']}_{c['categoria']}_{c['tipo']}"):
                ok = repo.compartir_jerga(c["concepto"], c["categoria"], c["tipo"])
                st.success("Compartida.") if ok else st.warning("Ya no cumple el mínimo de usuarios.")
                st.rerun()

    if not entradas:
        st.caption("Todavía no aprendió ninguna palabra.")
        return
    tabla = pd.DataFrame([{
        "Concepto": e["concepto"], "Categoría": e["categoria"], "Tipo": e["tipo"],
        "Estado": jerga.ESTADOS.get(e["estado"], e["estado"]), "Coincidencias": e["observaciones"],
        "Usos": e["usos"], "Último uso": e["ultimo_uso"].strftime("%d/%m/%y") if e["ultimo_uso"] else "—",
        "Alcance": _alcance(e),
        "IA respondió": e["conflicto"] or "",
    } for e in entradas])
    estados = st.multiselect("Estado", list(jerga.ESTADOS.values()), default=list(jerga.ESTADOS.values()),
                             key="jerga_estados")
    st.dataframe(tabla[tabla["Estado"].isin(estados)], width="stretch", hide_index=True)

    # Acciones sobre una entrada (cada una pide confirmar)
    opciones = {f"{e['concepto']} · {_alcance(e)} "
                f"({jerga.ESTADOS.get(e['estado'])})": e for e in entradas}
    elegida = st.selectbox("Entrada", list(opciones), key="jerga_entrada")
    e = opciones[elegida]
    accion = st.radio("Acción", ["Resolver (dejarla activa)", "Bloquear", "Borrar"], horizontal=True, key="jerga_accion")
    categoria, tipo = e["categoria"], e["tipo"]
    if accion.startswith("Resolver"):
        cats = sorted(jerga.categorias_autorizadas(_config()))
        categoria = st.selectbox("Categoría", cats, index=cats.index(categoria) if categoria in cats else 0,
                                 key="jerga_categoria")
        tipo = st.radio("Tipo", list(jerga.TIPOS), index=list(jerga.TIPOS).index(tipo), horizontal=True, key="jerga_tipo")
    confirmar = st.checkbox(f"Confirmo: {accion.split(' (')[0].lower()} \"{e['concepto']}\"", key="jerga_confirmar")
    if st.button("Aplicar", disabled=not confirmar, key="jerga_aplicar"):
        if accion == "Borrar":
            repo.borrar_jerga(e["id"])
        elif accion == "Bloquear":
            repo.bloquear_jerga(e["id"])
        else:
            repo.resolver_jerga(e["id"], categoria, tipo)
        st.success("Listo.")
        st.rerun()


def hora_de_lectura(ahora=None) -> str:
    """"17:35", en hora de Argentina."""
    from datetime import datetime
    import pytz
    return (ahora or datetime.now(pytz.utc)).astimezone(pytz.timezone("America/Argentina/Buenos_Aires")).strftime("%H:%M")


def _alcance(entrada) -> str:
    """Nombre visible del usuario (nunca el email), o "Compartida"."""
    if entrada["usuario_id"] is None:
        return "Compartida"
    return entrada["usuario"] or f"Usuario {entrada['usuario_id']}"


def _config():
    from src.settings import Settings
    return Settings()


def render_admin_panel():
    # --- 🔒 SEGURIDAD: segunda verificación (además de la de web_app.py) ---
    if not is_admin(st.session_state.get('user_email')):
        st.error("⛔ Acceso restringido.")
        st.stop()
    
    # --- 🎛️ PANEL DE CONTROL ---
    st.title("🎛️ Panel de Alta de Clientes")
    if alta_solo_en_base():
        st.info("ℹ️ El cliente queda activo en la base de datos y carga sus movimientos desde la app. "
                "No se crea hoja de Google.")
    else:
        st.warning("⚠️ El alta de clientes necesita DATA_BACKEND=postgres.")

    # Formulario de Alta
    with st.form("new_client_form"):
        col1, col2 = st.columns(2)
        with col1:
            nombre = st.text_input("Nombre del Cliente", placeholder="Ej: Juan Perez")
        with col2:
            email = st.text_input("Email del Cliente", placeholder="cliente@gmail.com")
        submitted = st.form_submit_button("🚀 Dar de alta", width="stretch")

    if submitted:
        if not nombre or not email:
            st.warning("⚠️ Por favor completa Nombre y Email.")
        else:
            with st.spinner(f"⚙️ Dando de alta a {nombre}..."):
                resultado = alta_cliente(nombre, email)
            if resultado.get("success"):
                st.success(f"✅ {nombre} quedó dado de alta. Ya puede crear su cuenta o iniciar sesión "
                           f"con {email.strip().lower()} y cargar movimientos desde la app.")
            else:
                st.error(f"❌ No se pudo dar de alta: {resultado.get('error')}")

    st.divider()
    render_salud_ia()

    st.divider()
    render_diccionario()

    st.divider()
    # Botón de Volver al Dashboard (Home)
    if st.button("⬅️ Volver al Dashboard"):
        st.session_state['show_admin_panel'] = False
        st.rerun()
