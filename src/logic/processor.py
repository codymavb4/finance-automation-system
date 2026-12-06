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
        clean_rows: List[List[Any]] = []
        metas: List[List[Any]] = []
        items_for_llm: List[Dict[str, Any]] = []
        goals_for_llm: List[str] = []

        now = self._now()
        fallback_dt = self._fallback_datetime(now)
        row_dates: Dict[int, datetime] = {}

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
            items_for_llm.append({"id": item_id, "texto": text_content})

        sin_hora = sum(1 for i in row_dates if row_dates[i] is fallback_dt)
        if sin_hora:
            print(f"[INFO] {sin_hora} movimiento(s) sin marca de hora: se registran con fecha {fallback_dt:%Y-%m-%d}.")

        # --- 1. PROCESAR GASTOS ---
        ai_results: List[Dict[str, Any]] = []
        if items_for_llm:
            try:
                print(f"[INFO] Procesando {len(items_for_llm)} items...")
                if self.llm_parser.is_active():
                    ai_results = self.llm_parser.parse_batch(items_for_llm)
                else:
                    print("[WARN] LLM Off. Usando Regex.")
            except Exception as e:
                print(f"[ERROR] Error IA: {e}")

            if not ai_results:
                for item in items_for_llm:
                    fallback_row = self._fallback_parse_raw(item["texto"])
                    if fallback_row:
                        fallback_row["id"] = item["id"]
                        ai_results.append(fallback_row)

            same_length = len(ai_results) == len(items_for_llm)

            for idx, res in enumerate(ai_results):
                try:
                    mov_dt = self._resolve_date(res, idx, same_length, row_dates, fallback_dt)
                    clean_rows.append(self._build_row(res, mov_dt, now))
                except Exception as e:
                    print(f"❌ Error row: {res} - {e}")

        # --- 2. PROCESAR METAS ---
        if goals_for_llm and self.llm_parser.is_active():
            print(f"[INFO] Analizando {len(goals_for_llm)} metas con IA...")
            parsed_goals = self.llm_parser.parse_goals(goals_for_llm)

            for g in parsed_goals:
                metas.append([
                    g.get("nombre", "Meta"),
                    g.get("monto", 0),
                    g.get("fecha", "")
                ])

        return clean_rows, metas

    def _resolve_date(self, res: Dict[str, Any], idx: int, same_length: bool,
                      row_dates: Dict[int, datetime], fallback_dt: datetime) -> datetime:
        """Fecha del movimiento: por el "id" que devuelve la IA; si falta, por posición."""
        raw_id = res.get("id")
        try:
            item_id = int(raw_id)
            if item_id in row_dates:
                return row_dates[item_id]
        except (TypeError, ValueError):
            pass
        if same_length and idx in row_dates:
            return row_dates[idx]
        return fallback_dt

    def _build_row(self, res: Dict[str, Any], mov_dt: datetime, now: datetime) -> List[Any]:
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
                    cotizacion_compra = 1.0  # Safety fallback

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
            "USD" if is_invest else "",
            cantidad if is_invest else "",
            cotizacion_compra if is_invest else ""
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

    def _fallback_parse_raw(self, text: str) -> Dict[str, Any]:
        try:
            matches = re.finditer(r'(?:\$)?(\d+(?:[.,]\d+)?)', text)
            candidates = []
            
            for match in matches:
                num_str = match.group(1)
                clean_num = num_str.replace('.', '').replace(',', '.') if ',' in num_str and '.' in num_str else num_str.replace(',', '.')
                try:
                    val = float(clean_num)
                    if not (2020 < val < 2030):
                        candidates.append((val, match.group(0)))
                except: pass
            
            if not candidates:
                return {}

            candidates.sort(key=lambda x: x[0], reverse=True)
            best_val, best_str = candidates[0]
            
            desc = text.replace(best_str, '', 1).strip()
            desc = re.sub(r'\s+', ' ', desc).strip()
            if not desc: desc = "Gasto Varios"

            return {
                "descripcion": desc,
                "monto": best_val,
                "categoria": "Varios (Fallback)",
                "tipo": "Gasto"
            }
        except Exception:
            return {}