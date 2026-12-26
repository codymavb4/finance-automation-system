"""
Versión PostgreSQL (Supabase) de la capa de datos. Tablas: db/schema.sql.

Se conecta con DATABASE_URL como `postgres` (el bot, el dashboard y el admin
ven todo, igual que hoy la Service Account con las hojas).

La API usa además `como_usuario(id)`: una vista del repositorio en la que cada
transacción entra con el rol limitado `econo_app` y `app.usuario_id`, así la
seguridad por fila de la base solo deja ver y cambiar las filas de ese usuario.
Sirve solo para las tablas con datos de usuario (movimientos, metas,
cargas_pendientes, usuarios, jerga); las del sistema (precios, llamadas_ia,
modelos_ia) van por el repositorio normal.

Los movimientos se devuelven con el MISMO formato que la hoja
(claves de COLUMNAS_MOVIMIENTO, valores como texto) para que el dashboard
funcione igual con cualquiera de las dos versiones.
"""
import copy
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Iterator, List, Optional

import pytz

from src.data.base import (COLUMNAS_FILA, CambioModelo, CargaPendiente, CargaRepetida, Cliente, FilaModelo, LimitePendientes, Meta, PendienteYaTomada,
                           RepositorioDatos, UsuarioNoHabilitado, numero_de_celda)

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
    fuente = None if _vacio(valores["Precio_Fuente"]) else str(valores["Precio_Fuente"]).strip()[:120]
    cotizado = None if (fuente is None or _vacio(valores["Precio_Cotizado_En"])) else (
        valores["Precio_Cotizado_En"] if isinstance(valores["Precio_Cotizado_En"], datetime)
        else datetime.fromisoformat(str(valores["Precio_Cotizado_En"]).strip()))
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
        "precio_fuente": fuente if cotizado is not None else None,   # van juntos o ninguno (check de la base)
        "precio_cotizado_en": cotizado,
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
LUGAR_PROVISORIO = 100000   # ver guardar_chequeo_ia


class RepositorioPostgres(RepositorioDatos):
    soporta_pendientes = True
    soporta_modelos_ia = True

    def __init__(self, dsn: Optional[str] = None, conexion=None, pool=None, **_ignorados):
        """
        dsn:      DATABASE_URL (por defecto, la de secrets/.env)
        conexion: conexión ya abierta (tests): se usa sin cerrarla ni confirmarla
        pool:     psycopg_pool.ConnectionPool (la API): cada transacción toma una conexión y la devuelve
        """
        self._usuario_id: Optional[int] = None
        self._pool = pool
        if conexion is None and pool is None and not dsn:
            from src.services.secrets_helper import get_setting
            dsn = get_setting("DATABASE_URL")
            if not dsn:
                raise ValueError("Falta DATABASE_URL (conexión a Supabase) en secrets o en el .env.")
        self._dsn = dsn
        self._conexion = conexion

    def como_usuario(self, usuario_id: int) -> "RepositorioPostgres":
        """El mismo repositorio, pero cada transacción entra como econo_app en nombre de ese usuario."""
        if not isinstance(usuario_id, int) or isinstance(usuario_id, bool) or usuario_id <= 0:
            raise ValueError("Usuario inválido.")
        vista = copy.copy(self)
        vista._usuario_id = usuario_id
        return vista

    @contextmanager
    def _tx(self, sistema: bool = False) -> Iterator[Any]:
        """Una transacción: si algo falla, no se guarda nada.
        sistema=True: tablas sin datos de usuario (precios, llamadas_ia, cadena, contadores): siempre como
        postgres, también en la vista como_usuario (econo_app no tiene permisos sobre ellas)."""
        usuario = None if sistema else self._usuario_id
        import psycopg
        from psycopg.rows import dict_row
        if self._conexion is not None:
            with self._conexion.transaction():
                with self._conexion.cursor(row_factory=dict_row) as cur:
                    self._entrar_como_usuario(cur, usuario)
                    yield cur
                    # Adentro de una transacción ajena (tests) el SET LOCAL duraría hasta el final de
                    # esa transacción: se vuelve a postgres a mano. Si hubo un error, el rollback lo deshace solo.
                    self._salir_del_usuario(cur, usuario)
            return
        if self._pool is not None:
            with self._pool.connection() as conn:       # transacción propia: commit al salir, rollback si falla
                with conn.cursor(row_factory=dict_row) as cur:
                    self._entrar_como_usuario(cur, usuario)
                    yield cur
            return
        with psycopg.connect(self._dsn, connect_timeout=20) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                self._entrar_como_usuario(cur, usuario)
                yield cur

    @staticmethod
    def _entrar_como_usuario(cur, usuario: Optional[int]) -> None:
        if usuario is None:
            return
        cur.execute("set local role econo_app")
        cur.execute("select set_config('app.usuario_id', %s, true)", (str(usuario),))

    @staticmethod
    def _salir_del_usuario(cur, usuario: Optional[int]) -> None:
        if usuario is None:
            return
        cur.execute("reset role")
        cur.execute("select set_config('app.usuario_id', '', true)")

    def esta_viva(self) -> bool:
        with self._tx() as cur:
            cur.execute("select 1 as ok")
            return cur.fetchone()["ok"] == 1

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

    ESTADOS_CLIENTE = ("activo", "pausado", "pendiente")

    def listar_clientes(self) -> List[Dict[str, Any]]:
        with self._tx() as cur:
            cur.execute("select u.id, u.nombre, u.email, u.estado, u.fecha_alta, count(m.id) as movimientos, "
                        "max(m.cargado_en) as ultimo_movimiento from usuarios u "
                        "left join movimientos m on m.usuario_id = u.id group by u.id order by u.id")
            return [dict(f) for f in cur.fetchall()]

    def actualizar_cliente(self, cliente_id: int, nombre: str, estado: str) -> None:
        nombre = (nombre or "").strip()
        if not nombre or estado not in self.ESTADOS_CLIENTE:
            raise ValueError("Nombre vacío o estado inválido.")
        with self._tx() as cur:
            cur.execute("update usuarios set nombre = %s, estado = %s where id = %s", (nombre, estado, cliente_id))
            if cur.rowcount != 1:
                raise ValueError(f"No existe el cliente {cliente_id}.")

    # ---------- API: quién es el usuario (conexión de sistema) ----------
    def usuario_de_firebase(self, uid: str, email: str) -> Cliente:
        """
        Usuario de la base para un token de Firebase ya verificado (email verificado).
        1. Por firebase_uid.  2. Si nadie lo tiene: por email, con firebase_uid vacío, y se lo vincula una vez.
        Un email que ya tiene otro uid (cuenta de Firebase recreada) no entra: lo resuelve el admin.
        """
        uid, email = (uid or "").strip(), (email or "").strip().lower()
        if not uid or not email:
            raise UsuarioNoHabilitado("token sin usuario o sin email")
        with self._tx() as cur:
            cur.execute("select id, email, nombre, estado, sheet_id, firebase_uid from usuarios "
                        "where firebase_uid = %s", (uid,))
            r = cur.fetchone()
            if r is None:
                cur.execute("select id, email, nombre, estado, sheet_id, firebase_uid from usuarios "
                            "where email = %s for update", (email,))
                r = cur.fetchone()
                if r is None:
                    raise UsuarioNoHabilitado("no está dado de alta")
                if r["firebase_uid"] is not None:
                    raise UsuarioNoHabilitado("el email ya está vinculado a otra cuenta de Firebase")
                cur.execute("update usuarios set firebase_uid = %s where id = %s", (uid, r["id"]))
        if r["estado"] != "activo":
            raise UsuarioNoHabilitado(f"cuenta {r['estado']}")
        return self._a_cliente(r)

    # ---------- API: datos del usuario (solo con como_usuario) ----------
    CAMPOS_API = ("id, cargado_en, fecha_movimiento, descripcion, categoria, monto, tipo_activo, simbolo, cantidad, "
                  "cotizacion, texto_original, origen, precio_fuente, precio_cotizado_en, editado_en")
    TIPOS_API = {"gasto": "monto < 0 and tipo_activo is null",
                 "ingreso": "monto > 0 and tipo_activo is null",
                 "inversion": "tipo_activo is not null"}

    def _solo_usuario(self) -> int:
        if self._usuario_id is None:
            raise RuntimeError("Esto es solo para la API: usá como_usuario(id).")
        return self._usuario_id

    def yo(self) -> Optional[Dict[str, Any]]:
        self._solo_usuario()
        with self._tx() as cur:
            cur.execute("select id, nombre, email, estado, fecha_alta from usuarios")   # RLS: solo el propio
            return cur.fetchone()

    def movimientos_api(self, desde: Optional[date] = None, hasta: Optional[date] = None,
                        categoria: Optional[str] = None, tipo: Optional[str] = None, limite: int = 50,
                        despues_de: Optional[tuple] = None) -> List[Dict[str, Any]]:
        """Lo último primero (fecha y después id). despues_de=(fecha, id) del último de la página anterior."""
        self._solo_usuario()
        condiciones, parametros = [], []
        if desde:
            condiciones.append("fecha_movimiento >= %s"); parametros.append(desde)
        if hasta:
            condiciones.append("fecha_movimiento <= %s"); parametros.append(hasta)
        if categoria:
            condiciones.append("categoria = %s"); parametros.append(categoria)
        if tipo:
            if tipo not in self.TIPOS_API:
                raise ValueError(f"tipo inválido: {tipo}")
            condiciones.append(self.TIPOS_API[tipo])
        if despues_de:
            condiciones.append("(fecha_movimiento, id) < (%s, %s)"); parametros += list(despues_de)
        donde = (" where " + " and ".join(condiciones)) if condiciones else ""
        with self._tx() as cur:   # RLS: solo los del usuario; no hace falta filtrar por usuario_id
            cur.execute(f"select {self.CAMPOS_API} from movimientos{donde} "
                        "order by fecha_movimiento desc, id desc limit %s", parametros + [limite])
            return [dict(r) for r in cur.fetchall()]

    def movimiento_api(self, movimiento_id: int) -> Optional[Dict[str, Any]]:
        self._solo_usuario()
        with self._tx() as cur:
            cur.execute(f"select {self.CAMPOS_API} from movimientos where id = %s", (movimiento_id,))
            r = cur.fetchone()
            return dict(r) if r else None

    def meta_api(self) -> Optional[Dict[str, Any]]:
        self._solo_usuario()
        with self._tx() as cur:
            cur.execute("select nombre, monto_objetivo, fecha_objetivo, creada_en from metas where activa")
            r = cur.fetchone()
            return dict(r) if r else None

    def estado_envio(self, clave_envio: str) -> Optional[Dict[str, Any]]:
        """Qué pasó con un envío (por su clave): None si nunca llegó."""
        self._solo_usuario()
        with self._tx() as cur:
            cur.execute("select id, estado, movimientos, ultimo_error from cargas_pendientes where clave_envio = %s",
                        (clave_envio,))
            r = cur.fetchone()
            return dict(r) if r else None

    def guardar_carga(self, cliente: Cliente, filas: List[List[Any]], meta: Optional[Meta], clave_envio: str,
                      texto: str, cargado_en: datetime, origen: str = "api") -> List[int]:
        """Movimientos y meta de una carga ya procesada, en una sola transacción, con su clave de envío
        anotada como 'procesada': si llega dos veces, la segunda no guarda nada (CargaRepetida)."""
        import psycopg
        if meta:
            self._validar_meta(meta)
        usuario_id = self._id(cliente)
        try:
            with self._tx() as cur:
                cur.execute("insert into cargas_pendientes (usuario_id, clave_envio, origen, texto, cargado_en, estado, "
                            "procesada_en, movimientos, avisada) values (%s, %s, %s, %s, %s, 'procesada', now(), %s, true) "
                            "on conflict (clave_envio) do nothing returning id",
                            (usuario_id, clave_envio, origen, texto, cargado_en, len(filas)))
                if cur.fetchone() is None:
                    raise CargaRepetida()
                ids = self._insertar_movimientos(cur, usuario_id, filas, origen)
                if meta:
                    self._insertar_meta(cur, usuario_id, meta)
                return ids
        except psycopg.errors.UniqueViolation:     # otro pedido con la misma clave ganó de mano
            raise CargaRepetida() from None

    def editar_movimiento(self, movimiento_id: int, operar) -> Optional[Dict[str, Any]]:
        """operar(actual) -> (cambios {columna: valor}, bloqueo o None). bloqueo = {concepto, categoria, tipo,
        descripcion}: la palabra del texto original queda bloqueada en el diccionario del usuario
        (corrigió lo que había respondido la IA). Todo en una transacción. None: el movimiento no es suyo o no existe."""
        usuario_id = self._solo_usuario()
        with self._tx() as cur:
            cur.execute(f"select {self.CAMPOS_API} from movimientos where id = %s for update", (movimiento_id,))
            actual = cur.fetchone()
            if actual is None:
                return None
            cambios, bloqueo = operar(dict(actual))
            if cambios:
                columnas = list(cambios)
                cur.execute("update movimientos set " + ", ".join(f"{c} = %s" for c in columnas) +
                            ", editado_en = now() where id = %s", [cambios[c] for c in columnas] + [movimiento_id])
            if bloqueo:
                cur.execute("insert into jerga (usuario_id, concepto, categoria, tipo, descripcion, estado, observaciones, "
                            "conflicto) values (%s, %(concepto)s, %(categoria)s, %(tipo)s, %(descripcion)s, 'bloqueada', 0, "
                            "'corregido por el usuario') on conflict (usuario_id, concepto) do update set "
                            "estado = 'bloqueada', conflicto = 'corregido por el usuario', actualizada_en = now()"
                            .replace("%s", "%(usuario_id)s", 1), {**bloqueo, "usuario_id": usuario_id})
            cur.execute(f"select {self.CAMPOS_API} from movimientos where id = %s", (movimiento_id,))
            return dict(cur.fetchone())

    def borrar_movimiento(self, movimiento_id: int) -> bool:
        self._solo_usuario()
        with self._tx() as cur:
            cur.execute("delete from movimientos where id = %s", (movimiento_id,))   # RLS: solo los propios
            return cur.rowcount == 1

    def guardar_meta_api(self, meta: Meta) -> Dict[str, Any]:
        usuario_id = self._solo_usuario()
        self._validar_meta(meta)
        with self._tx() as cur:
            self._insertar_meta(cur, usuario_id, meta)
            cur.execute("select nombre, monto_objetivo, fecha_objetivo, creada_en from metas where activa")
            return dict(cur.fetchone())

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
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            self._insertar_movimientos(cur, usuario_id, filas, origen)

    @staticmethod
    def _insertar_movimientos(cur, usuario_id: int, filas: List[List[Any]], origen: str) -> List[int]:
        if not filas:
            return []
        if origen not in ORIGENES:
            raise ValueError(f"origen '{origen}' no válido. Opciones: {', '.join(ORIGENES)}.")
        parametros = [{**fila_a_parametros(f), "usuario_id": usuario_id, "origen": origen} for f in filas]
        if any(p["monto"] is None or abs(p["monto"]) < 0.01 for p in parametros):
            # Última barrera, venga de donde venga: un movimiento sin monto no se guarda
            raise ValueError("Hay un movimiento sin monto (o con monto 0): no se guarda nada.")
        cur.executemany(
            "insert into movimientos (usuario_id, cargado_en, fecha_movimiento, descripcion, categoria, "
            "monto, tipo_activo, simbolo, cantidad, cotizacion, texto_original, origen, precio_fuente, "
            "precio_cotizado_en) values (%(usuario_id)s, "
            "%(cargado_en)s, %(fecha_movimiento)s, %(descripcion)s, %(categoria)s, %(monto)s, "
            "%(tipo_activo)s, %(simbolo)s, %(cantidad)s, %(cotizacion)s, %(texto_original)s, %(origen)s, "
            "%(precio_fuente)s, %(precio_cotizado_en)s) returning id",
            parametros, returning=True,
        )
        ids = []
        while True:
            fila = cur.fetchone()
            if fila:
                ids.append(fila["id"])
            if not cur.nextset():
                break
        return ids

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
        self._validar_meta(meta)   # antes de conectarse
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            self._insertar_meta(cur, usuario_id, meta)

    @staticmethod
    def _validar_meta(meta: Meta) -> None:
        if not meta.monto or meta.monto <= 0:  # meta_desde_lista ya las filtra; esto es por si acaso
            raise ValueError(f"La meta '{meta.nombre}' no tiene un monto válido ({meta.monto}).")

    @classmethod
    def _insertar_meta(cls, cur, usuario_id: int, meta: Meta) -> None:
        cls._validar_meta(meta)
        fecha = _fecha(meta.fecha) if meta.fecha else None
        # La anterior queda como historial; una sola activa por usuario
        cur.execute("update metas set activa = false where usuario_id = %s and activa", (usuario_id,))
        cur.execute("insert into metas (usuario_id, nombre, monto_objetivo, fecha_objetivo) "
                    "values (%s, %s, %s, %s)", (usuario_id, meta.nombre, meta.monto, fecha))

    # ---------- Cargas pendientes (IA que se repara sola, parte 4) ----------
    TRABADA_MIN = 15   # una 'procesando' más vieja que esto se considera abandonada y se puede volver a tomar
    ABIERTAS = ("pendiente", "procesando", "fallida")   # las que cuentan para el límite por usuario
    _CAMPOS_PENDIENTE = ("c.id, c.usuario_id, c.texto, c.cargado_en, c.estado, c.origen, c.intentos, c.tomada_en, "
                         "c.movimientos, c.noches, c.ultimo_error")

    @staticmethod
    def _a_pendiente(r: Dict[str, Any], cliente: Optional[Cliente] = None) -> CargaPendiente:
        return CargaPendiente(id=r["id"], usuario_id=r["usuario_id"], texto=r["texto"], cargado_en=r["cargado_en"],
                              estado=r["estado"], origen=r["origen"], intentos=r["intentos"],
                              tomada_en=r["tomada_en"], movimientos=r["movimientos"], cliente=cliente,
                              noches=r["noches"], motivo=r["ultimo_error"])

    def crear_pendiente(self, cliente: Cliente, texto: str, cargado_en: datetime, clave_envio: str,
                        origen: str = "app", primer_intento_en_min: int = 0,
                        max_abiertas: Optional[int] = None) -> int:
        if origen not in ("app", "api", "bot"):
            raise ValueError(f"origen '{origen}' no válido para una carga pendiente.")
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            # Misma clave: es el mismo envío (doble clic, reintento), no una carga nueva (ni cuenta para el límite)
            cur.execute("select id, usuario_id from cargas_pendientes where clave_envio = %s", (clave_envio,))
            r = cur.fetchone()
            if r:
                if r["usuario_id"] != usuario_id:
                    raise ValueError("Esa clave de envío ya se usó para otro usuario.")
                return r["id"]
            if max_abiertas is not None:
                cur.execute("select count(*) as n from cargas_pendientes where usuario_id = %s and estado = any(%s)",
                            (usuario_id, list(self.ABIERTAS)))
                if cur.fetchone()["n"] >= max_abiertas:
                    raise LimitePendientes(f"Ya hay {max_abiertas} cargas sin procesar.")
            cur.execute("insert into cargas_pendientes (usuario_id, clave_envio, origen, texto, cargado_en, "
                        "proximo_intento) values (%s, %s, %s, %s, %s, now() + make_interval(mins => %s)) "
                        "on conflict (clave_envio) do nothing returning id",
                        (usuario_id, clave_envio, origen, texto, cargado_en, primer_intento_en_min))
            r = cur.fetchone()
            if r:
                return r["id"]
            cur.execute("select id from cargas_pendientes where clave_envio = %s and usuario_id = %s",
                        (clave_envio, usuario_id))
            r = cur.fetchone()
        if not r:
            raise ValueError("Esa clave de envío ya se usó para otro usuario.")
        return r["id"]

    def pendientes_del_usuario(self, cliente: Cliente) -> List[CargaPendiente]:
        usuario_id = self._id(cliente)
        with self._tx() as cur:
            cur.execute(f"select {self._CAMPOS_PENDIENTE} from cargas_pendientes c where c.usuario_id = %s and "
                        "(c.estado in ('pendiente', 'procesando', 'fallida') or (c.estado = 'procesada' and not c.avisada)) "
                        "order by c.cargado_en, c.id", (usuario_id,))
            return [self._a_pendiente(r) for r in cur.fetchall()]

    def marcar_avisadas(self, cliente: Cliente, ids: List[int]) -> None:
        if not ids:
            return
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set avisada = true "
                        "where usuario_id = %s and id = any(%s) and estado = 'procesada'",
                        (self._id(cliente), list(ids)))

    def descartar_pendiente(self, cliente: Cliente, pendiente_id: int) -> bool:
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set estado = 'descartada' "
                        "where id = %s and usuario_id = %s and estado in ('pendiente', 'fallida')",
                        (pendiente_id, self._id(cliente)))
            return cur.rowcount == 1

    def reintentar_fallida(self, cliente: Cliente, pendiente_id: int) -> bool:
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set estado = 'pendiente', intentos = 0, noches = 0, "
                        "ultimo_error = null, tomada_en = null, proximo_intento = now() "
                        "where id = %s and usuario_id = %s and estado = 'fallida'",
                        (pendiente_id, self._id(cliente)))
            return cur.rowcount == 1

    def tomar_pendientes(self, limite: int, usuario_id: Optional[int] = None, modo: str = "bot",
                         excluir: Any = (), ids: Optional[List[int]] = None,
                         max_intentos_app: int = 3) -> List[CargaPendiente]:
        """Solo de usuarios activos. `for update skip locked`: si otro proceso está tomando una, la saltea
        en vez de esperar; el update con estado en el where hace que nunca la tomen dos."""
        if modo not in ("app", "bot"):
            raise ValueError(f"modo '{modo}' no válido.")
        filtros = []
        if usuario_id is not None:
            filtros.append("c.usuario_id = %(usuario)s")
        if ids is not None:
            filtros.append("c.id = any(%(ids)s)")
        if excluir:
            filtros.append("not (c.id = any(%(excluir)s))")
        if modo == "app":   # la app respeta los turnos (5 min, 30 min, 2 h) y no pasa de max_intentos_app
            turno = "c.proximo_intento <= now() and c.intentos - c.noches < %(max_app)s"
        else:               # el bot prueba todas una vez por noche
            turno = "true"
        with self._tx() as cur:
            cur.execute(
                "with elegidas as ("
                " select c.id from cargas_pendientes c join usuarios u on u.id = c.usuario_id"
                " where u.estado = 'activo' " + "".join(f" and {f}" for f in filtros) +
                f" and ((c.estado = 'pendiente' and {turno})"
                "  or (c.estado = 'procesando' and c.tomada_en < now() - make_interval(mins => %(trabada)s)))"
                " order by c.cargado_en, c.id limit %(limite)s for update of c skip locked) "
                "update cargas_pendientes c set estado = 'procesando', tomada_en = clock_timestamp() "
                "from elegidas e, usuarios u where c.id = e.id and u.id = c.usuario_id "
                f"returning {self._CAMPOS_PENDIENTE}, u.email, u.nombre, u.estado as estado_usuario, u.sheet_id",
                {"usuario": usuario_id, "ids": list(ids or []), "excluir": list(excluir or []),
                 "max_app": max_intentos_app, "trabada": self.TRABADA_MIN, "limite": limite})
            filas = cur.fetchall()
        filas.sort(key=lambda r: (r["cargado_en"], r["id"]))
        return [self._a_pendiente(r, Cliente(email=r["email"], nombre=r["nombre"], estado=r["estado_usuario"],
                                             sheet_id=r["sheet_id"], id=r["usuario_id"])) for r in filas]

    def completar_pendiente(self, pendiente: CargaPendiente, filas: List[List[Any]], meta: Optional[Meta]) -> None:
        if meta:
            self._validar_meta(meta)
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set estado = 'procesada', procesada_en = now(), movimientos = %s, "
                        "ultimo_error = null where id = %s and estado = 'procesando' and tomada_en = %s",
                        (len(filas), pendiente.id, pendiente.tomada_en))
            if cur.rowcount != 1:
                raise PendienteYaTomada(f"La carga pendiente #{pendiente.id} ya no es de este proceso.")
            self._insertar_movimientos(cur, pendiente.usuario_id, filas, pendiente.origen)
            if meta:
                self._insertar_meta(cur, pendiente.usuario_id, meta)

    def devolver_pendiente(self, pendiente: CargaPendiente, motivo: str, reintentar_en_min: int = 0,
                           noche: bool = False, noches_para_fallida: int = 3) -> str:
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set "
                        "estado = case when %(noche)s and noches + 1 >= %(max)s then 'fallida' else 'pendiente' end, "
                        "noches = noches + case when %(noche)s then 1 else 0 end, "
                        "tomada_en = null, intentos = intentos + 1, ultimo_error = %(motivo)s, "
                        "proximo_intento = now() + make_interval(mins => %(espera)s) "
                        "where id = %(id)s and estado = 'procesando' and tomada_en = %(tomada)s returning estado",
                        {"noche": noche, "max": noches_para_fallida, "motivo": (motivo or "")[:300],
                         "espera": reintentar_en_min, "id": pendiente.id, "tomada": pendiente.tomada_en})
            r = cur.fetchone()
        if not r:
            raise PendienteYaTomada(f"La carga pendiente #{pendiente.id} ya no es de este proceso.")
        return r["estado"]

    def marcar_fallida(self, pendiente: CargaPendiente, motivo: str) -> None:
        with self._tx() as cur:
            cur.execute("update cargas_pendientes set estado = 'fallida', tomada_en = null, intentos = intentos + 1, "
                        "ultimo_error = %s where id = %s and estado = 'procesando' and tomada_en = %s",
                        ((motivo or "")[:300], pendiente.id, pendiente.tomada_en))
            if cur.rowcount != 1:
                raise PendienteYaTomada(f"La carga pendiente #{pendiente.id} ya no es de este proceso.")

    def contar_pendientes(self) -> Dict[str, int]:
        with self._tx() as cur:
            cur.execute("select estado, count(*) as n from cargas_pendientes group by estado")
            conteo = {r["estado"]: r["n"] for r in cur.fetchall()}
            cur.execute("select count(*) as n from cargas_pendientes "
                        "where estado = 'procesada' and procesada_en > now() - interval '7 days'")
            conteo["procesadas_7d"] = cur.fetchone()["n"]
        return conteo

    def limpiar_pendientes(self, dias: int = 30) -> int:
        with self._tx() as cur:
            cur.execute("delete from cargas_pendientes where estado in ('procesada', 'descartada') "
                        "and actualizada_en < now() - make_interval(days => %s)", (dias,))
            return cur.rowcount

    # ---------- Medición de la IA (Paso 4b) ----------
    CAMPOS_LLAMADA = ("proveedor", "modelo", "modo", "tarea", "intento", "duracion_ms", "ok", "json_valido", "error",
                      "conexion_ms", "respuesta_ms")

    def registrar_llamada_ia(self, datos: Dict[str, Any]) -> None:
        valores = {c: datos.get(c) for c in self.CAMPOS_LLAMADA}
        valores["intento"] = valores["intento"] or 1
        with self._tx(sistema=True) as cur:
            cur.execute(
                "insert into llamadas_ia (proveedor, modelo, modo, tarea, intento, duracion_ms, ok, json_valido, error, "
                "conexion_ms, respuesta_ms) "
                "values (%(proveedor)s, %(modelo)s, %(modo)s, %(tarea)s, %(intento)s, %(duracion_ms)s, %(ok)s, "
                "%(json_valido)s, %(error)s, %(conexion_ms)s, %(respuesta_ms)s)", valores)

    # ---------- Cadena de modelos de IA (IA que se repara sola, partes 2 y 3) ----------
    CAMPOS_MODELO = ("modo", "modelo", "estado", "posicion", "reemplaza", "origen", "fallas_seguidas",
                     "ultimo_chequeo", "ultimo_resultado", "fijo_hasta")
    CAMPOS_CAMBIO = ("id", "creado_en", "corrida", "modo", "modelo", "accion", "reemplaza", "motivo", "lista_antes",
                     "lista_despues", "autor", "cadena_antes", "cadena_despues", "revertido_en", "revertido_por")

    def cadena_modelos_ia(self, modo: str) -> List[str]:
        with self._tx(sistema=True) as cur:
            cur.execute("select modelo from modelos_ia where modo = %s and estado in ('activo', 'fallando') "
                        "order by estado <> 'activo', posicion", (modo,))
            return [r["modelo"] for r in cur.fetchall()]

    def _leer_modelos(self, cur) -> List[FilaModelo]:
        cur.execute(f"select {', '.join(self.CAMPOS_MODELO)} from modelos_ia order by modo, posicion, modelo")
        return [FilaModelo(**r) for r in cur.fetchall()]

    def modelos_ia(self) -> List[FilaModelo]:
        with self._tx(sistema=True) as cur:
            return self._leer_modelos(cur)

    @staticmethod
    def _bloquear_modelos(cur) -> None:
        # El chequeo y el panel no se pisan: el segundo espera a que termine el primero
        cur.execute("lock table modelos_ia in share row exclusive mode")

    def _escribir_modelos(self, cur, filas: List[FilaModelo]) -> None:
        campos = self.CAMPOS_MODELO
        actualizar = ", ".join(f"{c} = excluded.{c}" for c in campos if c not in ("modo", "modelo"))
        # El índice único de lugares se controla fila por fila: si un modelo pasa del lugar 3 al 1
        # mientras otro ocupa el 3, chocarían en el medio. Por eso primero se corren a un lugar
        # provisorio (+100000) los activos que se van a escribir, y después se escriben los definitivos.
        for modo in sorted({f.modo for f in filas}):
            cur.execute("update modelos_ia set posicion = posicion + %s where modo = %s and estado = 'activo' "
                        "and modelo = any(%s)", (LUGAR_PROVISORIO, modo, [f.modelo for f in filas if f.modo == modo]))
        for f in filas:
            cur.execute(f"insert into modelos_ia ({', '.join(campos)}) "
                        f"values ({', '.join(f'%({c})s' for c in campos)}) "
                        f"on conflict (modo, modelo) do update set {actualizar}",
                        {c: getattr(f, c) for c in campos})

    @staticmethod
    def _insertar_cambio(cur, corrida: Optional[str], c: CambioModelo) -> int:
        from psycopg.types.json import Jsonb
        cur.execute("insert into cambios_modelos_ia (corrida, modo, modelo, accion, reemplaza, motivo, lista_antes, "
                    "lista_despues, autor, cadena_antes, cadena_despues) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
                    (corrida, c.modo, c.modelo, c.accion, c.reemplaza, c.motivo[:200], c.lista_antes, c.lista_despues,
                     c.autor, None if c.cadena_antes is None else Jsonb(c.cadena_antes),
                     None if c.cadena_despues is None else Jsonb(c.cadena_despues)))
        return cur.fetchone()["id"]

    def guardar_chequeo_ia(self, corrida: Optional[str], filas: List[FilaModelo], chequeos: List[Dict[str, Any]],
                           cambios: List[CambioModelo], dias_chequeos: int = 90, recalcular=None) -> None:
        with self._tx() as cur:
            if recalcular is not None:
                self._bloquear_modelos(cur)
                filas, cambios = recalcular(self._leer_modelos(cur))
            self._escribir_modelos(cur, filas)
            for ch in chequeos:
                cur.execute("insert into chequeos_ia (corrida, modo, modelo, aprobado, aciertos, total, mediana_ms, "
                            "causa, reintentado) values (%(corrida)s, %(modo)s, %(modelo)s, %(aprobado)s, "
                            "%(aciertos)s, %(total)s, %(mediana_ms)s, %(causa)s, %(reintentado)s)",
                            {**ch, "corrida": corrida})
            for c in cambios:
                self._insertar_cambio(cur, corrida, c)
            cur.execute("delete from chequeos_ia where creado_en < now() - make_interval(days => %s)",
                        (dias_chequeos,))

    def cambiar_cadena_ia(self, operar, revertir_desde=None) -> int:
        with self._tx() as cur:
            self._bloquear_modelos(cur)
            filas, cambio = operar(self._leer_modelos(cur))
            self._escribir_modelos(cur, filas)
            nuevo = self._insertar_cambio(cur, None, cambio)
            if revertir_desde is not None:
                modo, desde = revertir_desde
                cur.execute("update cambios_modelos_ia set revertido_en = now(), revertido_por = %s "
                            "where modo = %s and id >= %s and id <> %s and revertido_en is null",
                            (nuevo, modo, desde, nuevo))
            return nuevo

    def historial_cambios_ia(self, limite: int = 50) -> List[CambioModelo]:
        with self._tx() as cur:
            cur.execute(f"select {', '.join(self.CAMPOS_CAMBIO)} from cambios_modelos_ia order by id desc limit %s",
                        (limite,))
            return [CambioModelo(**r) for r in cur.fetchall()]

    def ultimos_chequeos_ia(self, dias: int = 7) -> List[Dict[str, Any]]:
        with self._tx() as cur:
            cur.execute("select creado_en, corrida, modo, modelo, aprobado, aciertos, total, mediana_ms, causa, "
                        "reintentado from chequeos_ia where creado_en > now() - make_interval(days => %s) "
                        "order by creado_en desc, id desc", (dias,))
            return cur.fetchall()

    # ---------- Diccionario de jerga (Paso 6) ----------
    CAMPOS_JERGA = ("categoria", "tipo", "descripcion", "estado", "observaciones", "ultima_carga", "conflicto")
    CONTADORES_JERGA = ("movimientos", "resueltos_sin_ia", "llamadas_evitadas", "sombra_aciertos", "sombra_fallos")

    def buscar_jerga(self, usuario_id: int, conceptos: List[str], hoy: Any = None) -> Dict[str, Dict[str, Any]]:
        if not conceptos:
            return {}
        with self._tx() as cur:
            cur.execute("select id, usuario_id, concepto, categoria, tipo, descripcion, estado, ultima_carga, "
                        "ultimo_uso from jerga "
                        "where concepto = any(%s) and (usuario_id = %s or usuario_id is null)",
                        (list(conceptos), usuario_id))
            filas = cur.fetchall()
        from src.logic.jerga import elegir_entradas
        return elegir_entradas(filas, conceptos, hoy)

    def aprender_jerga(self, usuario_id: int, observaciones: List[Any], carga: str) -> None:
        from src.logic.jerga import siguiente_estado
        with self._tx() as cur:
            for obs in observaciones:
                cur.execute("select id, ultimo_uso, " + ", ".join(self.CAMPOS_JERGA) + " from jerga "
                            "where usuario_id = %s and concepto = %s for update", (usuario_id, obs.concepto))
                actual = cur.fetchone()
                nuevo = siguiente_estado(actual, obs, carga)
                if nuevo is None:
                    continue
                if actual is None:
                    cur.execute("insert into jerga (usuario_id, concepto, " + ", ".join(self.CAMPOS_JERGA) + ") "
                                "values (%s, %s, " + ", ".join(["%s"] * len(self.CAMPOS_JERGA)) + ") "
                                "on conflict (usuario_id, concepto) do nothing",
                                (usuario_id, obs.concepto, *[nuevo[c] for c in self.CAMPOS_JERGA]))
                else:
                    cur.execute("update jerga set " + ", ".join(f"{c} = %s" for c in self.CAMPOS_JERGA) +
                                ", actualizada_en = now() where id = %s",
                                (*[nuevo[c] for c in self.CAMPOS_JERGA], actual["id"]))

    def usar_jerga(self, ids: List[int]) -> None:
        if ids:
            with self._tx(sistema=True) as cur:
                cur.executemany("update jerga set usos = usos + 1, ultimo_uso = now() where id = %s",
                                [(i,) for i in ids])

    def contar_jerga(self, fecha: Any, modo: str, contadores: Dict[str, int]) -> None:
        cols = self.CONTADORES_JERGA
        with self._tx(sistema=True) as cur:
            cur.execute("insert into jerga_diaria (fecha, modo, " + ", ".join(cols) + ") values (%s, %s, " +
                        ", ".join(["%s"] * len(cols)) + ") on conflict (fecha, modo) do update set " +
                        ", ".join(f"{c} = jerga_diaria.{c} + excluded.{c}" for c in cols),
                        (fecha, modo, *[int(contadores.get(c, 0)) for c in cols]))

    def listar_jerga(self) -> List[Dict[str, Any]]:
        with self._tx() as cur:
            # Sin nombres ni emails: solo si es personal o compartida y cuántos usuarios tienen el concepto
            cur.execute("select j.id, j.usuario_id, j.concepto, j.categoria, j.tipo, j.descripcion, j.estado, "
                        "j.observaciones, j.conflicto, j.usos, j.ultimo_uso, j.ultima_carga, "
                        "count(*) filter (where j.usuario_id is not null) over (partition by j.concepto) as usuarios "
                        "from jerga j "
                        "order by case j.estado when 'en_conflicto' then 0 when 'por_monto' then 1 "
                        "when 'activa' then 2 when 'candidata' then 3 else 4 end, j.usos desc, j.concepto")
            return [dict(f) for f in cur.fetchall()]

    def resumen_jerga(self) -> Dict[str, Dict[str, int]]:
        cols = self.CONTADORES_JERGA
        sumas = ", ".join([f"coalesce(sum({c}) filter (where fecha >= current_date - 6), 0) as {c}_7d, "
                           f"coalesce(sum({c}), 0) as {c}_total" for c in cols])
        with self._tx() as cur:
            cur.execute(f"select modo, {sumas} from jerga_diaria group by modo")
            return {f["modo"]: {k: int(v) for k, v in f.items() if k != "modo"} for f in cur.fetchall()}

    _CANDIDATAS_COMPARTIR = (
        "select j.concepto, j.categoria, j.tipo, min(j.descripcion) as descripcion, "
        "count(distinct j.usuario_id) as usuarios from jerga j "
        "where j.usuario_id is not null and j.estado = 'activa' "
        "and not exists (select 1 from jerga c where c.usuario_id is null and c.concepto = j.concepto) "
        "group by j.concepto, j.categoria, j.tipo having count(distinct j.usuario_id) >= %s")

    def jerga_para_compartir(self) -> List[Dict[str, Any]]:
        from src.logic.jerga import USUARIOS_PARA_COMPARTIR
        with self._tx() as cur:
            cur.execute(self._CANDIDATAS_COMPARTIR + " order by usuarios desc, j.concepto", (USUARIOS_PARA_COMPARTIR,))
            return [dict(f) for f in cur.fetchall()]

    def compartir_jerga(self, concepto: str, categoria: str, tipo: str) -> bool:
        """Crea la compartida solo si sigue cumpliendo el mínimo de usuarios (se vuelve a comprobar acá)."""
        from src.logic.jerga import USUARIOS_PARA_COMPARTIR
        with self._tx() as cur:
            cur.execute("select * from (" + self._CANDIDATAS_COMPARTIR + ") c "
                        "where concepto = %s and categoria = %s and tipo = %s",
                        (USUARIOS_PARA_COMPARTIR, concepto, categoria, tipo))
            c = cur.fetchone()
            if not c:
                return False
            cur.execute("insert into jerga (usuario_id, concepto, categoria, tipo, descripcion, estado, observaciones) "
                        "values (null, %s, %s, %s, %s, 'activa', %s) on conflict (usuario_id, concepto) do nothing",
                        (concepto, categoria, tipo, c["descripcion"], c["usuarios"]))
            return cur.rowcount == 1

    def borrar_jerga(self, entrada_id: int) -> None:
        with self._tx() as cur:
            cur.execute("delete from jerga where id = %s", (entrada_id,))

    def bloquear_jerga(self, entrada_id: int) -> None:
        with self._tx() as cur:
            cur.execute("update jerga set estado = 'bloqueada', actualizada_en = now() where id = %s", (entrada_id,))

    def resolver_jerga(self, entrada_id: int, categoria: str, tipo: str) -> None:
        """El admin decide un conflicto: la entrada queda activa con esa categoría y tipo, desde hoy (para el vencimiento)."""
        from src.logic.jerga import COINCIDENCIAS_PARA_ACTIVAR
        with self._tx() as cur:
            cur.execute("update jerga set categoria = %s, tipo = %s, estado = 'activa', conflicto = null, "
                        "observaciones = greatest(observaciones, %s), actualizada_en = now(), "
                        "ultima_carga = to_char(now() at time zone 'America/Argentina/Buenos_Aires', "
                        "'YYYY-MM-DD\"T\"HH24:MI:SS') where id = %s",
                        (categoria, tipo, COINCIDENCIAS_PARA_ACTIVAR, entrada_id))

    # ---------- Precios (Paso 7) ----------
    def guardar_precios(self, cotizaciones: List[Any]) -> None:
        if not cotizaciones:
            return
        with self._tx(sistema=True) as cur:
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
        with self._tx(sistema=True) as cur:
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
