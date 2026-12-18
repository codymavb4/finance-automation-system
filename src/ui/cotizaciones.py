"""Tarjetas de cotización del dólar (pestaña Patrimonio).

Las 4 tarjetas salen de una lista fija: cada nombre va pegado a su casa de DolarApi,
así un nombre nunca puede quedar con los valores de otra cotización. Se dibujan como
un solo bloque HTML (un elemento de Streamlit): no puede quedar una tarjeta suelta
de una ejecución anterior al lado de las nuevas.
"""
from typing import List, NamedTuple

from src.logic.formato import pesos

# (nombre visible, casa que entiende DolarMarketService.get_rate)
COTIZACIONES = (
    ("Dolar Blue", "blue"),
    ("Dolar Oficial", "oficial"),
    ("Dolar MEP", "mep"),
    ("Dolar CCL", "ccl"),
)


class Tarjeta(NamedTuple):
    nombre: str
    compra: float
    venta: float


def tarjetas_cotizacion(dolar_srv) -> List[Tarjeta]:
    return [Tarjeta(nombre, dolar_srv.get_rate(casa, "compra"), dolar_srv.get_rate(casa, "venta"))
            for nombre, casa in COTIZACIONES]


def _tarjeta_html(t: Tarjeta) -> str:
    return (
        '<div class="et-cotizacion">'
        f'<div class="et-cot-nombre">{t.nombre}</div>'
        '<div class="et-cot-valores">'
        f'<div><span class="et-cot-etiqueta">COMPRA</span><span class="et-cot-compra">{pesos(t.compra)}</span></div>'
        '<div class="et-cot-separador"></div>'
        f'<div><span class="et-cot-etiqueta">VENTA</span><span class="et-cot-venta">{pesos(t.venta)}</span></div>'
        '</div></div>'
    )


ESTILO = """<style>
.et-cotizaciones { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 10px; }
.et-cotizacion { background-color: #262730; border: 1px solid #3d3d3d; border-radius: 8px; padding: 12px; text-align: center; }
.et-cot-nombre { font-size: 1rem; color: #ddd; font-weight: bold; margin-bottom: 8px; border-bottom: 1px solid #444; padding-bottom: 4px; }
.et-cot-valores { display: flex; justify-content: space-between; align-items: center; }
.et-cot-valores > div:not(.et-cot-separador) { flex: 1; display: flex; flex-direction: column; }
.et-cot-separador { border-left: 1px solid #444; height: 35px; margin: 0 5px; }
.et-cot-etiqueta { font-size: 0.75rem; color: #aaa; letter-spacing: 1px; }
.et-cot-compra, .et-cot-venta { font-size: 1.2rem; font-weight: 600; }
.et-cot-compra { color: #00cc96; }
.et-cot-venta { color: #ef553b; }
@media (max-width: 640px) {
  .et-cotizaciones { grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .et-cotizacion { padding: 8px; }
  .et-cot-nombre { font-size: 0.85rem; }
  .et-cot-compra, .et-cot-venta { font-size: 1rem; }
  .et-cot-etiqueta { font-size: 0.65rem; }
}
</style>"""


def html_cotizaciones(tarjetas: List[Tarjeta]) -> str:
    """Las tarjetas en un solo bloque: 4 en fila en escritorio, 2x2 en el celular."""
    return ESTILO + '<div class="et-cotizaciones">' + "".join(_tarjeta_html(t) for t in tarjetas) + "</div>"
