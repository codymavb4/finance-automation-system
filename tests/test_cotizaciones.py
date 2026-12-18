"""Tarjetas de cotización de Patrimonio: siempre 4, cada una con sus propios valores."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.services.dolar_api import DolarMarketService  # noqa: E402
from src.ui.cotizaciones import html_cotizaciones, tarjetas_cotizacion  # noqa: E402

# Lo que devolvía DolarApi el 18/12 (casa -> compra, venta)
API = {"blue": (1670, 1690), "oficial": (1600, 1650), "bolsa": (1652.6, 1656.9),
       "contadoconliqui": (1746.6, 1747.5), "mayorista": (1613, 1622), "cripto": (1741.89, 1745.55),
       "tarjeta": (2080, 2145)}


def servicio_con_api():
    srv = DolarMarketService()
    srv._cache = {casa: {"casa": casa, "compra": c, "venta": v} for casa, (c, v) in API.items()}
    srv._last_update = 10**12  # no vuelve a llamar a la API
    return srv


def test_cuatro_tarjetas_cada_una_con_su_cotizacion():
    tarjetas = tarjetas_cotizacion(servicio_con_api())
    assert [(t.nombre, t.compra, t.venta) for t in tarjetas] == [
        ("Dolar Blue", 1670, 1690),
        ("Dolar Oficial", 1600, 1650),
        ("Dolar MEP", 1652.6, 1656.9),
        ("Dolar CCL", 1746.6, 1747.5),
    ]


def test_ningun_nombre_repetido_aunque_la_api_traiga_mas_casas():
    nombres = [t.nombre for t in tarjetas_cotizacion(servicio_con_api())]
    assert len(nombres) == len(set(nombres)) == 4


def test_oficial_no_cae_en_blue():
    """El error viejo: 'oficial' no estaba en el mapa y caía en blue (mismo nombre, valores del blue)."""
    srv = servicio_con_api()
    assert srv.get_rate("oficial", "venta") == 1650
    assert srv.get_rate("oficial", "venta") != srv.get_rate("blue", "venta")


def test_un_solo_bloque_con_las_cuatro_tarjetas():
    html = html_cotizaciones(tarjetas_cotizacion(servicio_con_api()))
    assert html.count('class="et-cotizaciones"') == 1
    assert html.count('class="et-cotizacion"') == 4
    assert html.count("Dolar Oficial") == 1
    assert "$\u00a01.650" in html and "$\u00a01.690" in html
