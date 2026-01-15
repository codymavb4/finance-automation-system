# 🤖 Financial Automation Bot (Versión 3.0)

Un sistema inteligente de finanzas personales automatizado con Python, Google Sheets y GitHub Actions. Diseñado para el contexto argentino 🇦🇷 con gestión fiscal, detección de inversiones y seguimiento de metas.

## 🚀 Funcionalidades Principales

### 1. Procesamiento Inteligente (ETL)
El bot lee datos desordenados de una hoja "Borrador" y los transforma en una base de datos estructurada.
- **Entiende lenguaje natural:** "Uber a casa", "Cena con amigos", "Pago VEP".
- **Clasificación automática:** Detecta categorías (Comida, Transporte, Servicios, etc.).
- **Limpieza de datos:** Convierte "1.500,00" a formato numérico, detecta fechas y signos.

### 2. Dashboard Patrimonial
No solo muestra gastos, sino tu salud financiera real.
- **Ingresos vs Gastos Reales:** Separa el consumo del ahorro.
- **Ahorro e Inversión:** Detecta compras de USD, CEDEARs o Plazos Fijos y los suma a tu patrimonio (no los cuenta como gasto perdido).
- **Asesor Financiero IA:** Un mensaje automático te alerta si tu tasa de ahorro es baja (<20%) o te felicita si es sólida.

### 3. Módulo Fiscal (AFIP) 🇦🇷
Ayuda a preparar tus papeles de trabajo para impuestos.
- **Categoría "Impuestos":** Detecta `Monotributo`, `Ingresos Brutos`, `VEP`.
- **Categoría "Deducibles":** Detecta gastos que se pueden deducir de Ganancias (`Prepaga`, `Servicio Doméstico`, `Donaciones`).
- **Resumen Fiscal:** Tabla dedicada en el Dashboard con totales facturados y deducibles.

### 4. Sistema de Metas (Goals) 🎯
Define un objetivo de ahorro y visualiza tu progreso.
- **Configuración Simple:** Escribe `META: Nombre, Monto, Fecha` en el borrador.
- **Seguimiento:** Calcula cuánto llevas ahorrado, cuánto te falta y cuánto debes ahorrar por mes para llegar a tiempo.

---

## 🛠️ Cómo Usar

### 1. Cargar Datos Diarios
Ve a la pestaña `Borrador_Finanzas` y escribe tus movimientos libremente en cualquier columna.
Ejemplos:
- `12/03 Uber al centro 4500`
- `Pago Monotributo 18000`
- `Cena 45000 Palermo`
- `Compra Dolar MEP 200000` (El bot detectará esto como Ahorro/Inversión).

### 2. Configurar una Meta
Para fijar un objetivo, escribe una línea con este formato (puede estar sola o mezclada con gastos):
`META: Vacaciones Disney, 6500000, 2026-12-01`

### 3. Ejecución
El sistema corre automáticamente **todos los días a las 00:00 (Hora Argentina)**.
También puedes ejecutarlo manualmente desde GitHub Actions -> "Run workflow".

---

## 📊 Estructura del Dashboard

- **A1-D3:** Métricas Clave (Ingresos, Gastos Consumo, Ahorro Acumulado, Balance Líquido).
- **A5:** Mensaje del Asesor Financiero (Alerta Roja / Verde).
- **A7:** Widget de Meta (Progreso y proyección mensual).
- **A11:** Tablas detalladas de gastos y evolución mensual.
- **H2:** Resumen Fiscal (Impuestos y Deducibles).
- **Gráficos:** Torta de Gastos (sin ahorros) y Barras de Evolución.

## 🔧 Instalación Local (Desarrollo)

1. Clonar repositorio.
2. Crear entorno virtual: `python -m venv venv`.
3. Instalar dependencias: `pip install -r requirements.txt`.
4. Configurar `.env` con `GCP_SERVICE_ACCOUNT_JSON`.
5. Ejecutar: `python main.py`.
