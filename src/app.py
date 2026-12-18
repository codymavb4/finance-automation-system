from typing import Optional

from src.settings import Settings
from src.services.google_sheets import GoogleSheetClient
from src.logic.processor import TransactionProcessor
from src.data import Cliente, RepositorioDatos, obtener_repositorio
from src.data.base import meta_desde_lista


class FinanceApp:
    """
    Procesa el borrador de UN cliente: lo lee de su hoja de Google, lo pasa por
    la IA y guarda el resultado en la capa de datos (Sheets o Postgres, según
    DATA_BACKEND).
    """

    def __init__(self, custom_config=None, repo: Optional[RepositorioDatos] = None,
                 cliente: Optional[Cliente] = None, borrador=None, processor=None):
        # Bot (GitHub Actions): config inyectada con el ID del cliente.
        # Uso local: Settings() lee .env o secrets.
        self.config = custom_config or Settings()
        self.repo = repo
        self.cliente = cliente or Cliente(email="", sheet_id=self.config.SHEET_NAME)
        self._borrador = borrador      # solo para tests
        self._processor = processor    # solo para tests

    def run(self) -> None:
        print("🚀 Iniciando Sistema V3.7 (Arquitectura Sólida)...")
        conf = self.config
        repo = self.repo or obtener_repositorio()

        # El borrador es la ENTRADA: sigue en la hoja de Google del cliente
        # (con cualquier DATA_BACKEND) hasta que exista la carga en el momento.
        borrador = self._borrador or GoogleSheetClient(conf)
        processor = self._processor or TransactionProcessor(conf, medidor=repo.registrar_llamada_ia)

        ws_borr, raw_rows = borrador.read_borrador()
        meta_para_guardar = None

        diccionario = None
        if raw_rows:
            from src.logic.jerga import crear_diccionario  # Paso 6: mismo diccionario que la app
            diccionario = crear_diccionario(repo, self.cliente, processor)
            if diccionario is not None:
                clean_rows, metas = processor.process_batch(raw_rows, diccionario=diccionario)
            else:
                clean_rows, metas = processor.process_batch(raw_rows)

            # Gestión de Meta: si hay varias, gana la última
            if metas:
                meta_para_guardar = meta_desde_lista(metas[-1])
                print(f"🎯 Meta detectada: {metas[-1]}")

            if clean_rows:
                repo.guardar_movimientos(self.cliente, clean_rows)
                print(f"✅ Gastos guardados: {len(clean_rows)}")

            if clean_rows or metas:
                borrador.clean_borrador(ws_borr)
                # Metas que la IA no pudo interpretar: vuelven al borrador para corregirlas
                pendientes = getattr(processor, "metas_pendientes", [])
                if pendientes:
                    borrador.devolver_al_borrador(ws_borr, pendientes)
                    print(f"⚠️ {len(pendientes)} meta(s) sin monto válido: quedaron en el borrador.")

        if meta_para_guardar:
            print("💾 Guardando meta...")
            repo.guardar_meta(self.cliente, meta_para_guardar)

        if diccionario is not None:
            diccionario.confirmar()  # aprende recién con todo guardado

        print("✅ Ejecución Finalizada Correctamente.")
