"""
Prepara el Registro de Clientes e importa los clientes que ya existen.

Antes de correrlo:
  1. Creá en tu Drive una hoja vacía llamada "EconoTotal - Registro de Clientes".
  2. Compartila como Editor con el email de la Service Account (el bot).

Uso (desde la raíz del repo):
    python scripts/migrar_registro_clientes.py <ID_REGISTRO> [--hoja ID_EXTRA ...]

Importa:
  - Cada línea de [clients] de .streamlit/secrets.toml (email -> hoja, por ID o por nombre).
  - Cada --hoja ID_EXTRA: hojas sin email que el bot también tiene que procesar
    (por ejemplo las que estaban fijas en main.py).
No duplica hojas que ya estén en el registro. Muestra todo y pide confirmación.
"""
import os
import sys
import tomllib

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import gspread
from google.oauth2.service_account import Credentials

from src.services.client_registry import ClientRegistry, HEADERS, TAB
from src.services.secrets_helper import get_gcp_creds_dict

SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]


def leer_clients_de_secrets():
    path = os.path.join(ROOT, ".streamlit", "secrets.toml")
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        return {k.strip().lower(): str(v).strip() for k, v in tomllib.load(f).get("clients", {}).items()}


def resolver_hoja(gc, valor):
    """Acepta un ID o un nombre de hoja. Devuelve (id, titulo) o (None, error)."""
    try:
        sh = gc.open_by_key(valor)
        return sh.id, sh.title
    except Exception:
        pass
    try:
        sh = gc.open(valor)
        return sh.id, sh.title
    except Exception as e:
        return None, f"no se pudo abrir ({type(e).__name__})"


def preparar_pestana(gc, registry_id):
    sh = gc.open_by_key(registry_id)
    try:
        ws = sh.worksheet(TAB)
    except gspread.exceptions.WorksheetNotFound:
        ws = sh.sheet1
        ws.update_title(TAB)
    if ws.row_values(1)[:len(HEADERS)] != HEADERS:
        if len(ws.get_all_values()) > 1:
            print(f"⛔ La pestaña '{TAB}' tiene datos pero no los encabezados esperados. Revisala a mano.")
            sys.exit(1)
        ws.update(values=[HEADERS], range_name="A1")
    return sh.title


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("--"):
        print(__doc__)
        sys.exit(1)

    registry_id = args[0].strip()
    extras = [args[i + 1].strip() for i, a in enumerate(args) if a == "--hoja" and i + 1 < len(args)]

    gc = gspread.authorize(Credentials.from_service_account_info(get_gcp_creds_dict(), scopes=SCOPES))
    titulo = preparar_pestana(gc, registry_id)
    registry = ClientRegistry(gc, registry_id)
    ya_registradas = {r["sheet_id"] for r in registry.all(use_cache=False)}

    nuevas, problemas = [], []
    for email, valor in leer_clients_de_secrets().items():
        sheet_id, info = resolver_hoja(gc, valor)
        if not sheet_id:
            problemas.append(f"{email} -> '{valor}': {info}")
        elif sheet_id not in ya_registradas:
            nuevas.append((email, info, sheet_id))
            ya_registradas.add(sheet_id)

    for valor in extras:
        sheet_id, info = resolver_hoja(gc, valor)
        if not sheet_id:
            problemas.append(f"--hoja {valor}: {info}")
        elif sheet_id not in ya_registradas:
            nuevas.append(("", info, sheet_id))
            ya_registradas.add(sheet_id)

    print(f"\nRegistro: {titulo}")
    print(f"Ya cargadas: {len(registry.all(use_cache=False))} · Para agregar: {len(nuevas)}\n")
    for email, nombre, sheet_id in nuevas:
        print(f"  + {email or '(sin email)':35} {nombre[:35]:35} {sheet_id[:12]}***")
    for p in problemas:
        print(f"  ⚠️  {p}")

    if not nuevas:
        print("\nNo hay nada nuevo para agregar.")
        return
    if input("\nEscribí MIGRAR para agregarlas: ").strip() != "MIGRAR":
        print("Cancelado. No se agregó nada.")
        return

    for email, nombre, sheet_id in nuevas:
        registry.add(email, nombre, sheet_id)
    print(f"\n✅ {len(nuevas)} cliente(s) agregados al registro.")
    print(f"   Poné CLIENTS_REGISTRY_ID = \"{registry_id}\" en secrets.toml, Streamlit Cloud y GitHub.")


if __name__ == "__main__":
    main()
