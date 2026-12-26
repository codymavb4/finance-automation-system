import streamlit as st
import pandas as pd
import plotly.express as px
import sys
import os
import base64
import time
import uuid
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
from src.logic.pendientes import (MAX_POR_APERTURA, hora_corta, mensaje_fallida, mensaje_pendiente,
                                  mensaje_procesada, pendiente_igual, procesar_pendientes)
from src.logic.formato import cantidad, dolares, escapar_markdown, pesos, plazo_meta, porcentaje
from src.ui.cotizaciones import html_cotizaciones, tarjetas_cotizacion
from src.ui.tabla_activos import linea_fuentes, tabla_activos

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


@st.cache_resource(show_spinner=False, ttl=3600)
def get_servicio_precios():
    """Precios de CEDEARs y cripto (src/services/precios.py): caché compartida; el último precio
    conocido se guarda en la base (tabla precios). Se rehace cada hora, como el del dólar."""
    from src.services.precios import ServicioPrecios
    return ServicioPrecios(almacen=get_repositorio(), coingecko_clave=get_setting("COINGECKO_API_KEY"))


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
    from src.logic.modelos_ia import usar_cadena_de
    from src.logic.processor import TransactionProcessor
    from src.logic import precio_momento
    repo = get_repositorio()
    usar_cadena_de(repo)   # la cadena de la app sale de la base (modelos_ia); si no responde, MODELOS_IA_APP
    processor = TransactionProcessor(Settings(), rapido=True, medidor=repo.registrar_llamada_ia)
    # "compré 0.01 BTC" sin monto: unidades × precio del momento (src/logic/precio_momento.py)
    processor.precio_al_momento = precio_momento.crear(get_servicio_precios())
    return processor


def _pendientes(repo, cliente):
    """Las cargas pendientes del usuario (y las procesadas sin avisar). Si la base no las tiene o falla, ninguna."""
    if cliente is None or not getattr(repo, "soporta_pendientes", False):
        return []
    try:
        return repo.pendientes_del_usuario(cliente)
    except Exception as e:
        print(f"[WARN] No se pudieron leer las cargas pendientes: {type(e).__name__}")
        return []


def render_pendientes(repo, cliente, pendientes):
    """Recuadro de pendientes (Descartar) y fallidas (Reintentar y Descartar), y el aviso verde (una vez)
    de las que ya se procesaron."""
    procesadas = [p for p in pendientes if p.estado == "procesada"]
    abiertas = [p for p in pendientes if p.estado in ("pendiente", "procesando", "fallida")]
    for p in procesadas:
        st.success(mensaje_procesada(p))
    if procesadas:
        try:
            repo.marcar_avisadas(cliente, [p.id for p in procesadas])
        except Exception as e:
            print(f"[WARN] No se pudieron marcar las cargas avisadas: {type(e).__name__}")
        _load_data_cached.clear()  # que el dashboard ya las incluya
    if not abiertas:
        return
    en_espera = [p for p in abiertas if p.estado != "fallida"]
    fallidas = [p for p in abiertas if p.estado == "fallida"]
    with st.container(border=True, key="pendientes"):
        if en_espera:
            st.markdown(f"**⏳ Pendientes ({len(en_espera)})**")
            st.caption("Se procesan solas cuando vuelva la IA, con su fecha y hora. Todavía no están en los totales.")
            _filas_pendientes(repo, cliente, en_espera)
        if en_espera and fallidas:
            st.divider()
        if fallidas:
            st.markdown(f"**❌ Cargas que no se pudieron procesar ({len(fallidas)})**")
            st.caption("No se procesan solas: corregilas cargándolas de nuevo o descartalas. "
                       "Reintentar las prueba otra vez. Todavía no están en los totales.")
            _filas_pendientes(repo, cliente, fallidas)


def _filas_pendientes(repo, cliente, cargas):
    for p in cargas:
        texto = escapar_markdown(" / ".join(l.strip() for l in p.texto.splitlines() if l.strip()))
        if p.estado == "fallida":
            col_texto, col_reintentar, col_descartar = st.columns([3, 1, 1], vertical_alignment="center")
            col_texto.markdown(f"❌ {hora_corta(p.cargado_en)} · {texto}  \n"
                               f":gray[{escapar_markdown(mensaje_fallida(p))}]")
            if col_reintentar.button("Reintentar", key=f"reintentar_{p.id}", width="stretch"):
                _reintentar_fallida(repo, cliente, p)
            if col_descartar.button("Descartar", key=f"descartar_{p.id}", width="stretch"):
                _descartar(repo, cliente, p)
            continue
        col_texto, col_boton = st.columns([4, 1], vertical_alignment="center")
        col_texto.markdown(f"{hora_corta(p.cargado_en)} · {texto}")
        if p.estado == "procesando":
            col_boton.caption("Procesando…")
        elif col_boton.button("Descartar", key=f"descartar_{p.id}", width="stretch"):
            _descartar(repo, cliente, p)


def _descartar(repo, cliente, p):
    try:
        ok = repo.descartar_pendiente(cliente, p.id)
    except Exception as e:
        ok = False
        print(f"[WARN] No se pudo descartar la carga pendiente #{p.id}: {type(e).__name__}")
    st.session_state['aviso_info_carga'] = ("🗑️ Carga pendiente descartada." if ok else
                                            "No se pudo descartar: puede que ya se esté procesando.")
    st.rerun()


def _reintentar_fallida(repo, cliente, p):
    """Vuelve a 'pendiente' con las cuentas en cero y se prueba en ese momento, en modo app."""
    try:
        if not repo.reintentar_fallida(cliente, p.id):
            aviso = "No se pudo reintentar: puede que ya se esté procesando."
        else:
            with st.spinner("Procesando con la IA..."):
                res = procesar_pendientes(repo, get_processor(), 1, usuario_id=cliente.id, modo="app", ids=[p.id],
                                          modo_diccionario=get_setting("DICCIONARIO_MODO"))
            if res.procesadas:
                aviso = None                        # el aviso verde sale de la lista en la próxima corrida
                _load_data_cached.clear()
            elif res.fallidas:
                aviso = "Volvió a fallar: revisá el texto, descartala y cargala de nuevo corregida."
            else:
                aviso = "La IA sigue sin responder: quedó pendiente y se reintenta sola."
    except Exception as e:
        aviso = "No se pudo reintentar ahora: quedó en la lista."
        print(f"[WARN] No se pudo reintentar la carga pendiente #{p.id}: {type(e).__name__}")
    if aviso:
        st.session_state['aviso_info_carga'] = aviso
    st.rerun()


def reintentar_pendientes_al_abrir(cliente):
    """Al final de la página, con el dashboard ya mostrado: como mucho MAX_POR_APERTURA pendientes de su
    turno (5 min, 30 min, 2 h), las más viejas, UNA vez por sesión (no en cada recarga de Streamlit)."""
    if st.session_state.get('pendientes_reintentadas'):
        return
    st.session_state['pendientes_reintentadas'] = True
    repo = get_repositorio()
    if cliente is None or not getattr(repo, "soporta_pendientes", False):
        return
    try:
        with st.spinner("Reintentando cargas pendientes..."):
            res = procesar_pendientes(repo, get_processor(), MAX_POR_APERTURA, usuario_id=cliente.id, modo="app",
                                      modo_diccionario=get_setting("DICCIONARIO_MODO"))
    except Exception as e:
        print(f"[WARN] No se pudieron reintentar las cargas pendientes: {type(e).__name__}")
        return
    if res.procesadas or res.fallidas:
        _load_data_cached.clear()
        st.rerun()   # para mostrar el aviso verde, la fallida en el recuadro y los totales nuevos


def _enviar_carga(repo, cliente, texto, estado):
    """Procesa el texto. Si la IA o la cotización no están, queda pendiente (aviso amarillo).
    Si no se guardó nada, el texto vuelve a la caja para no tener que escribirlo de nuevo."""
    # Una clave por envío: si esta corrida se corta y Streamlit la repite con el mismo texto,
    # se reusa la clave y la base no crea otra pendiente igual.
    envio = st.session_state.get('envio_carga')
    if not (envio and envio["texto"] == texto and not envio["hecho"]):
        envio = {"texto": texto, "clave": str(uuid.uuid4()), "hecho": False}
        st.session_state['envio_carga'] = envio
    with estado.container():
        with st.spinner("Procesando con la IA..."):
            try:
                res = cargar_texto(repo, cliente, texto, get_processor(),
                                   modo_diccionario=get_setting("DICCIONARIO_MODO"), clave_envio=envio["clave"])
            except Exception as e:
                res, error = None, e
            else:
                error = None
    envio["hecho"] = True
    if error is not None:
        st.session_state['carga_restaurar'] = texto
        st.session_state['aviso_error_carga'] = f"❌ No se guardó nada: {error}"
        st.rerun()
    if res.pendiente_id is not None:
        st.session_state['aviso_pendiente_carga'] = mensaje_pendiente(res.cargado_en)
        st.rerun()
    aviso = mensaje_carga(res)  # lo que entendió la IA: "Super Coto · Supermercado · −$ 15.000"
    aviso_meta = ("⚠️ No se entendió el monto de la meta. Probá así: META: Viaje, 2000000"
                  if res.metas_sin_monto else None)
    if aviso_meta:
        estado.warning(aviso_meta)
    if aviso:
        st.session_state['aviso_carga'] = aviso
        if aviso_meta:
            st.session_state['aviso_meta'] = aviso_meta  # que no se pierda con el rerun
        _load_data_cached.clear()  # que el dashboard lo muestre ya, sin esperar los 5 minutos
        st.rerun()


def render_carga(cliente):
    """
    Carga en el momento: se procesa con la IA y se guarda ya, sin esperar al bot.

    Todo vive en una caja fija: el formulario y, debajo del botón, UN lugar para el aviso que
    existe en cada corrida (vacío o no). Así ningún elemento cambia de posición entre corridas:
    si cambiaba (antes el aviso verde iba arriba y desaparecía al guardar), mientras la IA
    procesaba Streamlit mostraba en gris la caja de la corrida anterior y la página saltaba.

    Si la IA no responde, la carga queda pendiente y se ve en un recuadro debajo, con Descartar.
    """
    repo = get_repositorio()
    if 'carga_restaurar' in st.session_state:   # antes de crear la caja: después ya no se puede cambiar
        st.session_state['texto_carga'] = st.session_state.pop('carga_restaurar')
    with st.container(key="carga"):
        with st.form("carga_movimiento", clear_on_submit=True):
            texto = st.text_area(
                "✍️ Cargar movimiento",
                placeholder="Ej: 15000 super coto\nCobré 800000 de sueldo\nMETA: Viaje, 2000000, 2027-06-30",
                help="Un movimiento por línea. Para una meta, empezá la línea con META.",
                height=90,
                key="texto_carga",
            )
            enviado = st.form_submit_button("Guardar", type="primary", width="stretch")
        estado = st.empty()  # el único lugar del aviso: procesando, guardado, pendiente o error
        pendientes = _pendientes(repo, cliente)
        render_pendientes(repo, cliente, pendientes)

    if enviado and texto.strip():
        if pendiente_igual(texto, pendientes):
            st.session_state['carga_repetida'] = texto   # primero se pregunta (abajo)
        else:
            st.session_state.pop('carga_repetida', None)
            _enviar_carga(repo, cliente, texto, estado)
            return

    repetida = st.session_state.get('carga_repetida')
    if repetida:
        with estado.container():
            st.warning("Ya tenés esta carga pendiente. ¿Es otra?")
            col_si, col_no = st.columns(2)
            es_otra = col_si.button("Sí, es otra", key="repetida_si", width="stretch")
            cancelar = col_no.button("No, cancelar", key="repetida_no", width="stretch")
        if es_otra:
            st.session_state.pop('carga_repetida', None)
            _enviar_carga(repo, cliente, repetida, estado)
        elif cancelar:
            st.session_state.pop('carga_repetida', None)
            st.session_state['aviso_info_carga'] = "No se volvió a cargar: la pendiente sigue en la lista."
            st.rerun()
        return

    avisos = [(st.success, st.session_state.pop('aviso_carga', None)),
              (st.warning, st.session_state.pop('aviso_meta', None)),
              (st.warning, st.session_state.pop('aviso_pendiente_carga', None)),
              (st.error, st.session_state.pop('aviso_error_carga', None)),
              (st.info, st.session_state.pop('aviso_info_carga', None))]
    avisos = [(mostrar, texto_aviso) for mostrar, texto_aviso in avisos if texto_aviso]
    if avisos:
        with estado.container():
            for mostrar, texto_aviso in avisos:
                mostrar(texto_aviso)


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


@st.cache_resource(show_spinner=False, ttl=3600)
def get_dolar_service():
    """Una sola instancia compartida: su caché interna (1 h) evita llamar a DolarApi en cada clic.
    Se rehace cada hora: una instancia creada con código viejo no puede quedar viva para siempre."""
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
        col3.metric("Ahorro", pesos(metrics['ahorro']),
                    delta=f"{pesos(metrics['invertido'])} invertido", delta_color="off", delta_arrow="off",
                    help="Ingresos menos gastos: lo invertido más lo que quedó líquido.")
        col4.metric("Balance Líquido", pesos(metrics['balance']))

    st.markdown("---")

    # --- DIAGNÓSTICOS Y METAS ---
    c_diag1, c_diag2 = st.columns([1, 2])
    
    with c_diag1:
        health_pct, status, msg = analytics.calculate_health_kpi(metrics['ingresos'], metrics['ahorro'])
        if status == "SALUDABLE":
            st.success(msg)
        else:
            st.warning(msg) 
        
        # Eliminar Debug Prints para Prod
        # st.write("debug meta...", analytics.meta_config)

    with c_diag2:
        capital_actual = metrics['ahorro']  # mismo número que la tarjeta Ahorro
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
            plazo = plazo_meta(meta_data.get('fecha_objetivo'))
            m2.caption(("⌛ " if plazo.startswith("**Vencida") else "📅 ") + plazo)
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
            top_exp = analytics.get_top_expenses().copy()
            if "Monto" in top_exp.columns:
                top_exp["Monto"] = top_exp["Monto"].map(pesos)
            st.dataframe(top_exp, width="stretch", hide_index=True)

            st.subheader("Resumen Fiscal (AFIP)")
            fiscal = analytics.get_fiscal_summary()
            st.dataframe(
                pd.DataFrame([
                    {"Concepto": "Total Facturado", "Monto": pesos(fiscal['total_facturado'], 2)},
                    {"Concepto": "Impuestos Pagados", "Monto": pesos(fiscal['impuestos_pagados'], 2)}
                ]),
                width="stretch", hide_index=True
            )

        with c_tbl2:
            st.subheader("Evolución Mensual Numérica")
            evo_table = analytics.get_monthly_evolution_table().copy()
            for col in ("Ingresos", "Gastos", "Ahorro", "Balance"):
                if col in evo_table.columns:
                    evo_table[col] = evo_table[col].map(pesos)
            st.dataframe(evo_table, width="stretch", hide_index=True)

    with tab3:
        st.subheader("Historial")
        repo_hist, cliente_hist = get_repositorio(), st.session_state['cliente']
        if hasattr(repo_hist, "como_usuario") and getattr(cliente_hist, "id", None):
            # Con la base: editar y borrar desde la tabla (src/ui/historial.py)
            from src.logic.edicion import categorias_validas
            from src.ui.historial import render_historial
            render_historial(repo_hist, cliente_hist, categorias_validas(get_processor().config),
                             al_cambiar=_load_data_cached.clear)
        else:  # Google Sheets: solo la tabla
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
            # 2. Cotizaciones: los precios de CEDEARs y cripto se piden en otro hilo mientras se
            #    dibujan las del dólar, así abrir Patrimonio tarda lo que la fuente más lenta
            from concurrent.futures import ThreadPoolExecutor
            claves = patrimonio.claves_de_precio(tenencias)
            hilo_precios = ThreadPoolExecutor(max_workers=1)
            pedido_precios = hilo_precios.submit(get_servicio_precios().precios, claves) if claves else None
            hilo_precios.shutdown(wait=False)
            dolar_srv = get_dolar_service()
            
            # --- TICKER DE COTIZACIONES ---
            st.markdown("### 💵 Cotizaciones de Mercado (Referencia)")
            
            # Las 4 tarjetas en un solo bloque, cada nombre con su propia cotización (src/ui/cotizaciones.py)
            st.markdown(html_cotizaciones(tarjetas_cotizacion(dolar_srv)), unsafe_allow_html=True)

            st.divider()

            with st.spinner("Buscando precios..."):
                try:  # un error inesperado de las fuentes no rompe Patrimonio: esos activos quedan al costo
                    precios = pedido_precios.result() if pedido_precios else None
                except Exception as e:
                    print(f"[WARN] Precios por símbolo: {type(e).__name__}")
                    precios = None
                valuaciones = patrimonio.valuar(tenencias, dolar_srv, precios)

            total_invested = sum(v.tenencia.costo for v in valuaciones)
            total_current_val = sum(v.valor for v in valuaciones)
            al_costo = [v for v in valuaciones if v.al_costo]

            # 3. Mostrar Métricas Totales
            col_w1, col_w2, col_w3 = st.columns(3)
            col_w1.metric("Capital Invertido", pesos(total_invested))

            start_delta = total_current_val - total_invested
            col_w2.metric(
                "Valor de Mercado (Real)", pesos(total_current_val),
                # Streamlit decide el color por el "-" inicial: va un guion común, no el signo "−"
                delta=("-" if start_delta < 0 else "") + pesos(abs(start_delta)), delta_color="normal",
                help=(f"{len(al_costo)} activo(s) sin cotización suman a su costo." if al_costo else None),
            )

            # Valor de los dólares al tipo de cambio oficial
            usd, oficial_compra, en_pesos = patrimonio.dolares_al_oficial(tenencias, dolar_srv)
            col_w3.metric(
                "Tus dólares al oficial", pesos(en_pesos),
                delta=f"{dolares(usd)} × {pesos(oficial_compra)}", delta_color="off", delta_arrow="off",
                help="Solo los dólares que tenés (sin CEDEARs ni cripto), a lo que te dan si los vendés al oficial (compra).",
            )

            if al_costo:
                st.caption("ℹ️ Los activos sin cotización se muestran a lo que pagaste, sin ganancia ni pérdida: "
                           "nunca se inventa un precio.")

            st.divider()

            # 4. Tabla por activo: 5 columnas cortas, entra en el celular sin deslizar (src/ui/tabla_activos.py)
            df_portfolio, notas = tabla_activos(valuaciones)
            st.dataframe(df_portfolio, width="stretch", hide_index=True)
            for nota in notas:
                st.caption(f"— {escapar_markdown(nota)}")
            fuentes = linea_fuentes(precios)
            if fuentes:
                st.caption(fuentes)

    st.markdown(render_footer(), unsafe_allow_html=True)
    reintentar_pendientes_al_abrir(st.session_state['cliente'])   # último: el dashboard ya se ve

if __name__ == "__main__":
    main()