import streamlit as st
import sys
import os

# Ajuste de ruta para importar módulos desde el root del proyecto
# Si corremos desde 'streamit run src/ui/web_app.py', el CWD es el root.
# Pero el __file__ será src/ui/pages/99_Admin_Panel.py
# Necesitamos añadir el root al sys.path para importar src.services...
current_dir = os.path.dirname(os.path.abspath(__file__))
# current_dir es src/ui/pages
# root es ../../../ => src/ui/pages -> src/ui -> src -> root
root_path = os.path.abspath(os.path.join(current_dir, "../../../"))
if root_path not in sys.path:
    sys.path.insert(0, root_path)

from src.services.admin_service import clonar_hoja_cliente

# --- 🔒 SEGURIDAD: LOGIN SIMPLE ---
st.set_page_config(page_title="Admin Panel", page_icon="🔐", layout="centered")

# Definir contraseña de administrador (desde secrets.toml)
# Fallback: "1234" si no está configurada, para testing local
ADMIN_PASSWORD = st.secrets.get("ADMIN_PASSWORD", "1234") 

# Verificar Login
if "admin_logged_in" not in st.session_state:
    st.session_state.admin_logged_in = False

if not st.session_state.admin_logged_in:
    st.header("🔐 Acceso Restringido")
    pwd = st.text_input("Contraseña de Administrador", type="password")
    if st.button("Ingresar", type="primary"):
        if pwd == ADMIN_PASSWORD:
            st.session_state.admin_logged_in = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta")
    st.stop() # Detiene la ejecución aquí si no está logueado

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
    # Se recomienda poner esto en secrets["TEMPLATE_ID"] para no hardcodearlo
    default_template = st.secrets.get("TEMPLATE_ID", "PON_AQUI_EL_ID_LARGO_DE_TU_HOJA_PLANTILLA_EN_DRIVE")
    template_id_input = st.text_input("ID Plantilla Maestra (Google Sheet ID)", value=default_template, type="password")
    
    submitted = st.form_submit_button("🚀 Crear y Vincular", use_container_width=True)

if submitted:
    if not nombre or not email:
        st.warning("⚠️ Por favor completa Nombre y Email.")
    elif "PON_AQUI" in template_id_input:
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
            # Normalizamos email a minúsculas como hace el sistema
            email_lower = email.lower().strip()
            config_toml = f'"{email_lower}" = "{resultado["sheet_name"]}"'
            
            st.code(config_toml, language="toml")
            st.info(f"🔗 URL de la hoja: {resultado['url']}")
            st.write("👉 El cliente ya recibió la invitación por email.")
        else:
            st.error(f"❌ Error al crear hoja: {resultado['error']}")

st.divider()
# Botón de Salir
if st.button("Cerrar Sesión"):
    st.session_state.admin_logged_in = False
    st.rerun()
