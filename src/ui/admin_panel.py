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

def render_cargas_pendientes(repo):
    """IA que se repara sola, parte 4b: cuántas cargas esperan a la IA (solo cantidades, sin textos)."""
    if not getattr(repo, "soporta_pendientes", False):
        return
    try:
        conteo = repo.contar_pendientes()
    except Exception as e:
        st.error(f"No se pudieron contar las cargas pendientes: {type(e).__name__}")
        return
    st.subheader("Cargas pendientes")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Pendientes", conteo.get("pendiente", 0))
    col2.metric("En proceso", conteo.get("procesando", 0))
    col3.metric("Fallidas", conteo.get("fallida", 0))
    col4.metric("Procesadas (7 días)", conteo.get("procesadas_7d", 0))
    if conteo.get("fallida", 0):
        st.warning(f"⚠️ {conteo['fallida']} carga(s) fallida(s): el usuario las ve en la app con Reintentar y "
                   "Descartar.")
    st.divider()


def render_salud_ia():
    """Paso 4b: cómo vienen los modelos de IA (últimas 24 h contra los 7 días anteriores)."""
    from src.data import obtener_repositorio
    from src.logic import salud_ia

    try:
        repo = obtener_repositorio()
        render_cargas_pendientes(repo)
        from src.ui.panel_cadena import render_cadena_ia
        render_cadena_ia(repo)   # parte 3: cadena de modelos, cambios a mano, historial y chequeos
    except Exception as e:
        st.error(f"No se pudo leer la base: {type(e).__name__}")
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
        "Usos": e["usos"], "Última vez": _ultima_vez(e),
        "Alcance": _alcance(e), "Usuarios": e["usuarios"],
        "IA respondió": e["conflicto"] or "",
    } for e in entradas])
    estados = st.multiselect("Estado", list(jerga.ESTADOS.values()), default=list(jerga.ESTADOS.values()),
                             key="jerga_estados")
    st.dataframe(tabla[tabla["Estado"].isin(estados)], width="stretch", hide_index=True)

    # Acciones sobre una entrada (cada una pide confirmar)
    opciones = {f"{e['concepto']} · {_alcance(e)} ({jerga.ESTADOS.get(e['estado'])}) · #{e['id']}": e
                for e in entradas}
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
    """"Personal" (de un usuario, sin decir de quién) o "Compartida" (la aprobó el admin para todos)."""
    return "Compartida" if entrada["usuario_id"] is None else "Personal"


def _ultima_vez(entrada) -> str:
    """Último día en que la IA confirmó la palabra o el atajo la usó; "(vencida)" si pasaron más de 60 días."""
    from datetime import date
    from src.logic import jerga
    dia = jerga.ultima_actividad(entrada)
    if dia is None:
        return "—"
    vencida = entrada["usuario_id"] is not None and jerga.vencida(entrada, date.today())
    return dia.strftime("%d/%m/%y") + (" (vencida)" if vencida else "")


def _config():
    from src.settings import Settings
    return Settings()


def render_admin_panel():
    # --- 🔒 SEGURIDAD: segunda verificación (además de la de web_app.py) ---
    if not is_admin(st.session_state.get('user_email')):
        st.error("⛔ Acceso restringido.")
        st.stop()

    st.title("🎛️ Panel de Admin")
    alta, clientes, salud, diccionario = st.tabs(["➕ Alta de clientes", "👥 Clientes", "🤖 Salud de la IA",
                                                  "📖 Diccionario de jerga"])
    with alta:
        render_alta()
    with clientes:
        render_clientes()
    with salud:
        render_salud_ia()
    with diccionario:
        render_diccionario()

    st.divider()
    # Botón de Volver al Dashboard (Home)
    if st.button("⬅️ Volver al Dashboard"):
        st.session_state['show_admin_panel'] = False
        st.rerun()


def render_alta():
    if not alta_solo_en_base():
        st.warning("⚠️ El alta de clientes necesita DATA_BACKEND=postgres.")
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


ESTADOS_CLIENTE = {"activo": "Activo", "pausado": "Pausado", "pendiente": "Pendiente"}


def render_clientes():
    """Lista de clientes: cambiar el nombre visible y pausar o activar."""
    from src.data import obtener_repositorio
    repo = obtener_repositorio()
    try:
        lista = repo.listar_clientes()
    except Exception as e:
        st.error(f"No se pudo leer la lista de clientes: {type(e).__name__}")
        return
    if not lista:
        st.caption("No hay clientes (o DATA_BACKEND no es postgres).")
        return

    st.dataframe(pd.DataFrame([{
        "Nombre": c["nombre"], "Email": c["email"], "Estado": ESTADOS_CLIENTE.get(c["estado"], c["estado"]),
        "Alta": c["fecha_alta"].strftime("%d/%m/%y") if c["fecha_alta"] else "—",
        "Movimientos": c["movimientos"],
        "Último movimiento": c["ultimo_movimiento"].strftime("%d/%m/%y") if c["ultimo_movimiento"] else "—",
    } for c in lista]), width="stretch", hide_index=True)

    st.subheader("Editar cliente")
    opciones = {f"{c['nombre'] or '(sin nombre)'} · {c['email']}": c for c in lista}
    c = opciones[st.selectbox("Cliente", list(opciones), key="cliente_elegido")]
    nombre = st.text_input("Nombre visible", value=c["nombre"], key=f"cliente_nombre_{c['id']}")
    estados = list(ESTADOS_CLIENTE)
    es_admin = is_admin(c["email"])
    estado = st.radio("Estado", estados, index=estados.index(c["estado"]) if c["estado"] in estados else 0,
                      format_func=ESTADOS_CLIENTE.get, horizontal=True, key=f"cliente_estado_{c['id']}",
                      disabled=es_admin,
                      help="Pausado: no entra a la app y el bot no lo procesa. Sus datos no se borran.")
    if es_admin:
        st.caption("Es una cuenta de admin: no se puede pausar desde acá.")
    cambia = (nombre.strip(), estado) != (c["nombre"], c["estado"])
    if st.button("Guardar", disabled=not cambia or not nombre.strip(), key="cliente_guardar"):
        try:
            repo.actualizar_cliente(c["id"], nombre, c["estado"] if es_admin else estado)
            st.success("Listo.")
            st.rerun()
        except Exception as e:
            st.error(f"No se pudo guardar: {e}")
