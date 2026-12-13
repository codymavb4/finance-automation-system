from datetime import datetime, timedelta
import re
from typing import List, Any, Optional, Tuple, Dict
from src.logic.llm_parser import LLMTransactionParser
import dateparser
from src.services.dolar_api import DolarMarketService

# Formatos de la marca de hora que escribe el Apps Script en la columna B del borrador
# (texto plano "2026-12-05 14:30:00"); se aceptan también los que podría mostrar
# Sheets si convirtiera la celda a fecha con configuración regional argentina.
_TS_PATTERNS = [
    (re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}:\d{2}$"), ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]),
    (re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}$"), ["%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"]),
    (re.compile(r"^\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}:\d{2}$"), ["%d/%m/%Y %H:%M:%S"]),
    (re.compile(r"^\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}$"), ["%d/%m/%Y %H:%M"]),
]

# Si una fila no tiene marca de hora y el proceso corre antes de esta hora,
# se asume que el movimiento es del día anterior (el bot corre a las 00:00).
NIGHTLY_CUTOFF_HOURS = 6

_META_RE = re.compile(r"^\s*META\b", re.IGNORECASE)


class ErrorProcesamiento(Exception):
    """La IA no pudo procesar el borrador completo: no se guarda nada y el borrador queda intacto."""


class TransactionProcessor:
    def __init__(self, config):
        self.config = config
        self.tz = config.TIMEZONE
        self.llm_parser = LLMTransactionParser(config)
        self.dolar_service = DolarMarketService()

    # ---------- Fechas ----------
    def _now(self) -> datetime:
        return datetime.now(self.tz)

    def _localize(self, naive: datetime) -> datetime:
        # pytz necesita localize(); zoneinfo acepta replace()
        if hasattr(self.tz, "localize"):
            return self.tz.localize(naive)
        return naive.replace(tzinfo=self.tz)

    def _parse_timestamp(self, cell: Any) -> Optional[datetime]:
        text = str(cell).strip()
        for pattern, formats in _TS_PATTERNS:
            if pattern.match(text):
                for fmt in formats:
                    try:
                        return self._localize(datetime.strptime(text, fmt))
                    except ValueError:
                        continue
        return None

    def _fallback_datetime(self, now: datetime) -> datetime:
        """Fecha que se usa cuando la fila no trae marca de hora."""
        if now.hour < NIGHTLY_CUTOFF_HOURS:
            prev_day = (now - timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
            return prev_day
        return now

    def _split_row(self, row: List[Any]) -> Tuple[str, Optional[datetime]]:
        """Separa el texto del movimiento de su marca de hora (si la tiene)."""
        ts = None
        parts = []
        for cell in row:
            if cell in (None, ""):
                continue
            parsed = self._parse_timestamp(cell) if ts is None else None
            if parsed:
                ts = parsed
            else:
                parts.append(str(cell))
        return " ".join(parts).strip(), ts

    # ---------- Proceso principal ----------
    def process_batch(self, raw_rows: List[List[Any]]) -> Tuple[List[List[Any]], List[List[Any]]]:
        """
        Devuelve (movimientos, metas).
          - movimientos: filas en el orden de COLUMNAS_FILA (src/data/base.py)
          - metas: [nombre, monto, fecha] solo las válidas
        Si la IA no procesa TODOS los movimientos, lanza ErrorProcesamiento: es
        preferible reintentar la noche siguiente que guardar datos incorrectos.
        Las metas que no se pudieron interpretar quedan en self.metas_pendientes
        (textos) para devolverlas al borrador.
        """
        from src.data.base import meta_desde_lista

        clean_rows: List[List[Any]] = []
        metas: List[List[Any]] = []
        self.metas_pendientes: List[str] = []
        items_for_llm: List[Dict[str, Any]] = []
        goals_for_llm: List[str] = []

        now = self._now()
        fallback_dt = self._fallback_datetime(now)
        row_dates: Dict[int, datetime] = {}
        row_has_ts: Dict[int, bool] = {}

        for row in raw_rows:
            if not any(row):
                continue

            first_cell = str(row[0]).upper()
            if "PEGAR AQUÍ" in first_cell or "DATA PROCESADA" in first_cell:
                continue

            text_content, ts = self._split_row(row)
            if not text_content:
                continue

            # Metas: solo si el texto EMPIEZA con "META" (antes "metalúrgica" contaba como meta)
            if _META_RE.match(text_content):
                goals_for_llm.append(text_content)
                continue

            item_id = len(items_for_llm)
            row_dates[item_id] = ts or fallback_dt
            row_has_ts[item_id] = ts is not None
            items_for_llm.append({"id": item_id, "texto": text_content})

        sin_hora = sum(1 for i in row_has_ts if not row_has_ts[i])
        if sin_hora:
            print(f"[INFO] {sin_hora} movimiento(s) sin marca de hora: se registran con fecha {fallback_dt:%Y-%m-%d}.")

        # --- 1. MOVIMIENTOS: todos o ninguno ---
        if items_for_llm:
            if not self.llm_parser.is_active():
                raise ErrorProcesamiento("Falta GEMINI_API_KEY: no se puede procesar el borrador.")
            print(f"[INFO] Procesando {len(items_for_llm)} items...")
            try:
                ai_results = self.llm_parser.parse_batch(items_for_llm)
            except Exception as e:
                raise ErrorProcesamiento(f"Error de la IA: {e}") from e
            if not ai_results:
                raise ErrorProcesamiento("La IA no devolvió resultados (¿caída o límite de uso?).")

            ids = self._ids_devueltos(ai_results, len(items_for_llm))
            faltan = [i for i in range(len(items_for_llm)) if i not in ids]
            if faltan:
                raise ErrorProcesamiento(
                    f"La IA no devolvió {len(faltan)} de {len(items_for_llm)} movimiento(s): no se guarda nada."
                )

            for idx, res in enumerate(ai_results):
                item_id = self._resolve_id(res, idx, len(ai_results) == len(items_for_llm))
                if item_id not in row_dates:
                    raise ErrorProcesamiento(f"La IA devolvió un id que no existe ({item_id}): no se guarda nada.")
                try:
                    clean_rows.append(self._build_row(
                        res, row_dates[item_id], now,
                        hora_carga=row_dates[item_id] if row_has_ts[item_id] else None,
                        texto=items_for_llm[item_id]["texto"],
                    ))
                except Exception as e:
                    raise ErrorProcesamiento(f"Resultado de la IA inválido ({e}): no se guarda nada.") from e

        # --- 2. METAS: solo las válidas; si ninguna sirve, el texto vuelve al borrador ---
        if goals_for_llm:
            parsed_goals = []
            if self.llm_parser.is_active():
                print(f"[INFO] Analizando {len(goals_for_llm)} metas con IA...")
                try:
                    parsed_goals = self.llm_parser.parse_goals(goals_for_llm) or []
                except Exception as e:
                    print(f"[WARN] Error de la IA con las metas: {e}")
            for g in parsed_goals:
                valores = [g.get("nombre", ""), g.get("monto", ""), g.get("fecha", "")]
                if meta_desde_lista(valores):
                    metas.append(valores)
            if not metas:
                self.metas_pendientes = list(goals_for_llm)
                print(f"[WARN] {len(goals_for_llm)} meta(s) sin nombre o monto válido: quedan en el borrador.")

        return clean_rows, metas

    @staticmethod
    def _ids_devueltos(results: List[Dict[str, Any]], n_items: int) -> set:
        """Ids de entrada cubiertos por la IA (si no devolvió ids, se asume el orden)."""
        ids = set()
        for r in results:
            try:
                ids.add(int(r.get("id")))
            except (TypeError, ValueError):
                pass
        if not ids and len(results) == n_items:
            return set(range(n_items))
        return ids

    @staticmethod
    def _resolve_id(res: Dict[str, Any], idx: int, same_length: bool) -> int:
        """Id del texto de origen: el que devuelve la IA; si falta, por posición."""
        try:
            return int(res.get("id"))
        except (TypeError, ValueError):
            if same_length:
                return idx
            raise ErrorProcesamiento("La IA devolvió un movimiento sin id: no se sabe de qué texto salió.")

    def _build_row(self, res: Dict[str, Any], mov_dt: datetime, now: datetime,
                   hora_carga: Optional[datetime] = None, texto: str = "") -> List[Any]:
        raw_amount = float(res.get("amount", res.get("monto", 0.0)))
        tipo = res.get("tipo", "Gasto")
        signo = 1 if tipo == "Ingreso" else -1

        # --- Lógica Flex "Dólar es Dólar" ---
        is_invest = res.get("is_investment", False)
        tipo_activo = res.get("tipo_activo")  # "Dolar Blue", etc.
        input_currency = res.get("input_currency", "ARS")
        # Tipo de cambio: el que indicó la IA; si no, el del activo ("Dolar Blue"); si no, oficial
        rate_type = res.get("rate_type")
        if not rate_type and str(tipo_activo or "").strip().lower() in DolarMarketService.KEY_MAP:
            rate_type = tipo_activo
        rate_type = rate_type or "oficial"
        explicit_rate = res.get("explicit_rate")

        cantidad = 0.0
        cotizacion_compra = 0.0
        monto_final_ars = raw_amount

        if is_invest and tipo_activo:
            # 1. Precio de compra: el que dijo el usuario, o el del DÍA DEL MOVIMIENTO
            if explicit_rate and float(explicit_rate) > 0:
                cotizacion_compra = float(explicit_rate)
            else:
                cotizacion_compra = self.dolar_service.get_rate_on(
                    mov_dt.date(), rate_type, "venta", today=now.date()
                )
                if cotizacion_compra <= 0:
                    # Antes se usaba 1.0 y "100 dólares" quedaban como $100: mejor reintentar
                    raise ValueError(f"no hay cotización '{rate_type}' para el {mov_dt:%Y-%m-%d}")

            # 2. Cantidad y costo en pesos
            if input_currency == "USD":
                cantidad = raw_amount
                monto_final_ars = cantidad * cotizacion_compra
            else:
                monto_final_ars = raw_amount
                cantidad = monto_final_ars / cotizacion_compra if cotizacion_compra > 0 else 0

        return [
            now.strftime("%Y-%m-%d %H:%M:%S"),    # Fecha_Registro: cuándo lo procesó el bot
            mov_dt.strftime("%Y-%m-%d"),          # Fecha_Movimiento: cuándo lo cargó el usuario
            res.get("descripcion", "Sin Descripción").title(),
            res.get("categoria", "Varios"),
            monto_final_ars * signo,              # Siempre en pesos para el flujo de caja
            mov_dt.strftime("%Y-%m"),             # Mes_Año del movimiento
            # Activo real ("Dolar Blue", "Dolar MEP", "CEDEAR"...): el dashboard valúa cada uno con su cotización
            (str(tipo_activo).strip() or "USD") if is_invest and tipo_activo else "",
            cantidad if is_invest and tipo_activo else "",
            cotizacion_compra if is_invest and tipo_activo else "",
            # Solo para la base de datos (la hoja guarda las 9 primeras):
            hora_carga.strftime("%Y-%m-%d %H:%M:%S") if hora_carga else "",  # Cargado_En: hora real de carga
            texto,                                                             # Texto_Original
        ]

    def _extract_meta(self, row: List[Any]) -> Optional[List[str]]:
        for cell in row:
            cell_str = str(cell).strip()
            if cell_str.upper().startswith("META:"):
                try:
                    content = cell_str.split(':', 1)[1].strip()
                    parts = content.split(',') if ',' in content else content.split()
                    
                    if len(parts) < 2:
                         return None

                    nombre = parts[0].strip()
                    monto = parts[1].strip()
                    raw_date = parts[2].strip() if len(parts) > 2 else ""

                    clean_date = ""
                    if raw_date:
                        dt = dateparser.parse(raw_date, languages=['es', 'en'], settings={'DATE_ORDER': 'DMY'})
                        if dt:
                            clean_date = dt.strftime("%Y-%m-%d")
                    
                    return [nombre, monto, clean_date]
                except Exception:
                    return None
        return None
