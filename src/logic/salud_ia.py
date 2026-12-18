"""
Salud de los modelos de IA (Paso 4b): compara las últimas 24 h con los 7 días
anteriores (tabla llamadas_ia) y arma los avisos del panel de admin.

Un modelo "empeora" si, con al menos MIN_LLAMADAS en las últimas 24 h:
  - falla mucho: 20 % o más de errores, y 10 puntos más que antes (o 30 % si no hay historia);
  - devuelve JSON roto en el 10 % o más de las llamadas;
  - tarda el doble que antes y más de 5 s de mediana (o más de 15 s si no hay historia).
"""
from typing import Any, Dict, List, Tuple

MIN_LLAMADAS = 5


def _tasa(fila: Dict[str, Any], campo: str) -> float:
    return (fila.get(campo) or 0) / fila["llamadas"] if fila.get("llamadas") else 0.0


def tabla_por_modelo(resumen: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Una fila por modelo con los dos períodos lado a lado."""
    modelos: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for f in resumen:
        clave = (f["proveedor"], f["modelo"])
        modelos.setdefault(clave, {"modelo": f"{clave[0]}/{clave[1]}", "ultimas_24h": None, "previos_7d": None})
        modelos[clave][f["periodo"]] = f
    return list(modelos.values())


def avisos(resumen: List[Dict[str, Any]]) -> List[str]:
    mensajes = []
    for m in tabla_por_modelo(resumen):
        hoy, antes = m["ultimas_24h"], m["previos_7d"]
        if not hoy or hoy["llamadas"] < MIN_LLAMADAS:
            continue
        hay_historia = bool(antes and antes["llamadas"] >= MIN_LLAMADAS)

        err_hoy = _tasa(hoy, "errores")
        err_antes = _tasa(antes, "errores") if hay_historia else None
        if (hay_historia and err_hoy >= 0.20 and err_hoy - err_antes >= 0.10) or (not hay_historia and err_hoy >= 0.30):
            previo = f" (antes {err_antes:.0%})" if hay_historia else ""
            mensajes.append(f"{m['modelo']}: falló en el {err_hoy:.0%} de las llamadas de las últimas 24 h{previo}.")

        json_hoy = _tasa(hoy, "json_invalido")
        if json_hoy >= 0.10:
            mensajes.append(f"{m['modelo']}: devolvió JSON inválido en el {json_hoy:.0%} de las llamadas de las últimas 24 h.")

        ms_hoy = hoy.get("mediana_ms") or 0
        ms_antes = (antes.get("mediana_ms") or 0) if hay_historia else 0
        if (hay_historia and ms_antes and ms_hoy >= 2 * ms_antes and ms_hoy > 5000) or (not hay_historia and ms_hoy > 15000):
            previo = f" (antes {ms_antes / 1000:.1f} s)" if hay_historia and ms_antes else ""
            mensajes.append(f"{m['modelo']}: tarda {ms_hoy / 1000:.1f} s de mediana en las últimas 24 h{previo}.")
    return mensajes
