import streamlit as st
import pandas as pd
import plotly.express as px
import sys
import os
import base64
from datetime import datetime

# --- INICIO DEL PARCHE OBLIGATORIO ---
current_dir = os.path.dirname(os.path.abspath(__file__))
root_path = os.path.abspath(os.path.join(current_dir, "../../"))
sys.path.insert(0, root_path)
# --- FIN DEL PARCHE ---

from src.settings import Settings
from src.services.google_sheets import GoogleSheetClient
from src.logic.analytics import FinancialAnalytics

# --- Configuración Visual ---
st.set_page_config(
    page_title="EconoTotal App",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# ==============================================================================
# 🟢 INICIO NUEVO CÓDIGO: BLOQUEO DE SEGURIDAD (PASO 2)
# ==============================================================================

# --- Helpers Visuales (Globales) ---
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
             <p style="margin: 0; color: #888; font-size: 1.1rem; font-weight: 500;">Dashboard Financiero {datetime.now().year}</p>
        </div>
    """

def render_footer():
    return """
    <br><br>
    <div style="width: 100%; text-align: center; padding: 20px; border-top: 1px solid #333; color: #888;">
        <p style="font-size: 0.9rem; margin: 0;">EconoTotal © 2026 | Desarrollado por <strong>JuanTech</strong> ✨</p>
    </div>
    """

# 1. Limpiamos caché al inicio para evitar que un cliente vea datos del anterior
# ELIMINADO: Esto borraba el caché de TODOS los usuarios concurrentes. 
# Ahora usamos load_data(sheet_name) que separa cachés por ID.
# st.cache_data.clear() 
# st.cache_resource.clear()

# 2. Inicializamos la Configuración para ver quién es el usuario
try:
    settings = Settings()
    
    # 2.1 RECUPERACIÓN DE SESIÓN (Prioritario antes de mostrar login)
    if 'manual_sheet_id' in st.session_state:
        settings.SHEET_NAME = st.session_state['manual_sheet_id']
        # Mensaje discreto de restauración
        if 'login_success_shown' not in st.session_state:
            st.toast(f"🔓 Sesión Activa: {st.session_state['manual_user_email']}", icon="✅")
            st.session_state['login_success_shown'] = True

except Exception as e:
    st.error(f"Error crítico de sistema: {e}")
    st.stop()

# 3. EL MURO: SOLO mostramos Login si tras recuperar sesión sigue siendo None
if settings.SHEET_NAME is None:
    # --- UI LOGIN ---
    st.markdown(render_header(), unsafe_allow_html=True)
    st.markdown("---")
    
    # Mensaje de Alerta (Versión Compacta)
    st.markdown(f"""
    <div style="background-color: #2b0c0e; color: #e6a5ac; padding: 15px; border-radius: 8px; border: 1px solid #5c1e23; margin-bottom: 20px; font-size: 0.9rem; display: flex; align-items: center;">
        <span style="font-size: 1.5rem; margin-right: 15px;">🔒</span>
        <div>
            <strong>Acceso Seguro Requerido</strong><br>
            Ingresa tu email registrado para validar tu identidad y acceder a los datos.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # LOGIN MANUAL DE EMERGENCIA
    with st.form("auth_form"):
        col_log1, col_log2 = st.columns([2, 1])
        with col_log1:
            email_input = st.text_input("Ingresa tu Email Registrado:", placeholder="ejemplo@gmail.com")
        
        with col_log2:
            st.write("") # Spacer
            st.write("") 
            submitted = st.form_submit_button("🔓 Validar Identidad")
        
        if submitted:
            if email_input:
                email_key = email_input.strip().lower()
                
                # Validación Directa contra Secrets
                if "clients" in st.secrets:
                    clients_dict = {k.lower(): v for k, v in st.secrets["clients"].items()}
                    
                    if email_key in clients_dict:
                        # ÉXITO: Guardamos en Session State
                        sheet_id_manual = clients_dict[email_key]
                        st.session_state['manual_sheet_id'] = sheet_id_manual
                        st.session_state['manual_user_email'] = email_key
                        # No mostramos success aquí, hacemos rerun y el toast de arriba saldrá
                        st.rerun()
                    else:
                        st.error("❌ Email no autorizado. Contacta a soporte.")
                else:
                    st.error("❌ Error de configuración en el servidor.")
            else:
                st.warning("⚠️ Por favor ingresa un email.")
    
    st.markdown(render_footer(), unsafe_allow_html=True)
    
    # Si llegamos aquí y sigue siendo None, paramos
    st.stop()
# ---------------------------------------------------------
# 🎨 ESTILOS Y DASHBOARD
# ---------------------------------------------------------

# Estilos CSS Custom para compactar y tema oscuro
st.markdown("""
<style>
    /* Metric Cards Styling for Dark Theme */
    div[data-testid="stMetric"] {
        background-color: #262730;
        border: 1px solid #3d3d3d;
        padding: 15px;
        border-radius: 10px;
        box-shadow: 2px 2px 5px rgba(0,0,0,0.3);
    }
    /* Estilo para mensaje de éxito custom */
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

# --- Carga de Datos ---
# EL CAMBIO CLAVE: Agregamos el argumento 'sheet_name'
@st.cache_data(ttl=300, show_spinner=False)
def load_data(sheet_name): 
    # 1. Creamos la config base (Ahora Settings)
    conf = Settings()
    
    # 2. 🚨 FORZAMOS EL CAMBIO: Sobrescribimos el nombre de la hoja en la config
    # con el nombre específico que recibimos de argumento.
    # Esto asegura que el cliente de Google Sheets apunte a la hoja correcta.
    conf.SHEET_NAME = sheet_name 
    
    # 3. Iniciamos el cliente con esa config específica
    client = GoogleSheetClient(conf)
    
    # 4. Descargamos
    raw_data = client.get_historical_data()
    meta_config = client.get_meta_memory()
    
    return raw_data, meta_config


# --- Main App ---
def main():
    # 0. Sidebar & Branding (Helpers Globales Ahora)
    
    # 1. Header y Datos
    st.markdown(render_header(), unsafe_allow_html=True)
    st.markdown("---")

    with st.spinner("Sincronizando con Google Sheets..."):
        try:
            # CAMBIO CLAVE AQUÍ:
            # Le pasamos la hoja que validamos en el paso de seguridad (settings.SHEET_NAME)
            raw_data, meta_config = load_data(settings.SHEET_NAME)
            
            if not raw_data:
                st.error("No se pudieron cargar los datos.")
                return
            
            # Pass meta_config to Analytics
            analytics = FinancialAnalytics(raw_data, meta_config)
            
        except Exception as e:
            st.error(f"Error crítico cargando datos: {e}")
            return

    # 2. KPIs Principales
    metrics = analytics.calculate_basic_metrics()
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Ingresos", f"${metrics['ingresos']:,.0f}")
    col2.metric("Gastos", f"${metrics['gastos']:,.0f}", delta_color="inverse")
    col3.metric("Ahorro", f"${metrics['ahorro']:,.0f}")
    col4.metric("Balance Líquido", f"${metrics['balance']:,.0f}")

    st.markdown("---")

    # 3. Diagnóstico (Health & Meta)
    c_diag1, c_diag2 = st.columns([1, 2])
    
    with c_diag1:
        # Semáforo de Salud
        health_pct, status, msg = analytics.calculate_health_kpi(
            metrics['ingresos'], 
            metrics['ahorro'], 
            metrics['balance']
        )
        if status == "SALUDABLE":
            st.success(msg)
        else:
            st.warning(msg)

    with c_diag2:
        # Meta 2026
        capital_actual = metrics['ahorro'] + metrics['balance'] 
        meta_data = analytics.calculate_meta_status(capital_actual)

        # Lógica de Visualización Condicional
        progreso = meta_data['progreso_pct']
        nombre_meta = meta_data['nombre']
        target = meta_data['meta_objetivo']
        
        if progreso >= 1.0 and target > 1:
            # Estado: OBJETIVO LOGRADO
            st.markdown(f"""
            <div style="background-color: #d1e7dd; color: #0f5132; padding: 10px; border-radius: 5px; border: 1px solid #badbcc;">
                <h4 style="margin:0;">🎯 META: {nombre_meta} | ${capital_actual:,.0f} / ${target:,.0f} | Progreso: {progreso*100:.1f}%</h4>
            </div>
            <div style="background-color: #198754; color: white; padding: 10px; border-radius: 5px; margin-top: 5px; text-align: center; font-weight: bold;">
                🎉 ¡OBJETIVO LOGRADO! Superávit: ${meta_data['superavit']:,.0f}
            </div>
            """, unsafe_allow_html=True)
            
        elif target <= 1:
            # Estado: SIN META
            st.info("🎯 **Meta no configurada.** Puedes definir una en la hoja 'Borrador_Finanzas' (ej: 'META: Auto, 5000, 20-12-2026').")
            
        else:
            # Estado: EN PROGRESO
            st.progress(progreso, text=f"🎯 Meta: {nombre_meta} | ${capital_actual:,.0f} / ${target:,.0f}")
            
            m1, m2, m3 = st.columns(3)
            m1.caption(f"💰 **Faltan:** ${meta_data['monto_faltante']:,.0f}")
            m2.caption(f"📅 **Días Restantes:** {meta_data['dias_restantes']}")
            m3.caption(f"📉 **Ahorro/Mes:** ${meta_data['ahorro_mensual_necesario']:,.0f}")

    st.markdown("---")

    # 4. Pestañas de Contenido
    tab1, tab2, tab3 = st.tabs(["📊 Análisis Visual", "📋 Tablas de Control", "📝 Historial Transacciones"])

    with tab1:
        c_chart1, c_chart2 = st.columns(2)
        with c_chart1:
            dist_df = analytics.get_expense_distribution()
            if not dist_df.empty:
                fig_pie = px.pie(dist_df, values='Monto', names='Categoría', title="Distribución de Gastos", hole=0.4)
                st.plotly_chart(fig_pie, use_container_width=True)
        with c_chart2:
            evo_df = analytics.get_monthly_evolution_table()
            if not evo_df.empty:
                evo_melt = evo_df.melt(id_vars=['Mes'], value_vars=['Ingresos', 'Gastos'], var_name='Tipo', value_name='Monto')
                fig_bar = px.bar(evo_melt, x='Mes', y='Monto', color='Tipo', barmode='group', title="Evolución Mensual",
                                 color_discrete_map={'Ingresos': '#00CC96', 'Gastos': '#EF553B'})
                st.plotly_chart(fig_bar, use_container_width=True)

    with tab2:
        c_tbl1, c_tbl2 = st.columns([1, 2])
        with c_tbl1:
            st.subheader("Top Gastos")
            top_exp = analytics.get_top_expenses()
            st.dataframe(top_exp, use_container_width=True, hide_index=True, column_config={"Monto": st.column_config.NumberColumn(format="$%.0f")})

            st.subheader("Resumen Fiscal (AFIP)")
            fiscal = analytics.get_fiscal_summary()
            st.dataframe(
                pd.DataFrame([
                    {"Concepto": "Total Facturado", "Monto": fiscal['total_facturado']},
                    {"Concepto": "Impuestos Pagados", "Monto": fiscal['impuestos_pagados']}
                ]),
                use_container_width=True, hide_index=True, column_config={"Monto": st.column_config.NumberColumn(format="$%.2f")}
            )

        with c_tbl2:
            st.subheader("Evolución Mensual Numérica")
            evo_table = analytics.get_monthly_evolution_table()
            st.dataframe(
                evo_table, 
                use_container_width=True, 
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
            raw_tx, 
            use_container_width=True, 
            hide_index=True,
            column_config={
                "Monto": st.column_config.NumberColumn(format="$%.2f"),
                "Fecha_Movimiento": st.column_config.DateColumn(format="DD/MM/YYYY")
            }
        )

    # Footer (Usando Helper Global)
    st.markdown(render_footer(), unsafe_allow_html=True)

if __name__ == "__main__":
    main()