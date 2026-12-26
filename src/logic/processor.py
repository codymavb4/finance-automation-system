from datetime import datetime, timedelta
import math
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

CATEGORIA_INVERSION = "Ahorro e Inversion"

# Activos que se cuentan en unidades propias (10 CEDEARs, 0.01 BTC) y se identifican
# por símbolo. Los dólares se cuentan en USD y se identifican por el tipo de cambio.
ACTIVOS_POR_SIMBOLO = {"cedear": "CEDEAR", "cedears": "CEDEAR",
                       "crypto": "Crypto", "cripto": "Crypto"}
# Dólar con el que se pasan a pesos las compras en USD de cada activo, si el usuario no dijo otro
TIPO_CAMBIO_POR_DEFECTO = {"CEDEAR": "mep", "Crypto": "cripto"}

_SIMBOLO_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")


def activo_por_simbolo(tipo_activo: Any) -> Optional[str]:
    """'CEDEAR' o 'Crypto' si el activo se identifica por símbolo; None si no (dólares)."""
    return ACTIVOS_POR_SIMBOLO.get(str(tipo_activo or "").strip().lower())


def normalizar_simbolo(valor: Any) -> str:
    """'aapl ' -> 'AAPL'. Si no parece un símbolo, vacío: nunca se guarda uno dudoso."""
    texto = str(valor or "").strip().upper().replace(" ", "")
    if texto in ("", "NULL", "NONE", "N/A"):
        return ""
    return texto if _SIMBOLO_RE.match(texto) else ""


def _numero_positivo(valor: Any) -> Optional[float]:
    """Número > 0 que devolvió la IA, o None (null, 0, texto, negativo)."""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


class ErrorProcesamiento(Exception):
    """La IA no pudo procesar el borrador completo: no se guarda nada y el borrador queda intacto."""


class ServicioNoDisponible(ErrorProcesamiento):
    """No respondió ningún modelo de IA o no hay cotización: el texto está bien, conviene reintentar
    más tarde (la app lo deja como carga pendiente)."""


class RespuestaInvalida(ServicioNoDisponible):
    """La IA respondió, pero con un formato que no sirve (JSON con otra forma, ids que no existen, le faltan
    movimientos, campos inválidos). Es una falla del modelo, no del texto: se reintenta como si no hubiera
    respondido. El bot no corta por esto (otra carga puede andar)."""


class ContenidoInvalido(ErrorProcesamiento):
    """La IA respondió bien y el problema es el texto: falta el monto o no hay ningún movimiento.
    Reintentar no lo arregla: en la app vuelve a la caja; una pendiente pasa a fallida enseguida."""


class SinCotizacion(ValueError):
    """No se consiguió la cotización del día del movimiento."""


MENSAJE_SIN_MONTO = ("Falta el monto en uno de los movimientos (la IA no encontró ninguno). "
                     "Escribilo con el monto, por ejemplo «súper 15000».")
MENSAJE_SIN_MOVIMIENTOS = ("La IA no encontró ningún movimiento en el texto. "
                           "Escribilo con qué fue y el monto, por ejemplo «súper 15000».")


def monto_valido(valor: Any) -> bool:
    """Un movimiento solo se guarda con monto distinto de 0 (en pesos, con signo)."""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return False
    return math.isfinite(n) and abs(n) >= 0.01


class TransactionProcessor:
    def __init__(self, config, rapido: bool = False, medidor=None):
        """rapido: carga en la app (el usuario espera). medidor: guarda la medición de cada llamada a la IA."""
        self.config = config
        self.tz = config.TIMEZONE
        self.llm_parser = LLMTransactionParser(config, rapido=rapido, medidor=medidor)
        self.dolar_service = DolarMarketService()
        # Compra sin monto ("compré 0.01 BTC"): (clase, símbolo, hora de carga) -> PrecioMomento o None.
        # Solo la carga en el momento (app y API) lo usa; el bot nocturno no (src/logic/precio_momento.py).
        self.precio_al_momento = None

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
    def process_batch(self, raw_rows: List[List[Any]], diccionario=None) -> Tuple[List[List[Any]], List[List[Any]]]:
        """
        diccionario: src/logic/jerga.Diccionario del usuario (Paso 6). En modo activo, los textos
        simples con concepto conocido se resuelven sin IA; en sombra, solo aprende y compara.
        Quien guarda llama diccionario.confirmar() DESPUÉS de guardar.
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
        llamo_ia = False
        if items_for_llm:
            # Diccionario de jerga (Paso 6): en modo activo, lo conocido no va a la IA
            locales: Dict[int, Dict[str, Any]] = {}
            if diccionario is not None:
                diccionario.preparar(items_for_llm, now.isoformat())
                for it in items_for_llm:
                    res = diccionario.resolver(it["id"])
                    if res:
                        locales[it["id"]] = res
            a_la_ia = [it for it in items_for_llm if it["id"] not in locales]
            if locales:
                print(f"[INFO] {len(locales)} movimiento(s) resueltos con el diccionario, sin IA.")

            por_item: Dict[int, List[Dict[str, Any]]] = {i: [r] for i, r in locales.items()}
            if a_la_ia:
                if not self.llm_parser.is_active():
                    raise ServicioNoDisponible("No hay ningún modelo de IA con clave configurada (GEMINI_API_KEY o los de MODELOS_IA).")
                # A la IA van con ids 0..n-1 (los que espera el contrato); después se traducen
                envio = [{"id": j, "texto": it["texto"]} for j, it in enumerate(a_la_ia)]
                print(f"[INFO] Procesando {len(envio)} items...")
                llamo_ia = True
                try:
                    ai_results = self.llm_parser.parse_batch(envio)
                except Exception as e:
                    raise ServicioNoDisponible(f"Error de la IA: {e}") from e
                if ai_results is None or not all(isinstance(r, dict) for r in ai_results):
                    raise RespuestaInvalida("La IA respondió con otro formato: no se guarda nada.")
                if not ai_results:
                    raise ContenidoInvalido(MENSAJE_SIN_MOVIMIENTOS)

                ids = self._ids_devueltos(ai_results, len(envio))
                faltan = [i for i in range(len(envio)) if i not in ids]
                if faltan:
                    raise RespuestaInvalida(
                        f"La IA no devolvió {len(faltan)} de {len(envio)} movimiento(s): no se guarda nada."
                    )
                for idx, res in enumerate(ai_results):
                    j = self._resolve_id(res, idx, len(ai_results) == len(envio))
                    if not 0 <= j < len(envio):
                        raise RespuestaInvalida(f"La IA devolvió un id que no existe ({j}): no se guarda nada.")
                    por_item.setdefault(a_la_ia[j]["id"], []).append(res)

            for item_id in sorted(por_item):     # en el orden en que los escribió el usuario
                for res in por_item[item_id]:
                    try:
                        fila = self._build_row(
                            res, row_dates[item_id], now,
                            hora_carga=row_dates[item_id] if row_has_ts[item_id] else None,
                            texto=items_for_llm[item_id]["texto"],
                        )
                    except SinCotizacion as e:
                        raise ServicioNoDisponible(f"Sin cotización ({e}): no se guarda nada.") from e
                    except Exception as e:
                        raise RespuestaInvalida(f"Resultado de la IA inválido ({e}): no se guarda nada.") from e
                    # "asdf" -> la IA devolvió monto 0 y se guardaba "$ 0". Sin monto no se guarda nada
                    # (app, bot o pendiente): el texto vuelve a la caja o queda en el borrador.
                    if not monto_valido(fila[4]):
                        raise ContenidoInvalido(MENSAJE_SIN_MONTO)
                    clean_rows.append(fila)
                if diccionario is not None and item_id not in locales and len(por_item[item_id]) == 1:
                    diccionario.observar(item_id, por_item[item_id][0])

        # --- 2. METAS: solo las válidas; si ninguna sirve, el texto vuelve al borrador ---
        if goals_for_llm:
            parsed_goals = []
            if self.llm_parser.is_active():
                llamo_ia = True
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

        if diccionario is not None:
            diccionario.cerrar(len(items_for_llm), llamo_ia)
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
            raise RespuestaInvalida("La IA devolvió un movimiento sin id: no se sabe de qué texto salió.")

    def _build_row(self, res: Dict[str, Any], mov_dt: datetime, now: datetime,
                   hora_carga: Optional[datetime] = None, texto: str = "") -> List[Any]:
        try:
            raw_amount = float(res.get("amount", res.get("monto", 0.0)) or 0.0)
        except (TypeError, ValueError):
            raw_amount = 0.0   # un monto que no es número es un movimiento sin monto: no se guarda (ver monto_valido)
        tipo = res.get("tipo", "Gasto")
        categoria = res.get("categoria", "Varios")

        is_invest = bool(res.get("is_investment", False))
        tipo_activo = str(res.get("tipo_activo") or "").strip()
        es_activo = is_invest and bool(tipo_activo)

        # Movimiento común (o inversión sin activo): se guarda tal cual, sin datos de activo
        if not es_activo:
            signo = 1 if tipo == "Ingreso" else -1
            return self._fila(now, mov_dt, res, categoria, raw_amount * signo,
                              "", "", "", "", hora_carga, texto)

        # --- Compra o venta de un activo ---
        es_venta = str(res.get("operacion") or "").strip().lower() == "venta"
        signo = 1 if es_venta else -1          # vender trae pesos; comprar se lleva pesos
        categoria = CATEGORIA_INVERSION        # el dashboard la usa para separar ahorro de gastos
        input_currency = str(res.get("input_currency") or "ARS").strip().upper()
        explicit_rate = _numero_positivo(res.get("explicit_rate"))
        # Al comprar dólares pagás el precio de "venta" de la casa; al vender, cobrás el de "compra"
        punta = "compra" if es_venta else "venta"

        def tipo_de_cambio(rate_type: str) -> float:
            """Dólar del día del movimiento (o el que dijo el usuario). Nunca 1.0 por defecto."""
            if explicit_rate:
                return explicit_rate
            valor = self.dolar_service.get_rate_on(mov_dt.date(), rate_type, punta, today=now.date())
            if valor <= 0:
                # Antes se usaba 1.0 y "100 dólares" quedaban como $100: mejor reintentar
                raise SinCotizacion(f"no hay cotización '{rate_type}' para el {mov_dt:%Y-%m-%d}")
            return valor

        clase = activo_por_simbolo(tipo_activo)
        precio = None   # PrecioMomento si el monto lo calculó la app
        if clase is None:
            # Dólares: la cantidad son USD y la cotización es el tipo de cambio
            rate_type = res.get("rate_type")
            if not rate_type and tipo_activo.lower() in DolarMarketService.KEY_MAP:
                rate_type = tipo_activo
            cotizacion = tipo_de_cambio(rate_type or "oficial")
            if input_currency == "USD":
                cantidad = raw_amount
                monto_ars = cantidad * cotizacion
            else:
                monto_ars = raw_amount
                cantidad = monto_ars / cotizacion
            simbolo = ""
        else:
            # CEDEAR o Crypto: la cantidad son UNIDADES del activo (10 CEDEARs, 0.01 BTC).
            # Si el usuario no dijo cuántas, queda vacía: nunca se calcula con el dólar.
            tipo_activo = clase
            simbolo = normalizar_simbolo(res.get("simbolo"))
            unidades = _numero_positivo(res.get("cantidad"))
            precio_unitario = _numero_positivo(res.get("precio_unitario"))
            total = raw_amount if raw_amount > 0 else (
                unidades * precio_unitario if unidades and precio_unitario else 0.0)
            if input_currency == "USD" and total:
                total *= tipo_de_cambio(res.get("rate_type") or TIPO_CAMBIO_POR_DEFECTO[clase])
            if not total and unidades and simbolo and self.precio_al_momento is not None:
                precio = self.precio_al_momento(clase, simbolo, hora_carga)
                if precio is not None:
                    total = unidades * precio.precio
            monto_ars = total
            cantidad = unidades
            cotizacion = monto_ars / unidades if unidades and monto_ars else None

        if cantidad is not None:
            cantidad = -abs(cantidad) if es_venta else abs(cantidad)
        return self._fila(now, mov_dt, res, categoria, monto_ars * signo,
                          tipo_activo, "" if cantidad is None else cantidad,
                          "" if cotizacion is None else cotizacion, simbolo, hora_carga, texto,
                          precio)

    @staticmethod
    def _fila(now: datetime, mov_dt: datetime, res: Dict[str, Any], categoria: str, monto: float,
              tipo_activo: Any, cantidad: Any, cotizacion: Any, simbolo: str,
              hora_carga: Optional[datetime], texto: str, precio=None) -> List[Any]:
        """Fila en el orden de COLUMNAS_FILA (src/data/base.py)."""
        return [
            now.strftime("%Y-%m-%d %H:%M:%S"),    # Fecha_Registro: cuándo lo procesó el bot
            mov_dt.strftime("%Y-%m-%d"),          # Fecha_Movimiento: cuándo lo cargó el usuario
            str(res.get("descripcion") or "Sin Descripción").title(),
            categoria,
            monto,                                # Siempre en pesos para el flujo de caja
            mov_dt.strftime("%Y-%m"),             # Mes_Año del movimiento
            tipo_activo,                          # Activo real: "Dolar Blue", "CEDEAR", "Crypto"...
            cantidad,                             # Unidades; negativa = venta; vacía si no se sabe
            cotizacion,                           # Precio por unidad en pesos de esta operación
            simbolo,                              # AAPL, BTC... (solo CEDEAR y Crypto)
            # Solo para la base de datos (la hoja guarda las 10 primeras):
            hora_carga.strftime("%Y-%m-%d %H:%M:%S") if hora_carga else "",  # Cargado_En: hora real de carga
            texto,                                                             # Texto_Original
            precio.fuente if precio else "",                                   # Precio_Fuente: monto calculado
            precio.cotizado_en.isoformat() if precio else "",                  # Precio_Cotizado_En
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
