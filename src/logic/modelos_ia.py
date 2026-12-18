"""
Cadena de modelos de IA con respaldo (Fase 3, Paso 4b).

La lista sale del secret MODELOS_IA, en orden de preferencia, "proveedor/modelo"
separados por coma o por línea:

    MODELOS_IA = "gemini/gemini-3.8-flash, groq/<modelo>, cerebras/<modelo>, openrouter/<org>/<modelo>"

Cambiar de modelo es editar esa lista. Sin MODELOS_IA se usa solo Gemini
(GEMINI_MODEL o el modelo por defecto), como antes.

Cada proveedor usa su clave: GEMINI_API_KEY (o GOOGLE_API_KEY), GROQ_API_KEY,
CEREBRAS_API_KEY, OPENROUTER_API_KEY. Un modelo sin clave se saltea.

Por cada modelo: una llamada con tiempo máximo y, si el error es pasajero
(caída, límite, tiempo agotado, JSON roto), un reintento. Si vuelve a fallar,
pasa al siguiente. En la app (modo rápido) un tiempo agotado pasa directo al
siguiente modelo, sin reintento, y hay además un plazo total.
Cada intento se mide con `medidor` (tabla llamadas_ia), sin textos del usuario.
"""
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import requests

MODELO_GEMINI_POR_DEFECTO = "gemini-3.8-flash"

# Proveedores con API de chat compatible con OpenAI
URLS_OPENAI = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "cerebras": "https://api.cerebras.ai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
CLAVES = {
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "groq": ("GROQ_API_KEY",),
    "cerebras": ("CEREBRAS_API_KEY",),
    "openrouter": ("OPENROUTER_API_KEY",),
}
PROVEEDORES = tuple(CLAVES)

# Segundos. Se pueden cambiar con IA_TIMEOUT_APP, IA_TIMEOUT_BOT e IA_PLAZO_APP.
TIMEOUT_APP = 12.0   # por llamada, cuando el usuario espera en la app
TIMEOUT_BOT = 300.0  # por llamada, en el bot nocturno (sin apuro: el 18/12 Gemini tardó hasta 3 min)
PLAZO_APP = 40.0     # total de la cadena en la app: después de esto no se intenta otro modelo


@dataclass(frozen=True)
class Modelo:
    proveedor: str
    nombre: str

    @property
    def etiqueta(self) -> str:
        return f"{self.proveedor}/{self.nombre}"


class ErrorModelo(Exception):
    def __init__(self, mensaje: str, pasajero: bool, json_valido: Optional[bool] = None, por_tiempo: bool = False):
        """pasajero: puede andar si se reintenta. por_tiempo: se agotó el tiempo (en la app no se reintenta)."""
        super().__init__(mensaje)
        self.pasajero = pasajero
        self.json_valido = json_valido
        self.por_tiempo = por_tiempo


# ---------- Configuración ----------
def leer_lista(texto: str, gemini_model: str = "") -> List[Modelo]:
    """'gemini/x, groq/y' -> [Modelo]. Vacío: solo Gemini. Error claro si un proveedor no existe."""
    partes = [p.strip() for p in re.split(r"[,\n]", texto or "") if p.strip()]
    if not partes:
        return [Modelo("gemini", (gemini_model or "").strip() or MODELO_GEMINI_POR_DEFECTO)]
    modelos = []
    for parte in partes:
        proveedor, _, nombre = parte.partition("/")
        proveedor, nombre = proveedor.strip().lower(), nombre.strip()
        if proveedor not in PROVEEDORES or not nombre:
            raise ValueError(f"MODELOS_IA: '{parte}' no es válido. Formato: proveedor/modelo, "
                             f"con proveedor en {', '.join(PROVEEDORES)}.")
        modelos.append(Modelo(proveedor, nombre))
    return modelos


def _setting(clave: str) -> str:
    from src.services.secrets_helper import get_setting
    return get_setting(clave)


def _numero(clave: str, por_defecto: float) -> float:
    try:
        return float(_setting(clave) or por_defecto)
    except ValueError:
        return por_defecto


def clave_de(proveedor: str, leer: Callable[[str], str] = _setting) -> str:
    for nombre in CLAVES[proveedor]:
        valor = leer(nombre)
        if valor:
            return valor
    return ""


# ---------- Respuesta ----------
def json_de_respuesta(texto: str) -> Any:
    """JSON de la respuesta, aunque venga entre ```json ... ``` o con texto alrededor."""
    texto = (texto or "").strip()
    bloque = re.search(r"```(?:json)?\s*(.*?)```", texto, re.S)
    if bloque:
        texto = bloque.group(1).strip()
    try:
        return json.loads(texto)
    except ValueError:
        pass
    # Primer array u objeto completo dentro del texto
    for abre, cierra in (("[", "]"), ("{", "}")):
        i, j = texto.find(abre), texto.rfind(cierra)
        if 0 <= i < j:
            try:
                return json.loads(texto[i:j + 1])
            except ValueError:
                continue
    raise ValueError("la respuesta no es JSON válido")


def _error_http(proveedor: str, codigo: int, detalle: str) -> ErrorModelo:
    pasajero = codigo in (408, 425, 429) or codigo >= 500
    return ErrorModelo(f"{proveedor} HTTP {codigo}: {detalle[:160]}", pasajero, por_tiempo=codigo in (408, 504))


# ---------- Llamadas por proveedor ----------
def _llamar_gemini(modelo: Modelo, clave: str, prompt: str, timeout: float, rapido: bool) -> str:
    from google import genai
    from google.genai import types
    cliente = genai.Client(api_key=clave)
    try:
        respuesta = cliente.models.generate_content(
            model=modelo.nombre,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                thinking_config=types.ThinkingConfig(thinking_budget=0) if rapido else None,
                http_options=types.HttpOptions(timeout=int(timeout * 1000)),
            ),
        )
    except Exception as e:
        texto = str(e)
        codigo = re.match(r"\s*(\d{3})\b", texto)
        if codigo:
            raise _error_http("gemini", int(codigo.group(1)), texto) from e
        # Tiempo agotado o error de red: pasajero
        por_tiempo = "timeout" in (type(e).__name__ + texto).lower()
        raise ErrorModelo(f"gemini: {type(e).__name__}: {texto[:160]}", pasajero=True, por_tiempo=por_tiempo) from e
    return respuesta.text or ""


MAX_TOKENS_SALIDA = 8192  # con el valor por defecto (2048) los modelos que razonan se quedan sin respuesta


def _leer_con_plazo(r, plazo: float, proveedor: str, total: float) -> bytes:
    """
    Cuerpo de la respuesta con un tiempo TOTAL máximo. El timeout de requests solo mide
    el silencio entre bytes, y OpenRouter manda espacios de "sigo procesando" mientras
    el modelo piensa: sin esto, una llamada con 60 s de límite tardó 278 s (18/12/2026).
    """
    limite = time.monotonic() + plazo
    partes = []
    try:
        for parte in r.iter_content(chunk_size=8192):
            partes.append(parte)
            if time.monotonic() > limite:
                raise ErrorModelo(f"{proveedor}: tiempo agotado ({total:.0f} s)", pasajero=True, por_tiempo=True)
    finally:
        r.close()
    return b"".join(partes)


def _llamar_openai(modelo: Modelo, clave: str, prompt: str, timeout: float, rapido: bool) -> str:
    proveedor = modelo.proveedor
    inicio = time.monotonic()
    try:
        r = requests.post(
            URLS_OPENAI[proveedor],
            headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json"},
            json={"model": modelo.nombre, "temperature": 0, "max_tokens": MAX_TOKENS_SALIDA,
                  "messages": [{"role": "user", "content": prompt + "\n\nRespondé SOLO con el JSON, sin texto alrededor."}]},
            timeout=(10, timeout),
            stream=True,
        )
        cuerpo = _leer_con_plazo(r, max(0.0, timeout - (time.monotonic() - inicio)), proveedor, timeout)
    except requests.RequestException as e:
        raise ErrorModelo(f"{proveedor}: {type(e).__name__}", pasajero=True,
                          por_tiempo=isinstance(e, requests.Timeout)) from e
    if r.status_code != 200:
        raise _error_http(proveedor, r.status_code, cuerpo.decode("utf-8", "replace"))
    try:
        eleccion = json.loads(cuerpo)["choices"][0]
        texto = eleccion["message"].get("content") or ""
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise ErrorModelo(f"{proveedor}: respuesta con otro formato", pasajero=True) from e
    if eleccion.get("finish_reason") == "length":
        raise ErrorModelo(f"{proveedor}: respuesta cortada por largo", pasajero=False)
    if not texto.strip():
        raise ErrorModelo(f"{proveedor}: respuesta vacía", pasajero=True)
    return texto


LLAMADAS = {"gemini": _llamar_gemini, **{p: _llamar_openai for p in URLS_OPENAI}}


# ---------- Cadena ----------
class CadenaModelos:
    def __init__(self, modelos: Optional[List[Modelo]] = None, rapido: bool = False,
                 medidor: Optional[Callable[[Dict[str, Any]], None]] = None,
                 leer: Callable[[str], str] = _setting, llamadas: Optional[Dict[str, Callable]] = None,
                 reloj: Callable[[], float] = time.monotonic):
        """
        rapido: True en la app (el usuario espera): timeout corto, plazo total y Gemini sin razonamiento.
        medidor: recibe un dict por intento (para guardar en llamadas_ia). Si falla, se ignora.
        leer / llamadas / reloj: para tests.
        """
        self.modelos = modelos if modelos is not None else leer_lista(leer("MODELOS_IA"), leer("GEMINI_MODEL"))
        self.rapido = rapido
        self.medidor = medidor
        self._leer = leer
        self._llamadas = llamadas or LLAMADAS
        self._reloj = reloj
        self.timeout = _numero("IA_TIMEOUT_APP", TIMEOUT_APP) if rapido else _numero("IA_TIMEOUT_BOT", TIMEOUT_BOT)
        self.plazo = _numero("IA_PLAZO_APP", PLAZO_APP) if rapido else None

    def disponibles(self) -> List[Modelo]:
        """Modelos de la lista que tienen su clave configurada."""
        return [m for m in self.modelos if clave_de(m.proveedor, self._leer)]

    def activa(self) -> bool:
        return bool(self.disponibles())

    def _medir(self, **datos) -> None:
        if self.medidor is None:
            return
        try:
            self.medidor({"modo": "app" if self.rapido else "bot", **datos})
        except Exception as e:  # la medición nunca rompe una carga
            print(f"[WARN] No se pudo guardar la medición de la IA: {e}")

    def generar_json(self, prompt: str, tarea: str = "movimientos") -> Any:
        """JSON de la primera respuesta válida de la cadena. Si todos fallan, RuntimeError con cada causa."""
        disponibles = self.disponibles()
        if not disponibles:
            faltan = ", ".join(sorted({CLAVES[m.proveedor][0] for m in self.modelos}))
            raise RuntimeError(f"No hay ningún modelo de IA con clave configurada (falta {faltan}).")

        inicio = self._reloj()
        causas = []
        for modelo in disponibles:
            for intento in (1, 2):
                if self.plazo is not None and self._reloj() - inicio >= self.plazo:
                    causas.append(f"{modelo.etiqueta}: sin tiempo (plazo de {self.plazo:.0f} s)")
                    raise RuntimeError("Ningún modelo respondió a tiempo. " + " | ".join(causas))
                t0 = self._reloj()
                json_valido = None
                try:
                    texto = self._llamadas[modelo.proveedor](
                        modelo, clave_de(modelo.proveedor, self._leer), prompt, self.timeout, self.rapido)
                    try:
                        datos = json_de_respuesta(texto)
                    except ValueError as e:
                        json_valido = False
                        raise ErrorModelo(f"{modelo.proveedor}: {e}", pasajero=True, json_valido=False) from e
                    json_valido = True
                    self._medir(proveedor=modelo.proveedor, modelo=modelo.nombre, tarea=tarea, intento=intento,
                                duracion_ms=int((self._reloj() - t0) * 1000), ok=True, json_valido=True, error=None)
                    if len(disponibles) > 1 and (modelo is not disponibles[0] or intento > 1):
                        print(f"[INFO] IA: respondió {modelo.etiqueta} (intento {intento}).")
                    return datos
                except ErrorModelo as e:
                    self._medir(proveedor=modelo.proveedor, modelo=modelo.nombre, tarea=tarea, intento=intento,
                                duracion_ms=int((self._reloj() - t0) * 1000), ok=False,
                                json_valido=e.json_valido if e.json_valido is not None else json_valido,
                                error=str(e)[:200])
                    causas.append(f"{modelo.etiqueta} (intento {intento}): {e}")
                    print(f"[WARN] IA: {modelo.etiqueta} falló (intento {intento}): {e}")
                    if not e.pasajero:
                        break  # error permanente (clave, modelo inexistente): no tiene sentido reintentar
                    if self.rapido and e.por_tiempo:
                        break  # en la app, esperar otra vez al mismo modelo lento es peor que probar el siguiente
        raise RuntimeError("Ningún modelo respondió. " + " | ".join(causas))
