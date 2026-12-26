"""
Interfaz única de acceso a datos de EconoTotal (Fase 3, Paso 2).

La app, el bot y el panel de admin piden y guardan datos SOLO a través de
`RepositorioDatos`, sin saber dónde viven. Hay dos versiones:

  - RepositorioSheets   (src/data/sheets.py):   Google Sheets, como hasta ahora
  - RepositorioPostgres (src/data/postgres.py): Supabase

Se elige con DATA_BACKEND = sheets | postgres (ver src/data/__init__.py).

El borrador (lo que escribe el usuario en su hoja) NO es parte de esta interfaz:
es la entrada de datos y sigue en Google Sheets en las dos versiones hasta que
exista la carga en el momento (Paso 5).
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

# Columnas de un movimiento, en el orden en que las arma processor._build_row
# y en el que están en la pestaña Base_Datos_Historica.
#   - Cantidad_Activo: unidades del activo; negativa = venta (Paso 2c)
#   - Cotizacion_Compra: precio por unidad en pesos de esa operación (compra o venta)
#   - Simbolo: AAPL, KO, BTC... solo para CEDEAR y Crypto (Paso 2c, columna J de la hoja)
COLUMNAS_MOVIMIENTO = [
    "Fecha_Registro", "Fecha_Movimiento", "Descripción", "Categoría", "Monto",
    "Mes_Año", "Tipo_Activo", "Cantidad_Activo", "Cotizacion_Compra", "Simbolo",
]
# Columnas que el processor agrega al final y que solo guarda la base de datos
# (la hoja se queda con las 10 de arriba).
COLUMNAS_EXTRA = ["Cargado_En", "Texto_Original", "Precio_Fuente", "Precio_Cotizado_En"]  # precio: compra sin monto
COLUMNAS_FILA = COLUMNAS_MOVIMIENTO + COLUMNAS_EXTRA


@dataclass(frozen=True)
class Cliente:
    """Un cliente de EconoTotal. `sheet_id` es su hoja de Google; `id`, su fila en Postgres."""
    email: str
    nombre: str = ""
    estado: str = "activo"
    sheet_id: Optional[str] = None
    id: Optional[int] = None

    @property
    def etiqueta(self) -> str:
        """Nombre para mostrar en logs, sin exponer IDs completos."""
        return self.nombre or self.email or (self.sheet_id or "")[:10] or "?"

    @property
    def clave(self) -> str:
        """Identificador estable para cachés."""
        return f"{self.id or ''}|{self.email}|{self.sheet_id or ''}"


@dataclass(frozen=True)
class Meta:
    nombre: str
    monto: float
    fecha: str = ""  # "AAAA-MM-DD" o vacío


def numero_de_celda(valor: Any) -> Optional[float]:
    """Número de una celda ("-15000", "1.234,5", 1500.0). None si está vacía."""
    if valor is None or str(valor).strip() == "":
        return None
    if isinstance(valor, (int, float, Decimal)):
        return float(valor)
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in texto and "." in texto:      # 1.234,56 (formato argentino)
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:                     # 1234,56
        texto = texto.replace(",", ".")
    return float(texto)


def parsear_monto(texto: Any) -> float:
    """Monto de una meta tal como lo guardaba la hoja ("$5,000" -> 5000.0)."""
    return float(str(texto).strip().replace("$", "").replace(",", ""))


def meta_desde_lista(valores: List[Any]) -> Optional[Meta]:
    """Meta a partir de [nombre, monto, fecha?] (lo que devuelve el processor)."""
    valores = [str(v).strip() for v in valores if v is not None and str(v).strip()]
    if len(valores) < 2:
        return None
    try:
        monto = parsear_monto(valores[1])
    except ValueError:
        return None
    if monto <= 0:
        return None
    return Meta(nombre=valores[0], monto=monto, fecha=valores[2] if len(valores) > 2 else "")


def meta_como_filas(meta: Optional[Meta]) -> List[List[str]]:
    """Formato que espera FinancialAnalytics (el mismo que tenía App_Config)."""
    if meta is None:
        return []
    monto = int(meta.monto) if float(meta.monto).is_integer() else meta.monto
    filas = [[meta.nombre], [str(monto)]]
    if meta.fecha:
        filas.append([meta.fecha])
    return filas


@dataclass(frozen=True)
class CargaPendiente:
    """Una carga que no se pudo procesar en el momento (tabla cargas_pendientes).
    `tomada_en` es la marca de quien la está procesando: sin ella no se puede completar ni devolver."""
    id: int
    usuario_id: int
    texto: str
    cargado_en: datetime            # hora original: da la fecha y la cotización del movimiento
    estado: str = "pendiente"       # pendiente | procesando | procesada | fallida | descartada
    origen: str = "app"
    intentos: int = 0
    tomada_en: Optional[datetime] = None
    movimientos: Optional[int] = None
    cliente: Optional[Cliente] = None   # lo completa tomar_pendientes (el bot no tiene la sesión del usuario)
    noches: int = 0                     # noches que la intentó el bot (intentos - noches = desde la app)
    motivo: Optional[str] = None        # ultimo_error: por qué no se pudo (vocabulario fijo, sin texto)


class PendienteYaTomada(Exception):
    """Otro proceso la tomó o la terminó mientras tanto: no se guarda nada."""


class LimitePendientes(Exception):
    """El usuario ya tiene el máximo de cargas abiertas (pendientes, en proceso o fallidas)."""


@dataclass
class FilaModelo:
    """Un modelo de IA en la cadena de un modo (tabla modelos_ia). Ver src/logic/cadena_ia.py."""
    modo: str                          # "bot" o "app"
    modelo: str                        # "proveedor/modelo"
    estado: str = "activo"             # activo, fallando, candidato, fuera
    posicion: Optional[int] = None     # su lugar en la cadena (activo o fallando)
    reemplaza: Optional[str] = None    # si es suplente: el modelo cuyo lugar ocupa
    origen: str = "manual"             # semilla, manual, candidato
    fallas_seguidas: int = 0
    ultimo_chequeo: Optional[datetime] = None
    ultimo_resultado: Optional[str] = None
    fijo_hasta: Optional[datetime] = None  # fijado a mano (panel): una falla no lo mueve, dos seguidas sí


@dataclass
class CambioModelo:
    """Un cambio de la cadena (tabla cambios_modelos_ia), para el panel y para volver atrás."""
    modo: str
    modelo: str
    accion: str                        # semilla, al_final, vuelve, entra, sale, manual, volver_atras
    motivo: str
    lista_antes: str
    lista_despues: str
    reemplaza: Optional[str] = None
    autor: str = "chequeo"                       # chequeo o panel
    cadena_antes: Optional[List[Dict[str, Any]]] = None    # la cadena completa (para volver atrás)
    cadena_despues: Optional[List[Dict[str, Any]]] = None
    # Solo al leer el historial
    id: Optional[int] = None
    creado_en: Optional[datetime] = None
    corrida: Optional[str] = None
    revertido_en: Optional[datetime] = None
    revertido_por: Optional[int] = None


class UsuarioNoHabilitado(Exception):
    """El token es válido pero esa cuenta no puede usar la API (no está dada de alta, pausada o con otro uid)."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class CargaRepetida(Exception):
    """Esa clave de envío ya se guardó (doble clic, reintento de la red): no se guarda dos veces."""


class CadenaCambio(Exception):
    """La cadena cambió mientras se miraba (otro cambio o el chequeo): no se guarda nada."""


class RepositorioDatos(ABC):
    """Lo que la app necesita de la capa de datos. Cada versión lo implementa igual."""

    # Cargas pendientes (IA que se repara sola, parte 4): solo con la base de datos
    soporta_pendientes = False

    # ---------- Clientes ----------
    @abstractmethod
    def clientes_activos(self) -> List[Cliente]:
        """Clientes que el bot tiene que procesar."""

    @abstractmethod
    def buscar_cliente_activo(self, email: str) -> Optional[Cliente]:
        """Cliente activo con ese email (sin importar mayúsculas), o None."""

    @abstractmethod
    def agregar_cliente(self, email: str, nombre: str, sheet_id: Optional[str] = None,
                        estado: str = "activo") -> None:
        """Da de alta a un cliente. Error si el email ya existe."""

    # Panel de Admin, pestaña Clientes. No son abstractos: con Sheets se administra en la hoja.
    def listar_clientes(self) -> List[Dict[str, Any]]:
        """Todos los clientes (cualquier estado) con su cantidad de movimientos y la fecha del último."""
        return []

    def actualizar_cliente(self, cliente_id: int, nombre: str, estado: str) -> None:
        raise NotImplementedError("Solo con DATA_BACKEND=postgres.")

    # ---------- Movimientos ----------
    @abstractmethod
    def leer_movimientos(self, cliente: Cliente) -> List[Dict[str, Any]]:
        """Movimientos como dicts con las claves de COLUMNAS_MOVIMIENTO."""

    @abstractmethod
    def guardar_movimientos(self, cliente: Cliente, filas: List[List[Any]], origen: str = "bot") -> None:
        """Agrega movimientos (cada fila en el orden de COLUMNAS_FILA; las columnas extra son opcionales).
        origen: quién los cargó ("bot" = borrador nocturno, "app" = carga en la app web)."""

    # ---------- Metas ----------
    @abstractmethod
    def leer_meta(self, cliente: Cliente) -> Optional[Meta]:
        """Meta vigente del cliente, o None."""

    @abstractmethod
    def guardar_meta(self, cliente: Cliente, meta: Meta) -> None:
        """Reemplaza la meta vigente."""

    # ---------- Medición de la IA (Paso 4b) ----------
    # No son abstractos: con Sheets no se mide nada.
    def registrar_llamada_ia(self, datos: Dict[str, Any]) -> None:
        """Guarda un intento de llamada a un modelo (ver tabla llamadas_ia)."""

    def resumen_llamadas_ia(self) -> List[Dict[str, Any]]:
        """Por modelo: llamadas, errores, JSON inválido y tiempo mediano, últimas 24 h y 7 días anteriores."""
        return []

    # ---------- Precios (Paso 7): último precio conocido por símbolo, compartido ----------
    def guardar_precios(self, cotizaciones: List[Any]) -> None:
        """Guarda el último precio de cada (clase, símbolo). Sin base de precios (Sheets): no hace nada."""

    def ultimos_precios(self, claves: List[Any], desde: Any) -> List[Dict[str, Any]]:
        """Últimos precios guardados de esas (clase, símbolo), cotizados desde `desde`."""
        return []

    # ---------- Diccionario de jerga (Paso 6). Sin base (Sheets): vacío y no guarda ----------
    def buscar_jerga(self, usuario_id: int, conceptos: List[str], hoy: Any = None) -> Dict[str, Dict[str, Any]]:
        """{concepto: entrada usable}: la personal activa (no vencida a `hoy`); si no, la compartida activa."""
        return {}

    def aprender_jerga(self, usuario_id: int, observaciones: List[Any], carga: str) -> None:
        """Aplica lo que respondió la IA a las entradas personales (src/logic/jerga.siguiente_estado)."""

    def usar_jerga(self, ids: List[int]) -> None:
        """Suma un uso a cada entrada (una vez por aparición)."""

    def contar_jerga(self, fecha: Any, modo: str, contadores: Dict[str, int]) -> None:
        """Suma los contadores del día (tabla jerga_diaria)."""

    def listar_jerga(self) -> List[Dict[str, Any]]:
        return []

    def resumen_jerga(self) -> Dict[str, Dict[str, int]]:
        """{modo: {contador_7d, contador_total...}}."""
        return {}

    def jerga_para_compartir(self) -> List[Dict[str, Any]]:
        """Conceptos con la misma entrada activa en 3 usuarios o más, todavía sin compartida."""
        return []

    def compartir_jerga(self, concepto: str, categoria: str, tipo: str) -> bool:
        return False

    def borrar_jerga(self, entrada_id: int) -> None:
        pass

    def bloquear_jerga(self, entrada_id: int) -> None:
        pass

    def resolver_jerga(self, entrada_id: int, categoria: str, tipo: str) -> None:
        pass

    # ---------- Cargas pendientes (IA que se repara sola, parte 4). Sin base (Sheets): no hay ----------
    def crear_pendiente(self, cliente: Cliente, texto: str, cargado_en: datetime, clave_envio: str,
                        origen: str = "app", primer_intento_en_min: int = 0,
                        max_abiertas: Optional[int] = None) -> int:
        """Guarda el texto para procesarlo después. La misma clave_envio (doble clic, reintento) devuelve
        la misma pendiente en vez de crear otra. LimitePendientes si ya tiene max_abiertas abiertas."""
        raise NotImplementedError("Las cargas pendientes necesitan DATA_BACKEND=postgres.")

    def pendientes_del_usuario(self, cliente: Cliente) -> List[CargaPendiente]:
        """Las pendientes, en proceso y fallidas del usuario, más las procesadas que todavía no se le avisaron."""
        return []

    def marcar_avisadas(self, cliente: Cliente, ids: List[int]) -> None:
        pass

    def descartar_pendiente(self, cliente: Cliente, pendiente_id: int) -> bool:
        """True si estaba pendiente o fallida y se descartó (una en proceso no se puede descartar)."""
        return False

    def reintentar_fallida(self, cliente: Cliente, pendiente_id: int) -> bool:
        """Una fallida vuelve a 'pendiente' con las cuentas en cero. True si era fallida y del usuario."""
        return False

    def tomar_pendientes(self, limite: int, usuario_id: Optional[int] = None, modo: str = "bot",
                         excluir: Any = (), ids: Optional[List[int]] = None,
                         max_intentos_app: int = 3) -> List[CargaPendiente]:
        """Marca como 'procesando' las más viejas y las devuelve (también las trabadas).
        modo 'app': solo las de su turno (proximo_intento) y con menos de max_intentos_app intentos de la app.
        modo 'bot': todas las pendientes, sin mirar el turno, salvo las de `excluir` (ya probadas esta noche).
        Dos procesos a la vez nunca toman la misma."""
        return []

    def contar_pendientes(self) -> Dict[str, int]:
        """{estado: cantidad} de todos los usuarios, más 'procesadas_7d' (panel de admin, sin textos)."""
        return {}

    def limpiar_pendientes(self, dias: int = 30) -> int:
        """Borra las procesadas y descartadas sin cambios hace más de `dias`. Devuelve cuántas borró."""
        return 0

    # ---------- Cadena de modelos de IA (IA que se repara sola, parte 2): solo con la base ----------
    soporta_modelos_ia = False

    def cadena_modelos_ia(self, modo: str) -> List[str]:
        """La cadena en orden: activos por lugar, después los que están fallando. [] si no hay."""
        return []

    def modelos_ia(self) -> List[FilaModelo]:
        """Todas las filas de modelos_ia (los dos modos, también candidatos y fuera)."""
        return []

    def guardar_chequeo_ia(self, corrida: Optional[str], filas: List[FilaModelo], chequeos: List[Dict[str, Any]],
                           cambios: List[CambioModelo], dias_chequeos: int = 90, recalcular=None) -> None:
        """En UNA transacción: la cadena nueva, el resultado de cada modelo y los cambios.
        recalcular(filas_frescas) -> (filas, cambios): se vuelve a calcular sobre la cadena leída con la
        tabla bloqueada (si alguien la cambió desde el panel mientras corría el chequeo, no se pisa)."""
        raise NotImplementedError("La cadena de modelos necesita DATA_BACKEND=postgres.")

    def cambiar_cadena_ia(self, operar, revertir_desde=None) -> int:
        """Cambio desde el panel, en UNA transacción con la tabla bloqueada: operar(filas) -> (filas, cambio).
        revertir_desde=(modo, id): ese cambio y los posteriores de ese modo quedan revertidos por el nuevo.
        Devuelve el id del cambio."""
        raise NotImplementedError("La cadena de modelos necesita DATA_BACKEND=postgres.")

    def historial_cambios_ia(self, limite: int = 50) -> List[CambioModelo]:
        return []

    def ultimos_chequeos_ia(self, dias: int = 7) -> List[Dict[str, Any]]:
        return []

    def completar_pendiente(self, pendiente: CargaPendiente, filas: List[List[Any]], meta: Optional[Meta]) -> None:
        """En UNA transacción: guarda movimientos y meta y la marca procesada. PendienteYaTomada si ya no es suya."""
        raise NotImplementedError("Las cargas pendientes necesitan DATA_BACKEND=postgres.")

    def devolver_pendiente(self, pendiente: CargaPendiente, motivo: str, reintentar_en_min: int = 0,
                           noche: bool = False, noches_para_fallida: int = 3) -> str:
        """No se pudo procesar: vuelve a 'pendiente' con un intento más y el motivo (nunca el texto).
        noche=True (el bot): suma una noche; a las noches_para_fallida pasa a 'fallida'. Devuelve el estado."""
        raise NotImplementedError("Las cargas pendientes necesitan DATA_BACKEND=postgres.")

    def marcar_fallida(self, pendiente: CargaPendiente, motivo: str) -> None:
        """Reintentar no la arregla (falta el monto, no hay movimientos): pasa a 'fallida' enseguida."""
        raise NotImplementedError("Las cargas pendientes necesitan DATA_BACKEND=postgres.")
