import requests
import time
from datetime import date, timedelta
from typing import Dict, Optional, Tuple


class DolarMarketService:
    """
    Cotizaciones del dólar.
    - Actuales: DolarApi.com (con caché TTL para no saturar la API).
    - Históricas por fecha: ArgentinaDatos (api.argentinadatos.com), para
      registrar cada compra con la cotización del día en que se hizo.
    """

    BASE_URL = "https://dolarapi.com/v1/dolares"
    HISTORICAL_URL = "https://api.argentinadatos.com/v1/cotizaciones/dolares/{casa}/{yyyy}/{mm:02d}/{dd:02d}"
    TTL_SECONDS = 3600  # 1 hora de caché
    MAX_DAYS_BACK = 7   # fines de semana / feriados no tienen cotización propia

    # Alias -> "casa" de la API. Incluye las casas mismas (antes faltaban
    # "oficial" y "bolsa", y por eso caían en el valor por defecto: blue).
    KEY_MAP = {
        "oficial": "oficial", "dolar oficial": "oficial",
        "blue": "blue", "dolar blue": "blue",
        "bolsa": "bolsa", "mep": "bolsa", "dolar mep": "bolsa",
        "contadoconliqui": "contadoconliqui", "ccl": "contadoconliqui", "contado con liqui": "contadoconliqui",
        "tarjeta": "tarjeta",
        "mayorista": "mayorista",
        "cripto": "cripto",
    }
    DEFAULT_CASA = "blue"  # activos genéricos ("USD", CEDEAR, etc.) se valúan a blue, como antes

    def __init__(self):
        self._cache: Dict[str, dict] = {}
        self._last_update: float = 0
        self._hist_cache: Dict[Tuple[str, date], Optional[dict]] = {}

    @classmethod
    def normalize(cls, asset_type) -> str:
        return cls.KEY_MAP.get(str(asset_type).strip().lower(), cls.DEFAULT_CASA)

    # ---------- Cotización actual ----------
    def _refresh_cache_if_needed(self):
        now = time.time()
        if not self._cache or (now - self._last_update > self.TTL_SECONDS):
            try:
                response = requests.get(self.BASE_URL, timeout=5)
                response.raise_for_status()
                data = response.json()

                # La API devuelve una lista; la indexamos por "casa" (blue, oficial, etc.)
                new_cache = {}
                for item in data:
                    casa = item.get("casa", "").lower()
                    new_cache[casa] = item

                self._cache = new_cache
                self._last_update = now
                print(f"[INFO] Cotizaciones actualizadas: {list(self._cache.keys())}")
            except Exception as e:
                print(f"[WARN] Error actualizando DolarApi: {e}")
                # Si falla, mantenemos caché viejo si existe

    def get_rate(self, asset_type: str, mode: str = "compra") -> float:
        """
        Cotización actual.
        asset_type: 'oficial', 'blue', 'mep'/'bolsa', 'ccl', 'tarjeta', 'cripto', 'mayorista'.
        mode: 'compra' o 'venta'.
        """
        self._refresh_cache_if_needed()
        casa = self.normalize(asset_type)
        if casa in self._cache:
            return float(self._cache[casa].get(mode, 0) or 0)
        return 0.0

    def get_update_time(self, asset_type: str) -> Optional[str]:
        """Hora (Argentina, "DD/MM HH:MM") en que DolarApi actualizó esa cotización, o None."""
        self._refresh_cache_if_needed()
        valor = (self._cache.get(self.normalize(asset_type)) or {}).get("fechaActualizacion")
        if not valor:
            return None
        try:
            from datetime import datetime
            import pytz
            momento = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
            if momento.tzinfo is None:
                momento = pytz.utc.localize(momento)
            return momento.astimezone(pytz.timezone("America/Argentina/Buenos_Aires")).strftime("%d/%m %H:%M")
        except ValueError:
            return None

    def get_blue_sell(self) -> float:
        return self.get_rate("blue", "venta")

    def get_official_sell(self) -> float:
        return self.get_rate("oficial", "venta")

    # ---------- Cotización histórica ----------
    def _fetch_historical(self, casa: str, day: date) -> Optional[dict]:
        key = (casa, day)
        if key in self._hist_cache:
            return self._hist_cache[key]

        url = self.HISTORICAL_URL.format(casa=casa, yyyy=day.year, mm=day.month, dd=day.day)
        result = None
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list):
                    data = data[-1] if data else None
                if isinstance(data, dict) and data.get("venta") is not None:
                    result = data
        except Exception as e:
            print(f"[WARN] Error ArgentinaDatos {casa} {day}: {e}")

        self._hist_cache[key] = result
        return result

    def get_rate_on(self, day: date, asset_type: str, mode: str = "venta", today: Optional[date] = None) -> float:
        """
        Cotización vigente en `day`.
        - day == hoy: cotización actual (DolarApi).
        - day == ayer: histórica de ese día; si todavía no se publicó, la actual
          (a la medianoche, la actual ES el último cierre de ayer).
        - day más viejo: histórica, retrocediendo hasta MAX_DAYS_BACK días
          (fin de semana o feriado -> último día hábil anterior).
        Si no se encuentra nada, devuelve la actual.
        """
        today = today or date.today()
        casa = self.normalize(asset_type)

        if day >= today:
            return self.get_rate(casa, mode)

        days_back = 0 if day == today - timedelta(days=1) else self.MAX_DAYS_BACK
        for offset in range(days_back + 1):
            data = self._fetch_historical(casa, day - timedelta(days=offset))
            if data:
                value = float(data.get(mode, 0) or 0)
                if value > 0:
                    return value

        print(f"[WARN] Sin cotización histórica de {casa} para {day}; uso la actual.")
        return self.get_rate(casa, mode)


if __name__ == "__main__":
    # Test rápido
    srv = DolarMarketService()
    print(f"Blue Venta: {srv.get_blue_sell()}")
    print(f"Oficial Venta: {srv.get_official_sell()}")
    print(f"MEP Venta: {srv.get_rate('mep', 'venta')}")
    print(f"Blue hace 3 días: {srv.get_rate_on(date.today() - timedelta(days=3), 'blue')}")
