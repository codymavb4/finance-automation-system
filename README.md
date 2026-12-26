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
* **👥 Multi-usuario:** cada cliente ve solo sus datos. El alta se hace desde el panel de admin con nombre y email: el cliente queda activo en la base y carga desde la app.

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

**Dar de alta clientes sin crear archivos.** Al principio cada cliente era una copia de una plantilla de Google Sheets, y las Service Accounts nuevas no tienen cuota de Drive para crear archivos. Con la base de datos el alta es una fila: nombre, email y estado.

## 🗺️ Roadmap

Las fases están en el orden en que se trabajan: lo hecho arriba, lo que sigue abajo.

**Fase 1 — Confiabilidad ✅**
- [x] Configuración de claves centralizada, sin valores escritos en el código (v3.7.2)
- [x] Fecha y cotización según el momento en que se cargó el movimiento, no el del procesamiento
- [x] Cotización correcta para dólar oficial y MEP
- [x] Plantilla maestra limpia, separada de las hojas con datos reales
- [x] Registro de Clientes único: el bot nocturno procesa a todos los clientes activos
- [x] Alta automática de clientes con Apps Script (sin depender de la cuota de Drive del bot)
- [x] Verificación de email en el registro
- [x] Migración al SDK `google-genai`

**Fase 2 — Base de datos, API y app web 🔄 (en curso)**

El objetivo es pasar de una hoja de Google por cliente, procesada una vez por día, a una base de datos real con carga en el momento desde una app propia.

> 📍 **Dónde estamos (26/12/2026):** la app web y el bot nocturno trabajan sobre la base de datos; los movimientos se cargan desde el celular y se ven al instante, CEDEARs y cripto se valúan a precio real y el diccionario de jerga aprende en modo sombra. La IA se repara sola: un chequeo diario a las 00:17 prueba los modelos, la cadena de la app y la del bot se acomodan solas, y desde el panel de admin se ven, se cambian a mano y se vuelven atrás. Lo que sigue está ordenado por dependencias: cada paso necesita el anterior.

**Hecho**
- [x] **Base de datos y migración:** Supabase (PostgreSQL) con seguridad por fila ([`db/schema.sql`](db/schema.sql)); las hojas se migraron comparando cantidades y totales por cliente ([`scripts/migrar_a_supabase.py`](scripts/migrar_a_supabase.py))
- [x] **Activos reales:** cada CEDEAR y cripto con su símbolo y sus unidades, ventas a costo promedio y precio real por símbolo con fuente y hora (data912/BYMA, CriptoYa/CoinGecko)
- [x] **Corte a la base:** la app y el bot leen y guardan en Supabase, la carga desde el celular se ve al instante y el alta de clientes es una fila, sin crear hojas
- [x] **IA confiable:** tiempo máximo y reintento por llamada, cadena de modelos de respaldo (Gemini, Groq y OpenRouter) distinta para la app y el bot, y medición de cada llamada con avisos cuando un modelo empeora
- [x] **Diccionario de jerga en modo sombra:** aprende por usuario lo que responde la IA, corrige errores de tipeo y se compara con ella sin reemplazarla. Una palabra se activa con 3 días distintos y vence a los 60 días sin uso; lo compartido entre usuarios lo aprueba el admin
- [x] **Limpieza y panel de admin:** fuera el alta por plantilla, su Apps Script y el mantenimiento de Drive. El panel quedó en pestañas: alta, clientes (nombre y pausar o activar), salud de la IA y diccionario, sin mostrar nombres en el diccionario
- [x] **IA que se repara sola** (tolerancia a fallos): el reemplazo se busca antes de que un modelo falle, no mientras el usuario espera, porque la beta con usuarios reales no puede perder cargas
  - [x] Parte 1, chequeo diario (GitHub Actions, 00:17 h): prueba cada modelo de la lista con frases de respuesta conocida, con el monto exacto e incluidas frases con "lucas" y "k" para atrapar errores de ×1000. Si un modelo no responde por un error pasajero, se lo prueba una vez más al final
  - [x] Parte 2, cadena de modelos en la base, que se acomoda sola: una para el bot y otra para la app. El modelo que falla pasa al final de la cadena, sin borrarse, y si vuelve a aprobar recupera su lugar. Cuenta como falla solo el modelo que respondió mal o que siguió sin responder después del reintento (un 429, un 5xx o una demora se vuelve a probar una vez al final del chequeo). Si hay uno fallando, se prueban hasta dos candidatos gratis por noche (Groq y OpenRouter `:free` con precio 0 confirmado) y el primero que aprueba entra en su lugar, hasta que el titular vuelva. Solo sale de la cadena el modelo que el proveedor da por inexistente dos días seguidos. Si la base no responde, la app usa `MODELOS_IA_APP` y el bot `MODELOS_IA`. El bot nocturno arranca cuando termina el chequeo, y no corre dos veces en 12 horas
  - [x] Parte 3, en el panel de admin: la cadena de bot y de app con su último chequeo, el historial de cambios con su motivo y "Volver atrás" (deshace también los posteriores), cambios a mano (subir, bajar, sacar, devolver a su lugar, meter en la cadena, sumar candidato gratis) y los resultados de los últimos chequeos. Un cambio a mano queda fijado 7 días: una falla no lo mueve, dos noches seguidas sí. La base no deja la cadena sin un modelo activo
  - [x] Parte 4, cargas pendientes: si fallan todos los modelos en el momento, el texto queda guardado y se procesa cuando vuelva la IA, con la hora original (misma fecha y cotización), en vez de mostrar un error

**Lo que sigue, por dependencias**
1. [ ] **API con FastAPI y seguridad por fila:** cada movimiento se procesa y se guarda al instante, con la cotización de ese momento, y el acceso a la base pasa a un rol limitado que respeta la seguridad por fila
   - [ ] Si se carga una compra sin monto ("compré 0.01 BTC"), completarlo con el precio de ese momento y avisarlo en la confirmación
2. [ ] **Editar y borrar movimientos** desde la app (y que el diccionario deje de aprender de lo que el usuario corrigió)
   - [ ] En el Historial, mostrar el texto original que escribió el usuario cuando difiere de la descripción (por ejemplo, si la IA corrigió un error de tipeo)
3. [ ] **Reemplazar el borrador de Google Sheets y sacar Google** (Firebase Auth se queda)
   - [ ] El bot nocturno deja de leer el borrador de cada hoja: la carga pasa a la app y a la API
   - [ ] Apps Script de la marca de hora en el borrador, opción de guardar los datos en Sheets y Registro de Clientes en una hoja
   - [ ] Scripts de migración y de plantilla, que se usaron una sola vez, y las librerías que no se usan (`gspread`, `google-api-python-client`, `firebase-admin`, `matplotlib`, `altair`)
   - [ ] Cuenta de servicio de Google y su clave en GitHub Actions (de Streamlit ya se sacó)
   - [ ] Las hojas de los clientes, el Registro de Clientes y la Plantilla Maestra quedan como respaldo de solo lectura y después se archivan
4. [ ] **App web en React y beta**
   - [ ] Pensada primero para el celular: carga tipo chat, dashboard con gráficos nuevos, historial con filtros y exportación a CSV o Excel, patrimonio, metas y panel de admin
   - [ ] Feedback de beta testers: "¿Te está gustando?", bandeja de sugerencias y errores, botón "No es lo que quise decir" en cada movimiento y aviso cuando se implementa una sugerencia
   - [ ] Publicación de la API y de la app nueva
5. [ ] **Activar el diccionario de jerga** (deja el modo sombra: lo conocido se resuelve sin llamar a la IA)
   - [ ] Resolver sin IA las palabras de gastos hormiga dentro de su tope de monto (hoy quedan en "Depende del monto" y van siempre a la IA)
   - [ ] Con el uso real de la beta, automatizar lo que hoy decide el admin (por ejemplo, los conflictos en los que la IA repite siempre la misma respuesta)

**Fase 3 — Mostrarlo y beta pública**
- [ ] Cuenta demo con datos ficticios, capturas y GIF en este README
- [ ] Campaña de lanzamiento de la beta: quien quiera usarla escribe por privado y se le da el alta (son los testers reales)

**Fase 4 — Identidad bimonetaria**
- [ ] Billeteras (efectivo, banco, Mercado Pago, dólares guardados, broker) deducidas del texto: "pagué con MP" va a Mercado Pago, "saqué del cajero" pasa del banco al efectivo. Cada billetera arranca con su saldo inicial.
- [ ] Plata total disponible, sumando todas las billeteras
- [ ] Ver el mes en pesos o en dólares con un toque
- [ ] Comparar meses ajustando por inflación (fuente del IPC a confirmar)
- [ ] Consejos descriptivos con su cálculo a la vista ("este mes gastaste 30 % más en delivery"). Nunca recomendaciones de inversión.

**Fase 5 — Más formas de cargar movimientos**
- [ ] WhatsApp: mandás un mensaje o un audio y queda registrado, en la billetera que corresponda (usa la API de la Fase 2)
- [ ] Importar cualquier Excel, CSV o resumen del banco: la IA lo entiende y lo categoriza, y el usuario revisa una vista previa antes de guardar

*Las Fases 4 y 5 pueden cambiar de orden según lo que pidan los testers. Las billeteras van antes de WhatsApp porque los mensajes ya traen el dato ("pagué con MP").*

Cada función nueva tiene que sumar a alguno de los tres pilares de EconoTotal: **hablás, no llenás formularios** · **bimonetario de verdad** · **números en los que podés confiar**.

## 👥 Registro y alta de clientes

**Registro de Clientes.** Una hoja de tu Drive (pestaña `Clientes`: `email | nombre | sheet_id | estado | fecha_alta`) es la única lista de clientes. La app la usa para saber qué hoja abrir y el bot para saber cuáles procesar. Para pausar a alguien, poné `pausado` en `estado`.

1. Creá una hoja vacía "EconoTotal - Registro de Clientes" y compartila como Editor con la Service Account.
2. `python scripts/migrar_registro_clientes.py <ID_REGISTRO> --hoja <ID_HOJA_EXTRA>` prepara la pestaña e importa los clientes actuales.
3. Poné `CLIENTS_REGISTRY_ID` en `secrets.toml`, Streamlit Cloud y como secret de GitHub.

**Alta de clientes.** En el Panel de Admin se cargan nombre y email. Con `DATA_BACKEND=postgres` el cliente queda activo en la base, sin hoja de Google, y carga sus movimientos desde la app. Antes el alta copiaba una Plantilla Maestra con un Apps Script; se sacó en la Fase 2.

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

## 📝 Cambios

Ver [CHANGELOG.md](CHANGELOG.md).

---
*Desarrollado por **JuanTech** · [github.com/codymavb4](https://github.com/codymavb4)*
