import requests
import time
from typing import Dict, Optional

class DolarMarketService:
    """
    Servicio para consultar cotizaciones de DolarApi.com
    Implementa caché simple (TTL) para no saturar la API.
    """
    
    BASE_URL = "https://dolarapi.com/v1/dolares"
    TTL_SECONDS = 3600  # 1 hora de caché

    def __init__(self):
        self._cache: Dict[str, dict] = {}
        self._last_update: float = 0

    def _refresh_cache_if_needed(self):
        now = time.time()
        if not self._cache or (now - self._last_update > self.TTL_SECONDS):
            try:
                response = requests.get(self.BASE_URL, timeout=5)
                response.raise_for_status()
                data = response.json()
                
                # Mapear respuesta a diccionario por "casa" (blue, oficial, etc.)
                # La API devuelve una lista de objetos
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
        Obtiene la cotización.
        asset_type: 'oficial', 'blue', 'bolsa' (mep), 'contadoconliqui' (ccl), 'tarjeta', 'cripto'.
        mode: 'compra' o 'venta'.
        """
        self._refresh_cache_if_needed()
        
        # Normalización de keys
        key_map = {
            "dolar blue": "blue",
            "dolar oficial": "oficial",
            "dolar mep": "bolsa",
            "mep": "bolsa",
            "ccl": "contadoconliqui",
            "contado con liqui": "contadoconliqui",
            "tarjeta": "tarjeta",
            "mayorista": "mayorista",
            "cripto": "cripto"
        }
        
        target_key = key_map.get(str(asset_type).lower(), "blue")
        
        if target_key in self._cache:
            val = self._cache[target_key].get(mode, 0)
            return float(val)
        
        return 0.0

    def get_blue_sell(self) -> float:
        return self.get_rate("blue", "venta")

    def get_official_sell(self) -> float:
        return self.get_rate("oficial", "venta")
        
if __name__ == "__main__":
    # Test rápido
    srv = DolarMarketService()
    print(f"Blue Venta: {srv.get_blue_sell()}")
    print(f"MEP Venta: {srv.get_rate('mep', 'venta')}")
