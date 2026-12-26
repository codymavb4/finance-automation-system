"""
Cadena de modelos de IA con respaldo (Fase 3, Paso 4b).

La lista sale del secret MODELOS_IA, en orden de preferencia, "proveedor/modelo"
separados por coma o por línea:

    MODELOS_IA = "gemini/gemini-3.8-flash, groq/<modelo>, cerebras/<modelo>, openrouter/<org>/<modelo>"

Cambiar de modelo es editar esa lista. Sin MODELOS_IA se usa solo Gemini
(GEMINI_MODEL o el modelo por defecto), como antes.

Desde la parte 2 de "IA que se repara sola", la cadena vive en la tabla modelos_ia (una por modo:
bot y app) y la acomoda el chequeo diario. La app y el bot la leen con usar_cadena_de(repo). Si la
base no responde: la app usa MODELOS_IA_APP (o MODELOS_IA si llega vacía) y el bot, MODELOS_IA.

Cada proveedor usa su clave: GEMINI_API_KEY (o GOOGLE_API_KEY), GROQ_API_KEY,
CEREBRAS_API_KEY, OPENROUTER_API_KEY. Un modelo sin clave se saltea.

Por cada modelo: una llamada con tiempo máximo y, si el error es pasajero
(caída, límite, tiempo agotado, JSON roto), un reintento. Si vuelve a fallar,
pasa al siguiente. En la app (modo rápido) un tiempo agotado pasa directo al
siguiente modelo, sin reintento, y hay además un plazo total.

Los tiempos son de punta a punta: cada intento corre en un hilo aparte y la
cadena lo espera como máximo lo que queda (el tiempo por llamada o el plazo
total, lo que venza antes). Si no terminó, sigue sin esperarlo; el hilo viejo
termina solo y su respuesta se descarta. requests no puede cortar mientras se
conecta (cada dirección tiene su propio límite), por eso el corte es desde afuera.

Cada intento se mide con `medidor` (tabla llamadas_ia), sin textos del usuario,
con la duración de la conexión (TCP + TLS) y la de la respuesta por separado.
"""
import json
import re
import threading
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
PLAZO_APP = 40.0     # total de la cadena en la app: corta también una llamada en curso
CONEXION = 4.0       # para conectarse (por dirección; el total lo pone el hilo)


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


# ---------- Fases de cada llamada (conexión / respuesta) ----------
_FASES = threading.local()  # cada intento corre en su hilo: las fases quedan en el dict de ese intento


def _anotar(clave: str, segundos: float) -> None:
    fases = getattr(_FASES, "d", None)
    if fases is not None:
        fases[clave] = int(segundos * 1000)


def _medir_conexiones() -> None:
    """Envuelve connect() de urllib3 (lo usa requests) para anotar cuánto tarda conectarse:
    DNS + TCP + TLS. Solo anota en los hilos de la cadena; el resto del programa no cambia."""
    from urllib3.connection import HTTPConnection, HTTPSConnection
    for clase in (HTTPConnection, HTTPSConnection):
        original = clase.__dict__.get("connect")
        if original is None or getattr(original, "_mide_fases", False):
            continue

        def connect(self, *a, _original=original, **k):
            t0 = time.monotonic()
            try:
                return _original(self, *a, **k)
            finally:
                _anotar("conexion_ms", time.monotonic() - t0)
        connect._mide_fases = True
        clase.connect = connect


_medir_conexiones()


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
    agotado = ErrorModelo(f"{proveedor}: tiempo agotado ({total:.0f} s)", pasajero=True, por_tiempo=True)
    partes = []
    try:
        # >= y antes de leer: si el límite ya pasó (respuesta que llegó tarde), corta aunque el
        # reloj no haya avanzado (en Windows avanza de a 15,6 ms y "ahora > límite" daba falso)
        if time.monotonic() >= limite:
            raise agotado
        for parte in r.iter_content(chunk_size=8192):
            partes.append(parte)
            if time.monotonic() >= limite:
                raise agotado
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
            timeout=(min(CONEXION, timeout), timeout),
            stream=True,
        )
        cuerpo = _leer_con_plazo(r, max(0.0, timeout - (time.monotonic() - inicio)), proveedor, timeout)
        fases = getattr(_FASES, "d", None)
        if fases is not None:  # la respuesta: desde que terminó de conectarse hasta el último byte
            fases["respuesta_ms"] = max(0, int((time.monotonic() - inicio) * 1000) - fases.get("conexion_ms", 0))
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
class _Vencido(Exception):
    """El intento no terminó dentro de la espera."""


def _con_espera(funcion: Callable[[], str], espera: float, fases: Dict[str, int]) -> str:
    """Corre `funcion` en un hilo y la espera como máximo `espera` segundos.
    Si no terminó, _Vencido: el hilo sigue solo (daemon) y su resultado se descarta."""
    listo = threading.Event()
    resultado: Dict[str, Any] = {}

    def trabajo():
        _FASES.d = fases
        try:
            resultado["texto"] = funcion()
        except BaseException as e:  # noqa: BLE001 - se re-lanza en el hilo de la cadena
            resultado["error"] = e
        finally:
            _FASES.d = None
            listo.set()

    threading.Thread(target=trabajo, daemon=True, name="llamada-ia").start()
    if not listo.wait(max(0.0, espera)):
        raise _Vencido()
    if "error" in resultado:
        raise resultado["error"]
    return resultado["texto"]


def _fases_de(fases: Dict[str, int]) -> Dict[str, Optional[int]]:
    """Columnas conexion_ms / respuesta_ms (None si no se llegó a medir, o si el proveedor no las da)."""
    return {"conexion_ms": fases.get("conexion_ms"), "respuesta_ms": fases.get("respuesta_ms")}


# La registran la app y el bot (usar_cadena_de): modo -> nombres "proveedor/modelo" de la base.
FUENTE_CADENA: Optional[Callable[[str], List[str]]] = None
CACHE_CADENA_SEG = 600.0     # la app no consulta la base en cada carga
ESPERA_SI_FALLA_SEG = 60.0   # si la base no respondió, no se la vuelve a probar en cada carga
_MEMORIA: Dict[str, Any] = {}   # modo -> (vence, nombres)


def olvidar_cadena() -> None:
    """La próxima carga vuelve a leer la cadena de la base (el panel la llama al cambiarla). En Streamlit
    Cloud es un solo proceso para todos los usuarios: el cambio vale enseguida para todos."""
    _MEMORIA.clear()


def usar_cadena_de(repo: Any, ttl: float = CACHE_CADENA_SEG, reloj: Callable[[], float] = time.monotonic) -> bool:
    """Que la cadena salga de la base (tabla modelos_ia), con un rato de memoria. False si el repo no la tiene."""
    global FUENTE_CADENA
    if not getattr(repo, "soporta_modelos_ia", False):
        FUENTE_CADENA = None
        return False
    memoria = _MEMORIA
    memoria.clear()

    def fuente(modo: str) -> List[str]:
        ahora = reloj()
        guardado = memoria.get(modo)
        if guardado and ahora < guardado[0]:
            return guardado[1]
        try:
            nombres = repo.cadena_modelos_ia(modo)
        except Exception as e:
            memoria[modo] = (ahora + ESPERA_SI_FALLA_SEG, [])
            print(f"[WARN] No se pudo leer la cadena de modelos de la base ({type(e).__name__}): se usa la variable.")
            return []
        memoria[modo] = (ahora + ttl, nombres)
        return nombres

    FUENTE_CADENA = fuente
    return True


def lista_activa(modo: str, leer: Callable[[str], str] = _setting) -> List[Modelo]:
    """La cadena del modo: la de la base y, si no hay o no responde, la variable de respaldo."""
    if FUENTE_CADENA is not None:
        try:
            nombres = FUENTE_CADENA(modo)
        except Exception as e:
            nombres = []
            print(f"[WARN] No se pudo leer la cadena de modelos ({type(e).__name__}): se usa la variable.")
        if nombres:
            try:
                return leer_lista(", ".join(nombres), leer("GEMINI_MODEL") or "")
            except ValueError as e:
                print(f"[WARN] La cadena de la base no es válida ({e}): se usa la variable.")
    texto = (leer("MODELOS_IA_APP") or "") if modo == "app" else ""
    return leer_lista(texto or leer("MODELOS_IA") or "", leer("GEMINI_MODEL") or "")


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
        self._modelos_fijos = modelos   # None: la cadena del modo, leída en cada uso (cambia sola)
        self.rapido = rapido
        self.medidor = medidor
        self._leer = leer
        self._llamadas = llamadas or LLAMADAS
        self._reloj = reloj
        self.timeout = _numero("IA_TIMEOUT_APP", TIMEOUT_APP) if rapido else _numero("IA_TIMEOUT_BOT", TIMEOUT_BOT)
        self.plazo = _numero("IA_PLAZO_APP", PLAZO_APP) if rapido else None

    @property
    def modelos(self) -> List[Modelo]:
        if self._modelos_fijos is not None:
            return self._modelos_fijos
        return lista_activa("app" if self.rapido else "bot", self._leer)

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
                fases: Dict[str, int] = {}
                restante = None if self.plazo is None else self.plazo - (t0 - inicio)
                corta_el_plazo = restante is not None and restante < self.timeout
                espera = restante if corta_el_plazo else self.timeout
                llamada = self._llamadas[modelo.proveedor]
                clave = clave_de(modelo.proveedor, self._leer)
                try:
                    try:
                        texto = _con_espera(lambda: llamada(modelo, clave, prompt, self.timeout, self.rapido),
                                            espera, fases)
                    except _Vencido:
                        fases = dict(fases)  # lo que alcanzó a medir (si hay conexión, la lenta fue la respuesta)
                        if corta_el_plazo:
                            self._medir(proveedor=modelo.proveedor, modelo=modelo.nombre, tarea=tarea, intento=intento,
                                        duracion_ms=int((self._reloj() - t0) * 1000), ok=False, json_valido=None,
                                        error=f"sin tiempo (plazo de {self.plazo:.0f} s)", **_fases_de(fases))
                            causas.append(f"{modelo.etiqueta}: sin tiempo (plazo de {self.plazo:.0f} s)")
                            raise RuntimeError("Ningún modelo respondió a tiempo. " + " | ".join(causas))
                        raise ErrorModelo(f"{modelo.proveedor}: tiempo agotado ({self.timeout:.0f} s)",
                                          pasajero=True, por_tiempo=True)
                    try:
                        datos = json_de_respuesta(texto)
                    except ValueError as e:
                        json_valido = False
                        raise ErrorModelo(f"{modelo.proveedor}: {e}", pasajero=True, json_valido=False) from e
                    json_valido = True
                    self._medir(proveedor=modelo.proveedor, modelo=modelo.nombre, tarea=tarea, intento=intento,
                                duracion_ms=int((self._reloj() - t0) * 1000), ok=True, json_valido=True, error=None,
                                **_fases_de(fases))
                    if len(disponibles) > 1 and (modelo is not disponibles[0] or intento > 1):
                        print(f"[INFO] IA: respondió {modelo.etiqueta} (intento {intento}).")
                    return datos
                except ErrorModelo as e:
                    self._medir(proveedor=modelo.proveedor, modelo=modelo.nombre, tarea=tarea, intento=intento,
                                duracion_ms=int((self._reloj() - t0) * 1000), ok=False,
                                json_valido=e.json_valido if e.json_valido is not None else json_valido,
                                error=str(e)[:200], **_fases_de(dict(fases)))
                    causas.append(f"{modelo.etiqueta} (intento {intento}): {e}")
                    print(f"[WARN] IA: {modelo.etiqueta} falló (intento {intento}): {e}")
                    if not e.pasajero:
                        break  # error permanente (clave, modelo inexistente): no tiene sentido reintentar
                    if self.rapido and e.por_tiempo:
                        break  # en la app, esperar otra vez al mismo modelo lento es peor que probar el siguiente
        raise RuntimeError("Ningún modelo respondió. " + " | ".join(causas))
