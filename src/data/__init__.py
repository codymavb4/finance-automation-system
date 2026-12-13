"""
Capa de datos de EconoTotal. Uso:

    from src.data import obtener_repositorio
    repo = obtener_repositorio()
    cliente = repo.buscar_cliente_activo("alguien@gmail.com")
    movimientos = repo.leer_movimientos(cliente)

DATA_BACKEND (secrets o variable de entorno) elige dónde viven los datos:
  - "sheets"   (por defecto): Google Sheets, como hasta ahora
  - "postgres": Supabase (Paso 2b)
"""
from src.data.base import COLUMNAS_MOVIMIENTO, Cliente, Meta, RepositorioDatos  # noqa: F401

BACKENDS = ("sheets", "postgres")


def backend_configurado() -> str:
    from src.services.secrets_helper import get_setting
    valor = (get_setting("DATA_BACKEND") or "sheets").strip().lower()
    if valor not in BACKENDS:
        raise ValueError(f"DATA_BACKEND='{valor}' no es válido. Opciones: {', '.join(BACKENDS)}.")
    return valor


def obtener_repositorio(**kwargs) -> RepositorioDatos:
    backend = backend_configurado()
    if backend == "postgres":
        raise NotImplementedError(
            "DATA_BACKEND=postgres todavía no está disponible (llega en el Paso 2b). Usá 'sheets'."
        )
    from src.data.sheets import RepositorioSheets
    return RepositorioSheets(**kwargs)
