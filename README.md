# 📊 EconoTotal — Finanzas personales con IA para Argentina

> **Estado del proyecto:** 🟢 **En desarrollo activo.** Retomado en diciembre de 2026 con nuevas funciones en camino (ver [Roadmap](#️-roadmap)).

EconoTotal es un gestor de finanzas personales y patrimonio pensado para la economía argentina, donde ahorrar implica convivir con varios tipos de cambio. Escribís (o dictás) lo que gastaste como se lo dirías a un amigo, y la IA lo convierte en un movimiento ordenado y categorizado.

> *"Pagué 15 lucas en el súper"* → Gasto · Supermercado · $15.000
> *"Compré 100 dólares blue"* → Activo USD · 100 unidades · cotización blue del día

📸 *Capturas y demo: próximamente.*

---

## ✨ Qué hace

* **💬 Carga en lenguaje natural:** entiende jerga argentina ("lucas", "palo", "gambas") y decide la categoría por contexto, no solo por palabras clave.
* **💱 Dólar y activos:** detecta compras de dólar oficial, blue y MEP, CEDEARs y cripto, y las valúa con cotizaciones de [DolarApi](https://dolarapi.com). *Cada CEDEAR y cripto se guarda con su símbolo (AAPL, BTC) y sus unidades. Hasta que llegue su cotización por símbolo se muestran a lo que pagaste: nunca con un precio inventado.*
* **📈 Patrimonio en tiempo real:** compara lo que pagaste contra el valor de hoy y muestra la ganancia o pérdida.
* **🎯 Metas:** "META: Auto nuevo, 8000000, diciembre" crea un objetivo con seguimiento de progreso.
* **👥 Multi-usuario:** cada cliente tiene su propia hoja privada. El alta desde el panel de admin crea la hoja, la comparte y anota al cliente en el Registro de Clientes en un solo paso.

## ⚙️ Cómo funciona

1. **Borrador:** el usuario anota sus movimientos en la columna A de la pestaña `Borrador_Finanzas`. Un Apps Script ([`apps_script/registro_hora.gs`](apps_script/registro_hora.gs)) anota en la columna B la fecha y hora exactas de cada uno.
2. **Procesamiento nocturno:** todos los días a las 00:00 (hora argentina) un job de GitHub Actions recorre a todos los clientes activos del **Registro de Clientes**, lee sus borradores, los manda **en un solo lote** a Gemini (una llamada por usuario por día, para ahorrar créditos de IA), cotiza cada compra de dólares con el valor **del día en que se cargó** y guarda todo en `Base_Datos_Historica`.
3. **Dashboard:** la app web (Streamlit) muestra KPIs, gráficos, historial y patrimonio.

## 🛠️ Stack

| Capa | Tecnología |
|---|---|
| Interfaz | Python, Streamlit, Plotly |
| Autenticación | Firebase Auth (email y contraseña, con verificación de email) |
| Datos | Google Sheets API, Google Drive API v3 (Service Account) y Apps Script |
| IA | Google Gemini (SDK `google-genai`) |
| Mercado | DolarApi (actual) y ArgentinaDatos (histórico) |
| Automatización | GitHub Actions (cron diario) |

## 🧠 Desafíos resueltos

**Extraer datos de texto libre.** A nadie le gusta llenar formularios. Un prompt con reglas para el contexto argentino hace que Gemini devuelva JSON estructurado: tipo de movimiento, categoría, moneda, monto y cotización (explícita o la del mercado).

**Valuar activos sin saturar APIs.** El servicio de DolarApi guarda las cotizaciones en caché con vencimiento (TTL) y cruza la cantidad comprada con el precio actual para calcular el rendimiento.

**Dar de alta clientes sin trabajo manual.** El panel de admin clona una plantilla maestra, la renombra y la comparte con el email del cliente usando la API de Drive.

**Cuota de Drive llena (error 403).** Las pruebas llenaron la papelera oculta de la Service Account. El panel de admin muestra el uso de cuota y permite vaciar la papelera.

## 🗺️ Roadmap

**Fase 1 — Confiabilidad ✅**
- [x] Configuración de claves centralizada, sin valores escritos en el código (v3.7.2)
- [x] Fecha y cotización según el momento en que se cargó el movimiento, no el del procesamiento
- [x] Cotización correcta para dólar oficial y MEP
- [x] Plantilla maestra limpia, separada de las hojas con datos reales
- [x] Registro de Clientes único: el bot nocturno procesa a todos los clientes activos
- [x] Alta automática de clientes con Apps Script (sin depender de la cuota de Drive del bot)
- [x] Verificación de email en el registro
- [x] Migración al SDK `google-genai`

**Fase 3 — Base de datos, API y app web 🔄 (en curso)**

El objetivo es pasar de una hoja de Google por cliente, procesada una vez por día, a una base de datos real con carga en el momento desde una app propia.

> 📍 **Dónde estamos (19/12/2026):** la app web y el bot nocturno trabajan sobre la base de datos; los movimientos se cargan desde el celular y se ven al instante, CEDEARs y cripto se valúan a precio real, y el diccionario de jerga aprende en modo sombra. Lo que sigue está ordenado por dependencias: cada paso necesita el anterior.

**Hecho**
- [x] **Base de datos:** proyecto en Supabase (PostgreSQL), con tablas con seguridad por fila: cada usuario solo puede leer y modificar sus propios datos ([`db/schema.sql`](db/schema.sql))
- [x] **Capa de acceso a datos:** la misma app funciona sobre Sheets o sobre Postgres según una variable, sin romper nada. Cada activo con su símbolo (AAPL, BTC) y sus unidades reales; las ventas restan de la tenencia a costo promedio
- [x] **Migración** de las hojas a la base, comparando cantidades y totales por cliente ([`scripts/migrar_a_supabase.py`](scripts/migrar_a_supabase.py))
- [x] **Corte**
  - [x] La app web lee y guarda en la base
  - [x] Carga en el momento desde el dashboard: escribís el gasto y lo ves al instante
  - [x] Alta de clientes directo en la base, sin crear una hoja
  - [x] El bot nocturno guarda en la base; de la hoja solo lee el borrador
- [x] **Confiabilidad de la IA**
  - [x] Tiempo máximo por llamada y un reintento
  - [x] Cadena de modelos de respaldo (Gemini, Groq y OpenRouter, con capa gratuita): si uno tarda o falla, responde el siguiente. El orden se cambia editando una lista, distinta para la app (el más rápido primero) y para el bot (el más preciso primero)
  - [x] Medición de cada llamada (modelo, tiempo, errores, respuesta válida) y aviso en el panel de admin cuando un modelo empeora
- [x] **Precio real de CEDEARs y cripto** por símbolo, con fuente y hora visibles (data912/BYMA y CriptoYa/CoinGecko; último precio conocido hasta 3 días en la tabla `precios`)
  - [ ] Pendiente: si se carga una compra sin monto ("compré 0.01 BTC"), completarlo con el precio de ese momento y avisarlo en la confirmación
- [x] **Diccionario de jerga en modo sombra:** aprende por usuario lo que responde la IA y se compara con ella, sin reemplazarla. Lo compartido entre usuarios lo aprueba el admin

**Lo que sigue, por dependencias**
1. [ ] **Sacar lo que ya no se usa** (hoy no interviene en producción)
   - [ ] Alta por plantilla: copia de la Plantilla Maestra, verificación de plantilla limpia y el campo de la plantilla en el panel de admin
   - [ ] Apps Script del alta de clientes y su app web publicada, con sus claves
   - [ ] Sección "Mantenimiento" del panel de admin: espacio de Drive y papelera
2. [ ] **API con FastAPI y seguridad por fila:** cada movimiento se procesa y se guarda al instante, con la cotización de ese momento, y el acceso a la base pasa a un rol limitado que respeta la seguridad por fila
3. [ ] **Editar y borrar movimientos** desde la app (y que el diccionario deje de aprender de lo que el usuario corrigió)
   - [ ] En el Historial, mostrar el texto original que escribió el usuario cuando difiere de la descripción (por ejemplo, si la IA corrigió un error de tipeo)
4. [ ] **Reemplazar el borrador de Google Sheets y sacar Google** (Firebase Auth se queda)
   - [ ] El bot nocturno deja de leer el borrador de cada hoja: la carga pasa a la app y a la API
   - [ ] Apps Script de la marca de hora en el borrador
   - [ ] Opción de guardar los datos en Sheets y Registro de Clientes en una hoja
   - [ ] Scripts de migración y de plantilla, que se usaron una sola vez
   - [ ] Librerías `gspread` y `google-api-python-client`, y también `firebase-admin`, `matplotlib` y `altair`, que no se usan
   - [ ] Cuenta de servicio de Google y sus credenciales en Streamlit y en GitHub Actions
   - [ ] Las hojas de los clientes, el Registro de Clientes y la Plantilla Maestra quedan como respaldo de solo lectura y después se archivan
5. [ ] **App web en React y beta**
   - [ ] Pensada primero para el celular: carga tipo chat, dashboard con gráficos nuevos, historial con filtros y exportación a CSV o Excel, patrimonio, metas y panel de admin
   - [ ] Feedback de beta testers: "¿Te está gustando?", bandeja de sugerencias y errores, botón "No es lo que quise decir" en cada movimiento y aviso cuando se implementa una sugerencia
   - [ ] Publicación de la API y de la app nueva
6. [ ] **Activar el diccionario de jerga** (deja el modo sombra: lo conocido se resuelve sin llamar a la IA)
   - [ ] Resolver sin IA las palabras de gastos hormiga dentro de su tope de monto (hoy quedan en "Depende del monto" y van siempre a la IA)

**Fase 2 — Mostrarlo y beta pública** *(después de la Fase 3)*
- [ ] Cuenta demo con datos ficticios, capturas y GIF en este README
- [ ] Campaña de lanzamiento de la beta: quien quiera usarla escribe por privado y se le da el alta (son los testers reales)

**Fase 4 — Identidad bimonetaria**
- [ ] Billeteras (efectivo, banco, Mercado Pago, dólares guardados, broker) deducidas del texto: "pagué con MP" va a Mercado Pago, "saqué del cajero" pasa del banco al efectivo. Cada billetera arranca con su saldo inicial.
- [ ] Plata total disponible, sumando todas las billeteras
- [ ] Ver el mes en pesos o en dólares con un toque
- [ ] Comparar meses ajustando por inflación (fuente del IPC a confirmar)
- [ ] Consejos descriptivos con su cálculo a la vista ("este mes gastaste 30 % más en delivery"). Nunca recomendaciones de inversión.

**Fase 5 — Más formas de cargar movimientos**
- [ ] WhatsApp: mandás un mensaje o un audio y queda registrado, en la billetera que corresponda (usa la API de la Fase 3)
- [ ] Importar cualquier Excel, CSV o resumen del banco: la IA lo entiende y lo categoriza, y el usuario revisa una vista previa antes de guardar

*Las Fases 4 y 5 pueden cambiar de orden según lo que pidan los testers. Las billeteras van antes de WhatsApp porque los mensajes ya traen el dato ("pagué con MP").*

Cada función nueva tiene que sumar a alguno de los tres pilares de EconoTotal: **hablás, no llenás formularios** · **bimonetario de verdad** · **números en los que podés confiar**.

## 👥 Registro y alta de clientes

**Registro de Clientes.** Una hoja de tu Drive (pestaña `Clientes`: `email | nombre | sheet_id | estado | fecha_alta`) es la única lista de clientes. La app la usa para saber qué hoja abrir y el bot para saber cuáles procesar. Para pausar a alguien, poné `pausado` en `estado`.

1. Creá una hoja vacía "EconoTotal - Registro de Clientes" y compartila como Editor con la Service Account.
2. `python scripts/migrar_registro_clientes.py <ID_REGISTRO> --hoja <ID_HOJA_EXTRA>` prepara la pestaña e importa los clientes actuales.
3. Poné `CLIENTS_REGISTRY_ID` en `secrets.toml`, Streamlit Cloud y como secret de GitHub.

**Alta automática.** Las Service Accounts creadas después de abril de 2025 no pueden crear archivos en Drive, así que el alta la hace un Apps Script que corre con tu cuenta ([`apps_script/alta_clientes.gs`](apps_script/alta_clientes.gs)):

1. En [script.google.com](https://script.google.com) creá un proyecto nuevo y pegá el archivo.
2. En *Configuración del proyecto → Propiedades del script* cargá `TEMPLATE_ID`, `REGISTRY_ID` y `BOT_EMAIL`.
3. Ejecutá `generarToken()` y copiá el token del registro de ejecución.
4. *Implementar → Nueva implementación → App web*, con "Ejecutar como: yo" y "Quién tiene acceso: cualquier persona".
5. Poné la URL (`.../exec`) en `ALTA_WEBAPP_URL` y el token en `ALTA_TOKEN`.

## 🔐 Contenido privado

El código es abierto, pero las **reglas que le enseñan a la IA el vocabulario y el contexto argentino** y la lista de palabras clave son privadas. El repo incluye versiones de ejemplo genéricas en [`prompts/`](prompts/): el sistema funciona con ellas, pero con resultados más básicos que la versión de producción.

## 💻 Correrlo localmente

```bash
git clone https://github.com/codymavb4/finance-automation-system.git
cd finance-automation-system
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**Configuración:**
1. Creá un proyecto en Google Cloud con las APIs de Sheets y Drive habilitadas, y una Service Account.
2. Copiá `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` y completalo. Las claves sueltas van **arriba** de cualquier `[sección]`.
3. En un `.env` poné `GCP_SERVICE_ACCOUNT_JSON`, `GEMINI_API_KEY` y `FIREBASE_API_KEY`.

```bash
streamlit run src/ui/web_app.py      # dashboard
python run_local_processor.py        # procesar el borrador a mano
python -m pytest tests/ -q           # tests (sin red ni credenciales)
```

## 🔒 Seguridad

* Cada usuario trabaja sobre su propia hoja; la app solo la lee y la muestra.
* Las claves (GCP, Firebase, Gemini) viven en `.env` y `secrets.toml`, que están en `.gitignore`.
* El registro es abierto, pero hay que verificar el email para entrar y el acceso a una hoja requiere activación por parte del administrador.
* El alta automática está protegida con un token secreto.

## 📝 Cambios

Ver [CHANGELOG.md](CHANGELOG.md).

---
*Desarrollado por **JuanTech** · [github.com/codymavb4](https://github.com/codymavb4)*
