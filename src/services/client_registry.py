"""
Registro único de clientes de EconoTotal.

Es una hoja de Google Sheets (tuya, compartida con el bot como Editor) con
una pestaña "Clientes":

    email | nombre | sheet_id | estado | fecha_alta

La leen la app web (para saber qué hoja abrir al iniciar sesión), el bot
nocturno (para saber qué hojas procesar) y el alta automática (que agrega filas).
Se configura con CLIENTS_REGISTRY_ID en secrets o variables de entorno.
"""
import os
import time
from datetime import datetime
from typing import Dict, List, Optional

TAB = "Clientes"
HEADERS = ["email", "nombre", "sheet_id", "estado", "fecha_alta"]
ACTIVE_STATES = {"", "activo", "active"}
CACHE_SECONDS = 60


def get_registry_id() -> str:
    try:
        import streamlit as st
        value = st.secrets.get("CLIENTS_REGISTRY_ID")
        if value:
            return str(value).strip()
    except Exception:
        pass
    return (os.getenv("CLIENTS_REGISTRY_ID") or "").strip()


class ClientRegistry:
    def __init__(self, gspread_client, registry_id: Optional[str] = None):
        self.registry_id = registry_id or get_registry_id()
        if not self.registry_id:
            raise ValueError(
                "Falta CLIENTS_REGISTRY_ID: el ID de la hoja 'Registro de Clientes' "
                "(en secrets.toml, .env, Streamlit Cloud o secret de GitHub)."
            )
        self._gc = gspread_client
        self._ws = None
        self._cache: Optional[List[Dict[str, str]]] = None
        self._cache_at = 0.0

    # ---------- Lectura ----------
    def _worksheet(self):
        if self._ws is None:
            self._ws = self._gc.open_by_key(self.registry_id).worksheet(TAB)
        return self._ws

    def all(self, use_cache: bool = True) -> List[Dict[str, str]]:
        if use_cache and self._cache is not None and time.time() - self._cache_at < CACHE_SECONDS:
            return self._cache

        values = self._worksheet().get_all_values()
        rows = []
        if values:
            header = [h.strip().lower() for h in values[0]]
            for raw in values[1:]:
                row = {h: (raw[i].strip() if i < len(raw) else "") for i, h in enumerate(header) if h}
                if not row.get("sheet_id"):
                    continue
                row["email"] = row.get("email", "").lower()
                row["estado"] = row.get("estado", "").lower()
                rows.append(row)

        self._cache, self._cache_at = rows, time.time()
        return rows

    def active(self) -> List[Dict[str, str]]:
        return [r for r in self.all() if r.get("estado", "") in ACTIVE_STATES]

    def sheet_for(self, email: str) -> Optional[str]:
        email = (email or "").strip().lower()
        for r in self.active():
            if email and r.get("email") == email:
                return r["sheet_id"]
        return None

    def exists(self, email: str) -> bool:
        email = (email or "").strip().lower()
        return any(r.get("email") == email for r in self.all(use_cache=False))

    # ---------- Escritura ----------
    def add(self, email: str, nombre: str, sheet_id: str, estado: str = "activo") -> None:
        email = (email or "").strip().lower()
        if email and self.exists(email):
            raise ValueError(f"{email} ya está en el registro.")
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._worksheet().append_row([email, nombre, sheet_id, estado, fecha], value_input_option="RAW")
        self._cache = None
