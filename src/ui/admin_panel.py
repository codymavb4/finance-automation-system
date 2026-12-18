import streamlit as st
import sys
import os

# Ajuste de ruta para importar módulos desde el root del proyecto
current_dir = os.path.dirname(os.path.abspath(__file__))
root_path = os.path.abspath(os.path.join(current_dir, "../../"))
if root_path not in sys.path:
    sys.path.insert(0, root_path)

import pandas as pd
from src.services.secrets_helper import get_template_id, is_admin
from src.services.admin_service import (
    alta_cliente,
    alta_por_webapp_configurada,
    alta_solo_en_base,
    obtener_estado_almacenamiento, 
    listar_archivos_papelera, 
    vaciar_papelera_nuclear
)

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


def render_admin_panel():
    # --- 🔒 SEGURIDAD: segunda verificación (además de la de web_app.py) ---
    if not is_admin(st.session_state.get('user_email')):
        st.error("⛔ Acceso restringido.")
        st.stop()
    
    # --- 🎛️ PANEL DE CONTROL ---
    st.title("🎛️ Panel de Alta de Clientes")
    solo_base = alta_solo_en_base()
    if solo_base:
        st.info("ℹ️ El cliente queda activo en la base de datos y carga sus movimientos desde la app. "
                "No se crea hoja de Google.")
    else:
        st.markdown("Generador automático de hojas de cálculo a partir de la Plantilla Maestra.")
        st.info("ℹ️ Usar solo para nuevos clientes. Esto creará una copia en Google Drive y la compartirá.")

    usa_webapp = alta_por_webapp_configurada()
    # La plantilla solo la necesita el plan B (copia con la Service Account)
    pide_plantilla = not solo_base and not usa_webapp
    if solo_base:
        pass
    elif usa_webapp:
        st.caption("✅ Alta por app web de Apps Script (la hoja queda en tu Drive).")
    else:
        st.caption("⚠️ Sin ALTA_WEBAPP_URL / ALTA_TOKEN: se intenta copiar con la Service Account, "
                   "que puede fallar por falta de cuota de Drive.")

    # Formulario de Alta
    with st.form("new_client_form"):
        col1, col2 = st.columns(2)
        with col1:
            nombre = st.text_input("Nombre del Cliente", placeholder="Ej: Juan Perez")
        with col2:
            email = st.text_input("Email GMAIL del Cliente", placeholder="cliente@gmail.com")

        template_id_input = None
        if pide_plantilla:
            # Solo el plan B necesita el ID acá; la app web usa su propia propiedad TEMPLATE_ID.
            default_template = get_template_id()
            if not default_template:
                st.warning("⚠️ Falta `TEMPLATE_ID` en secrets. Pegalo abajo o configuralo en secrets.toml.")
            template_id_input = st.text_input("ID Plantilla Maestra", value=default_template, type="password")

        submitted = st.form_submit_button("🚀 Crear y Vincular", width="stretch")

    if submitted:
        if not nombre or not email:
            st.warning("⚠️ Por favor completa Nombre y Email.")
        elif pide_plantilla and not template_id_input:
            st.error("⚠️ Debes configurar el ID de la Plantilla Maestra (TEMPLATE_ID).")
        else:
            with st.spinner(f"⚙️ Dando de alta a {nombre}..."):
                resultado = alta_cliente(nombre, email, template_id_input)

            if resultado.get("success") and resultado.get("solo_base"):
                st.success(f"✅ {nombre} quedó dado de alta. Ya puede crear su cuenta o iniciar sesión "
                           f"con {email.strip().lower()} y cargar movimientos desde la app.")
            elif resultado.get("success"):
                st.balloons()
                st.success(f"✅ {nombre} quedó dado de alta y agregado al Registro de Clientes.")
                st.info(f"🔗 Hoja del cliente: {resultado.get('url', '')}")
                st.write("👉 El cliente recibió la invitación por email y ya puede iniciar sesión en la app. "
                         "El bot procesa su borrador desde esta medianoche.")
                if resultado.get("warning"):
                    st.warning(resultado["warning"])
            else:
                st.error(f"❌ No se pudo dar de alta: {resultado.get('error')}")

    st.divider()
    render_salud_ia()

    st.divider()
    st.header("🛠️ Mantenimiento del Sistema")

    # --- MONITOR DE ALMACENAMIENTO ---
    st.subheader("💾 Estado del Disco (Google Drive)")
    estado = obtener_estado_almacenamiento()

    if not estado.get("success"):
        st.error(f"Error leyendo almacenamiento: {estado.get('error')}")
    else:
        uso = estado['usage_mb']
        total = estado['limit_mb']
        porcentaje = estado['percent'] / 100
        
        # Barra de progreso visual
        st.progress(min(porcentaje, 1.0), text=f"Uso: {uso} MB / {total} MB ({estado['percent']:.1f}%)")
        
        if porcentaje > 0.9:
            st.error("⚠️ ALERTA CRÍTICA: El almacenamiento está lleno. No se pueden crear hojas nuevas.")

    # --- GESTOR DE BASURA ---
    with st.expander("🗑️ Gestión de Papelera (Liberar Espacio)"):
        st.write("Aquí puedes ver y eliminar los archivos residuales de pruebas anteriores.")
        
        # Botón para refrescar la lista
        if st.button("🔄 Escanear Papelera"):
            st.session_state.papelera_items = listar_archivos_papelera()
        
        # Mostrar tabla si hay items
        items = st.session_state.get('papelera_items', [])
        if not items:
            # Intentamos cargar si es la primera vez
            items = listar_archivos_papelera()
        
        if items:
            st.write(f"Encontrados **{len(items)}** archivos visibles en basura.")
            
            # Convertir a DataFrame para visualización bonita
            df_trash = pd.DataFrame(items)
            if not df_trash.empty:
                st.dataframe(df_trash[['name', 'mimeType']], width="stretch")
            
            st.warning("⚠️ ¡CUIDADO! Esta acción es irreversible.")
            
            col_btn1, col_btn2 = st.columns([1, 4])
            with col_btn1:
                if st.button("🔥 VACIAR PAPELERA", type="primary"):
                    with st.spinner("Eliminando archivos definitivamente..."):
                        exito, mensaje = vaciar_papelera_nuclear()
                        if exito:
                            st.success("✅ ¡Espacio liberado! Papelera vacía.")
                            # Limpiar estado y recargar página
                            if 'papelera_items' in st.session_state:
                                del st.session_state.papelera_items
                            import time
                            time.sleep(2)
                            st.rerun()
                        else:
                            st.error(f"❌ Error: {mensaje}")
        else:
            st.info("✅ La papelera parece estar limpia.")

    st.divider()
    # Botón de Volver al Dashboard (Home)
    if st.button("⬅️ Volver al Dashboard"):
        st.session_state['show_admin_panel'] = False
        st.rerun()
