"""Formato de números para mostrar en la app (estilo argentino: $ 1.500.000,50).
Entre "$" y el número va un espacio que no se parte (NBSP)."""
import math
from datetime import date, datetime
from typing import Any, Optional


def _a_numero(valor: Any) -> Optional[float]:
    """float, o None si no es un número (None, NaN, texto)."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(numero) else numero


def _separadores(texto: str) -> str:
    """1,500,000.50 -> 1.500.000,50"""
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def pesos(valor: Any, decimales: int = 0) -> str:
    """1500000 -> "$ 1.500.000"; -15000 -> "−$ 15.000"."""
    numero = _a_numero(valor)
    if numero is None:
        return "$\u00a0—"
    texto = _separadores(f"{abs(numero):,.{decimales}f}")
    menos = "−\u2060" if numero < 0 else ""  # unidor de palabras: el "−" no se separa del "$"
    return f"{menos}$\u00a0{texto}"  # espacio que no se parte: "$" y el número nunca quedan en líneas distintas


def pesos_corto(valor: Any) -> str:
    """Para columnas angostas: desde un millón, "$ 78,6 M"; abajo, como pesos()."""
    numero = _a_numero(valor)
    if numero is None or abs(numero) < 1_000_000:
        return pesos(valor)
    signo = "−\u2060" if numero < 0 else ""
    return f"{signo}$\u00a0{_separadores(f'{abs(numero) / 1_000_000:,.1f}')}\u00a0M"


def dolares(valor: Any) -> str:
    """26.6666 -> "US$ 26,67"; vacío -> "US$ —"."""
    numero = _a_numero(valor)
    if numero is None:
        return "US$\u00a0—"
    signo = "−\u2060" if numero < 0 else ""
    return f"{signo}US$\u00a0{_separadores(f'{abs(numero):,.2f}')}"


def porcentaje(valor: Any, decimales: int = 2) -> str:
    """0.1234 -> "12,34 %"; vacío -> "—"."""
    numero = _a_numero(valor)
    if numero is None:
        return "—"
    signo = "−" if numero < 0 else ""
    return f"{signo}{_separadores(f'{abs(numero) * 100:,.{decimales}f}')}\u00a0%"


def cantidad(valor: Any) -> str:
    """Unidades de un activo, sin ceros de más: 100 -> "100"; 26.6667 -> "26,67"; 0.0125 -> "0,0125".
    Desde 1 unidad, 2 decimales (dólares, CEDEARs); menos de 1, hasta 8 (cripto)."""
    numero = _a_numero(valor)
    if numero is None:
        return "—"
    decimales = 2 if abs(numero) >= 1 else 8
    texto = _separadores(f"{numero:,.{decimales}f}")
    if "," in texto:
        texto = texto.rstrip("0").rstrip(",")
    return texto.replace("-", "−")


def plazo_meta(fecha_objetivo: Any, hoy: Optional[date] = None) -> str:
    """Plazo de la meta en markdown: "**Días restantes:** 95 (24/03/2027)" o "**Vencida** el 24/03/2026"."""
    if fecha_objetivo is None:
        return "**Sin fecha límite**"
    if isinstance(fecha_objetivo, datetime):
        fecha_objetivo = fecha_objetivo.date()
    hoy = hoy or date.today()
    fecha = fecha_objetivo.strftime("%d/%m/%Y")
    dias = (fecha_objetivo - hoy).days
    if dias < 0:
        return f"**Vencida** el {fecha}"
    return f"**Días restantes:** {dias} ({fecha})"


def escapar_markdown(texto: Optional[str]) -> str:
    """Streamlit toma $...$ como fórmula: se escapan los signos $ para que se vean tal cual."""
    return (texto or "").replace("$", r"\$")
