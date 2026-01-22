# 📊 EconoTotal v3.7 - Sistema de Automatización Financiera

**EconoTotal** es un sistema inteligente que automatiza el seguimiento de tus finanzas personales y empresariales. Olvídate de categorizar gastos manualmente en Excel; escribe lo que gastaste en lenguaje natural y deja que EconoTotal haga el resto.

---

## 🌟 Novedades v3.7 (Gestión de Activos)

Esta versión introduce un módulo completo de inversiones y patrimonio:

*   **📈 Gestión de Activos:** Detecta automáticamente compras de **Dólar (Blue/MEP/Oficial), CEDEARs y Crypto**.
    *   *Ejemplo:* "Compré 200 dólares blue a 1200" → Se guarda como Activo: USD, Cantidad: 200, Cotización: 1200.
*   **💱 Valuación en Tiempo Real:** Se conecta a la API de **DolarApi.com** para actualizar el valor de tu cartera al precio de venta actual (Blue, MEP, CCL, Cripto).
*   **🔄 Recarga Manual:** Nuevo botón en la App para limpiar caché y recargar datos de la hoja instantáneamente.
*   **📊 Tablero de Patrimonio:** Nueva pestaña dedicada para ver tu "Tenencia Real", valorizada en pesos al día de hoy, con indicadores de Ganancia/Pérdida.
*   **🔓 Registro Abierto & Freemium:** Nuevo sistema de registro de cuentas con validación por "Activación Soft-Lock".
*   **🔌 App_Config:** Nueva arquitectura de configuración que desacopla la lógica del backend de la visualización.

---

## 🚀 Características Principales

*   **💬 Input Natural:** Escribe gastos como si chatearas (ej: *"Cena con amigos 15000"*). El sistema detecta fecha, monto y concepto automáticamente.
*   **🧠 Potenciado por Google Gemini:** Utilizamos IA Generativa de última generación para entender el contexto de tus gastos, detectar anomalías y categorizar con precisión humana (Supermercado, Ocio, Servicios, etc.).
*   **🎯 Metas Dinámicas:** Configura objetivos financieros (ej: "Viaje a Japón") y sigue tu progreso en tiempo real.
*   **🌙 Dark Mode:** Dashboard visual profesional, optimizado para bajo consumo visual.
*   **🛡️ Multi-Tenancy Seguro:** Arquitectura diseñada para múltiples usuarios con aislamiento total de datos.

---

## 🛠️ ¿Cómo Funciona?

El sistema opera en un ciclo de 3 pasos simples:

### 1. El Borrador (Google Sheets)
En tu hoja de cálculo asignada, ve a la pestaña **`Borrador_Finanzas`** y escribe tus movimientos libremente:

> *   Sueldo Enero 500.000
> *   Compra Coto 45.000
> *   **Compre 100 dolares blue** (¡Nuevo v3.7!)
> *   **META: Auto Nuevo, 8000000, 2026-12-01**

### 2. El Procesador (Google Gemini + DolarApi)
Todas las noches a la **00:00**, nuestro **Bot Financiero** se despierta, lee tu borrador, cotiza tus activos y lo guarda en tu base de datos histórica.

### 3. El Panel de Control (Web App)
Accede a tu Dashboard privado:
*   KPIs de Salud Financiera.
*   **Nueva Pestaña Patrimonio:** Tenencia de activos y ROI.
*   Gráficos de evolución y distribución.

---

## 💻 Instalación (Desarrolladores)

Si deseas desplegar tu propia instancia de EconoTotal:

1.  **Clonar Repositorio:**
    `git clone https://github.com/tu-usuario/econo-total.git`
    `cd econo-total`

2.  **Instalar Dependencias:**
    `pip install -r requirements.txt`

3.  **Configuración:**
    *   Crea un proyecto en GCP con acceso a Google Sheets.
    *   Genera la Service Account.
    *   Crea un archivo `.env` o Secrets en Streamlit.

4.  **Ejecutar Localmente:**
    `streamlit run src/ui/web_app.py`

---

## 🔒 Privacidad y Seguridad

EconoTotal v3.7 implementa una arquitectura **Zero Trust**:
*   **Aislamiento:** Cada cliente tiene su propia hoja de cálculo encriptada por Google.
*   **SaaS Freemium:** El acceso es público, pero la vinculación a una hoja de datos requiere activación administrativa (Soft-Lock), garantizando control total sobre quién consume recursos.
*   **Sin Fugas:** La memoria de procesamiento es volátil; no guardamos tus datos bancarios en nuestros servidores, solo procesamos y devolvemos a tu hoja.

---

*Desarrollado con ❤️ y Python por Juan Tech.*
