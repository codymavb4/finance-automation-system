"""
Lectura centralizada de configuración sensible.

Orden de búsqueda para cada valor:
  1. st.secrets (Streamlit Cloud o .streamlit/secrets.toml local)
  2. Variables de entorno (.env local o GitHub Actions)

No hay valores "de respaldo" escritos en el código: si falta algo,
la función devuelve vacío y la UI muestra qué clave hay que configurar.
"""
import json
import os
from typing import List, Optional

import streamlit as st
from dotenv import load_dotenv

load_dotenv()  # para correr local con .env


def _secret(key: str):
    """Lee una clave de nivel superior de st.secrets sin romper si no existe el archivo."""
    try:
        return st.secrets.get(key)
    except Exception:
        return None


def get_admin_emails() -> List[str]:
    """
    Emails con acceso al Panel de Admin.

    Acepta en secrets.toml (SIEMPRE arriba de cualquier [seccion]):
        ADMIN_EMAILS = ["vos@gmail.com", "otro@gmail.com"]
    o, por compatibilidad:
        ADMIN_EMAIL = "vos@gmail.com"
    o la variable de entorno ADMIN_EMAILS="a@gmail.com,b@gmail.com".
    """
    raw = _secret("ADMIN_EMAILS") or _secret("ADMIN_EMAIL") or os.getenv("ADMIN_EMAILS") or os.getenv("ADMIN_EMAIL") or []

    if isinstance(raw, str):
        raw = raw.split(",")

    return [str(e).strip().lower() for e in raw if str(e).strip()]


def is_admin(email: Optional[str]) -> bool:
    if not email:
        return False
    return email.strip().lower() in get_admin_emails()


def get_setting(key: str) -> str:
    """Cualquier clave simple: primero st.secrets, después variables de entorno."""
    return str(_secret(key) or os.getenv(key) or "").strip()


def get_template_id() -> str:
    """ID de la Plantilla Maestra que se clona para cada cliente nuevo."""
    return str(_secret("TEMPLATE_ID") or os.getenv("TEMPLATE_ID") or "").strip()


def get_gcp_creds_dict() -> dict:
    """
    Credenciales de la Service Account.
    - Streamlit Cloud: sección [gcp_service_account] en secrets.
    - Local / GitHub Actions: variable GCP_SERVICE_ACCOUNT_JSON (JSON completo).
    """
    try:
        if "gcp_service_account" in st.secrets:
            return dict(st.secrets["gcp_service_account"])
    except Exception:
        pass

    raw_json = os.getenv("GCP_SERVICE_ACCOUNT_JSON")
    if raw_json:
        return json.loads(raw_json)

    raise ValueError(
        "Faltan las credenciales de Google: configurá [gcp_service_account] en secrets "
        "o GCP_SERVICE_ACCOUNT_JSON en el .env."
    )
