# 📊 Financial Automation Bot (Versión 3.6) - Manual de Usuario

Bienvenido a tu asistente personal de finanzas. Este sistema transforma la tarea tediosa de llevar cuentas en un proceso automático e inteligente. Tú solo escribes lo que gastas como si fuera un chat, y el bot se encarga de organizar, calcular impuestos, medir tu progreso y graficar tu evolución.

Diseñado específicamente para el contexto argentino 🇦🇷 (AFIP, Dólar, Inflación).

---

## 🛠️ ¿Cómo se usa? (Tu única tarea)

Tu interacción con el sistema se reduce a una sola pestaña en Google Sheets llamada **"Borrador_Finanzas"**.

### 1. Carga de Gastos e Ingresos
No necesitas llenar columnas específicas ni seleccionar categorías de una lista. Simplemente escribe en la hoja de borrador lo que hiciste, usando tu propio lenguaje.

**Ejemplos válidos:**
> "Cena en Palermo 45000"
> "Uber al trabajo 8500"
> "Pago Monotributo enero 18000"
> "Cobro factura cliente 350000"
> "Compra 200 USD MEP"

**El bot es inteligente:**
* Detecta automáticamente si es **Gasto** (Uber) o **Ingreso** (Cobro).
* Reconoce **Inversiones**: Si compras Dólares, CEDEARs o haces un Plazo Fijo, **no lo cuenta como gasto perdido**, sino como movimiento patrimonial (Ahorro).
* Limpia los números: Entiende "$1.500,00", "1500", o "15k".

### 2. Configuración de Metas 🎯
¿Estás ahorrando para algo específico (un viaje, un auto, una PC)? Díselo al bot escribiendo una línea con este formato exacto en el borrador:

`META: Nombre del Objetivo, Monto Total, Fecha Límite`

**Ejemplo:**
> `META: Viaje a Europa, 4500000, 2026-12-01`

El sistema creará una barra de progreso dedicada en tu Dashboard, te dirá cuánto te falta y calculará cuánto debes ahorrar por mes para llegar a tiempo.

---

## 📈 El Dashboard (Tu Reporte Visual)

Cada vez que el sistema se ejecuta, la pestaña **"Dashboard"** se borra y se dibuja de nuevo. Aquí te explicamos qué significa cada sección de arriba a abajo:

### 1. 🟦 Métricas Principales (Arriba a la Izquierda)
Es el resumen de tu salud financiera actual:
* **Ingresos:** Todo el dinero que entró.
* **Gastos:** Dinero que se fue en consumo (comida, salidas, servicios).
* **Ahorro:** Dinero que se fue a inversiones o moneda dura (USD).
* **Balance Líquido:** Lo que te sobra en pesos en el bolsillo.

### 2. 🚦 El Asesor Financiero (Semaforo)
Justo debajo de las métricas, verás una franja de color:
* **Verde:** Tu tasa de ahorro es saludable (>20%). ¡Vas bien!
* **Rojo:** Estás gastando casi todo lo que ganas. El bot te sugerirá revisar gastos.

### 3. 🎯 Widget de Meta
Una barra unificada que muestra tu objetivo principal.
* Si estás **en camino**, te dirá: *"Faltan X días. Ahorro necesario: $X/mes"*.
* Si ya **llegaste**, se pondrá verde y celebrará: *"¡OBJETIVO LOGRADO! Superávit: $X"*.

### 4. 🏛️ Módulo Fiscal AFIP (Arriba a la Derecha)
Una tabla gris diseñada para ayudarte con tus impuestos argentinos:
* **Total Facturado:** Suma de tus ingresos blancos.
* **Impuestos Pagados:** Suma automática de Monotributo, IIBB, VEPs, Tasas municipales.
* **Deducciones Ganancias:** Si el bot detecta gastos como "Prepaga", "Servicio Doméstico" o "Donaciones", los suma aquí para que sepas cuánto puedes descontar.

### 5. 📊 Tablas Detalladas (Abajo)
* **Ranking de Gastos:** ¿En qué se te va la plata? (Supermercado, Salidas, Tecnología...).
* **Evolución Mensual:** Una tabla mes a mes para ver si estás mejorando o empeorando tu capacidad de ahorro durante el año.

### 6. 📉 Gráficos Visuales (Derecha)
* **Gráfico de Torta (Arriba):** Muestra visualmente tus gastos de consumo.
* **Gráfico de Barras (Abajo):** Compara tus Ingresos vs. Gastos a lo largo de los meses.

---

## 🔄 Ejecución

El sistema está diseñado para correr automáticamente.
1.  Ingresa tus datos en el **Borrador**.
2.  Ejecuta el programa.
3.  Espera unos segundos.
4.  Ve a la pestaña **Dashboard** y disfruta de tu reporte actualizado.

---

**Nota:** *Este sistema prioriza la privacidad. Tus datos viven en tu hoja de cálculo personal y el código se ejecuta en tu entorno seguro.*
