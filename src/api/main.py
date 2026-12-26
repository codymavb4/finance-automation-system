"""
API de EconoTotal (FastAPI), primera parte: lectura.

    uvicorn src.api.main:app --reload        # http://localhost:8000/docs

Cada pedido (salvo /salud) trae `Authorization: Bearer <ID token de Firebase>`:
  1. El token se verifica (src/api/auth.py) y da uid + email verificado.
  2. La conexión de sistema busca al usuario por uid (o lo vincula por email la primera vez).
  3. Los datos se leen con `repo.como_usuario(id)`: rol econo_app con seguridad por fila, así la
     base misma impide ver filas de otro usuario aunque el código tuviera un error.

Los logs no muestran tokens, textos de carga ni montos.
"""
import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, List, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from src.api.auth import TokenInvalido, VerificadorFirebase
from src.data.base import Cliente, UsuarioNoHabilitado

log = logging.getLogger("econo.api")
VERSION = "0.1.0"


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
              servicio_dolar: Optional[Callable[[], Any]] = None) -> FastAPI:
    """
    repo:             RepositorioPostgres (por defecto, con un pool sobre DATABASE_URL)
    verificador:      VerificadorFirebase (por defecto, con FIREBASE_PROJECT_ID)
    servicio_precios / servicio_dolar: funciones que devuelven el servicio (tests: falsos, sin red)
    """
    app = FastAPI(title="EconoTotal API", version=VERSION,
                  description="Finanzas personales para Argentina. Autenticación: ID token de Firebase.")
    estado = {"repo": repo, "verificador": verificador, "precios": None, "dolar": None}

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
