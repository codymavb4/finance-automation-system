"""Formato de números para mostrar en la app (estilo argentino: $ 1.500.000,50).
Entre "$" y el número va un espacio que no se parte (NBSP)."""
from typing import Any, Optional


def pesos(valor: Any, decimales: int = 0) -> str:
    """1500000 -> "$ 1.500.000"; -15000 -> "−$ 15.000"."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return "$\u00a0—"
    texto = f"{abs(numero):,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    menos = "−\u2060" if numero < 0 else ""  # unidor de palabras: el "−" no se separa del "$"
    return f"{menos}$\u00a0{texto}"  # espacio que no se parte: "$" y el número nunca quedan en líneas distintas


def escapar_markdown(texto: Optional[str]) -> str:
    """Streamlit toma $...$ como fórmula: se escapan los signos $ para que se vean tal cual."""
    return (texto or "").replace("$", r"\$")
