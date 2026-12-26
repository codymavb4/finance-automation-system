"""
Editar un movimiento a mano (API y Historial de la app). Lógica pura: la usa
RepositorioPostgres.editar_movimiento dentro de su transacción.

Reglas:
  - Se puede cambiar descripción, categoría, monto y fecha. En los activos, también la cantidad y,
    en CEDEARs y cripto, el símbolo. Los activos siempre van a "Ahorro e Inversion".
  - El monto va con signo, como se guarda: negativo = gasto o compra. En un activo el signo no
    cambia: una compra no pasa a venta editándola (se borra y se carga de nuevo).
  - Si cambia el monto o la cantidad de un activo, la cotización (precio por unidad) se recalcula.
    Si cambia el monto, deja de ser "calculado con el precio del momento".
  - El tipo y la categoría tienen que coincidir: un ingreso va en una categoría de ingresos
    ("Ingresos") y un gasto en una de gastos. Se revisa cuando cambia alguno de los dos.
  - Si cambia la categoría o el tipo (gasto o ingreso), la palabra del texto original queda bloqueada
    en el diccionario de ese usuario: la IA se había equivocado y el diccionario no aprende de eso.
"""
import math
import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, Optional, Tuple

from src.logic.processor import CATEGORIA_INVERSION, activo_por_simbolo

CAMPOS = ("descripcion", "categoria", "monto", "fecha_movimiento", "cantidad", "simbolo")
SIMBOLO = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
MONTO_MAXIMO = 1e12
FECHA_MINIMA = date(2000, 1, 1)
CATEGORIAS_INGRESO = frozenset({"Ingresos"})   # la única de ingresos en el diccionario y en el contrato de la IA


def es_de_ingresos(categoria: str) -> bool:
    return categoria in CATEGORIAS_INGRESO


def categorias_para(tipo: str, categorias: Iterable[str]) -> list:
    """Las categorías que se pueden elegir para un Gasto o un Ingreso (el formulario solo ofrece esas)."""
    ingreso = tipo == "Ingreso"
    return sorted(c for c in set(categorias) | (CATEGORIAS_INGRESO if ingreso else set())
                  if es_de_ingresos(c) == ingreso and c != CATEGORIA_INVERSION)


class EdicionInvalida(ValueError):
    pass


def _numero(valor: Any, campo: str) -> float:
    try:
        n = float(valor)
    except (TypeError, ValueError):
        raise EdicionInvalida(f"{campo}: tiene que ser un número.")
    if not math.isfinite(n):
        raise EdicionInvalida(f"{campo}: tiene que ser un número.")
    return n


def _tipo(monto: float) -> str:
    return "Ingreso" if monto > 0 else "Gasto"


def calcular(actual: Dict[str, Any], pedido: Dict[str, Any], categorias: Iterable[str], hoy: date,
             concepto_de=None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """
    actual: la fila (columnas de movimientos). pedido: solo los campos que cambian.
    categorias: las válidas para gastos e ingresos. concepto_de(texto) -> concepto del diccionario o None.
    Devuelve (cambios {columna: valor}, bloqueo para el diccionario o None).
    """
    desconocidos = set(pedido) - set(CAMPOS)
    if desconocidos:
        raise EdicionInvalida(f"No se puede editar: {', '.join(sorted(desconocidos))}.")
    activo = actual.get("tipo_activo")
    por_simbolo = activo_por_simbolo(activo) if activo else None
    cambios: Dict[str, Any] = {}

    if "descripcion" in pedido:
        texto = str(pedido["descripcion"] or "").strip()
        if not 1 <= len(texto) <= 120:
            raise EdicionInvalida("La descripción tiene que tener entre 1 y 120 caracteres.")
        cambios["descripcion"] = texto

    if "categoria" in pedido:
        categoria = str(pedido["categoria"] or "").strip()
        if activo:
            if categoria != CATEGORIA_INVERSION:
                raise EdicionInvalida(f"Un activo siempre va a «{CATEGORIA_INVERSION}».")
        elif categoria not in set(categorias) | {actual["categoria"]}:
            raise EdicionInvalida(f"Categoría desconocida: {categoria}.")
        cambios["categoria"] = categoria

    monto_actual = float(actual["monto"])
    if "monto" in pedido:
        monto = _numero(pedido["monto"], "Monto")
        if not 0.01 <= abs(monto) <= MONTO_MAXIMO:
            raise EdicionInvalida("El monto tiene que ser distinto de 0.")
        if activo and (monto > 0) != (monto_actual > 0):
            raise EdicionInvalida("Una compra no se puede pasar a venta (ni al revés): borrala y cargala de nuevo.")
        cambios["monto"] = round(monto, 2)

    if "fecha_movimiento" in pedido:
        valor = pedido["fecha_movimiento"]
        try:
            fecha = valor if isinstance(valor, date) else date.fromisoformat(str(valor))
        except ValueError:
            raise EdicionInvalida("Fecha inválida (AAAA-MM-DD).")
        if not FECHA_MINIMA <= fecha <= hoy + timedelta(days=1):
            raise EdicionInvalida("La fecha no puede ser futura ni anterior al 2000.")
        cambios["fecha_movimiento"] = fecha

    if "cantidad" in pedido:
        if not activo:
            raise EdicionInvalida("Solo los activos tienen cantidad.")
        cantidad = abs(_numero(pedido["cantidad"], "Cantidad"))
        if cantidad <= 0:
            raise EdicionInvalida("La cantidad tiene que ser mayor que 0.")
        venta = actual.get("cantidad") is not None and float(actual["cantidad"]) < 0 or (
            actual.get("cantidad") is None and monto_actual > 0)
        cambios["cantidad"] = -cantidad if venta else cantidad

    if "simbolo" in pedido:
        if not por_simbolo:
            raise EdicionInvalida("Solo los CEDEARs y la cripto tienen símbolo.")
        simbolo = str(pedido["simbolo"] or "").strip().upper()
        if not SIMBOLO.match(simbolo):
            raise EdicionInvalida("Símbolo inválido (por ejemplo AAPL o BTC).")
        cambios["simbolo"] = simbolo

    cambios = {k: v for k, v in cambios.items() if v != actual.get(k)}   # solo lo que cambia de verdad
    if "monto" in cambios:
        cambios["precio_fuente"] = None          # ahora el monto lo dijo el usuario
        cambios["precio_cotizado_en"] = None
    # Precio por unidad de esta operación, si cambió alguno de los dos
    if activo and ("monto" in cambios or "cantidad" in cambios):
        monto = cambios.get("monto", monto_actual)
        cantidad = cambios.get("cantidad", actual.get("cantidad"))
        cambios["cotizacion"] = abs(monto) / abs(float(cantidad)) if cantidad else None

    bloqueo = None
    nueva_categoria = cambios.get("categoria", actual["categoria"])
    nuevo_tipo = _tipo(float(cambios.get("monto", monto_actual)))
    if not activo and ("categoria" in cambios or "monto" in cambios) and \
            es_de_ingresos(nueva_categoria) != (nuevo_tipo == "Ingreso"):
        if nuevo_tipo == "Ingreso":
            raise EdicionInvalida(f"Un ingreso va en una categoría de ingresos ({', '.join(sorted(CATEGORIAS_INGRESO))}), "
                                  f"no en «{nueva_categoria}».")
        raise EdicionInvalida(f"Un gasto no puede ir en «{nueva_categoria}»: elegí una categoría de gastos.")
    if not activo and (nueva_categoria != actual["categoria"] or nuevo_tipo != _tipo(monto_actual)):
        concepto = concepto_de(actual.get("texto_original") or "") if concepto_de else None
        if concepto:
            bloqueo = {"concepto": concepto, "categoria": nueva_categoria, "tipo": nuevo_tipo,
                       "descripcion": cambios.get("descripcion", actual["descripcion"])}
    return cambios, bloqueo


def categorias_validas(config) -> set:
    """Las categorías de gastos e ingresos que se pueden elegir al editar."""
    from src.logic.jerga import categorias_autorizadas
    base = {"Ingresos", "Varios"}
    try:
        return base | (categorias_autorizadas(config) if config is not None else set())
    except Exception:
        return base


def editar_con(repo, movimiento_id: int, pedido: Dict[str, Any], categorias: Iterable[str],
               hoy: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Edita en la base (repo de un usuario, como_usuario) con estas reglas. None: no existe o no es suyo."""
    import pytz
    from datetime import datetime
    hoy = hoy or datetime.now(pytz.timezone("America/Argentina/Buenos_Aires")).date()
    categorias = set(categorias)
    return repo.editar_movimiento(movimiento_id, lambda actual: calcular(actual, pedido, categorias, hoy,
                                                                         concepto_de=concepto_del_texto))


def concepto_del_texto(texto: str) -> Optional[str]:
    """La palabra del diccionario que sale de ese texto ("birra 3000" -> "birra"), o None."""
    from src.logic.jerga import analizar
    try:
        atajo = analizar(texto)
    except Exception:
        return None
    return atajo.concepto if atajo else None
