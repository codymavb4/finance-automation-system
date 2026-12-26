"""
Cadena de modelos que se acomoda sola (IA que se repara sola, parte 2). Lógica pura: no llama a la
IA ni a la base. La usa scripts/chequeo_ia.py; la cadena vive en la tabla modelos_ia.

Reglas (una cadena por modo, "bot" y "app"):
- Falla = respondió mal, o no respondió y tampoco en el reintento del chequeo.
- El que falla pasa al final de la cadena ('fallando'); no se borra. Si aprueba otra vez, vuelve a
  su lugar y su suplente vuelve a ser candidato (la cadena no crece).
- Si hay uno fallando sin suplente, se prueban candidatos gratis (como mucho MAX_CANDIDATOS_POR_NOCHE
  por modo, en el orden de CANDIDATOS); el primero que aprueba entra en su lugar.
- Si el proveedor dice que el modelo no existe dos días seguidos, sale ('fuera').
- Si en un modo no aprueba ninguno, no se cambia nada (probablemente el problema es otro).

Parte 3 (panel): un cambio a mano o un "volver atrás" fija por DIAS_FIJADO días los modelos que tocó.
Mientras está fijado, una falla no lo mueve; FALLAS_PARA_SOLTAR fallas seguidas lo sueltan y se aplica
la regla de siempre. Cada cambio guarda la cadena completa antes y después (para volver atrás).
La cadena nunca queda sin un activo (también lo controla la base).
"""
import copy
import json
import re
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.data.base import CambioModelo, FilaModelo

# Elegidos por Juan el 26/12/2026 de la lista de scripts/modelos_gratis.py, en este orden.
CANDIDATOS: Tuple[str, ...] = (
    "groq/openai/gpt-oss-20b",
    "groq/qwen/qwen3.8-27b",
    "openrouter/google/gemma-4-31b-it:free",
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
)
MAX_CANDIDATOS_POR_NOCHE = 2
NO_EXISTE = "no existe"
DIAS_FIJADO = 7
FALLAS_PARA_SOLTAR = 2
EN_CADENA = ("activo", "fallando")


class CambioInvalido(ValueError):
    """Un cambio a mano que no se puede hacer (el mensaje es para el panel)."""

_NO_EXISTE = re.compile(r"HTTP 404|\b404 [A-Z_]{4,}|NOT_FOUND|model_not_found|does not exist|decommission"
                        r"|no longer (?:supported|available)", re.IGNORECASE)


def causa(r: Any) -> str:
    """Resultado de un chequeo en palabras fijas (nunca el texto del error del proveedor)."""
    if r.aprobado:
        return f"aprobó {r.aciertos}/{r.total}"
    error = r.error or ""
    if not error:
        return f"respuesta incorrecta ({r.aciertos}/{r.total})"
    if error == "sin clave":
        return "sin clave"
    if _NO_EXISTE.search(error):
        return NO_EXISTE
    m = re.search(r"HTTP (\d{3})", error) or re.search(r"\b(\d{3}) [A-Z_]{4,}", error)
    if m:
        return f"HTTP {m.group(1)}"
    if re.search(r"tiempo agotado|sin tiempo|timed? ?out|DEADLINE", error, re.IGNORECASE):
        return "demora"
    if "vacía" in error or "formato" in error or "JSON" in error:
        return "respuesta vacía o con otro formato"
    return "error"


def orden(filas: Sequence[FilaModelo], modo: str) -> List[str]:
    """La cadena como la usan el bot y la app: activos por lugar, después los que fallan."""
    en_cadena = [f for f in filas if f.modo == modo and f.estado in ("activo", "fallando")]
    return [f.modelo for f in sorted(en_cadena, key=lambda f: (f.estado != "activo", f.posicion or 0))]


def _lista(nombres: List[str]) -> str:
    return ", ".join(nombres)


def foto(filas: Sequence[FilaModelo], modo: str) -> List[Dict[str, Any]]:
    """La cadena completa de un modo, en orden: lo que hace falta para volver atrás."""
    en = {f.modelo: f for f in filas if f.modo == modo and f.estado in EN_CADENA}
    return [{"modelo": m, "estado": en[m].estado, "posicion": en[m].posicion, "reemplaza": en[m].reemplaza}
            for m in orden(filas, modo)]


def firma(filas: Sequence[FilaModelo], modo: str) -> str:
    """Para saber si la cadena de un modo cambió mientras se miraba (incluye candidatos y fuera)."""
    return json.dumps(sorted([f.modelo, f.estado, f.posicion, f.reemplaza] for f in filas if f.modo == modo),
                      default=str)


def fijado(f: FilaModelo, ahora: datetime) -> bool:
    return f.fijo_hasta is not None and f.fijo_hasta > ahora


def semilla(modo: str, nombres: Sequence[str], origen_texto: str) -> Tuple[List[FilaModelo], List[CambioModelo]]:
    """La primera vez: la cadena sale de la variable (MODELOS_IA o MODELOS_IA_APP)."""
    vistos: List[str] = []
    for n in nombres:
        if n not in vistos:
            vistos.append(n)
    filas = [FilaModelo(modo, n, "activo", i + 1, origen="semilla") for i, n in enumerate(vistos)]
    despues = foto(filas, modo)
    cambios = [CambioModelo(modo, n, "semilla", f"lista inicial desde {origen_texto}", "", _lista(vistos),
                            cadena_antes=[], cadena_despues=despues) for n in vistos]
    return filas, cambios


def agregar_candidatos(filas: Sequence[FilaModelo], modos: Sequence[str],
                       candidatos: Sequence[str] = CANDIDATOS) -> List[FilaModelo]:
    """Suma como 'candidato' los que todavía no están en ese modo (los que ya están no se tocan)."""
    nuevas = list(filas)
    presentes = {(f.modo, f.modelo) for f in filas}
    for modo in modos:
        for c in candidatos:
            if (modo, c) not in presentes:
                nuevas.append(FilaModelo(modo, c, "candidato", None, origen="candidato"))
    return nuevas


def _suplente_de(filas: Sequence[FilaModelo], modo: str, titular: str) -> Optional[FilaModelo]:
    return next((f for f in filas if f.modo == modo and f.estado == "activo" and f.reemplaza == titular), None)


def sin_suplente(filas: Sequence[FilaModelo], modo: str) -> List[str]:
    """Los que están fallando y nadie ocupa su lugar, por lugar."""
    fallando = sorted((f for f in filas if f.modo == modo and f.estado == "fallando"), key=lambda f: f.posicion or 0)
    return [f.modelo for f in fallando if _suplente_de(filas, modo, f.modelo) is None]


def aplicar_resultados(filas: Sequence[FilaModelo], resultados: Sequence[Any], ahora: datetime
                       ) -> Tuple[List[FilaModelo], List[CambioModelo], Dict[str, List[str]]]:
    """Con el resultado de los modelos de la cadena (ya con el reintento): la cadena nueva, los cambios
    y, por modo, los que necesitan suplente. Un modelo sin clave no se toca."""
    filas = copy.deepcopy(list(filas))
    idx = {(f.modo, f.modelo): f for f in filas}
    cambios: List[CambioModelo] = []
    necesitan: Dict[str, List[str]] = {}
    modos = list(dict.fromkeys(r.modo for r in resultados))
    for modo in modos:
        rs = [r for r in resultados if r.modo == modo and (modo, r.modelo) in idx
              and idx[(modo, r.modelo)].estado in ("activo", "fallando") and r.error != "sin clave"]
        if not rs:
            continue
        antes, foto_antes = orden(filas, modo), foto(filas, modo)
        reacomodar = any(r.aprobado for r in rs)   # si no aprobó ninguno, no se cambia nada
        hubo: List[Tuple[str, str, str, Optional[str]]] = []
        for r in rs:
            f = idx[(modo, r.modelo)]
            c, previo = causa(r), f.ultimo_resultado
            f.ultimo_chequeo, f.ultimo_resultado = ahora, c
            if r.aprobado:
                f.fallas_seguidas = 0
            else:
                f.fallas_seguidas += 1
            if not reacomodar or f.estado not in ("activo", "fallando"):
                continue
            if fijado(f, ahora) and not r.aprobado:
                if f.fallas_seguidas < FALLAS_PARA_SOLTAR:
                    continue                   # fijado a mano: una falla no lo mueve
                f.fijo_hasta = None            # dos seguidas: se suelta y la cadena se repara igual
            detalle = c + (" también en el reintento" if r.reintentado else "")
            if r.aprobado:
                s_fijado = _suplente_de(filas, modo, f.modelo)
                if f.estado == "fallando" and s_fijado is not None and fijado(s_fijado, ahora):
                    continue                   # su suplente está fijado a mano: no lo desplaza
                if f.estado == "fallando":
                    f.estado = "activo"
                    hubo.append((f.modelo, "vuelve", f"{c}: vuelve a su lugar", None))
                    s = _suplente_de(filas, modo, f.modelo)
                    if s is not None:
                        s.estado, s.posicion, s.reemplaza = "candidato", None, None
                        hubo.append((s.modelo, "sale", f"vuelve {f.modelo} a su lugar", f.modelo))
            elif c == NO_EXISTE and previo == NO_EXISTE:
                s = _suplente_de(filas, modo, f.modelo)
                f.estado, f.posicion, f.reemplaza = "fuera", None, None
                hubo.append((f.modelo, "sale", "el proveedor dice que no existe, dos días seguidos", None))
                if s is not None:
                    s.reemplaza = None   # se queda con el lugar
            elif f.reemplaza is not None:
                titular = f.reemplaza
                f.estado, f.posicion, f.reemplaza = "candidato", None, None
                hubo.append((f.modelo, "sale", f"falló como suplente: {detalle}", titular))
            elif f.estado == "activo":
                f.estado = "fallando"
                hubo.append((f.modelo, "al_final", detalle, None))
        despues, foto_despues = orden(filas, modo), foto(filas, modo)
        cambios += [CambioModelo(modo, m, accion, motivo, _lista(antes), _lista(despues), reemplaza,
                                 cadena_antes=foto_antes, cadena_despues=foto_despues)
                    for m, accion, motivo, reemplaza in hubo]
        necesitan[modo] = sin_suplente(filas, modo) if reacomodar else []
    return filas, cambios, necesitan


def candidatos_a_probar(filas: Sequence[FilaModelo], modo: str, permitido: Callable[[str], bool],
                        maximo: int = MAX_CANDIDATOS_POR_NOCHE, preferidos: Sequence[str] = CANDIDATOS) -> List[str]:
    """Hasta `maximo` candidatos de ese modo, en el orden elegido; solo los gratis (permitido)."""
    lugar = {c: i for i, c in enumerate(preferidos)}
    cands = [f.modelo for f in filas if f.modo == modo and f.estado == "candidato" and permitido(f.modelo)]
    return sorted(cands, key=lambda m: (lugar.get(m, len(lugar)), m))[:maximo]


def colocar_candidatos(filas: Sequence[FilaModelo], modo: str, necesitan: Sequence[str],
                       resultados: Sequence[Any], ahora: datetime) -> Tuple[List[FilaModelo], List[CambioModelo]]:
    """El primero que aprueba entra en el lugar del primero que falla, y así."""
    filas = copy.deepcopy(list(filas))
    idx = {(f.modo, f.modelo): f for f in filas}
    faltan = [n for n in necesitan if idx.get((modo, n)) is not None and idx[(modo, n)].estado == "fallando"
              and _suplente_de(filas, modo, n) is None]   # si se recalcula sobre una cadena más nueva
    antes, foto_antes = orden(filas, modo), foto(filas, modo)
    hubo: List[Tuple[str, str, str, Optional[str]]] = []
    for r in resultados:
        f = idx.get((modo, r.modelo))
        if f is None or f.estado != "candidato" or r.error == "sin clave":
            continue
        c, previo = causa(r), f.ultimo_resultado
        f.ultimo_chequeo, f.ultimo_resultado = ahora, c
        if r.aprobado and faltan:
            titular = idx[(modo, faltan.pop(0))]
            f.estado, f.posicion, f.reemplaza = "activo", titular.posicion, titular.modelo
            hubo.append((f.modelo, "entra", f"{c}, en lugar de {titular.modelo}", titular.modelo))
        elif not r.aprobado and c == NO_EXISTE and previo == NO_EXISTE:
            f.estado = "fuera"
            hubo.append((f.modelo, "sale", "el proveedor dice que no existe, dos días seguidos", None))
    despues, foto_despues = orden(filas, modo), foto(filas, modo)
    return filas, [CambioModelo(modo, m, a, mot, _lista(antes), _lista(despues), rem,
                                cadena_antes=foto_antes, cadena_despues=foto_despues) for m, a, mot, rem in hubo]


def fila_chequeo(r: Any) -> Dict[str, Any]:
    """Una fila de chequeos_ia (sin textos: solo números y la causa en palabras fijas)."""
    return {"modo": r.modo, "modelo": r.modelo, "aprobado": r.aprobado, "aciertos": r.aciertos, "total": r.total,
            "mediana_ms": None if r.segundos is None else int(r.segundos * 1000),
            "causa": causa(r)[:120], "reintentado": bool(r.reintentado)}


# ---------- Cambios a mano (panel de admin, parte 3) ----------
def _hasta(ahora: datetime) -> datetime:
    return ahora + timedelta(days=DIAS_FIJADO)


def _fila(filas: Sequence[FilaModelo], modo: str, modelo: str) -> FilaModelo:
    f = next((f for f in filas if f.modo == modo and f.modelo == modelo), None)
    if f is None:
        raise CambioInvalido(f"{modelo} no está en la lista de {modo}.")
    return f


def _cambio_manual(filas_antes: Sequence[FilaModelo], filas: List[FilaModelo], modo: str, modelo: str, accion: str,
                   motivo: str, reemplaza: Optional[str] = None) -> Tuple[List[FilaModelo], CambioModelo]:
    if any(f.modo == modo for f in filas) and not any(f.modo == modo and f.estado == "activo" for f in filas):
        raise CambioInvalido(f"La cadena {modo} quedaría sin ningún modelo activo: no se puede.")
    return filas, CambioModelo(modo, modelo, accion, motivo, _lista(orden(filas_antes, modo)),
                               _lista(orden(filas, modo)), reemplaza, autor="panel",
                               cadena_antes=foto(filas_antes, modo), cadena_despues=foto(filas, modo))


def mover(filas: Sequence[FilaModelo], modo: str, modelo: str, arriba: bool, ahora: datetime
          ) -> Tuple[List[FilaModelo], CambioModelo]:
    """Sube o baja un activo un lugar. Un suplente se mueve con su titular (comparten el lugar)."""
    nuevas = copy.deepcopy(list(filas))
    f = _fila(nuevas, modo, modelo)
    if f.estado != "activo":
        raise CambioInvalido("Solo se pueden subir o bajar los modelos activos.")
    activos = sorted((g for g in nuevas if g.modo == modo and g.estado == "activo"), key=lambda g: g.posicion)
    i = next(k for k, g in enumerate(activos) if g.modelo == modelo)
    j = i - 1 if arriba else i + 1
    if not 0 <= j < len(activos):
        raise CambioInvalido(f"{modelo} ya está {'primero' if arriba else 'último'} entre los activos.")
    p1, p2 = f.posicion, activos[j].posicion
    for g in nuevas:
        if g.modo == modo and g.estado in EN_CADENA and g.posicion in (p1, p2):
            g.posicion = p2 if g.posicion == p1 else p1
    for g in (f, activos[j]):
        g.fijo_hasta = _hasta(ahora)
    return _cambio_manual(filas, nuevas, modo, modelo, "manual",
                          f"{'subió' if arriba else 'bajó'} al lugar {j + 1} (a mano)")


def sacar(filas: Sequence[FilaModelo], modo: str, modelo: str, ahora: datetime) -> Tuple[List[FilaModelo], CambioModelo]:
    """Fuera de la cadena: el chequeo nunca lo vuelve a sumar solo. Si tenía suplente, se queda con el lugar."""
    nuevas = copy.deepcopy(list(filas))
    f = _fila(nuevas, modo, modelo)
    if f.estado not in EN_CADENA:
        raise CambioInvalido(f"{modelo} no está en la cadena.")
    s = _suplente_de(nuevas, modo, modelo)
    titular = f.reemplaza
    f.estado, f.posicion, f.reemplaza, f.fijo_hasta = "fuera", None, None, None
    if s is not None:
        s.reemplaza, s.fijo_hasta = None, _hasta(ahora)
    return _cambio_manual(filas, nuevas, modo, modelo, "manual", "sacado de la cadena (a mano)", titular)


def devolver(filas: Sequence[FilaModelo], modo: str, modelo: str, ahora: datetime
             ) -> Tuple[List[FilaModelo], CambioModelo]:
    """Uno que está fallando vuelve a su lugar; su suplente vuelve a candidato."""
    nuevas = copy.deepcopy(list(filas))
    f = _fila(nuevas, modo, modelo)
    if f.estado != "fallando":
        raise CambioInvalido(f"{modelo} no está fallando.")
    s = _suplente_de(nuevas, modo, modelo)
    if s is not None:
        s.estado, s.posicion, s.reemplaza, s.fijo_hasta = "candidato", None, None, None
    ocupado = any(g.modo == modo and g.estado == "activo" and g.posicion == f.posicion for g in nuevas)
    if ocupado:   # su lugar lo tiene otro (no su suplente): va después del último
        f.posicion = max(g.posicion for g in nuevas if g.modo == modo and g.estado in EN_CADENA) + 1
    f.estado, f.fijo_hasta = "activo", _hasta(ahora)
    return _cambio_manual(filas, nuevas, modo, modelo, "manual", "devuelto a su lugar (a mano)",
                          s.modelo if s is not None else None)


def meter(filas: Sequence[FilaModelo], modo: str, modelo: str, ahora: datetime) -> Tuple[List[FilaModelo], CambioModelo]:
    """Un candidato (o uno que estaba fuera) entra al final de los activos."""
    nuevas = copy.deepcopy(list(filas))
    f = _fila(nuevas, modo, modelo)
    if f.estado in EN_CADENA:
        raise CambioInvalido(f"{modelo} ya está en la cadena.")
    lugares = [g.posicion for g in nuevas if g.modo == modo and g.estado in EN_CADENA]
    f.estado, f.posicion, f.reemplaza, f.fijo_hasta = "activo", max(lugares, default=0) + 1, None, _hasta(ahora)
    activos = len([g for g in nuevas if g.modo == modo and g.estado == "activo"])
    return _cambio_manual(filas, nuevas, modo, modelo, "manual", f"metido en la cadena, lugar {activos} (a mano)")


def sumar_candidato(filas: Sequence[FilaModelo], modo: str, modelo: str, permitido: Callable[[str], bool]
                    ) -> Tuple[List[FilaModelo], CambioModelo]:
    """Un candidato nuevo: solo gratis (la misma regla que los del chequeo)."""
    from src.logic.modelos_ia import leer_lista
    modelo = (modelo or "").strip()
    try:
        m, = leer_lista(modelo)
    except ValueError:
        raise CambioInvalido("Escribilo como proveedor/modelo, por ejemplo groq/openai/gpt-oss-20b.")
    modelo = m.etiqueta
    if not permitido(modelo):
        raise CambioInvalido("Solo se pueden sumar candidatos gratis: Groq, u OpenRouter :free con precio 0.")
    nuevas = copy.deepcopy(list(filas))
    f = next((g for g in nuevas if g.modo == modo and g.modelo == modelo), None)
    if f is not None and f.estado != "fuera":
        raise CambioInvalido(f"{modelo} ya está en la lista de {modo} ({f.estado}).")
    if f is not None:
        f.estado, f.fijo_hasta = "candidato", None
    else:
        nuevas.append(FilaModelo(modo, modelo, "candidato", None, origen="candidato"))
    return _cambio_manual(filas, nuevas, modo, modelo, "manual", "sumado como candidato (a mano)")


def posteriores(historial: Sequence[CambioModelo], cambio: CambioModelo) -> List[CambioModelo]:
    """Los cambios del mismo modo que vinieron después y que también se deshacen."""
    return sorted((c for c in historial if c.modo == cambio.modo and c.id is not None and cambio.id is not None
                   and c.id > cambio.id and c.revertido_en is None), key=lambda c: c.id)


def volver_atras(filas: Sequence[FilaModelo], cambio: CambioModelo, ahora: datetime
                 ) -> Tuple[List[FilaModelo], CambioModelo, List[str]]:
    """Deja la cadena como estaba antes de `cambio` (también deshace los posteriores). Devuelve además
    los avisos: modelos de la foto vieja que ya no se pueden volver a poner."""
    modo = cambio.modo
    if cambio.revertido_en is not None:
        raise CambioInvalido(f"El cambio #{cambio.id} ya se volvió atrás.")
    if cambio.cadena_antes is None:
        raise CambioInvalido(f"El cambio #{cambio.id} es de antes del panel: no tiene la cadena guardada.")
    nuevas = copy.deepcopy(list(filas))
    idx = {f.modelo: f for f in nuevas if f.modo == modo}
    avisos, vieja = [], {}
    for x in cambio.cadena_antes:
        f = idx.get(x["modelo"])
        if f is None or (f.estado == "fuera" and f.ultimo_resultado == NO_EXISTE):
            avisos.append(f"{x['modelo']} no se vuelve a poner: el proveedor dice que no existe.")
            continue
        vieja[x["modelo"]] = x
    for f in idx.values():
        if f.modelo in vieja:
            x = vieja[f.modelo]
            nuevo = (x["estado"], x["posicion"], x["reemplaza"] if x["reemplaza"] in vieja else None)
        elif f.estado in EN_CADENA:
            nuevo = ("candidato", None, None)
        else:
            continue
        if (f.estado, f.posicion, f.reemplaza) != nuevo:
            f.estado, f.posicion, f.reemplaza = nuevo
            f.fijo_hasta = _hasta(ahora) if f.estado in EN_CADENA else None
    nuevas, nuevo_cambio = _cambio_manual(filas, nuevas, modo, cambio.modelo, "volver_atras",
                                          f"vuelve a como estaba antes del cambio #{cambio.id}")
    return nuevas, nuevo_cambio, avisos
