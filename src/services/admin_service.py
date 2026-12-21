"""
Alta de clientes desde el Panel de Admin.

El cliente queda anotado en Supabase, activo y sin hoja de Google: carga sus
movimientos desde la app. Necesita DATA_BACKEND=postgres.

Antes el alta copiaba la Plantilla Maestra (con un Apps Script o con la Service
Account) y había una sección de mantenimiento de Drive. Se sacaron en la Fase 3:
con la base de datos ya no se crean hojas.
"""


def alta_solo_en_base() -> bool:
    """El alta solo funciona con DATA_BACKEND=postgres."""
    from src.data import backend_configurado
    return backend_configurado() == "postgres"


def alta_cliente(nombre_cliente, email_cliente):
    """Anota al cliente en Supabase, activo y sin hoja. Devuelve {"success": bool, "error"?: str}."""
    email_cliente = (email_cliente or "").strip().lower()
    nombre_cliente = (nombre_cliente or "").strip()

    if not alta_solo_en_base():
        return {"success": False,
                "error": "El alta de clientes necesita DATA_BACKEND=postgres (ya no se crean hojas de Google)."}
    if not nombre_cliente or "@" not in email_cliente:
        return {"success": False, "error": "Nombre o email inválido."}
    try:
        from src.data import obtener_repositorio
        obtener_repositorio().agregar_cliente(email_cliente, nombre_cliente, None, "activo")
    except Exception as e:
        return {"success": False, "error": str(e)}
    return {"success": True}
