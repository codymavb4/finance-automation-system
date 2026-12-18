"""
Versión PostgreSQL (Supabase) de la capa de datos. Tablas: db/schema.sql.

Se conecta con DATABASE_URL como `postgres` (el bot, el dashboard y el admin
ven todo, igual que hoy la Service Account con las hojas). El rol limitado
`econo_app` con seguridad por fila lo va a usar la API del Paso 5.

Los movimientos se devuelven con el MISMO formato que la hoja
(claves de COLUMNAS_MOVIMIENTO, valores como texto) para que el dashboard
funcione igual con cualquiera de las dos versiones.
"""
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Iterator, List, Optional

import pytz

from src.data.base import COLUMNAS_FILA, Cliente, Meta, RepositorioDatos, numero_de_celda

TZ = pytz.timezone("America/Argentina/Buenos_Aires")
ORIGENES = ("migracion", "bot", "app", "api")


# ---------- Conversión entre la fila de la hoja y la tabla ----------
def _vacio(valor: Any) -> bool:
    return valor is None or str(valor).strip() == ""


_numero = numero_de_celda  # nombre de siempre (lo usan los tests)


def _fecha_hora(valor: Any) -> datetime:
    """Fecha_Registro ("AAAA-MM-DD HH:MM:SS", hora de Argentina) -> datetime con zona."""
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else TZ.localize(valor)
    texto = str(valor).strip()
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return TZ.localize(datetime.strptime(texto, formato))
        except ValueError:
            continue
    raise ValueError(f"Fecha y hora no reconocida: {texto!r}")


def _fecha(valor: Any) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(f"Fecha no reconocida: {texto!r}")


def fila_a_parametros(fila: List[Any]) -> Dict[str, Any]:
    """Fila en el orden de COLUMNAS_FILA -> columnas de la tabla movimientos."""
    valores = dict(zip(COLUMNAS_FILA, list(fila) + [""] * (len(COLUMNAS_FILA) - len(fila))))
    tipo_activo = None if _vacio(valores["Tipo_Activo"]) else str(valores["Tipo_Activo"]).strip()
    # Hora real de carga (Apps Script); si no está, la de procesamiento (filas viejas / sin marca)
    cargado = valores["Cargado_En"] if not _vacio(valores["Cargado_En"]) else valores["Fecha_Registro"]
    texto = None if _vacio(valores["Texto_Original"]) else str(valores["Texto_Original"]).strip()
    simbolo = None if (tipo_activo is None or _vacio(valores["Simbolo"])) else str(valores["Simbolo"]).strip().upper()
    return {
        "simbolo": simbolo,
        "texto_original": texto,
        "cargado_en": _fecha_hora(cargado),
        "fecha_movimiento": _fecha(valores["Fecha_Movimiento"]),
        "descripcion": str(valores["Descripción"]).strip() or "Sin Descripción",
        "categoria": str(valores["Categoría"]).strip() or "Varios",
        "monto": _numero(valores["Monto"]) or 0.0,
        "tipo_activo": tipo_activo,
        "cantidad": _numero(valores["Cantidad_Activo"]) if tipo_activo else None,
        "cotizacion": _numero(valores["Cotizacion_Compra"]) if tipo_activo else None,
    }


def _texto_numero(valor: Optional[Decimal]) -> str:
    if valor is None:
        return ""
    valor = Decimal(valor)
    return str(int(valor)) if valor == valor.to_integral_value() else format(valor.normalize(), "f")


def registro_a_movimiento(r: Dict[str, Any]) -> Dict[str, Any]:
    """Fila de la tabla -> dict con el formato de la hoja."""
    cargado = r["cargado_en"].astimezone(TZ)
    return {
        "Fecha_Registro": cargado.strftime("%Y-%m-%d %H:%M:%S"),
        "Fecha_Movimiento": r["fecha_movimiento"].strftime("%Y-%m-%d"),
        "Descripción": r["descripcion"],
        "Categoría": r["categoria"],
        "Monto": _texto_numero(r["monto"]),
        "Mes_Año": r["fecha_movimiento"].strftime("%Y-%m"),
        "Tipo_Activo": r["tipo_activo"] or "",
        "Cantidad_Activo": _texto_numero(r["cantidad"]),
        "Cotizacion_Compra": _texto_numero(r["cotizacion"]),
        "Simbolo": r.get("simbolo") or "",
    }


# ---------- Repositorio ----------
class RepositorioPostgres(RepositorioDatos):
    def __init__(self, dsn: Optional[str] = None, conexion=None, **_ignorados):
        """
        dsn:      DATABASE_URL (por defecto, la de secrets/.env)
        conexion: conexión ya abierta (tests): se usa sin cerrarla ni confirmarla
        """
        if conexion is None and not dsn:
            from src.services.secrets_helper import get_setting
            dsn = get_setting("DATABASE_URL")
            if not dsn:
                raise ValueError("Falta DATABASE_URL (conexión a Supabase) en secrets o en el .env.")
        self._dsn = dsn
        self._conexion = conexion

    @contextmanager
    def _tx(self) -> Iterator[Any]:
        """Una transacción: si algo falla, no se guarda nada."""
        import psycopg
        from psycopg.rows import dict_row
        if self._conexion is not None:
            with self._conexion.transaction():
                with self._conexion.cursor(row_factory=dict_row) as cur:
                    yield cur
            return
        with psycopg.connect(self._dsn, connect_timeout=20) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                yield cur

    @staticmethod
    def _id(cliente: Cliente) -> int:
        if cliente.id is None:
            raise ValueError(f"{cliente.etiqueta} no tiene id de usuario en la base.")
        return cliente.id

    @staticmethod
    def _a_cliente(r: Dict[str, Any]) -> Cliente:
        return Cliente(email=r["email"], nombre=r["nombre"], estado=r["estado"],
                       sheet_id=r["sheet_id"], id=r["id"])

    # ---------- Clientes ----------
    def clientes_activos(self) -> List[Cliente]:
        with self._tx() as cur:
            cur.execute("select id, email, nombre, estado, sheet_id from usuarios "
                        "where estado = 'activo' order by id")
            return [self._a_cliente(r) for r in cur.fetchall()]

    def buscar_cliente_activo(self, email: str) -> Optional[Cliente]:
        email = (email or "").strip().lower()
        if not email:
            return None
        with self._tx() as cur:
            cur.execute("select id, email, nombre, estado, sheet_id from usuarios "
                        "where email = %s and estado = 'activo'", (email,))
            r = cur.fetchone()
        return self._a_cliente(r) if r else None

    def agregar_cliente(self, email: str, nombre: str, sheet_id: Optional[str] = None,
                        estado: str = "activo") -> None:
        import psycopg
        email = (email or "").strip().lower()
        try:
            with self._tx() as cur:
                cur.execute("insert into usuarios (email, nombre, sheet_id, estado) values (%s, %s, %s, %s)",
                            (email, (nombre or "").strip(), sheet_id or None, estado))
        except psycopg.errors.UniqueViolation:
            raise ValueError(f"{email} ya está registrado.") from None

    # ---------- Movimientos ----------
    def leer_movimientos(self, cliente: Cliente) -> List[Dict[str, Any]]:
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            cur.execute("select cargado_en, fecha_movimiento, descripcion, categoria, monto, "
                        "tipo_activo, cantidad, cotizacion, simbolo from movimientos "
                        "where usuario_id = %s order by fecha_movimiento, id", (usuario_id,))
            return [registro_a_movimiento(r) for r in cur.fetchall()]

    def guardar_movimientos(self, cliente: Cliente, filas: List[List[Any]], origen: str = "bot") -> None:
        if not filas:
            return
        if origen not in ORIGENES:
            raise ValueError(f"origen '{origen}' no válido. Opciones: {', '.join(ORIGENES)}.")
        usuario_id = self._id(cliente)
        parametros = [{**fila_a_parametros(f), "usuario_id": usuario_id, "origen": origen} for f in filas]
        with self._tx() as cur:
            cur.executemany(
                "insert into movimientos (usuario_id, cargado_en, fecha_movimiento, descripcion, categoria, "
                "monto, tipo_activo, simbolo, cantidad, cotizacion, texto_original, origen) values (%(usuario_id)s, "
                "%(cargado_en)s, %(fecha_movimiento)s, %(descripcion)s, %(categoria)s, %(monto)s, "
                "%(tipo_activo)s, %(simbolo)s, %(cantidad)s, %(cotizacion)s, %(texto_original)s, %(origen)s)",
                parametros,
            )

    # ---------- Metas ----------
    def leer_meta(self, cliente: Cliente) -> Optional[Meta]:
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            cur.execute("select nombre, monto_objetivo, fecha_objetivo from metas "
                        "where usuario_id = %s and activa", (usuario_id,))
            r = cur.fetchone()
        if not r:
            return None
        fecha = r["fecha_objetivo"].strftime("%Y-%m-%d") if r["fecha_objetivo"] else ""
        return Meta(nombre=r["nombre"], monto=float(r["monto_objetivo"]), fecha=fecha)

    def guardar_meta(self, cliente: Cliente, meta: Meta) -> None:
        if not meta.monto or meta.monto <= 0:  # meta_desde_lista ya las filtra; esto es por si acaso
            raise ValueError(f"La meta '{meta.nombre}' no tiene un monto válido ({meta.monto}).")
        fecha = _fecha(meta.fecha) if meta.fecha else None
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            # La anterior queda como historial; una sola activa por usuario
            cur.execute("update metas set activa = false where usuario_id = %s and activa", (usuario_id,))
            cur.execute("insert into metas (usuario_id, nombre, monto_objetivo, fecha_objetivo) "
                        "values (%s, %s, %s, %s)", (usuario_id, meta.nombre, meta.monto, fecha))

    # ---------- Medición de la IA (Paso 4b) ----------
    CAMPOS_LLAMADA = ("proveedor", "modelo", "modo", "tarea", "intento", "duracion_ms", "ok", "json_valido", "error",
                      "conexion_ms", "respuesta_ms")

    def registrar_llamada_ia(self, datos: Dict[str, Any]) -> None:
        valores = {c: datos.get(c) for c in self.CAMPOS_LLAMADA}
        valores["intento"] = valores["intento"] or 1
        with self._tx() as cur:
            cur.execute(
                "insert into llamadas_ia (proveedor, modelo, modo, tarea, intento, duracion_ms, ok, json_valido, error, "
                "conexion_ms, respuesta_ms) "
                "values (%(proveedor)s, %(modelo)s, %(modo)s, %(tarea)s, %(intento)s, %(duracion_ms)s, %(ok)s, "
                "%(json_valido)s, %(error)s, %(conexion_ms)s, %(respuesta_ms)s)", valores)

    # ---------- Precios (Paso 7) ----------
    def guardar_precios(self, cotizaciones: List[Any]) -> None:
        if not cotizaciones:
            return
        with self._tx() as cur:
            cur.executemany(
                "insert into precios (clase, simbolo, precio, fuente, punta, cotizado_en) "
                "values (%s, %s, %s, %s, %s, %s) "
                "on conflict (clase, simbolo) do update set precio = excluded.precio, fuente = excluded.fuente, "
                "punta = excluded.punta, cotizado_en = excluded.cotizado_en, guardado_en = now() "
                "where precios.cotizado_en <= excluded.cotizado_en",  # nunca pisa un precio más nuevo
                [(c.clase, c.simbolo, c.precio, c.fuente, c.punta, c.hora) for c in cotizaciones])

    def ultimos_precios(self, claves: List[Any], desde: Any) -> List[Dict[str, Any]]:
        if not claves:
            return []
        with self._tx() as cur:
            cur.execute(
                "select clase, simbolo, precio, fuente, punta, cotizado_en from precios "
                "where (clase, simbolo) in (select * from unnest(%s::text[], %s::text[])) and cotizado_en >= %s",
                ([c for c, _ in claves], [s for _, s in claves], desde))
            return [dict(f) for f in cur.fetchall()]

    def resumen_llamadas_ia(self) -> List[Dict[str, Any]]:
        with self._tx() as cur:
            cur.execute("""
                select proveedor, modelo,
                       case when creada_en >= now() - interval '24 hours' then 'ultimas_24h' else 'previos_7d' end as periodo,
                       count(*)                                           as llamadas,
                       count(*) filter (where not ok)                     as errores,
                       count(*) filter (where json_valido is false)       as json_invalido,
                       percentile_cont(0.5) within group (order by duracion_ms)::int as mediana_ms
                from llamadas_ia
                where creada_en >= now() - interval '8 days'
                group by 1, 2, 3
                order by 1, 2, 3
            """)
            return [dict(r) for r in cur.fetchall()]
