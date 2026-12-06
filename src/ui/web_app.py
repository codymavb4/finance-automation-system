import streamlit as st
import pandas as pd
import plotly.express as px
import sys
import os
import base64
import time
from datetime import datetime

current_dir = os.path.dirname(os.path.abspath(__file__))
root_path = os.path.abspath(os.path.join(current_dir, "../../"))
sys.path.insert(0, root_path)

from src.settings import Settings
from src.services.google_sheets import GoogleSheetClient
from src.logic.analytics import FinancialAnalytics
from src.services.authentication import FirebaseAuth
from src.services.secrets_helper import is_admin, get_gcp_creds_dict, get_setting
from src.services.client_registry import ClientRegistry, get_registry_id

# --- CONFIGURACIÓN DE PÁGINA ---
st.set_page_config(
    page_title="EconoTotal",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# --- ESTILOS CSS ---
st.markdown("""
<style>
    div[data-testid="stMetric"] {
        background-color: #262730;
        border: 1px solid #3d3d3d;
        padding: 15px;
        border-radius: 10px;
        box-shadow: 2px 2px 5px rgba(0,0,0,0.3);
    }
    .success-box {
        background-color: #d4edda;
        color: #155724;
        padding: 15px;
        border-radius: 10px;
        border: 1px solid #c3e6cb;
        text-align: center;
        font-weight: bold;
    }
    .block-container {
        padding-top: 2rem;
    }
</style>
""", unsafe_allow_html=True)

# --- FUNCIONES AUXILIARES DE UI ---
def get_img_as_base64(file_path):
    with open(file_path, "rb") as f:
        data = f.read()
    return base64.b64encode(data).decode()

def render_header():
    logo_path = os.path.join(root_path, "src", "assets", "logo_v2.jpg")
    if os.path.exists(logo_path):
        img_b64 = get_img_as_base64(logo_path)
        return f"""
        <div style="display: flex; align-items: center; margin-bottom: 20px;">
            <img src="data:image/jpeg;base64,{img_b64}" style="height: 60px; margin-right: 15px; border-radius: 10px;">
            <div style="display: flex; flex-direction: column;">
                <h1 style="margin: 0; font-size: 3rem; line-height: 1;">EconoTotal</h1>
                <p style="margin: 0; color: #888; font-size: 1.1rem; font-weight: 500;">Dashboard Financiero {datetime.now().year}</p>
            </div>
        </div>
        """
    return f"""
        <div style="margin-bottom: 20px;">
            <h1 style="margin: 0; font-size: 3rem; line-height: 1;">EconoTotal</h1>
            <p style="margin: 0; color: #888; font-size: 1.1rem; font-weight: 500;">Versión 3.7 - Dashboard Financiero {datetime.now().year}</p>
        </div>
    """

def render_footer():
    return """
    <br><br>
    <div style="width: 100%; text-align: center; padding: 20px; border-top: 1px solid #333; color: #888;">
        <p style="font-size: 0.9rem; margin: 0;">EconoTotal © 2026 | Desarrollado por <strong>JuanTech</strong> 💻</p>
    </div>
    """

# --- VERIFICACIÓN DE EMAIL ---
def verificacion_requerida() -> bool:
    """Activada por defecto. Solo se apaga con REQUIRE_EMAIL_VERIFICATION = "false" (emergencias)."""
    return get_setting("REQUIRE_EMAIL_VERIFICATION").lower() not in ("false", "0", "no")


# --- REGISTRO DE CLIENTES ---
@st.cache_resource(show_spinner=False)
def get_client_registry():
    """Registro de Clientes (hoja de Google). None si CLIENTS_REGISTRY_ID no está configurado."""
    if not get_registry_id():
        return None
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(
        get_gcp_creds_dict(),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"],
    )
    return ClientRegistry(gspread.authorize(creds))


def buscar_hoja_cliente(email):
    """ID de la hoja del cliente, o None si no tiene una asignada (usuario freemium)."""
    registry = get_client_registry()
    if registry is not None:
        try:
            return registry.sheet_for(email)
        except Exception as e:
            st.error(f"No se pudo leer el Registro de Clientes: {e}")
            return None
    # Compatibilidad: mientras no haya registro, se usa [clients] de secrets
    try:
        return st.secrets.get("clients", {}).get(email)
    except Exception:
        return None


# --- GESTIÓN DE DATOS ---
@st.cache_data(ttl=300, show_spinner=False)
def _load_data_cached(sheet_name):
    """Lee la hoja una vez cada 5 minutos por usuario. Si falla, no se guarda en caché."""
    conf = Settings()
    conf.SHEET_NAME = sheet_name
    client = GoogleSheetClient(conf)
    return client.get_historical_data(), client.get_meta_memory()


def load_data(sheet_name):
    try:
        return _load_data_cached(sheet_name)
    except Exception as e:
        print(f"Error loading data: {e}")
        return [], []


@st.cache_resource(show_spinner=False)
def get_dolar_service():
    """Una sola instancia compartida: su caché interna (1 h) evita llamar a DolarApi en cada clic."""
    from src.services.dolar_api import DolarMarketService
    return DolarMarketService()


# --- PANTALLA DE LOGIN CON FIREBASE ---
def login_screen():
    st.markdown(render_header(), unsafe_allow_html=True)
    st.markdown("---")
    
    # Inicializar el servicio de Auth
    auth = FirebaseAuth()

    # Estado para controlar si mostramos el formulario de "Recuperar Password"
    if "show_reset_flow" not in st.session_state:
        st.session_state["show_reset_flow"] = False

    # --- FLUJO 1: RECUPERACIÓN DE CONTRASEÑA ---
    if st.session_state["show_reset_flow"]:
        st.warning("📧 Recuperación de Contraseña")
        with st.form("reset_form"):
            email_reset = st.text_input("Ingresa tu email registrado:").strip().lower()
            col_res1, col_res2 = st.columns(2)
            with col_res1:
                submit_reset = st.form_submit_button("Enviar Correo")
            with col_res2:
                cancel_reset = st.form_submit_button("Cancelar")

            if submit_reset:
                if email_reset:
                    res = auth.reset_password(email_reset)
                    if res["success"]:
                        st.success("✅ Correo enviado. Revisa tu bandeja de entrada (y spam) para cambiar tu contraseña.")
                        st.session_state["show_reset_flow"] = False # Volver al login
                    else:
                        st.error(f"Error: {res['error']}")
                else:
                    st.error("Ingresa un email.")
            
            if cancel_reset:
                st.session_state["show_reset_flow"] = False
                st.rerun()

    # --- FLUJO 2: LOGIN NORMAL ---
    # --- FLUJO 2: LOGIN / REGISTRO ---
    else:
        st.markdown(f"""
        <div style="background-color: #2b0c0e; color: #e6a5ac; padding: 15px; border-radius: 8px; border: 1px solid #5c1e23; margin-bottom: 20px; font-size: 0.9rem; display: flex; align-items: center;">
            <span style="font-size: 1.5rem; margin-right: 15px;">🔒</span>
            <div>
                <strong>Acceso Seguro</strong><br>
                Ingresa tus credenciales o crea una cuenta nueva.
            </div>
        </div>
        """, unsafe_allow_html=True)

        tab_login, tab_signup = st.tabs(["🔓 Iniciar Sesión", "✨ Crear Cuenta"])

        # --- TAB DE INICIO DE SESIÓN ---
        with tab_login:
            with st.form("auth_form"):
                col_log1, col_log2 = st.columns(2)
                with col_log1:
                    email_input = st.text_input("📧 Email:", placeholder="usuario@gmail.com").strip().lower()
                with col_log2:
                    password_input = st.text_input("🔑 Contraseña:", type="password")
                
                submitted = st.form_submit_button("Entrar", width="stretch")
                
                if submitted:
                    result = auth.login(email_input, password_input)
                    
                    if result["success"] and verificacion_requerida() and \
                            not auth.is_email_verified(result["data"].get("idToken")):
                        # Contraseña correcta, pero el email todavía no se verificó:
                        # sin esto, cualquiera podría registrarse con el email de un cliente.
                        st.session_state['pending_verification_token'] = result["data"].get("idToken")
                        st.session_state['pending_verification_email'] = email_input
                        st.warning(f"📧 Antes de entrar, verificá tu email: te mandamos un link a **{email_input}**. "
                                   "Revisá también la carpeta de spam.")
                    elif result["success"]:
                        st.session_state.pop('pending_verification_token', None)
                        st.success("✅ ¡Bienvenido!")
                        st.session_state['authenticated'] = True
                        st.session_state['user_email'] = email_input
                        
                        # Verificar si es usuario Premium (tiene hoja asignada en el Registro de Clientes)
                        sheet_id = buscar_hoja_cliente(email_input)
                        st.session_state['sheet_id'] = sheet_id
                        st.session_state['is_premium'] = bool(sheet_id)
                        st.rerun()
                    else:
                        err_msg = result["error"]
                        if "INVALID_PASSWORD" in err_msg:
                            st.error("❌ Contraseña incorrecta.")
                        elif "EMAIL_NOT_FOUND" in err_msg:
                            st.error("❌ Usuario no encontrado. Ve a la pestaña 'Crear Cuenta'.")
                        elif "MISSING_PASSWORD" in err_msg:
                            st.error("⚠️ Ingresa tu contraseña.")
                        elif "TOO_MANY_ATTEMPTS_TRY_LATER" in err_msg:
                            st.error("⏳ Muchos intentos fallidos. Intenta más tarde.")
                        elif "INVALID_LOGIN_CREDENTIALS" in err_msg:
                            st.error("❌ Mail o contraseña incorrecta.")
                        else:
                            st.error(f"Error: {err_msg}")

            # Reenviar verificación (fuera del form)
            if st.session_state.get('pending_verification_token'):
                if st.button("📨 Reenviar email de verificación"):
                    res_ver = auth.send_verification_email(st.session_state['pending_verification_token'])
                    if res_ver["success"]:
                        st.success(f"✅ Listo, revisá {st.session_state.get('pending_verification_email')}.")
                    else:
                        st.error(f"No se pudo reenviar: {res_ver['error']}. Volvé a iniciar sesión y probá de nuevo.")

            # Link Olvidé Contraseña (Fuera del form)
            if st.button("¿Olvidaste tu contraseña?", type="secondary"):
                st.session_state["show_reset_flow"] = True
                st.rerun()

        # --- TAB DE REGISTRO ---
        with tab_signup:
            with st.form("signup_form"):
                st.write("Crea tu cuenta por primera vez:")
                col_s1, col_s2 = st.columns(2)
                with col_s1:
                    new_email = st.text_input("Email Nuevo:", placeholder="tucorreo@ejemplo.com").strip().lower()
                new_pass = st.text_input("Crear Contraseña:", type="password", help="Mínimo 6 caracteres")
                if st.form_submit_button("Crear Cuenta", width="stretch"):
                    # 1. Validación Básica
                    if len(new_pass) < 6:
                        st.error("⚠️ La contraseña debe tener al menos 6 caracteres.")
                    else:
                        # 2. Creación en Firebase (Abierto - Freemium)
                        res_reg = auth.register_user(new_email, new_pass)
                        if res_reg["success"]:
                            st.success("✅ ¡Cuenta creada!")
                            if res_reg["data"].get("verification_sent"):
                                st.info(f"📧 Te mandamos un link a **{new_email}**: hacé clic para verificar tu email "
                                        "y después iniciá sesión.")
                            st.info("ℹ️ Tu cuenta inicia en modo 'Activación Pendiente'.")
                            st.balloons()
                        else:
                            err_reg = res_reg["error"]
                            if "EMAIL_EXISTS" in err_reg:
                                st.error("⚠️ Este correo ya tiene cuenta. Intenta iniciar sesión o recuperar contraseña.")
                            else:
                                st.error(f"Error al crear cuenta: {err_reg}")

    st.markdown(render_footer(), unsafe_allow_html=True)

# --- PANTALLA DE ACTIVACIÓN (SOFT-LOCK) ---
def render_activation_screen():
    st.markdown(render_header(), unsafe_allow_html=True)
    st.markdown("---")
    
    st.warning("⚠️ Activación Pendiente")
    
    st.markdown(f"""
    ### ¡Hola, {st.session_state['user_email']}! 👋
    
    Tu cuenta ha sido registrada correctamente en nuestro sistema. 
    Para acceder a tu **Dashboard Privado** y comenzar a automatizar tus finanzas, necesitas una **Suscripción Activa**.
    
    **¿Qué incluye el Plan Premium?**
    *   ✅ Hoja de Cálculo Privada de Google (Encriptada).
    *   ✅ Procesamiento diario con IA (Gemini 2.0).
    *   ✅ Valuación de Activos en Tiempo Real.
    *   ✅ Soporte Prioritario.
    
    **Pasos para activar:**
    1.  Realiza el pago/suscripción.
    2.  Envíanos el comprobante por WhatsApp.
    3.  Te asignaremos tu Hoja Personal y te avisaremos cuando estés listo.
    """)
    
    import urllib.parse
    email = st.session_state.get('user_email', 'Usuario')
    msg = urllib.parse.quote(f"Hola! Quiero activar mi suscripción Premium en EconoTotal, mi mail es {email}.")
    wa_link = f"https://wa.me/5493512663665?text={msg}"

    st.markdown(f"""
    <div style='text-align: center; margin-top: 20px;'>
        <a href="{wa_link}" target="_blank">
            <button style="background-color:#25D366; color:white; border:none; padding:12px 24px; border-radius:50px; font-weight:bold; cursor:pointer; font-size:18px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                📲 Activar por WhatsApp
            </button>
        </a>
    </div>
    <br><br>
    """, unsafe_allow_html=True)

    if st.button("Cerrar Sesión"):
        st.session_state.clear()
        st.rerun()

# --- MAIN APP ---
def main():
    # 0. Safety Check: API Key
    if not st.secrets.get("FIREBASE_API_KEY") and not os.getenv("FIREBASE_API_KEY"):
        st.error("🚨 Error Crítico: No se encontró `FIREBASE_API_KEY`.")
        st.info("Por favor configura la clave en `.streamlit/secrets.toml` o variables de entorno.")
        st.stop()

    # 1. Inicializar Estado de Sesión
    if 'authenticated' not in st.session_state:
        st.session_state['authenticated'] = False

    # 2. Control de Flujo: Si no está autenticado, mostrar Login y DETENER ejecución
    if not st.session_state['authenticated']:
        login_screen()
        st.stop()

    # --- ZONA PRIVADA (SOLO USUARIOS LOGUEADOS) ---
    
    # 3. Soft-Lock: Si está autenticado pero NO tiene hoja asignada (Freemium)
    if not st.session_state.get('sheet_id'):
        render_activation_screen()
        st.stop()

    # --- RENDER ADMIN PANEL IF ACTIVE ---
    if st.session_state.get('show_admin_panel', False) and is_admin(st.session_state.get('user_email')):
        import src.ui.admin_panel as admin_module
        admin_module.render_admin_panel()
        st.stop() # Detenemos la ejecución para no mostrar el dashboard debajo

    # Barra Lateral con Info de Usuario y Logout
    with st.sidebar:
        st.info(f"👤 Usuario: **{st.session_state['user_email']}**")
        if st.session_state.get('is_premium'):
            st.caption("✨ Plan: Premium")
        else:
            st.caption("🆓 Plan: Free")
            
        # --- ADMIN LOGIN CHECK ---
        user_email = st.session_state.get('user_email', '').strip().lower()

        # Lista de admins definida en secrets (ADMIN_EMAILS / ADMIN_EMAIL). Sin emails hardcodeados.
        if is_admin(user_email):
            st.divider()
            if st.button("⚙️ Panel de Admin", width="stretch"):
                st.session_state['show_admin_panel'] = True
                st.rerun()

        if st.button("🔄 Recargar Datos", width="stretch"):
            st.cache_data.clear()
            st.rerun()

        st.divider()
        
        if st.button("Cerrar Sesión", type="primary", width="stretch"):
            st.session_state['authenticated'] = False
            st.session_state['user_email'] = None
            st.session_state['sheet_id'] = None
            st.session_state['show_admin_panel'] = False
            st.rerun()

    # Header Principal
    st.markdown(render_header(), unsafe_allow_html=True)
    # Carga de Datos usando el ID de la sesión
    with st.spinner(f"Sincronizando datos de {st.session_state['user_email']}..."):
        try:
            # Usamos el ID guardado en sesión
            raw_data, meta_config = load_data(st.session_state['sheet_id'])
            
            if raw_data is None: # Only error on None (failure), allow [] (empty sheet)
                st.error("No se pudieron cargar los datos. Verifica conexión o permisos.")
                return
            
            # If empty list, we continue (Analytics handles empty DF)
            if not raw_data:
                st.info("ℹ️ Tu base de datos está vacía. Comienza agregando movimientos.")
            
            analytics = FinancialAnalytics(raw_data, meta_config)
            
        except Exception as e:
            st.error(f"Error crítico cargando datos: {e}")
            return

    # --- DASHBOARD METRICS ---
    metrics = analytics.calculate_basic_metrics()
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Ingresos", f"${metrics['ingresos']:,.0f}")
    col2.metric("Gastos", f"${metrics['gastos']:,.0f}", delta_color="inverse")
    col3.metric("Ahorro", f"${metrics['ahorro']:,.0f}")
    col4.metric("Balance Líquido", f"${metrics['balance']:,.0f}")

    st.markdown("---")

    # --- DIAGNÓSTICOS Y METAS ---
    c_diag1, c_diag2 = st.columns([1, 2])
    
    with c_diag1:
        health_pct, status, msg = analytics.calculate_health_kpi(
            metrics['ingresos'], 
            metrics['ahorro'], 
            metrics['balance']
        )
        if status == "SALUDABLE":
            st.success(msg)
        else:
            st.warning(msg) 
        
        # Eliminar Debug Prints para Prod
        # st.write("debug meta...", analytics.meta_config)

    with c_diag2:
        capital_actual = metrics['ahorro'] + metrics['balance'] 
        meta_data = analytics.calculate_meta_status(capital_actual)

        progreso = meta_data['progreso_pct']
        nombre_meta = meta_data['nombre']
        target = meta_data['meta_objetivo']
        
        if progreso >= 1.0 and target > 1:
            st.markdown(f"""
            <div style="background-color: #d1e7dd; color: #0f5132; padding: 10px; border-radius: 5px; border: 1px solid #badbcc;">
                <h4 style="margin:0;">🎯 META: {nombre_meta} | ${capital_actual:,.0f} / ${target:,.0f} | Progreso: {progreso*100:.1f}%</h4>
            </div>
            <div style="background-color: #198754; color: white; padding: 10px; border-radius: 5px; margin-top: 5px; text-align: center; font-weight: bold;">
                🎉 ¡OBJETIVO LOGRADO! Superávit: ${meta_data['superavit']:,.0f}
            </div>
            """, unsafe_allow_html=True)
            
        elif target <= 1:
            st.info("🎯 **Meta no configurada.** Puedes definir una en la hoja 'Borrador_Finanzas'.")
            
        else:
            st.markdown(rf"🎯 Meta: {nombre_meta} | \${capital_actual:,.0f} / <span style='background-color:rgba(0, 200, 83, 0.2); color:#00c853; padding:2px 6px; border-radius:4px;'>\${target:,.0f}</span>", unsafe_allow_html=True)
            st.progress(progreso)
            
            m1, m2, m3 = st.columns(3)
            m1.caption(f"💰 **Faltan:** ${meta_data['monto_faltante']:,.0f}")
            dias = meta_data['dias_restantes']
            m2.caption(f"📅 **Días Restantes:** {dias}" if dias >= 0 else f"⌛ **Meta vencida** hace {-dias} días")
            m3.caption(f"📉 **Ahorro/Mes:** ${meta_data['ahorro_mensual_necesario']:,.0f}")

    st.markdown("---")

    # --- PESTAÑAS PRINCIPALES ---
    tab1, tab2, tab3, tab4 = st.tabs(["📊 Análisis Visual", "📋 Tablas de Control", "📝 Historial Transacciones", "💎 Patrimonio"])

    with tab1:
        c_chart1, c_chart2 = st.columns(2)
        with c_chart1:
            dist_df = analytics.get_expense_distribution()
            if not dist_df.empty:
                fig_pie = px.pie(dist_df, values='Monto', names='Categoría', title="Distribución de Gastos", hole=0.4)
                st.plotly_chart(fig_pie, width="stretch")
        with c_chart2:
            evo_df = analytics.get_monthly_evolution_table()
            if not evo_df.empty:
                evo_melt = evo_df.melt(id_vars=['Mes'], value_vars=['Ingresos', 'Gastos'], var_name='Tipo', value_name='Monto')
                fig_bar = px.bar(evo_melt, x='Mes', y='Monto', color='Tipo', barmode='group', title="Evolución Mensual",
                                 color_discrete_map={'Ingresos': '#00CC96', 'Gastos': '#EF553B'})
                # Fix: Force categorical axis to prevent awkward time scaling with single points
                fig_bar.update_xaxes(type='category')
                st.plotly_chart(fig_bar, width="stretch")

    with tab2:
        c_tbl1, c_tbl2 = st.columns([1, 2])
        with c_tbl1:
            st.subheader("Top Gastos")
            top_exp = analytics.get_top_expenses()
            st.dataframe(top_exp, width="stretch", hide_index=True, column_config={"Monto": st.column_config.NumberColumn(format="$%.0f")})

            st.subheader("Resumen Fiscal (AFIP)")
            fiscal = analytics.get_fiscal_summary()
            st.dataframe(
                pd.DataFrame([
                    {"Concepto": "Total Facturado", "Monto": fiscal['total_facturado']},
                    {"Concepto": "Impuestos Pagados", "Monto": fiscal['impuestos_pagados']}
                ]),
                width="stretch", hide_index=True, column_config={"Monto": st.column_config.NumberColumn(format="$%.2f")}
            )

        with c_tbl2:
            st.subheader("Evolución Mensual Numérica")
            evo_table = analytics.get_monthly_evolution_table()
            st.dataframe(
                evo_table, 
                width="stretch", 
                hide_index=True,
                column_config={
                    "Ingresos": st.column_config.NumberColumn(format="$%.0f"),
                    "Gastos": st.column_config.NumberColumn(format="$%.0f"),
                    "Ahorro": st.column_config.NumberColumn(format="$%.0f"),
                    "Balance": st.column_config.NumberColumn(format="$%.0f"),
                }
            )

    with tab3:
        st.subheader("Historial Completo")
        raw_tx = analytics.get_recent_transactions(500)
        st.dataframe(
            raw_tx.style.format({"Monto": lambda x: f"-${abs(x):.2f}" if x < 0 else f"${x:.2f}"}), 
            width="stretch", 
            hide_index=True,
            column_config={
                "Monto": st.column_config.NumberColumn(label="Monto"),
                "Fecha_Movimiento": st.column_config.DateColumn(format="DD/MM/YYYY")
            }
        )
    
    with tab4:
        st.subheader("Gestión de Patrimonio e Inversiones")
        
        # 1. Procesar datos de Inversiones desde raw_data
        # raw_data es list[dict]. Filtramos donde Tipo_Activo no sea vacío
        assets_agg = {} # { 'Dolar Blue': {'cantidad': 0, 'costo_ars': 0} }
        
        for row in raw_data:
            t_activo = row.get("Tipo_Activo", "")
            if t_activo:
                try:
                    cant = float(str(row.get("Cantidad_Activo", 0)).replace(',','.'))
                    # Monto es negativo en gastos/inversiones en la DB usualmente, pero chequeamos signo
                    # En procesador: monto_abs * signo. Si es inversion (gasto), el monto es negativo.
                    costo = abs(float(str(row.get("Monto", 0)))) 
                    
                    if t_activo not in assets_agg:
                        assets_agg[t_activo] = {'cantidad': 0.0, 'costo_ars': 0.0}
                    
                    assets_agg[t_activo]['cantidad'] += cant
                    assets_agg[t_activo]['costo_ars'] += costo
                except:
                    continue
        
        if not assets_agg:
            st.info("No se detectaron activos en tu portafolio aún.")
        else:
            # 2. Obtener cotizaciones en vivo
            dolar_srv = get_dolar_service()
            
            # --- TICKER DE COTIZACIONES ---
            st.markdown("### 💵 Cotizaciones de Mercado (Referencia)")
            
            # Helper para cards de cotización
            def rate_card(label, buy, sell):
                return f"""
                <div style="background-color: #262730; border: 1px solid #3d3d3d; border-radius: 8px; padding: 12px; text-align: center; margin-bottom: 10px;">
                    <div style="font-size: 1rem; color: #ddd; font-weight: bold; margin-bottom: 8px; border-bottom: 1px solid #444; padding-bottom: 4px;">{label}</div>
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <div style="text-align: center; flex: 1;">
                            <span style="font-size: 0.75rem; color: #aaa; letter-spacing: 1px;">COMPRA</span><br>
                            <span style="font-size: 1.2rem; color: #00cc96; font-weight: 600;">${buy:,.0f}</span>
                        </div>
                        <div style="border-left: 1px solid #444; height: 35px; margin: 0 5px;"></div>
                        <div style="text-align: center; flex: 1;">
                            <span style="font-size: 0.75rem; color: #aaa; letter-spacing: 1px;">VENTA</span><br>
                            <span style="font-size: 1.2rem; color: #ef553b; font-weight: 600;">${sell:,.0f}</span>
                        </div>
                    </div>
                </div>
                """

            c_tick1, c_tick2, c_tick3, c_tick4 = st.columns(4)
            
            with c_tick1:
                st.markdown(rate_card("Dolar Blue", dolar_srv.get_rate('blue', 'compra'), dolar_srv.get_rate('blue', 'venta')), unsafe_allow_html=True)
            with c_tick2:
                st.markdown(rate_card("Dolar Oficial", dolar_srv.get_rate('oficial', 'compra'), dolar_srv.get_rate('oficial', 'venta')), unsafe_allow_html=True)
            with c_tick3:
                st.markdown(rate_card("Dolar MEP", dolar_srv.get_rate('mep', 'compra'), dolar_srv.get_rate('mep', 'venta')), unsafe_allow_html=True)
            with c_tick4:
                st.markdown(rate_card("Dolar CCL", dolar_srv.get_rate('ccl', 'compra'), dolar_srv.get_rate('ccl', 'venta')), unsafe_allow_html=True)
            
            st.divider()

            portfolio_data = []
            total_invested = 0
            total_current_val = 0
            
            # Loading placeholder
            with st.spinner("Calculando valorizaciones..."):
                for asset, data in assets_agg.items():
                    qty = data['cantidad']
                    cost_basis = data['costo_ars']
                    
                    # Intentar obtener cotización actual (Venta = Valor de mercado si liquido)
                    # Mapeo simple: si es CEDEAR o Acciones, hoy usamos Dolar CCL como proxy dummy o Blue
                    # Idealmente si es "Dolar Blue", usamos Blue Compra (puntas: Banco Compra = Lo que recibo)
                    market_rate = dolar_srv.get_rate(asset, "compra") 
                    
                    # Si devuelve 0 (ej: activo desconocido o pesos), fallback a 1 o precio costo promedio
                    if market_rate == 0:
                         # Fallback inteligente: si no hay cotización, asumimos que vale lo mismo (mantenemos valor libros)
                         # O si es Plazo Fijo, podríamos proyectar (pero v1 simple)
                         current_val = cost_basis 
                         market_rate = cost_basis / qty if qty else 0
                    else:
                        current_val = qty * market_rate
                    
                    diff = current_val - cost_basis
                    perf_pct = (diff / cost_basis) * 100 if cost_basis > 0 else 0
                    
                    total_invested += cost_basis
                    total_current_val += current_val
                    
                    portfolio_data.append({
                        "Activo": asset,
                        "Tenencia": qty,
                        "Precio Mercado": market_rate,
                        "Valor Actual": current_val,
                        "Costo Orig.": cost_basis,
                        "Rendimiento ($)": diff,
                        "Rendimiento (%)": perf_pct / 100 # Para dar formato %
                    })
            
            # 3. Mostrar Métricas Totales
            col_w1, col_w2, col_w3 = st.columns(3)
            col_w1.metric("Capital Invertido", f"${total_invested:,.0f}")
            
            start_delta = total_current_val - total_invested
            # Hack simple para formato currency: Streamlit maneja floats en delta con flecha automatica
            # y colores standard (Verde sube, Rojo baja).
            # Para texto custom, usamos delta como string.
            
            col_w2.metric("Valor de Mercado (Real)", f"${total_current_val:,.0f}", delta=f"{start_delta:,.2f}", delta_color="normal")

            # Calcular Valor Oficial (según pedido específico)
            rate_oficial = dolar_srv.get_official_sell()
            total_usd_holding = sum(d['cantidad'] for a, d in assets_agg.items() if 'USD' in str(a).upper() or 'DOLAR' in str(a).upper())
            val_oficial = total_usd_holding * rate_oficial
            
            col_w3.metric("Valor Oficial (ARS)", f"${val_oficial:,.0f}", help=f"Cotización Oficial Venta: ${rate_oficial:,.2f}")
            
            st.divider()
            
            # 4. Tabla Detallada
            df_portfolio = pd.DataFrame(portfolio_data)
            
            # Helper for currency formatting with negative sign before symbol
            def fmt_currency(x):
                s = f"${abs(x):,.0f}"
                return f"-{s}" if x < 0 else s
            
            # Helper for tenencia (no trailing zeros)
            def fmt_quantity(x):
                return f"{x:g}"

            st.dataframe(
                df_portfolio.style.format({
                    "Tenencia": fmt_quantity,
                    "Precio Mercado": "${:,.2f}",
                    "Valor Actual": "${:,.0f}",
                    "Costo Orig.": "${:,.0f}",
                    "Rendimiento ($)": fmt_currency,
                    "Rendimiento (%)": "{:.2%}"
                }), 
                width="stretch",
                hide_index=True
            )

    st.markdown(render_footer(), unsafe_allow_html=True)

if __name__ == "__main__":
    main()