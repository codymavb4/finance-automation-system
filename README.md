# 📊 EconoTotal v3.7 - Arquitectura y Portfolio (MVP)

> **Estado del Proyecto:** 🛑 Archivado / MVP Técnico Completado.
> Este sistema se desarrolló como un laboratorio de pruebas para integrar Inteligencia Artificial (LLMs), APIs en tiempo real y arquitecturas multi-usuario (multi-tenant) en la nube. Habiendo cumplido sus objetivos técnicos, el proyecto queda como caso de estudio y referencia de arquitectura.

EconoTotal es un gestor de finanzas y *Wealth Management* diseñado para el complejo contexto económico de Argentina, donde el ahorro implica múltiples tipos de cambio y activos. 



## 🛠️ Stack Tecnológico

* **Frontend & Interfaz:** Python, Streamlit
* **Autenticación (Identity):** Firebase Auth (Google OAuth)
* **Base de Datos & Almacenamiento:** Google Sheets API, Google Drive API v3 (GCP Service Accounts)
* **Motor de Inteligencia Artificial:** Google Gemini API (`google-genai` / Prompt Engineering)
* **Datos de Mercado:** DolarApi (Cotizaciones REST en tiempo real)

## 🧠 Desafíos de Ingeniería y Soluciones Implementadas

Durante el desarrollo de la v3.7, el proyecto pasó de ser un simple script a un sistema escalable, enfrentando y resolviendo los siguientes retos técnicos:

### 1. Extracción de Datos No Estructurados (LLM Parsing)
* **Problema:** Los usuarios odian los formularios rígidos. Ingresar datos financieros estructurados genera fricción.
* **Solución:** Se implementó una capa de procesamiento de lenguaje natural con Google Gemini. Mediante *Prompt Engineering* determinista, el sistema recibe texto libre (ej. *"Compré 100 dólares blue a 1200"*) y el LLM extrae un JSON estructurado detectando intención (Inversión vs. Gasto), activo subyacente, moneda, monto de entrada y tasa de conversión explícita o implícita.

### 2. Valuación de Activos en Tiempo Real y Caché
* **Problema:** En Argentina, un "Dólar" tiene múltiples valores (Blue, MEP, Cripto). Valuar el patrimonio requería tipos de cambio actualizados sin saturar APIs externas.
* **Solución:** Se integró `DolarApi` mediante un servicio en Python implementando un sistema de caché local con `TTL` (Time To Live). El procesador matemático cruza la cantidad histórica de activos comprados contra el valor de mercado en tiempo real, calculando el ROI instantáneo en el dashboard del cliente.

### 3. Aprovisionamiento Multi-Tenant Automático
* **Problema:** El alta de clientes requería la creación manual de hojas de cálculo, configuración de columnas y asignación de permisos, un proceso no escalable.
* **Solución:** Se desarrolló un script de automatización (`admin_service.py`) usando Google Drive API. Al registrar un usuario, el sistema clona una "Plantilla Maestra", la renombra de forma programática, inyecta los permisos `writer` al email del cliente y guarda el ID generado en el entorno seguro de la aplicación.

### 4. Gestión de Cuotas de Almacenamiento (Error 403)
* **Problema:** Las pruebas continuas de clonación llenaron la cuota de almacenamiento oculta de la Service Account (Google Drive Trash), bloqueando la creación de nuevas cuentas.
* **Solución:** Se construyó un panel de telemetría interno que consulta la API de Drive para monitorizar la cuota (`storageQuota`). Se implementó una "Opción Nuclear" (`files().emptyTrash()`) que permite purgar la papelera de la Service Account directamente desde el frontend de administración, garantizando el flujo operativo.

## 🔒 Arquitectura de Seguridad (Zero Trust approach)

* **Aislamiento de Datos:** Cada usuario opera sobre su propio archivo físico de Google Sheets encriptado. La aplicación web actúa solo como un motor de procesamiento y visualización en memoria volátil.
* **Gestión de Secretos:** Implementación estricta de variables de entorno (`.env` local y `secrets.toml` en producción) aislando claves de GCP, Firebase y Gemini del código fuente.
* **Soft-Lock Freemium:** Autenticación abierta para captación, pero con restricción de ejecución en backend condicionada a la validación de suscripción en la base de datos de control.

## 🚀 Conclusión del Laboratorio

EconoTotal cumplió su misión: demostrar que es posible orquestar múltiples servicios Serverless, APIs y modelos generativos para crear una herramienta financiera robusta con bajo costo de infraestructura. Las habilidades adquiridas en diseño de sistemas, debugging de integraciones y manejo de estados forman la base para mis futuros desarrollos en ingeniería de software a escala empresarial.

---
*Desarrollado y arquitectado con Python.*
