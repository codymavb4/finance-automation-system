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

from src.logic.analytics import FinancialAnalytics
from src.logic import patrimonio
from src.services.authentication import FirebaseAuth
from src.services.secrets_helper import is_admin, get_setting
from src.data import obtener_repositorio
from src.data.base import meta_como_filas
from src.logic.carga import cargar_texto, mensaje_carga
from src.logic.formato import escapar_markdown, pesos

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
    /* Encabezado */
    .et-header { display: flex; align-items: center; margin-bottom: 20px; }
    .et-logo { height: 60px; margin-right: 15px; border-radius: 10px; }
    .et-titulo { margin: 0 !important; font-size: 3rem !important; line-height: 1 !important; }
    .et-subtitulo { margin: 0; color: #888; font-size: 1.1rem; font-weight: 500; }
    /* Celular: encabezado compacto para que la carga y las métricas entren en la primera pantalla */
    @media (max-width: 640px) {
        .block-container { padding-top: 3.5rem; }
        .et-header { margin-bottom: 8px; }
        .et-logo { height: 36px; margin-right: 10px; border-radius: 8px; }
        .et-titulo { font-size: 1.6rem !important; padding: 0 !important; }
        .et-subtitulo { font-size: 0.8rem; }
        /* Métricas de 2 en 2, más compactas */
        .st-key-metricas [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 0.5rem !important; }
        .st-key-metricas [data-testid="stColumn"] {
            flex: 1 1 calc(50% - 0.25rem) !important;
            min-width: calc(50% - 0.25rem) !important;
            width: calc(50% - 0.25rem) !important;
        }
        .st-key-metricas div[data-testid="stMetric"] { padding: 10px 12px !important; }
        .st-key-metricas [data-testid="stMetricValue"] { font-size: 1.3rem !important; }
        .st-key-metricas [data-testid="stMetricLabel"] p { font-size: 0.8rem !important; }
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
        <div class="et-header">
            <img src="data:image/jpeg;base64,{img_b64}" class="et-logo">
            <div style="display: flex; flex-direction: column;">
                <h1 class="et-titulo">EconoTotal</h1>
                <p class="et-subtitulo">Dashboard Financiero {datetime.now().year}</p>
            </div>
        </div>
        """
    return f"""
        <div class="et-header">
            <div style="display: flex; flex-direction: column;">
                <h1 class="et-titulo">EconoTotal</h1>
                <p class="et-subtitulo">Dashboard Financiero {datetime.now().year}</p>
            </div>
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


# --- CAPA DE DATOS (Sheets o Postgres según DATA_BACKEND) ---
@st.cache_resource(show_spinner=False)
def get_repositorio():
    """Una sola conexión a la capa de datos para toda la app."""
    from src.data import backend_configurado
    if backend_configurado() == "postgres":
        return obtener_repositorio()
    try:  # solo Sheets: [clients] de secrets, para cuando no hay Registro de Clientes
        clientes_legacy = dict(st.secrets.get("clients", {}))
    except Exception:
        clientes_legacy = {}
    return obtener_repositorio(clientes_legacy=clientes_legacy)


def buscar_cliente(email):
    """Cliente activo con ese email, o None si no tiene datos asignados (usuario freemium)."""
    try:
        return get_repositorio().buscar_cliente_activo(email)
    except Exception as e:
        st.error(f"No se pudo leer la lista de clientes: {e}")
        return None


@st.cache_data(ttl=300, show_spinner=False)
def _load_data_cached(clave, _cliente):
    """Lee los datos una vez cada 5 minutos por usuario (la caché usa `clave`). Si falla, no se guarda."""
    repo = get_repositorio()
    return repo.leer_movimientos(_cliente), meta_como_filas(repo.leer_meta(_cliente))


def load_data(cliente):
    try:
        return _load_data_cached(cliente.clave, cliente)
    except Exception as e:
        print(f"Error loading data: {e}")
        return [], []


@st.cache_resource(show_spinner=False)
def get_processor():
    """El mismo procesador que usa el bot nocturno, en modo rápido (el usuario espera).
    Cada llamada a la IA se mide en la base (tabla llamadas_ia)."""
    from src.settings import Settings
    from src.logic.processor import TransactionProcessor
    return TransactionProcessor(Settings(), rapido=True, medidor=get_repositorio().registrar_llamada_ia)


def render_carga(cliente):
    """Carga en el momento: se procesa con la IA y se guarda ya, sin esperar al bot."""

    aviso = st.session_state.pop('aviso_carga', None)
    if aviso:
        st.success(aviso)

    with st.form("carga_movimiento", clear_on_submit=True):
        texto = st.text_area(
            "✍️ Cargar movimiento",
            placeholder="Ej: 15000 super coto\nCobré 800000 de sueldo\nMETA: Viaje, 2000000, 2027-06-30",
            help="Un movimiento por línea. Para una meta, empezá la línea con META.",
            height=90,
        )
        enviado = st.form_submit_button("Guardar", type="primary", width="stretch")

    if enviado and texto.strip():
        with st.spinner("Procesando con la IA..."):
            try:
                res = cargar_texto(get_repositorio(), cliente, texto, get_processor())
            except Exception as e:
                st.error(f"❌ No se guardó nada: {e}")
                return
        aviso = mensaje_carga(res)  # lo que entendió la IA: "Super Coto · Supermercado · −$ 15.000"
        if res.metas_sin_monto:
            st.warning("⚠️ No se entendió el monto de la meta. Probá así: META: Viaje, 2000000")
        if aviso:
            st.session_state['aviso_carga'] = aviso
            _load_data_cached.clear()  # que el dashboard lo muestre ya, sin esperar los 5 minutos
            st.rerun()


# Gráficos: que se lean en un celular (leyenda horizontal, sin barra de herramientas, altura fija)
CONFIG_GRAFICO = {"displayModeBar": False}


def estilo_grafico(fig, leyenda_abajo: bool = True):
    fig.update_layout(
        height=380,
        margin=dict(l=8, r=8, t=48, b=8),
        title_font_size=16,
        separators=",.",  # 1,5M y 1.500.000, al estilo argentino
        legend=dict(orientation="h", xanchor="center", x=0.5, title_text="",
                    **({"yanchor": "top", "y": -0.05} if leyenda_abajo else {"yanchor": "bottom", "y": 1.0})),
    )
    return fig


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
                        
                        # Verificar si es usuario Premium (cliente activo en la capa de datos)
                        cliente = buscar_cliente(email_input)
                        st.session_state['cliente'] = cliente
                        st.session_state['is_premium'] = cliente is not None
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
    *   ✅ Tus movimientos en una base de datos privada.
    *   ✅ Procesamiento diario con IA (Gemini 2.0).
    *   ✅ Valuación de Activos en Tiempo Real.
    *   ✅ Soporte Prioritario.
    
    **Pasos para activar:**
    1.  Realiza el pago/suscripción.
    2.  Envíanos el comprobante por WhatsApp.
    3.  Activamos tu cuenta y te avisamos: cerrá sesión y volvé a entrar.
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
    
    # 3. Soft-Lock: Si está autenticado pero NO es cliente activo (Freemium)
    if not st.session_state.get('cliente'):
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
            st.session_state['cliente'] = None
            st.session_state['show_admin_panel'] = False
            st.rerun()

    # Header Principal
    st.markdown(render_header(), unsafe_allow_html=True)
    render_carga(st.session_state['cliente'])
    # Carga de Datos usando el ID de la sesión
    with st.spinner(f"Sincronizando datos de {st.session_state['user_email']}..."):
        try:
            # Usamos el cliente guardado en sesión
            raw_data, meta_config = load_data(st.session_state['cliente'])
            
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
    with st.container(key="metricas"):  # la clave le da la clase CSS .st-key-metricas (2x2 en el celular)
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Ingresos", pesos(metrics['ingresos']))
        col2.metric("Gastos", pesos(metrics['gastos']), delta_color="inverse")
        col3.metric("Ahorro", pesos(metrics['ahorro']))
        col4.metric("Balance Líquido", pesos(metrics['balance']))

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
                <h4 style="margin:0;">🎯 META: {nombre_meta} | {escapar_markdown(pesos(capital_actual))} / {escapar_markdown(pesos(target))} | Progreso: {progreso*100:.1f}%</h4>
            </div>
            <div style="background-color: #198754; color: white; padding: 10px; border-radius: 5px; margin-top: 5px; text-align: center; font-weight: bold;">
                🎉 ¡OBJETIVO LOGRADO! Superávit: {escapar_markdown(pesos(meta_data['superavit']))}
            </div>
            """, unsafe_allow_html=True)
            
        elif target <= 1:
            st.info("🎯 **Meta no configurada.** Cargala arriba empezando con META (ej: META: Viaje, 2000000).")
            
        else:
            st.markdown(f"🎯 Meta: {escapar_markdown(nombre_meta)} | {escapar_markdown(pesos(capital_actual))} / <span style='background-color:rgba(0, 200, 83, 0.2); color:#00c853; padding:2px 6px; border-radius:4px;'>{escapar_markdown(pesos(target))}</span>", unsafe_allow_html=True)
            st.progress(progreso)
            
            m1, m2, m3 = st.columns(3)
            m1.caption(f"💰 **Faltan:** {escapar_markdown(pesos(meta_data['monto_faltante']))}")
            dias = meta_data['dias_restantes']
            m2.caption(f"📅 **Días Restantes:** {dias}" if dias >= 0 else f"⌛ **Meta vencida** hace {-dias} días")
            m3.caption(f"📉 **Ahorro/Mes:** {escapar_markdown(pesos(meta_data['ahorro_mensual_necesario']))}")

    st.markdown("---")

    # --- PESTAÑAS PRINCIPALES ---
    tab1, tab2, tab3, tab4 = st.tabs(["📊 Gráficos", "📋 Tablas", "📝 Historial", "💎 Patrimonio"])  # cortos: entran en el celular

    with tab1:
        c_chart1, c_chart2 = st.columns(2)
        with c_chart1:
            dist_df = analytics.get_expense_distribution()
            if not dist_df.empty:
                fig_pie = px.pie(dist_df, values='Monto', names='Categoría', title="Distribución de Gastos", hole=0.4)
                fig_pie.update_traces(textposition="inside", textinfo="percent")
                st.plotly_chart(estilo_grafico(fig_pie), width="stretch", config=CONFIG_GRAFICO)
        with c_chart2:
            evo_df = analytics.get_monthly_evolution_table()
            if not evo_df.empty:
                evo_melt = evo_df.melt(id_vars=['Mes'], value_vars=['Ingresos', 'Gastos'], var_name='Tipo', value_name='Monto')
                fig_bar = px.bar(evo_melt, x='Mes', y='Monto', color='Tipo', barmode='group', title="Evolución Mensual",
                                 color_discrete_map={'Ingresos': '#00CC96', 'Gastos': '#EF553B'})
                # Fix: Force categorical axis to prevent awkward time scaling with single points
                fig_bar.update_xaxes(type='category', title_text="")
                fig_bar.update_yaxes(title_text="", tickprefix="$ ")
                st.plotly_chart(estilo_grafico(fig_bar, leyenda_abajo=False), width="stretch", config=CONFIG_GRAFICO)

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
        st.subheader("Historial")
        raw_tx = analytics.get_recent_transactions(500)
        if raw_tx.empty:
            st.info("Todavía no hay movimientos.")
        else:
            # Lo que importa primero (en el celular entra sin deslizar); el resto, a la derecha
            principales = ["Fecha_Movimiento", "Descripción", "Monto", "Categoría"]
            extra = [c for c in ("Tipo_Activo", "Simbolo", "Cantidad_Activo") if c in raw_tx.columns]
            tabla = raw_tx[principales + extra].copy()
            tabla["Monto"] = tabla["Monto"].map(pesos)
            st.dataframe(
                tabla,
                width="stretch",
                hide_index=True,
                column_config={
                    "Fecha_Movimiento": st.column_config.DateColumn("Fecha", format="DD/MM/YY", width="small"),
                    "Descripción": st.column_config.TextColumn("Descripción", width="medium"),
                    "Monto": st.column_config.TextColumn("Monto", width="small"),
                    "Tipo_Activo": st.column_config.TextColumn("Activo"),
                    "Simbolo": st.column_config.TextColumn("Símbolo"),
                    "Cantidad_Activo": st.column_config.TextColumn("Cantidad"),
                },
            )
    
    with tab4:
        st.subheader("Gestión de Patrimonio e Inversiones")
        
        # 1. Tenencias por activo y símbolo, con ventas a costo promedio (src/logic/patrimonio.py)
        tenencias = patrimonio.calcular_tenencias(raw_data)

        if not tenencias:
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

            with st.spinner("Calculando valorizaciones..."):
                valuaciones = patrimonio.valuar(tenencias, dolar_srv)

            total_invested = sum(v.tenencia.costo for v in valuaciones)
            total_current_val = sum(v.valor for v in valuaciones)
            al_costo = [v for v in valuaciones if v.al_costo]

            # 3. Mostrar Métricas Totales
            col_w1, col_w2, col_w3 = st.columns(3)
            col_w1.metric("Capital Invertido", f"${total_invested:,.0f}")

            start_delta = total_current_val - total_invested
            col_w2.metric(
                "Valor de Mercado (Real)", f"${total_current_val:,.0f}",
                delta=f"{start_delta:,.2f}", delta_color="normal",
                help=(f"{len(al_costo)} activo(s) sin cotización suman a su costo." if al_costo else None),
            )

            # Valor de los dólares al tipo de cambio oficial
            rate_oficial = dolar_srv.get_official_sell()
            val_oficial = patrimonio.dolares_en_mano(tenencias) * rate_oficial
            col_w3.metric("Valor Oficial (ARS)", f"${val_oficial:,.0f}", help=f"Cotización Oficial Venta: ${rate_oficial:,.2f}")

            if al_costo:
                st.caption("ℹ️ Los activos sin cotización se muestran a lo que pagaste, sin ganancia ni pérdida: "
                           "nunca se inventa un precio. La cotización de CEDEARs y cripto por símbolo llega en la próxima versión.")

            st.divider()

            # 4. Tabla Detallada
            df_portfolio = pd.DataFrame([{
                "Activo": v.tenencia.nombre,
                "Tenencia": None if v.tenencia.incompleta else v.tenencia.cantidad,
                "Precio Mercado": v.precio,
                "Valor Actual": v.valor,
                "Costo Orig.": v.tenencia.costo,
                "Rendimiento ($)": v.rendimiento,
                "Rendimiento (%)": v.rendimiento_pct,
                "Fuente / Nota": v.fuente or v.nota,
            } for v in valuaciones])

            # Helper for currency formatting with negative sign before symbol
            def fmt_currency(x):
                if x is None or pd.isna(x):
                    return "—"
                s = f"${abs(x):,.0f}"
                return f"-{s}" if x < 0 else s

            # Helper for tenencia (no trailing zeros)
            def fmt_quantity(x):
                return "—" if x is None or pd.isna(x) else f"{x:g}"

            def fmt_precio(x):
                return "sin cotización" if x is None or pd.isna(x) else f"${x:,.2f}"

            def fmt_pct(x):
                return "—" if x is None or pd.isna(x) else f"{x:.2%}"

            st.dataframe(
                df_portfolio.style.format({
                    "Tenencia": fmt_quantity,
                    "Precio Mercado": fmt_precio,
                    "Valor Actual": "${:,.0f}",
                    "Costo Orig.": "${:,.0f}",
                    "Rendimiento ($)": fmt_currency,
                    "Rendimiento (%)": fmt_pct,
                }),
                width="stretch",
                hide_index=True
            )

    st.markdown(render_footer(), unsafe_allow_html=True)

if __name__ == "__main__":
    main()