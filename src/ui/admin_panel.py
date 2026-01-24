import streamlit as st
import sys
import os

# Ajuste de ruta para importar módulos desde el root del proyecto
current_dir = os.path.dirname(os.path.abspath(__file__))
root_path = os.path.abspath(os.path.join(current_dir, "../../"))
if root_path not in sys.path:
    sys.path.insert(0, root_path)

import importlib
import src.services.admin_service
# FORZAR RECARGA: Para evitar problemas de caché en Streamlit Cloud
importlib.reload(src.services.admin_service)

from src.services.admin_service import clonar_hoja_cliente, listar_archivos_bot, eliminar_archivo_bot

def render_admin_panel():
    # --- 🔒 SEGURIDAD: VERIFICACIÓN ADICIONAL (Opcional) ---
    # Ya estamos protegiendo el acceso desde web_app.py verificando el email,
    # pero podemos mantener validaciones aquí si fuera necesario.
    
    # --- 🎛️ PANEL DE CONTROL ---
    st.title("🎛️ Panel de Alta de Clientes")
    st.markdown("Generador automático de hojas de cálculo a partir de la Plantilla Maestra.")
    st.info("ℹ️ Usar solo para nuevos clientes. Esto creará una copia en Google Drive y la compartirá.")

    # Formulario de Alta
    with st.form("new_client_form"):
        col1, col2 = st.columns(2)
        with col1:
            nombre = st.text_input("Nombre del Cliente", placeholder="Ej: Juan Perez")
        with col2:
            email = st.text_input("Email GMAIL del Cliente", placeholder="cliente@gmail.com")
        
        # ID de tu Hoja Maestra
        admin_cfg = st.secrets.get("admin", {})
        
        # Intentar varias keys por seguridad (case-sensitivity)
        default_template = (
            admin_cfg.get("template_id") or 
            admin_cfg.get("TEMPLATE_ID") or 
            st.secrets.get("TEMPLATE_ID") or 
            ""
        )
        
        # --- FALLBACK FINAL (Hardcoded) ---
        # Si falla la lectura de secretos, usamos el ID conocido
        if not default_template:
            default_template = "1aVT-swpTypgMC202AffTfV125Dyi8-a0Y6EdrrScXYM"

        if not default_template:
             # Si aún así falla (lo cual es imposible con el hardcode), mostramos todas las keys
             st.warning(f"⚠️ Falta TB_ID. Keys globales: {list(st.secrets.keys())}")

        # Input oculto o readonly si ya está en secrets
        template_id_input = st.text_input("ID Plantilla Maestra", value=default_template, type="password")
        
        submitted = st.form_submit_button("🚀 Crear y Vincular", use_container_width=True)

    if submitted:
        if not nombre or not email:
            st.warning("⚠️ Por favor completa Nombre y Email.")
        elif not template_id_input:
            st.error("⚠️ Debes configurar el ID de la Plantilla Maestra (TEMPLATE_ID).")
        else:
            with st.spinner(f"⚙️ Clonando plantilla para {nombre}... esto toma unos segundos."):
                resultado = clonar_hoja_cliente(nombre, email, template_id_input)
            
            if resultado["success"]:
                st.balloons()
                st.success("✅ ¡Cliente dado de alta exitosamente!")
                
                st.divider()
                st.subheader("📋 Datos para Copiar a Base de Datos (Secrets/Firestore)")
                
                # Código listo para copiar y pegar en secrets.toml
                email_lower = email.lower().strip()
                config_toml = f'"{email_lower}" = "{resultado["sheet_name"]}"'
                
                st.code(config_toml, language="toml")
                st.info(f"🔗 URL de la hoja: {resultado['url']}")
                st.write("👉 El cliente ya recibió la invitación por email.")
            else:
                st.error(f"❌ Error al crear hoja: {resultado['error']}")

    st.divider()
    
    # --- SECCIÓN DE MANTENIMIENTO ---
    
    with st.expander("🗑️ Mantenimiento de Almacenamiento (Bot Drive)"):
        st.warning("⚠️ CUIDADO: Estas acciones son irreversibles. Borra solo archivos antiguos o de prueba.")
        if st.button("📂 Listar Archivos del Bot"):
            files = listar_archivos_bot()
            if files:
                st.write(f"Encontrados {len(files)} archivos.")
                for f in files:
                    col_f1, col_f2, col_f3 = st.columns([3, 2, 1])
                    col_f1.caption(f"📄 {f.get('name')} (ID: ...{f.get('id')[-6:]})")
                    col_f2.caption(f"📅 {f.get('createdTime')}")
                    
                    if col_f3.button("🗑️ Eliminar", key=f"del_{f['id']}"):
                        ok, msg = eliminar_archivo_bot(f['id'])
                        if ok:
                            st.success("Archivo eliminado.")
                            st.rerun()
                        else:
                            st.error(f"Error: {msg}")
            else:
                st.info("No se encontraron archivos o el bot no tiene acceso de lista.")

    st.divider()
    # Botón de Volver al Dashboard (Home)
    if st.button("⬅️ Volver al Dashboard"):
        st.session_state['show_admin_panel'] = False
        st.rerun()
