"""
Fase 3, Paso 3: copia clientes, movimientos y metas de Google Sheets a Supabase.

Uso (desde la raíz del repo, con DATABASE_URL y las credenciales de Google en el .env):
    python scripts/migrar_a_supabase.py             # SIMULACIÓN: copia, compara y deshace todo
    python scripts/migrar_a_supabase.py --aplicar   # copia, compara y confirma
    ... --excluir a@x.com --excluir b@x.com         # no lee su hoja ni toca su usuario en la base

Cómo trabaja, cliente por cliente y en una transacción por cliente:
  1. Lee del Registro de Clientes a TODOS (activos y pausados). Las filas sin email
     no se migran: la base exige email (es con lo que el usuario entra a la app).
  2. Lee su Base_Datos_Historica y su meta (App_Config).
  3. Crea o actualiza el usuario y copia sus movimientos (origen = 'migracion') y su meta.
  4. Compara hoja y base: cantidad de movimientos, total de montos y cantidades
     por activo, y la meta. Si algo no coincide, ese cliente se deshace entero.

Se puede correr varias veces: hasta el corte (Paso 4) la hoja es la fuente de verdad,
así que en cada corrida se reemplazan los movimientos 'migracion' del cliente por los
de la hoja. Si un cliente ya tiene movimientos con otro origen (cargados sobre la base),
no se toca y se avisa.

Corrección de filas viejas: antes del arreglo de Tipo_Activo, toda compra de dólares
quedaba como "USD". Si la descripción dice de qué dólar se trata ("Compra Dolares
Oficial"), se guarda con su nombre real ("Dolar Oficial"); si no lo dice, queda "USD".
Nunca se inventa: solo se usa lo que está escrito en la descripción.
"""
import argparse
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from src.data.base import COLUMNAS_MOVIMIENTO, Cliente, Meta, numero_de_celda  # noqa: E402

ESTADOS_ACTIVOS = {"", "activo", "active"}
PAUSA_ENTRE_CLIENTES = 2  # segundos, por los límites de lectura de la API de Google

# Nombre real del dólar según lo que diga la descripción (en este orden)
_DOLAR_POR_DESCRIPCION = [
    (re.compile(r"\bmep\b|\bbolsa\b", re.I), "Dolar MEP"),
    (re.compile(r"\boficial\b", re.I), "Dolar Oficial"),
    (re.compile(r"\bblue\b", re.I), "Dolar Blue"),
]
_ACTIVOS_GENERICOS = {"USD", "DOLAR", "DOLARES", "DÓLAR", "DÓLARES"}


class MigracionInvalida(Exception):
    """Hoja y base no coinciden: el cliente se deshace."""


# ---------- Lógica pura (testeada en tests/test_migracion.py) ----------
def estado_en_base(estado_registro: str) -> str:
    return "activo" if (estado_registro or "").strip().lower() in ESTADOS_ACTIVOS else "pausado"


def fecha_alta(valor: str) -> Optional[datetime]:
    import pytz
    for formato in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return pytz.timezone("America/Argentina/Buenos_Aires").localize(
                datetime.strptime((valor or "").strip(), formato))
        except ValueError:
            continue
    return None


def corregir_activo_viejo(tipo_activo: str, descripcion: str) -> str:
    """'USD' de las filas viejas -> nombre real del dólar, solo si la descripción lo dice."""
    tipo = (tipo_activo or "").strip()
    if tipo.upper() not in _ACTIVOS_GENERICOS:
        return tipo
    for patron, nombre in _DOLAR_POR_DESCRIPCION:
        if patron.search(descripcion or ""):
            return nombre
    return tipo


def fila_vacia(mov: Dict[str, Any]) -> bool:
    return not any(str(v).strip() for v in mov.values())


def preparar_filas(movimientos: List[Dict[str, Any]]) -> Tuple[List[List[Any]], List[str]]:
    """Movimientos de la hoja -> filas para la base (orden COLUMNAS_MOVIMIENTO) y notas de lo corregido."""
    filas, notas = [], []
    for i, mov in enumerate(movimientos, start=2):  # fila 1 = encabezados
        if fila_vacia(mov):
            continue
        fila = [mov.get(c, "") for c in COLUMNAS_MOVIMIENTO]
        tipo = str(mov.get("Tipo_Activo", "")).strip()
        corregido = corregir_activo_viejo(tipo, str(mov.get("Descripción", "")))
        if corregido != tipo:
            fila[COLUMNAS_MOVIMIENTO.index("Tipo_Activo")] = corregido
            notas.append(f"fila {i}: Tipo_Activo '{tipo}' -> '{corregido}' (por la descripción)")
        filas.append(fila)
    return filas, notas


def _decimal(valor: Any) -> Decimal:
    n = numero_de_celda(valor)
    return Decimal("0") if n is None else Decimal(str(n)).quantize(Decimal("0.01"))


def resumen(movimientos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Lo que tiene que coincidir entre hoja y base."""
    movs = [m for m in movimientos if not fila_vacia(m)]
    cantidades: Dict[Tuple[str, str], Decimal] = defaultdict(Decimal)
    for m in movs:
        tipo = str(m.get("Tipo_Activo", "")).strip()
        if tipo:
            clave = (tipo, str(m.get("Simbolo", "")).strip().upper())
            n = numero_de_celda(m.get("Cantidad_Activo"))
            cantidades[clave] += Decimal(str(n)).quantize(Decimal("0.00000001")) if n is not None else 0
    return {
        "movimientos": len(movs),
        "total_montos": sum((_decimal(m.get("Monto")) for m in movs), Decimal("0")),
        "cantidades": dict(cantidades),
    }


def comparar(hoja: Dict[str, Any], base: Dict[str, Any]) -> List[str]:
    """Diferencias entre los dos resúmenes (lista vacía = coinciden)."""
    difs = []
    for clave in ("movimientos", "total_montos"):
        if hoja[clave] != base[clave]:
            difs.append(f"{clave}: hoja {hoja[clave]} · base {base[clave]}")
    for activo in sorted(set(hoja["cantidades"]) | set(base["cantidades"])):
        h, b = hoja["cantidades"].get(activo, 0), base["cantidades"].get(activo, 0)
        if Decimal(h) != Decimal(b):
            difs.append(f"cantidad de {' '.join(filter(None, activo))}: hoja {h} · base {b}")
    return difs


def meta_igual(a: Optional[Meta], b: Optional[Meta]) -> bool:
    if a is None or b is None:
        return a is b
    from src.data.postgres import _fecha
    fecha = lambda m: _fecha(m.fecha) if m.fecha else None  # "25/12/2026" y "2026-12-25" son la misma
    return a.nombre == b.nombre and round(float(a.monto), 2) == round(float(b.monto), 2) and fecha(a) == fecha(b)


def excluido(fila_registro: Dict[str, str], excluidos) -> bool:
    """El email de la fila está en la lista de excluidos (sin importar mayúsculas ni espacios)."""
    email = (fila_registro.get("email") or "").strip().lower()
    return bool(email) and email in {(e or "").strip().lower() for e in excluidos}


def ocultar_email(email: str) -> str:
    usuario, _, dominio = (email or "").partition("@")
    return f"{usuario[:3]}***@{dominio}" if dominio else "***"


# ---------- Migración de un cliente (dentro de su transacción) ----------
def migrar_cliente(repo_pg, fila_registro: Dict[str, str], movimientos: List[Dict[str, Any]],
                   meta: Optional[Meta]) -> Dict[str, Any]:
    """Crea/actualiza el usuario, copia todo y compara. Lanza MigracionInvalida si no coincide."""
    email = fila_registro["email"]
    filas, notas = preparar_filas(movimientos)

    with repo_pg._tx() as cur:
        cur.execute("select id from usuarios where email = %s", (email,))
        existente = cur.fetchone()
        if existente:
            usuario_id = existente["id"]
            cur.execute("select count(*) as n from movimientos where usuario_id = %s and origen <> 'migracion'",
                        (usuario_id,))
            if cur.fetchone()["n"]:
                raise MigracionInvalida("ya tiene movimientos cargados sobre la base: no se pisa")
            cur.execute("delete from movimientos where usuario_id = %s", (usuario_id,))
            cur.execute("delete from metas where usuario_id = %s", (usuario_id,))
            cur.execute("update usuarios set nombre = %s, sheet_id = %s, estado = %s where id = %s",
                        (fila_registro.get("nombre", ""), fila_registro["sheet_id"],
                         estado_en_base(fila_registro.get("estado", "")), usuario_id))
        else:
            cur.execute("insert into usuarios (email, nombre, sheet_id, estado, fecha_alta) "
                        "values (%s, %s, %s, %s, coalesce(%s, now())) returning id",
                        (email, fila_registro.get("nombre", ""), fila_registro["sheet_id"],
                         estado_en_base(fila_registro.get("estado", "")), fecha_alta(fila_registro.get("fecha_alta", ""))))
            usuario_id = cur.fetchone()["id"]

    cliente = Cliente(email=email, nombre=fila_registro.get("nombre", ""), sheet_id=fila_registro["sheet_id"],
                      id=usuario_id)
    repo_pg.guardar_movimientos(cliente, filas, origen="migracion")
    if meta is not None:
        repo_pg.guardar_meta(cliente, meta)

    # Comparación: la hoja (ya corregida) contra lo que quedó en la base
    hoja = resumen([dict(zip(COLUMNAS_MOVIMIENTO, f)) for f in filas])
    base = resumen(repo_pg.leer_movimientos(cliente))
    difs = comparar(hoja, base)
    if not meta_igual(meta, repo_pg.leer_meta(cliente)):
        difs.append(f"meta: hoja {meta} · base {repo_pg.leer_meta(cliente)}")
    if difs:
        raise MigracionInvalida("; ".join(difs))
    return {"usuario_id": usuario_id, "notas": notas, **hoja}


# ---------- Programa ----------
def main() -> int:
    parser = argparse.ArgumentParser(description="Copia las hojas de Google a Supabase (Fase 3, Paso 3).")
    parser.add_argument("--aplicar", action="store_true", help="confirmar los cambios (sin esto, es una simulación)")
    parser.add_argument("--excluir", action="append", default=[], metavar="EMAIL",
                        help="cliente que NO se migra: no se lee su hoja ni se toca su usuario en la base (repetible)")
    args = parser.parse_args()

    import psycopg
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))

    from src.data.postgres import RepositorioPostgres
    from src.data.sheets import RepositorioSheets
    from src.services.secrets_helper import get_setting

    modo = "APLICAR" if args.aplicar else "SIMULACIÓN (no se guarda nada)"
    print(f">>> Migración de hojas a Supabase · modo: {modo}\n")

    sheets = RepositorioSheets()
    registro = sheets._registro()
    if registro is None:
        print("[ERROR] Falta CLIENTS_REGISTRY_ID en el .env.")
        return 1
    filas_registro = registro.all(use_cache=False)

    dsn = get_setting("DATABASE_URL")
    if not dsn:
        print("[ERROR] Falta DATABASE_URL en el .env.")
        return 1

    ok, con_error, omitidos, excluidos = 0, 0, 0, 0
    with psycopg.connect(dsn, connect_timeout=20) as conn:
        repo_pg = RepositorioPostgres(conexion=conn)
        for i, fila in enumerate(filas_registro):
            etiqueta = fila.get("nombre") or fila.get("email") or fila["sheet_id"][:10]
            if excluido(fila, args.excluir):
                excluidos += 1
                print(f"[EXCLUIDO] {etiqueta} ({ocultar_email(fila['email'])}): no se lee su hoja ni se toca la base.")
                continue
            if not fila.get("email"):
                omitidos += 1
                print(f"[OMITIDO] {etiqueta} ({fila['sheet_id'][:10]}***): sin email en el Registro. "
                      "Agregale el email para migrarlo.")
                continue
            if i:
                time.sleep(PAUSA_ENTRE_CLIENTES)
            cliente_hoja = Cliente(email=fila["email"], sheet_id=fila["sheet_id"])
            try:
                movimientos = sheets.leer_movimientos(cliente_hoja)
                meta = sheets.leer_meta(cliente_hoja)
                with conn.transaction(force_rollback=not args.aplicar):
                    r = migrar_cliente(repo_pg, fila, movimientos, meta)
            except Exception as e:
                con_error += 1
                print(f"[ERROR] {etiqueta}: {type(e).__name__}: {e}  -> no se guardó nada de este cliente")
                continue
            ok += 1
            print(f"[OK] {etiqueta} · {estado_en_base(fila.get('estado', ''))} · {r['movimientos']} movimientos · "
                  f"total ${r['total_montos']:,.2f} · meta: {meta.nombre if meta else '—'}")
            for activo, cantidad in sorted(r["cantidades"].items()):
                print(f"       {' '.join(filter(None, activo))}: {cantidad.normalize():f}")
            for nota in r["notas"]:
                print(f"       corregido {nota}")

    print(f"\n>>> {modo} terminada. Coinciden: {ok} · Con error: {con_error} · Omitidos: {omitidos} · "
          f"Excluidos: {excluidos}")
    if not args.aplicar and ok:
        print(">>> Todo se deshizo. Si está bien, corré de nuevo con --aplicar.")
    return 1 if con_error else 0


if __name__ == "__main__":
    sys.exit(main())
