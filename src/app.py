from src.config import Config
from src.services.google_sheets import GoogleSheetClient
from src.logic.processor import TransactionProcessor
from src.logic.dashboard import DashboardBuilder

class FinanceApp:
    def run(self):
        print("🚀 Iniciando Sistema V3.6 (POO Refactor - Funcionalidad v3.5)...")
        
        conf = Config()
        sheets = GoogleSheetClient(conf)
        processor = TransactionProcessor(conf)
        dashboard = DashboardBuilder(sheets, conf)

        # 1. ETL
        ws_borr, raw_rows = sheets.read_borrador()
        
        if raw_rows:
            clean, metas = processor.process_batch(raw_rows)
            
            if clean:
                sheets.write_historico(clean)
                print(f"✅ Gastos: {len(clean)}")
            
            if metas:
                sheets.write_meta(metas[-1])
                print(f"🎯 Meta actualizada.")
                
            if clean or metas:
                sheets.clean_borrador(ws_borr)
        
        # 2. Reporting
        print("📊 Actualizando Dashboard...")
        dashboard.update_visuals()
        print("✅ Fin.")