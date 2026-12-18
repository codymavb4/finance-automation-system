"""
Versión Google Sheets de la capa de datos: envuelve el código que ya funcionaba
(GoogleSheetClient y ClientRegistry) sin cambiar su comportamiento.

  - Clientes    -> hoja "Registro de Clientes" (CLIENTS_REGISTRY_ID)
  - Movimientos -> pestaña Base_Datos_Historica de la hoja de cada cliente
  - Meta        -> pestaña App_Config de la hoja de cada cliente
"""
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

from src.data.base import COLUMNAS_MOVIMIENTO, Cliente, Meta, RepositorioDatos, meta_desde_lista

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _credenciales_por_defecto():
    from google.oauth2.service_account import Credentials
    from src.services.secrets_helper import get_gcp_creds_dict
    return Credentials.from_service_account_info(get_gcp_creds_dict(), scopes=SCOPES)


class RepositorioSheets(RepositorioDatos):
    def __init__(self, credenciales=None, registry_id: Optional[str] = None,
                 clientes_legacy: Optional[Dict[str, str]] = None,
                 gspread_client=None, hoja_factory: Optional[Callable[[str], Any]] = None):
        """
        credenciales:     Credentials de la Service Account (por defecto, las de secrets/.env)
        registry_id:      ID del Registro de Clientes (por defecto, CLIENTS_REGISTRY_ID)
        clientes_legacy:  {email: sheet_id} de [clients] en secrets, para cuando no hay registro
        gspread_client / hoja_factory: solo para tests
        """
        self._credenciales = credenciales
        self._registry_id = registry_id
        self._clientes_legacy = {k.strip().lower(): v for k, v in (clientes_legacy or {}).items()}
        self._gc = gspread_client
        self._hoja_factory = hoja_factory
        self._registry = None

    # ---------- Conexiones ----------
    def _gspread(self):
        if self._gc is None:
            import gspread
            self._gc = gspread.authorize(self._credenciales or _credenciales_por_defecto())
        return self._gc

    def _registro(self):
        if self._registry is None:
            from src.services.client_registry import ClientRegistry, get_registry_id
            registry_id = self._registry_id or get_registry_id()
            if not registry_id:
                return None
            self._registry = ClientRegistry(self._gspread(), registry_id)
        return self._registry

    def _hoja(self, cliente: Cliente):
        """GoogleSheetClient de la hoja del cliente."""
        if not cliente.sheet_id:
            raise ValueError(f"{cliente.etiqueta} no tiene hoja de Google asignada.")
        if self._hoja_factory is not None:
            return self._hoja_factory(cliente.sheet_id)
        from src.services.google_sheets import GoogleSheetClient
        creds = self._credenciales or _credenciales_por_defecto()
        config = SimpleNamespace(SHEET_NAME=cliente.sheet_id, get_credentials=lambda: creds)
        return GoogleSheetClient(config)

    # ---------- Clientes ----------
    @staticmethod
    def _a_cliente(fila: Dict[str, str]) -> Cliente:
        return Cliente(email=fila.get("email", ""), nombre=fila.get("nombre", ""),
                       estado=fila.get("estado", "") or "activo", sheet_id=fila["sheet_id"])

    def clientes_activos(self) -> List[Cliente]:
        registro = self._registro()
        if registro is None:
            raise ValueError(
                "Falta CLIENTS_REGISTRY_ID: el ID de la hoja 'Registro de Clientes' "
                "(en secrets.toml, .env, Streamlit Cloud o secret de GitHub)."
            )
        return [self._a_cliente(f) for f in registro.active()]

    def buscar_cliente_activo(self, email: str) -> Optional[Cliente]:
        email = (email or "").strip().lower()
        if not email:
            return None
        registro = self._registro()
        if registro is not None:
            for fila in registro.active():
                if fila.get("email") == email:
                    return self._a_cliente(fila)
            return None
        # Compatibilidad: mientras no haya registro, se usa [clients] de secrets
        sheet_id = self._clientes_legacy.get(email)
        return Cliente(email=email, sheet_id=sheet_id) if sheet_id else None

    def agregar_cliente(self, email: str, nombre: str, sheet_id: Optional[str] = None,
                        estado: str = "activo") -> None:
        registro = self._registro()
        if registro is None:
            raise ValueError("Falta CLIENTS_REGISTRY_ID: no hay Registro de Clientes donde anotar el alta.")
        registro.add(email, nombre, sheet_id or "", estado)

    # ---------- Movimientos ----------
    def leer_movimientos(self, cliente: Cliente) -> List[Dict[str, Any]]:
        return self._hoja(cliente).get_historical_data()

    def guardar_movimientos(self, cliente: Cliente, filas: List[List[Any]], origen: str = "bot") -> None:
        # La hoja no tiene columna de origen: se ignora.
        if filas:
            n = len(COLUMNAS_MOVIMIENTO)  # la hoja no tiene columnas para hora de carga ni texto original
            self._hoja(cliente).write_historico([list(f)[:n] for f in filas])

    # ---------- Metas ----------
    def leer_meta(self, cliente: Cliente) -> Optional[Meta]:
        # App_Config guarda nombre, monto y fecha en A1:A3 (a veces en otra forma): se aplanan.
        filas = self._hoja(cliente).get_meta_memory() or []
        return meta_desde_lista([c for fila in filas for c in fila])

    def guardar_meta(self, cliente: Cliente, meta: Meta) -> None:
        monto = int(meta.monto) if float(meta.monto).is_integer() else meta.monto
        # Siempre 3 celdas: si la meta nueva no tiene fecha, se borra la de la anterior
        self._hoja(cliente).write_meta([meta.nombre, monto, meta.fecha])
