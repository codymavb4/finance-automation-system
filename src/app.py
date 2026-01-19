from src.settings import Settings
from src.services.google_sheets import GoogleSheetClient
from src.logic.processor import TransactionProcessor
# from src.logic.dashboard import DashboardBuilder

class FinanceApp:
    # 🟢 NUEVO: Método Constructor para recibir la configuración manual
    def __init__(self, custom_config=None):
        if custom_config:
            # Caso GitHub Actions: Usamos la config inyectada con el ID del cliente
            self.config = custom_config
        else:
            # Caso Web App / Default: Creamos una nueva (leerá .env o secrets)
            self.config = Settings()

    def run(self) -> None:
        print("🚀 Iniciando Sistema V3.6 (Arquitectura Sólida)...")
        
        # 1. Inicialización de Componentes
        # 🟢 CAMBIO: Usamos la config guardada en el __init__
        conf = self.config 
        
        sheets = GoogleSheetClient(conf)
        processor = TransactionProcessor(conf)
        # dashboard = DashboardBuilder(sheets, conf)

        # 2. ETL (Extract, Transform, Load)
        ws_borr, raw_rows = sheets.read_borrador()
        
        meta_para_guardar = None
        new_transactions_count = 0

        if raw_rows:
            clean_rows, metas = processor.process_batch(raw_rows)
            
            # Gestión de Meta (Last Win)
            if metas:
                # metas es una lista de listas: [['Name', 'Monto', 'Date'], ...]
                # Tomamos la última encontrada como válida
                # Como es una lista simple, la pasamos tal cual
                meta_para_guardar = metas[-1] # ['Name', '5000', '2026-12-25']
                print(f"🎯 Meta detectada: {meta_para_guardar}")

            # Persistencia de Datos
            if clean_rows:
                sheets.write_historico(clean_rows)
                new_transactions_count = len(clean_rows)
                print(f"✅ Gastos guardados: {new_transactions_count}")
            
            # Limpieza del Borrador
            if clean_rows or metas:
                sheets.clean_borrador(ws_borr)
        
        # 3. Reporting (Regeneración Visual)
        # DEPRECATED: El renderizado visual ahora se maneja vía Streamlit (Web App)
        # if new_transactions_count > 0 or meta_para_guardar:
        #     print("📊 Actualizando Dashboard...")
        # else:
        #      print("ℹ️ No hubo cambios, pero regenerando vistas por seguridad...")

        # Pasamos la nueva meta detectada (si existe) para actualización inmediata
        # dashboard.update_visuals(new_meta=meta_para_guardar)

        # 4. Persistencia de Meta (Respaldo)
        # Se guarda en Z1 *después* de que el dashboard ha sido recreado
        if meta_para_guardar:
            print(f"💾 Respaldando configuración de meta...")
            sheets.write_meta(meta_para_guardar)

        print("✅ Ejecución Finalizada Correctamente.")