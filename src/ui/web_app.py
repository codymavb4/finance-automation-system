import streamlit as st
import sys
import os

# --- CORRECCIÓN ROBUSTA DE RUTAS (SOLUCIÓN DEFINITIVA) ---
# 1. Obtenemos la ruta absoluta de este archivo (web_app.py)
current_dir = os.path.dirname(os.path.abspath(__file__))

# 2. Subimos dos niveles para llegar a la raíz del proyecto
# De: .../finance-automation-system/src/ui
# A:  .../finance-automation-system
project_root = os.path.abspath(os.path.join(current_dir, "../../"))

# 3. Insertamos la raíz en la POSICIÓN 0 (Al principio de todo)
# Esto obliga a Python a buscar aquí antes que en cualquier librería instalada.
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 4. Debug (Opcional: ayuda a ver en logs si funcionó)
print(f"✅ Raíz del proyecto agregada: {project_root}")
# ---------------------------------------------------------

# Ahora los imports deberían funcionar sin fallas
try:
    from src.config import Config
    from src.services.google_sheets import GoogleSheetClient
    from src.logic.analytics import FinancialAnalytics
except ModuleNotFoundError as e:
    st.error(f"❌ Error Crítico de Importación: {e}")
    st.info(f"Rutas actuales: {sys.path}")
    st.stop()

# --- Configuración Visual ---
st.set_page_config(
    page_title="Dashboard EconoTotal V3.6",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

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
@st.cache_data(ttl=300)
def load_data():
    conf = Config()
    client = GoogleSheetClient(conf)
    raw_data = client.get_historical_data()
    meta_config = client.get_meta_memory() # Fetch meta from Z1:Z3
    return raw_data, meta_config

# --- Main App ---
def main():
    # 1. Header y Datos
    st.title("📊 Dashboard Financiero")
    
    with st.spinner("Sincronizando con Google Sheets..."):
        try:
            raw_data, meta_config = load_data()
            if not raw_data:
                st.error("No se pudieron cargar los datos.")
                return
            
            # Pass meta_config to Analytics
            analytics = FinancialAnalytics(raw_data, meta_config)
            
        except Exception as e:
            st.error(f"Error crítico: {e}")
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
