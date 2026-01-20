# 📊 EconoTotal v3.6 - Sistema de Automatización Financiera

**EconoTotal** es un sistema inteligente que automatiza el seguimiento de tus finanzas personales y empresariales. Olvídate de categorizar gastos manualmente en Excel; escribe lo que gastaste en lenguaje natural y deja que EconoTotal haga el resto.

![alt text](../Capturas_Streamlit/Dashboard1.png)
![alt text](../Capturas_Streamlit/AnalisisVisual.png)
![alt text](../Capturas_Streamlit/TablaControl.png)
![alt text](../Capturas_Streamlit/HistorialTransacciones.png)
---

## 🚀 Características Principales

*   **💬 Input Natural:** Escribe gastos como si chatearas (ej: *"Cena con amigos 15000"*). El sistema detecta fecha, monto y concepto automáticamente.
*   **🧠 Potenciado por Google Gemini:** Utilizamos IA Generativa de última generación para entender el contexto de tus gastos, detectar anomalías y categorizar con precisión humana (Supermercado, Ocio, Servicios, etc.).
*   **🎯 Metas Dinámicas:** Configura objetivos financieros (ej: "Viaje a Japón") y sigue tu progreso en tiempo real con barras de estado y cálculos de superávit.
*   **🌙 Dark Mode:** Dashboard visual profesional, optimizado para bajo consumo visual y alta legibilidad.
*   **🛡️ Multi-Tenancy Seguro:** Arquitectura diseñada para múltiples usuarios con aislamiento total de datos mediante Google Sheets privados.

---

## 🛠️ ¿Cómo Funciona?

El sistema opera en un ciclo de 3 pasos simples:

### 1. El Borrador (Google Sheets)
En tu hoja de cálculo asignada, ve a la pestaña **`Borrador_Finanzas`** y escribe tus movimientos libremente:

> *   Sueldo Enero 500.000
> *   Compra Coto 45.000
> *   Uber a casa 3.500
> *   **META: Auto Nuevo, 8000000, 2026-12-01**

### 2. El Procesador (Google Gemini)
Todas las noches a la **00:00**, nuestro **Bot Financiero** se despierta, lee tu borrador, limpia los datos, categoriza cada gasto y lo guarda en tu base de datos histórica segura. ¡Tu borrador quedará limpio para el día siguiente!

### 3. El Panel de Control (Web App)
Accede a tu Dashboard privado para ver métricas en tiempo real:
*   KPIs de Salud Financiera.
*   Gráficos de evolución mensual.
*   Distribución de gastos.
*   Estado de tus objetivos.

---

## 💻 Instalación (Desarrolladores)

Si deseas desplegar tu propia instancia de EconoTotal:

1.  **Clonar Repositorio:**
    git clone https://github.com/tu-usuario/econo-total.git
    cd econo-total

2.  **Instalar Dependencias:**
    pip install -r requirements.txt

3.  **Configuración:**
    *   Crea un proyecto en Google Cloud Platform y habilita la API de Google Sheets.
    *   Genera una Service Account y descarga el JSON.
    *   Crea un archivo `.env` (ver `.env.example`) o configura los Secrets en tu entorno de despliegue.

4.  **Ejecutar Localmente:**
    streamlit run src/ui/web_app.py

---

## 🔒 Privacidad y Seguridad

EconoTotal v3.6 implementa una arquitectura **Zero Trust**:
*   **Aislamiento:** Cada cliente tiene su propia hoja de cálculo encriptada por Google.
*   **Acceso:** El Dashboard valida tu identidad contra una lista blanca segura.
*   **Sin Fugas:** La memoria de procesamiento es volátil; no guardamos tus datos bancarios en nuestros servidores, solo procesamos y devolvemos a tu hoja.

---

*Desarrollado con ❤️ y Python por Juan Tech.*
