"""
API de EconoTotal (FastAPI): carga, movimientos (ver, editar, borrar), metas y patrimonio.

    uvicorn src.api.main:app --reload        # http://localhost:8000/docs

Cada pedido (salvo /salud) trae `Authorization: Bearer <ID token de Firebase>`:
  1. El token se verifica (src/api/auth.py) y da uid + email verificado.
  2. La conexión de sistema busca al usuario por uid (o lo vincula por email la primera vez).
  3. Los datos se leen con `repo.como_usuario(id)`: rol econo_app con seguridad por fila, así la
     base misma impide ver filas de otro usuario aunque el código tuviera un error.

Los logs no muestran tokens, textos de carga ni montos.
"""
import logging
import threading
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, List, Literal, Optional
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from src.api.auth import TokenInvalido, VerificadorFirebase
from src.data.base import Cliente, UsuarioNoHabilitado

log = logging.getLogger("econo.api")
VERSION = "0.2.0"


def sin_logs_duplicados() -> None:
    """Importar Streamlit (lo usa secrets_helper) le agrega su propio handler a los loggers de uvicorn,
    y cada pedido salía dos veces en la terminal. Además lo vuelve a poner cuando lee su configuración
    (la primera vez que se usa st.secrets llama otra vez a init_uvicorn_logs). En el proceso de la API
    (no sirve páginas de Streamlit) se apaga esa función, se saca el handler, se sacan esos loggers de
    la lista de Streamlit y los que quedan sin handler vuelven a pasarle todo a "uvicorn"."""
    import streamlit.logger as registro_streamlit  # dispara init_uvicorn_logs
    registro_streamlit.init_uvicorn_logs = lambda: None
    for nombre in ("uvicorn", "uvicorn.access", "uvicorn.error", "uvicorn.asgi"):
        registro = logging.getLogger(nombre)
        extra = getattr(registro, "streamlit_console_handler", None)
        if extra is not None:
            registro.removeHandler(extra)
            del registro.streamlit_console_handler
        registro_streamlit._loggers.pop(nombre, None)
        if nombre != "uvicorn" and not registro.handlers:
            registro.propagate = True


# ---------- Respuestas ----------
class Salud(BaseModel):
    estado: Literal["ok", "sin_base"]
    version: str


class Yo(BaseModel):
    id: int
    nombre: str
    email: str
    estado: str
    fecha_alta: Optional[datetime] = None


class Movimiento(BaseModel):
    id: int
    cargado_en: datetime
    fecha_movimiento: date
    descripcion: str
    categoria: str
    monto: float                       # pesos; negativo = gasto o compra
    tipo_activo: Optional[str] = None
    simbolo: Optional[str] = None
    cantidad: Optional[float] = None   # unidades; negativa = venta
    cotizacion: Optional[float] = None  # pesos por unidad
    texto_original: Optional[str] = None
    origen: str
    precio_fuente: Optional[str] = None       # el monto lo calculó la app con este precio
    precio_cotizado_en: Optional[datetime] = None
    editado_en: Optional[datetime] = None


class PaginaMovimientos(BaseModel):
    movimientos: List[Movimiento]
    siguiente: Optional[str] = None    # pasalo como `despues_de` para la página siguiente


class MetaActual(BaseModel):
    nombre: str
    monto_objetivo: float
    fecha_objetivo: Optional[date] = None
    creada_en: Optional[datetime] = None


class MetaNueva(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    monto_objetivo: float = Field(gt=0, le=1e12)
    fecha_objetivo: Optional[date] = None


class CargaNueva(BaseModel):
    texto: str = Field(min_length=1, max_length=5000)
    clave_envio: UUID      # una por envío: si el pedido llega dos veces, se guarda una sola


class MovimientoCargado(BaseModel):
    id: Optional[int] = None
    descripcion: str
    categoria: str
    monto: float
    tipo_activo: Optional[str] = None
    simbolo: Optional[str] = None
    cantidad: Optional[float] = None
    precio_fuente: Optional[str] = None   # el monto lo calculó la app con este precio


class ResultadoCarga(BaseModel):
    estado: Literal["guardada", "pendiente", "repetida", "descartada"]
    mensaje: str
    movimientos: List[MovimientoCargado] = []
    confirmacion: List[str] = []          # una línea por movimiento, lista para mostrar
    meta: Optional[MetaNueva] = None
    metas_sin_monto: List[str] = []
    pendiente_id: Optional[int] = None


class CargaPendiente(BaseModel):
    id: int
    estado: str
    texto: str
    cargado_en: datetime
    intentos: int
    motivo: Optional[str] = None
    movimientos: Optional[int] = None


class Edicion(BaseModel):
    """Solo los campos que cambian. monto con signo, como se guarda (negativo = gasto o compra)."""
    descripcion: Optional[str] = None
    categoria: Optional[str] = None
    monto: Optional[float] = None
    fecha_movimiento: Optional[date] = None
    cantidad: Optional[float] = None
    simbolo: Optional[str] = None


class Tenencia(BaseModel):
    nombre: str
    tipo_activo: str
    simbolo: Optional[str] = None
    cantidad: float
    costo: float
    valor: float
    precio: Optional[float] = None
    fuente: str = ""
    nota: str = ""
    al_costo: bool
    rendimiento: Optional[float] = None
    rendimiento_pct: Optional[float] = None


class Patrimonio(BaseModel):
    tenencias: List[Tenencia]
    costo_total: float
    valor_total: float


def _numeros(fila: dict) -> dict:
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in fila.items()}


def _cursor(texto: Optional[str]):
    """"AAAA-MM-DD.id" -> (fecha, id)."""
    if not texto:
        return None
    try:
        fecha, ident = texto.split(".")
        return date.fromisoformat(fecha), int(ident)
    except ValueError:
        raise HTTPException(422, "despues_de inválido")


# ---------- App ----------
def crear_app(repo=None, verificador: Optional[VerificadorFirebase] = None,
              servicio_precios: Optional[Callable[[], Any]] = None,
              servicio_dolar: Optional[Callable[[], Any]] = None,
              procesador: Optional[Callable[[], Any]] = None) -> FastAPI:
    """
    repo:             RepositorioPostgres (por defecto, con un pool sobre DATABASE_URL)
    verificador:      VerificadorFirebase (por defecto, con FIREBASE_PROJECT_ID)
    servicio_precios / servicio_dolar / procesador: funciones que devuelven el servicio (tests: falsos, sin red)
    """
    sin_logs_duplicados()
    app = FastAPI(title="EconoTotal API", version=VERSION,
                  description="Finanzas personales para Argentina. Autenticación: ID token de Firebase.")
    estado = {"repo": repo, "verificador": verificador, "precios": None, "dolar": None, "procesador": None}
    # El procesador guarda datos de cada carga mientras la procesa: una carga a la vez
    turno_carga = threading.Lock()

    def obtener_repo():
        if estado["repo"] is None:
            from psycopg_pool import ConnectionPool

            from src.data.postgres import RepositorioPostgres
            from src.services.secrets_helper import get_setting
            dsn = get_setting("DATABASE_URL")
            if not dsn:
                raise RuntimeError("Falta DATABASE_URL")
            # Pocas conexiones: el Session pooler de Supabase Free tiene un límite bajo
            pool = ConnectionPool(dsn, min_size=1, max_size=4, kwargs={"connect_timeout": 20},
                                  check=ConnectionPool.check_connection, open=True)
            estado["repo"] = RepositorioPostgres(pool=pool)
        return estado["repo"]

    def obtener_verificador() -> VerificadorFirebase:
        if estado["verificador"] is None:
            from src.services.secrets_helper import get_setting
            estado["verificador"] = VerificadorFirebase(get_setting("FIREBASE_PROJECT_ID"))
        return estado["verificador"]

    def precios():
        if estado["precios"] is None:
            if servicio_precios is not None:
                estado["precios"] = servicio_precios()
            else:
                from src.services.precios import ServicioPrecios
                from src.services.secrets_helper import get_setting
                estado["precios"] = ServicioPrecios(almacen=obtener_repo(),
                                                    coingecko_clave=get_setting("COINGECKO_API_KEY"))
        return estado["precios"]

    def dolar():
        if estado["dolar"] is None:
            if servicio_dolar is not None:
                estado["dolar"] = servicio_dolar()
            else:
                from src.services.dolar_api import DolarMarketService
                estado["dolar"] = DolarMarketService()
        return estado["dolar"]

    def obtener_procesador():
        """El mismo procesador que la caja de carga de la app: modo rápido, cadena de la app, cada llamada
        medida en llamadas_ia y compra sin monto con el precio del momento."""
        if estado["procesador"] is None:
            if procesador is not None:
                estado["procesador"] = procesador()
            else:
                from src.logic import precio_momento
                from src.logic.modelos_ia import usar_cadena_de
                from src.logic.processor import TransactionProcessor
                from src.settings import Settings
                sistema = obtener_repo()
                usar_cadena_de(sistema)
                proc = TransactionProcessor(Settings(), rapido=True, medidor=sistema.registrar_llamada_ia)
                proc.precio_al_momento = precio_momento.crear(precios())
                estado["procesador"] = proc
        return estado["procesador"]

    def categorias():
        from src.logic.edicion import categorias_validas
        return categorias_validas(getattr(obtener_procesador(), "config", None))

    bearer = HTTPBearer(auto_error=False)

    def usuario_actual(credenciales: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> Cliente:
        no_autorizado = {"WWW-Authenticate": "Bearer"}
        if credenciales is None or credenciales.scheme.lower() != "bearer":
            raise HTTPException(401, "Falta el token (Authorization: Bearer ...)", headers=no_autorizado)
        try:
            identidad = obtener_verificador().verificar(credenciales.credentials)
        except TokenInvalido as e:
            raise HTTPException(401, f"Token inválido: {e.motivo}", headers=no_autorizado)
        try:
            return obtener_repo().usuario_de_firebase(identidad.uid, identidad.email)
        except UsuarioNoHabilitado as e:
            log.info("API: usuario no habilitado (%s)", e.motivo)
            raise HTTPException(403, f"Esta cuenta no puede usar EconoTotal: {e.motivo}")

    def datos(cliente: Cliente = Depends(usuario_actual)):
        """Repositorio limitado a ese usuario por la seguridad por fila."""
        return obtener_repo().como_usuario(cliente.id)

    @app.exception_handler(Exception)
    async def error_inesperado(_request: Request, e: Exception):
        log.error("API: error inesperado (%s)", type(e).__name__)   # sin el mensaje: podría traer datos
        return JSONResponse(status_code=500, content={"detail": "Error interno"})

    @app.get("/salud", response_model=Salud, tags=["general"])
    def salud():
        try:
            viva = obtener_repo().esta_viva()
        except Exception as e:
            log.warning("API: la base no responde (%s)", type(e).__name__)
            viva = False
        return Salud(estado="ok" if viva else "sin_base", version=VERSION)

    @app.get("/yo", response_model=Yo, tags=["usuario"])
    def yo(repo_usuario=Depends(datos)):
        fila = repo_usuario.yo()
        if fila is None:
            raise HTTPException(404, "Usuario no encontrado")
        return Yo(**fila)

    @app.get("/movimientos", response_model=PaginaMovimientos, tags=["movimientos"])
    def movimientos(repo_usuario=Depends(datos), desde: Optional[date] = None, hasta: Optional[date] = None,
                    categoria: Optional[str] = Query(None, max_length=60),
                    tipo: Optional[Literal["gasto", "ingreso", "inversion"]] = None,
                    limite: int = Query(50, ge=1, le=200), despues_de: Optional[str] = None):
        filas = repo_usuario.movimientos_api(desde=desde, hasta=hasta, categoria=categoria, tipo=tipo,
                                             limite=limite + 1, despues_de=_cursor(despues_de))
        hay_mas = len(filas) > limite
        filas = filas[:limite]
        siguiente = f"{filas[-1]['fecha_movimiento'].isoformat()}.{filas[-1]['id']}" if hay_mas else None
        return PaginaMovimientos(movimientos=[Movimiento(**_numeros(f)) for f in filas], siguiente=siguiente)

    @app.get("/movimientos/{movimiento_id}", response_model=Movimiento, tags=["movimientos"])
    def movimiento(movimiento_id: int, repo_usuario=Depends(datos)):
        fila = repo_usuario.movimiento_api(movimiento_id)
        if fila is None:   # también si es de otro usuario: la base no lo deja ver
            raise HTTPException(404, "Movimiento no encontrado")
        return Movimiento(**_numeros(fila))

    @app.get("/metas/actual", response_model=Optional[MetaActual], tags=["metas"])
    def meta_actual(repo_usuario=Depends(datos)):
        fila = repo_usuario.meta_api()
        return MetaActual(**_numeros(fila)) if fila else None

    # ---------- Carga ----------
    def _cargados(res) -> List[MovimientoCargado]:
        from src.data.base import COLUMNAS_FILA, numero_de_celda
        salida = []
        for i, fila in enumerate(res.filas):
            m = dict(zip(COLUMNAS_FILA, list(fila) + [""] * len(COLUMNAS_FILA)))
            cantidad = numero_de_celda(m["Cantidad_Activo"]) if str(m["Cantidad_Activo"]).strip() else None
            salida.append(MovimientoCargado(
                id=res.ids[i] if i < len(res.ids) else None, descripcion=str(m["Descripción"]),
                categoria=str(m["Categoría"]), monto=float(numero_de_celda(m["Monto"]) or 0),
                tipo_activo=str(m["Tipo_Activo"]) or None, simbolo=str(m["Simbolo"]) or None, cantidad=cantidad,
                precio_fuente=str(m["Precio_Fuente"]) or None))
        return salida

    def _envio_previo(previo: dict, response: Response) -> ResultadoCarga:
        if previo["estado"] == "procesada":
            response.status_code = 200
            return ResultadoCarga(estado="repetida", mensaje=f"Esta carga ya estaba guardada "
                                  f"({previo['movimientos'] or 0} movimientos): no se guardó de nuevo.")
        if previo["estado"] == "descartada":
            response.status_code = 200
            return ResultadoCarga(estado="descartada", mensaje="Esta carga se descartó.")
        if previo["estado"] == "fallida":
            raise HTTPException(422, f"Esta carga no se pudo procesar: {previo['ultimo_error'] or 'revisala'}.")
        response.status_code = 202
        return ResultadoCarga(estado="pendiente", pendiente_id=previo["id"],
                              mensaje="La carga está pendiente: se procesa sola cuando vuelva la IA.")

    @app.post("/cargas", response_model=ResultadoCarga, status_code=201, tags=["cargas"])
    def cargar(pedido: CargaNueva, response: Response, cliente: Cliente = Depends(usuario_actual)):
        """Texto libre, como en la caja de la app ("súper 15 lucas", "compré 0.01 BTC").
        201 guardada · 202 pendiente (la IA no respondió) · 200 repetida · 422 falta algo en el texto."""
        from src.data.base import CargaRepetida, LimitePendientes
        from src.logic.carga import cargar_texto, linea_movimiento
        from src.logic.processor import ContenidoInvalido, ServicioNoDisponible
        from src.services.secrets_helper import get_setting
        repo_usuario = obtener_repo().como_usuario(cliente.id)
        clave = str(pedido.clave_envio)
        previo = repo_usuario.estado_envio(clave)
        if previo:
            return _envio_previo(previo, response)
        try:
            with turno_carga:
                res = cargar_texto(repo_usuario, cliente, pedido.texto, obtener_procesador(), clave_envio=clave,
                                   origen="api", registrar_envio=True,
                                   modo_diccionario=get_setting("DICCIONARIO_MODO") or None)
        except CargaRepetida:
            return _envio_previo(repo_usuario.estado_envio(clave) or {"estado": "procesada", "movimientos": None},
                                 response)
        except ContenidoInvalido as e:
            raise HTTPException(422, str(e))
        except LimitePendientes as e:
            raise HTTPException(429, str(e))
        except ServicioNoDisponible:
            raise HTTPException(503, "La IA no está disponible y la carga no se pudo guardar para más tarde.")
        except ValueError as e:
            raise HTTPException(422, str(e))
        if res.pendiente_id is not None:
            response.status_code = 202
            return ResultadoCarga(estado="pendiente", pendiente_id=res.pendiente_id,
                                  mensaje="La IA no respondió: la carga quedó guardada y se procesa sola, "
                                          "con la fecha y la cotización de ahora.")
        meta = MetaNueva(nombre=res.meta.nombre, monto_objetivo=res.meta.monto,
                         fecha_objetivo=date.fromisoformat(res.meta.fecha) if res.meta.fecha else None) if res.meta else None
        return ResultadoCarga(estado="guardada", mensaje="Guardado.", movimientos=_cargados(res),
                              confirmacion=[linea_movimiento(f) for f in res.filas], meta=meta,
                              metas_sin_monto=res.metas_sin_monto)

    @app.get("/cargas/pendientes", response_model=List[CargaPendiente], tags=["cargas"])
    def pendientes(cliente: Cliente = Depends(usuario_actual)):
        """Las que esperan a la IA, las que no se pudieron procesar y las procesadas sin avisar."""
        lista = obtener_repo().como_usuario(cliente.id).pendientes_del_usuario(cliente)
        return [CargaPendiente(id=p.id, estado=p.estado, texto=p.texto, cargado_en=p.cargado_en,
                               intentos=p.intentos, motivo=p.motivo, movimientos=p.movimientos) for p in lista]

    @app.post("/cargas/{pendiente_id}/reintentar", status_code=204, tags=["cargas"])
    def reintentar(pendiente_id: int, cliente: Cliente = Depends(usuario_actual)):
        """Una carga que no se pudo procesar vuelve a la fila (la procesa la app o el bot)."""
        if not obtener_repo().como_usuario(cliente.id).reintentar_fallida(cliente, pendiente_id):
            raise HTTPException(404, "No hay una carga fallida con ese id")
        return Response(status_code=204)

    @app.delete("/cargas/{pendiente_id}", status_code=204, tags=["cargas"])
    def descartar(pendiente_id: int, cliente: Cliente = Depends(usuario_actual)):
        if not obtener_repo().como_usuario(cliente.id).descartar_pendiente(cliente, pendiente_id):
            raise HTTPException(404, "No hay una carga pendiente o fallida con ese id")
        return Response(status_code=204)

    # ---------- Editar y borrar ----------
    @app.patch("/movimientos/{movimiento_id}", response_model=Movimiento, tags=["movimientos"])
    def editar(movimiento_id: int, edicion: Edicion, repo_usuario=Depends(datos)):
        """Solo los campos que cambian. Si cambia la categoría o el tipo, la palabra del texto original
        queda bloqueada en tu diccionario (la IA se había equivocado)."""
        from src.logic.edicion import EdicionInvalida, editar_con
        pedido = edicion.model_dump(exclude_unset=True)
        if not pedido:
            raise HTTPException(422, "No hay nada para cambiar")
        try:
            fila = editar_con(repo_usuario, movimiento_id, pedido, categorias())
        except EdicionInvalida as e:
            raise HTTPException(422, str(e))
        if fila is None:
            raise HTTPException(404, "Movimiento no encontrado")
        return Movimiento(**_numeros(fila))

    @app.delete("/movimientos/{movimiento_id}", status_code=204, tags=["movimientos"])
    def borrar(movimiento_id: int, repo_usuario=Depends(datos)):
        if not repo_usuario.borrar_movimiento(movimiento_id):
            raise HTTPException(404, "Movimiento no encontrado")
        return Response(status_code=204)

    @app.put("/metas/actual", response_model=MetaActual, tags=["metas"])
    def cambiar_meta(meta: MetaNueva, repo_usuario=Depends(datos)):
        """La meta nueva queda activa; la anterior, en el historial."""
        from src.data.base import Meta
        fila = repo_usuario.guardar_meta_api(Meta(nombre=meta.nombre.strip(), monto=meta.monto_objetivo,
                                                  fecha=meta.fecha_objetivo.isoformat() if meta.fecha_objetivo else ""))
        return MetaActual(**_numeros(fila))

    @app.get("/patrimonio", response_model=Patrimonio, tags=["patrimonio"])
    def patrimonio_actual(cliente: Cliente = Depends(usuario_actual)):
        from src.logic import patrimonio
        movimientos_hoja = obtener_repo().como_usuario(cliente.id).leer_movimientos(cliente)
        tenencias = patrimonio.calcular_tenencias(movimientos_hoja)
        claves = patrimonio.claves_de_precio(tenencias)
        cotizaciones = precios().precios(claves) if claves else None
        valuaciones = patrimonio.valuar(tenencias, dolar(), cotizaciones)
        salida = [Tenencia(nombre=v.tenencia.nombre, tipo_activo=v.tenencia.tipo_activo,
                           simbolo=v.tenencia.simbolo or None, cantidad=v.tenencia.cantidad, costo=v.tenencia.costo,
                           valor=v.valor, precio=v.precio, fuente=v.fuente, nota=v.nota, al_costo=v.al_costo,
                           rendimiento=v.rendimiento, rendimiento_pct=v.rendimiento_pct) for v in valuaciones]
        return Patrimonio(tenencias=salida, costo_total=sum(t.costo for t in salida),
                          valor_total=sum(t.valor for t in salida))

    return app


def __getattr__(nombre: str):
    """`uvicorn src.api.main:app`: la app real se arma recién cuando se la pide (los tests no la arman)."""
    if nombre == "app":
        globals()["app"] = crear_app()
        return globals()["app"]
    raise AttributeError(nombre)
