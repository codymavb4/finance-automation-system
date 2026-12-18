"""
Patrimonio: cuánto tiene el usuario de cada activo y cuánto vale (Fase 3, Paso 2c).

Lógica pura, sin Streamlit: la usa hoy el dashboard y la va a usar la API del Paso 5.

Reglas (pilar 3, "números en los que podés confiar"):
  - Cada activo se agrupa por tipo y símbolo: "CEDEAR AAPL" y "CEDEAR KO" son distintos.
  - Las ventas (cantidad negativa) restan de la tenencia y del costo, a costo promedio.
  - Si falta un dato (símbolo, cantidad o cotización), el activo se muestra AL COSTO
    y con una nota que dice qué falta. Nunca se supone un precio.
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.data.base import numero_de_celda
from src.logic.processor import activo_por_simbolo

_CERO = 1e-9


@dataclass
class Tenencia:
    tipo_activo: str          # "Dolar Blue", "CEDEAR", "Crypto"...
    simbolo: str = ""         # "AAPL", "BTC"... vacío en dólares o si no se sabe
    cantidad: float = 0.0     # unidades que quedan
    costo: float = 0.0        # pesos pagados por lo que queda (costo promedio)
    incompleta: bool = False  # hubo operaciones sin cantidad: la cantidad no es confiable

    @property
    def por_simbolo(self) -> bool:
        return activo_por_simbolo(self.tipo_activo) is not None

    @property
    def nombre(self) -> str:
        if not self.por_simbolo:
            return self.tipo_activo
        return f"{self.tipo_activo} {self.simbolo}" if self.simbolo else f"{self.tipo_activo} (sin especificar)"


@dataclass
class Valuacion:
    tenencia: Tenencia
    valor: float                    # pesos: a precio de mercado, o al costo si no hay precio
    precio: Optional[float] = None  # pesos por unidad; None = sin cotización
    fuente: str = ""                # de dónde sale el precio
    nota: str = ""                  # qué falta, si se muestra al costo

    @property
    def al_costo(self) -> bool:
        return self.precio is None

    @property
    def rendimiento(self) -> Optional[float]:
        return None if self.al_costo else self.valor - self.tenencia.costo

    @property
    def rendimiento_pct(self) -> Optional[float]:
        r = self.rendimiento
        return r / self.tenencia.costo if r is not None and self.tenencia.costo > 0 else None


def calcular_tenencias(movimientos: Iterable[Dict[str, Any]]) -> List[Tenencia]:
    """Tenencias a partir de los movimientos (formato de la hoja), en orden de fecha."""
    filas = [m for m in movimientos if str(m.get("Tipo_Activo") or "").strip()]
    filas.sort(key=lambda m: str(m.get("Fecha_Movimiento") or ""))  # sort estable: respeta el orden de carga

    tenencias: Dict[Tuple[str, str], Tenencia] = {}
    for m in filas:
        tipo = str(m["Tipo_Activo"]).strip()
        clase = activo_por_simbolo(tipo)
        simbolo = str(m.get("Simbolo") or "").strip().upper() if clase else ""
        clave = (clase or tipo, simbolo)
        t = tenencias.setdefault(clave, Tenencia(tipo_activo=clase or tipo, simbolo=simbolo))

        monto = _numero(m.get("Monto")) or 0.0
        cantidad = _numero(m.get("Cantidad_Activo"))
        if clase and not simbolo:
            # CEDEARs y cripto anteriores al Paso 2c: su "cantidad" estaba calculada en
            # dólares, no en unidades del activo. No sirve para contar unidades.
            cantidad = None
        es_venta = cantidad < 0 if cantidad is not None else monto > 0

        if not es_venta:
            t.costo += abs(monto)
            if cantidad is None:
                t.incompleta = True
            else:
                t.cantidad += cantidad
        elif cantidad is None or t.incompleta or t.cantidad <= _CERO:
            # Venta sin datos para saber qué parte del costo se va: se resta lo cobrado
            t.incompleta = True
            t.costo = max(0.0, t.costo - abs(monto))
            if cantidad is not None:
                t.cantidad += cantidad
        else:
            vendida = min(-cantidad, t.cantidad)
            t.costo -= t.costo * vendida / t.cantidad
            t.cantidad += cantidad
            if t.cantidad < -_CERO:
                t.incompleta = True  # vendió más de lo que tenía registrado

    return [t for t in tenencias.values()
            if t.incompleta or abs(t.cantidad) > _CERO or t.costo > _CERO]


def claves_de_precio(tenencias: Iterable[Tenencia]) -> List[Tuple[str, str]]:
    """(clase, símbolo) de los CEDEARs y cripto que se pueden cotizar (para ServicioPrecios.precios)."""
    return sorted({(t.tipo_activo, t.simbolo) for t in tenencias if t.por_simbolo and t.simbolo and not t.incompleta})


def hora_argentina(momento) -> str:
    """datetime (UTC o con zona) -> "18/12 15:30" en hora de Argentina."""
    from datetime import timedelta, timezone
    return momento.astimezone(timezone(timedelta(hours=-3))).strftime("%d/%m %H:%M")


def valuar(tenencias: Iterable[Tenencia], dolar_srv, precios=None) -> List[Valuacion]:
    """
    Valor actual de cada tenencia.
      - Dólares: cantidad x cotización de "compra" (lo que te darían si vendés hoy), de DolarApi.
      - CEDEARs y cripto: cantidad x precio de `precios` (ResultadoPrecios de src/services/precios.py,
        pedido antes: esta función no sale a la red). Sin precio: al costo, con la nota de por qué.
    """
    resultado = []
    for t in tenencias:
        if t.por_simbolo:
            cot = precios.de(t.tipo_activo, t.simbolo) if (precios is not None and t.simbolo) else None
            if not t.simbolo:
                nota = "Falta el símbolo: cargalo de nuevo diciendo cuál es (ej. \"10 cedears de Apple\")"
            elif t.incompleta:
                nota = "Falta la cantidad de unidades de alguna operación"
            elif cot is not None:
                fuente = f"{cot.fuente}, {cot.punta}, {hora_argentina(cot.hora)}"
                if cot.guardada:
                    fuente = f"Último precio conocido: {fuente}"
                resultado.append(Valuacion(t, valor=t.cantidad * cot.precio, precio=cot.precio, fuente=fuente))
                continue
            elif precios is not None and precios.motivos.get((t.tipo_activo, t.simbolo)) == "desconocido":
                clase = "CEDEAR" if t.tipo_activo == "CEDEAR" else "cripto"
                nota = f"No encontramos {t.simbolo} como {clase}: revisá el símbolo"
            else:
                nota = "Sin cotización en este momento"
            resultado.append(Valuacion(t, valor=t.costo, nota=nota))
            continue

        if t.incompleta:
            resultado.append(Valuacion(t, valor=t.costo, nota="Falta la cantidad de alguna operación"))
            continue
        precio = dolar_srv.get_rate(t.tipo_activo, "compra")
        if not precio or precio <= 0:
            resultado.append(Valuacion(t, valor=t.costo, nota="Sin cotización en este momento"))
            continue
        hora = dolar_srv.get_update_time(t.tipo_activo)
        fuente = f"DolarApi, {t.tipo_activo} compra" + (f", {hora}" if hora else "")
        resultado.append(Valuacion(t, valor=t.cantidad * precio, precio=precio, fuente=fuente))
    return resultado


def dolares_en_mano(tenencias: Iterable[Tenencia]) -> float:
    """USD que tiene el usuario (todas las clases de dólar juntas, sin CEDEARs ni cripto)."""
    return sum(t.cantidad for t in tenencias if not t.por_simbolo and not t.incompleta)


def dolares_al_oficial(tenencias: Iterable[Tenencia], dolar_srv) -> Tuple[float, float, float]:
    """(US$ que tenés, oficial compra, pesos). Compra: es lo que te dan si los vendés,
    la misma cotización con la que valuar() pone precio a los dólares oficiales en la tabla."""
    usd = dolares_en_mano(tenencias)
    cotizacion = dolar_srv.get_rate("oficial", "compra")
    return usd, cotizacion, usd * cotizacion


def _numero(valor: Any) -> Optional[float]:
    try:
        return numero_de_celda(valor)
    except ValueError:
        return None
