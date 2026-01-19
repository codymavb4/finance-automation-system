import streamlit as st
import pandas as pd
import plotly.express as px
import sys
import os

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
    page_title="Dashboard EconoTotal V3.6",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# ==============================================================================
# 🟢 INICIO NUEVO CÓDIGO: BLOQUEO DE SEGURIDAD (PASO 2)
# ==============================================================================

# 1. Limpiamos caché al inicio para evitar que un cliente vea datos del anterior
# ELIMINADO: Esto borraba el caché de TODOS los usuarios concurrentes. 
# Ahora usamos load_data(sheet_name) que separa cachés por ID.
# st.cache_data.clear() 
# st.cache_resource.clear()

# 2. Inicializamos la Configuración para ver quién es el usuario
try:
    settings = Settings()
except Exception as e:
    st.error(f"Error crítico de sistema: {e}")
    st.stop()

# 3. EL MURO: Si SHEET_NAME es None, detenemos todo.
if settings.SHEET_NAME is None:
    # Intentamos obtener el email para el mensaje
    try:
        email_actual = st.experimental_user.email if st.experimental_user.email else "No Detectado"
    except:
        email_actual = "Usuario Externo"
        
    st.markdown(f"""
    <div style="background-color: #f8d7da; color: #721c24; padding: 20px; border-radius: 10px; border: 1px solid #f5c6cb; text-align: center;">
        <h2>🔐 Acceso Seguro</h2>
        <p>No pudimos detectar tu cuenta de Google automáticamente.</p>
        <p style="font-size: 0.9em;">Por motivos de seguridad y privacidad, ingresa tu email para validar tu identidad.</p>
    </div>
    """, unsafe_allow_html=True)

    # LOGIN MANUAL DE EMERGENCIA
    email_input = st.text_input("Ingresa tu Email Registrado:", placeholder="ejemplo@gmail.com")
    
    if st.button("🔓 Validar Identidad"):
        if email_input:
            email_key = email_input.strip().lower()
            
            # Validación Directa contra Secrets
            if "clients" in st.secrets:
                clients_dict = {k.lower(): v for k, v in st.secrets["clients"].items()}
                
                if email_key in clients_dict:
                    # ÉXITO: Recargamos usando este ID
                    sheet_id_manual = clients_dict[email_key]
                    st.session_state['manual_sheet_id'] = sheet_id_manual
                    st.session_state['manual_user_email'] = email_key
                    st.success("✅ Identidad Validada. Cargando tu Dashboard...")
                    st.rerun()
                else:
                    st.error("❌ Email no autorizado. Contacta a soporte.")
            else:
                st.error("❌ Error de configuración en el servidor.")
        else:
            st.warning("⚠️ Por favor ingresa un email.")
    
    # Si ya tenemos sesión manual validada, la usamos
    if 'manual_sheet_id' in st.session_state:
        # Sobrescribimos la config para continuar
        settings.SHEET_NAME = st.session_state['manual_sheet_id']
        st.info(f"🔑 Sesión Temporal: {st.session_state['manual_user_email']}")
    else:
        st.stop() # 🛑 AQUÍ MUERE EL CÓDIGO SI NO TIENE PERMISO Y NO SE LOGUEÓ


# 🛑 DEBUG MODE (Para detectar fugas)
# Mostrar info de sesión en el sidebar
with st.sidebar:
    st.header("🔧 Debug / Diagnóstico")
    try:
        debug_email = st.experimental_user.email
    except:
        debug_email = "No Detectado"
        
    st.write(f"**Usuario:** {debug_email}")
    
    if settings.SHEET_NAME:
        # Enmascarar ID
        masked_id = settings.SHEET_NAME[:5] + "..." + settings.SHEET_NAME[-5:]
        st.write(f"**Hoja ID:** {masked_id}")
        st.write(f"**Fuente:** {getattr(settings, 'CONFIG_SOURCE', 'Unknown')}")
        
        if "Finance_Automation_Test" in settings.SHEET_NAME:
            st.error("⚠️ ESTÁS VIENDO DATOS DE PRUEBA")
    else:
        st.write("**Hoja ID:** N/A")
        st.write(f"**Fuente:** {getattr(settings, 'CONFIG_SOURCE', 'Unknown')}")
        
    if st.button("🗑️ Borrar Caché Local"):
        st.cache_data.clear()
        st.cache_resource.clear()
        st.rerun()

    st.markdown("---")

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
    # 1. Header y Datos
    st.title("📊 Dashboard Financiero")
    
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
        # FIX: Pasamos ingresos, ahorro Y BALANCE para el cálculo correcto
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
        # FIX: Usamos el capital total acumulado
        capital_actual = metrics['ahorro'] + metrics['balance'] 
        meta_data = analytics.calculate_meta_status(capital_actual)

        # Lógica de Visualización Condicional
        progreso = meta_data['progreso_pct']
        nombre_meta = meta_data['nombre']
        target = meta_data['meta_objetivo']
        
        if progreso >= 1.0:
            # Estado: OBJETIVO LOGRADO
            st.markdown(f"""
            <div style="background-color: #d1e7dd; color: #0f5132; padding: 10px; border-radius: 5px; border: 1px solid #badbcc;">
                <h4 style="margin:0;">🎯 META: {nombre_meta} | ${capital_actual:,.0f} / ${target:,.0f} | Progreso: {progreso*100:.1f}%</h4>
            </div>
            <div style="background-color: #198754; color: white; padding: 10px; border-radius: 5px; margin-top: 5px; text-align: center; font-weight: bold;">
                🎉 ¡OBJETIVO LOGRADO! Superávit: ${meta_data['superavit']:,.0f}
            </div>
            """, unsafe_allow_html=True)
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

    if st.button("🔄 Actualizar Datos"):
        st.cache_data.clear()
        st.rerun()

if __name__ == "__main__":
    main()
# comentario