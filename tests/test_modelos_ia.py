"""Tests de la cadena de modelos con respaldo y de los avisos de salud (Paso 4b). Sin red."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import modelos_ia, salud_ia  # noqa: E402
from src.logic.modelos_ia import CadenaModelos, ErrorModelo, Modelo, json_de_respuesta, leer_lista  # noqa: E402

CLAVES = {"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "CEREBRAS_API_KEY": "c"}
OK = '[{"id": 0}]'


class Reloj:
    """Reloj falso: cada llamada simulada avanza los segundos que se le indiquen."""
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def cadena(lista, respuestas, claves=CLAVES, rapido=False, reloj=None, medidor=None):
    """respuestas: {proveedor: [texto | ErrorModelo | (segundos, texto)]}, se consumen en orden."""
    llamados = []
    reloj = reloj or Reloj()

    def llamar(modelo, clave, prompt, timeout, rapido_):
        llamados.append(modelo.etiqueta)
        r = respuestas[modelo.proveedor].pop(0)
        if isinstance(r, tuple):
            reloj.t += r[0]
            r = r[1]
        if isinstance(r, Exception):
            raise r
        return r

    c = CadenaModelos(leer_lista(lista), rapido=rapido, medidor=medidor, leer=lambda k: claves.get(k, ""),
                      llamadas={p: llamar for p in modelos_ia.PROVEEDORES}, reloj=reloj)
    return c, llamados


# ---------- Lista ----------
def test_lista_en_orden_con_coma_o_linea_y_modelos_con_barra():
    assert leer_lista("gemini/a, groq/b\nopenrouter/meta-llama/c:free") == [
        Modelo("gemini", "a"), Modelo("groq", "b"), Modelo("openrouter", "meta-llama/c:free")]


def test_lista_vacia_usa_gemini_como_antes():
    assert leer_lista("", "gemini-x") == [Modelo("gemini", "gemini-x")]
    assert leer_lista("") == [Modelo("gemini", modelos_ia.MODELO_GEMINI_POR_DEFECTO)]


@pytest.mark.parametrize("texto", ["chatgpt/x", "groq", "groq/"])
def test_lista_con_errores_avisa(texto):
    with pytest.raises(ValueError, match="MODELOS_IA"):
        leer_lista(texto)


# ---------- Respaldo y reintento ----------
def test_si_el_primero_responde_no_se_llama_a_los_demas():
    c, llamados = cadena("gemini/a, groq/b", {"gemini": [OK]})
    assert c.generar_json("p") == [{"id": 0}] and llamados == ["gemini/a"]


def test_error_pasajero_se_reintenta_una_vez_y_despues_pasa_al_siguiente():
    caido = ErrorModelo("503", pasajero=True)
    c, llamados = cadena("gemini/a, groq/b", {"gemini": [caido, caido], "groq": [OK]})
    assert c.generar_json("p") == [{"id": 0}]
    assert llamados == ["gemini/a", "gemini/a", "groq/b"]


def test_el_reintento_puede_salvar_la_llamada():
    c, llamados = cadena("gemini/a, groq/b", {"gemini": [ErrorModelo("503", pasajero=True), OK]})
    assert c.generar_json("p") == [{"id": 0}] and llamados == ["gemini/a", "gemini/a"]


def test_en_la_app_un_tiempo_agotado_pasa_directo_al_siguiente_y_en_el_bot_se_reintenta():
    lento = ErrorModelo("504", pasajero=True, por_tiempo=True)
    app, llamados_app = cadena("gemini/a, groq/b", {"gemini": [lento, OK], "groq": [OK]}, rapido=True)
    app.generar_json("p")
    assert llamados_app == ["gemini/a", "groq/b"]
    bot, llamados_bot = cadena("gemini/a, groq/b", {"gemini": [lento, OK], "groq": [OK]}, rapido=False)
    bot.generar_json("p")
    assert llamados_bot == ["gemini/a", "gemini/a"]


@pytest.mark.parametrize("status,por_tiempo", [(504, True), (408, True), (503, False), (429, False)])
def test_que_errores_http_son_por_tiempo(status, por_tiempo):
    assert modelos_ia._error_http("x", status, "").por_tiempo is por_tiempo


def test_error_permanente_pasa_directo_al_siguiente():
    c, llamados = cadena("gemini/a, groq/b", {"gemini": [ErrorModelo("404", pasajero=False)], "groq": [OK]})
    c.generar_json("p")
    assert llamados == ["gemini/a", "groq/b"]


def test_json_roto_cuenta_como_falla_pasajera():
    c, llamados = cadena("gemini/a, groq/b", {"gemini": ["no es json", "tampoco"], "groq": [OK]})
    assert c.generar_json("p") == [{"id": 0}]
    assert llamados == ["gemini/a", "gemini/a", "groq/b"]


def test_modelo_sin_clave_se_saltea():
    c, llamados = cadena("openrouter/x, groq/b", {"groq": [OK]})
    assert c.generar_json("p") == [{"id": 0}] and llamados == ["groq/b"]


def test_sin_ninguna_clave_dice_cual_falta():
    c, _ = cadena("groq/b", {}, claves={})
    assert not c.activa()
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        c.generar_json("p")


def test_si_todos_fallan_el_error_trae_cada_causa():
    c, _ = cadena("gemini/a, groq/b", {"gemini": [ErrorModelo("404 gem", False)],
                                       "groq": [ErrorModelo("401 groq", False)]})
    with pytest.raises(RuntimeError, match="404 gem.*401 groq"):
        c.generar_json("p")


def test_en_la_app_el_plazo_total_corta_la_cadena(monkeypatch):
    monkeypatch.setattr(modelos_ia, "_setting", lambda k: "")
    reloj = Reloj()
    lento = (25, ErrorModelo("503 lento", pasajero=True))
    c, llamados = cadena("gemini/a, groq/b, cerebras/c", {"gemini": [lento, lento], "groq": [OK], "cerebras": [OK]},
                         rapido=True, reloj=reloj)
    with pytest.raises(RuntimeError, match="a tiempo"):
        c.generar_json("p")
    assert llamados == ["gemini/a", "gemini/a"]  # 50 s > plazo de 40 s: no se prueba otro modelo


# ---------- Medición ----------
def test_mide_cada_intento_sin_textos_del_usuario():
    medidas = []
    reloj = Reloj()
    c, _ = cadena("gemini/a, groq/b", {"gemini": [(3, "roto"), (2, ErrorModelo("503", True))], "groq": [(1, OK)]},
                  reloj=reloj, medidor=medidas.append, rapido=False)
    c.generar_json("texto privado del usuario", tarea="movimientos")
    assert [(m["proveedor"], m["intento"], m["ok"], m["json_valido"], m["duracion_ms"]) for m in medidas] == [
        ("gemini", 1, False, False, 3000), ("gemini", 2, False, None, 2000), ("groq", 1, True, True, 1000)]
    assert all(m["modo"] == "bot" and m["tarea"] == "movimientos" for m in medidas)
    assert "texto privado" not in str(medidas)


def test_si_la_medicion_falla_la_carga_sigue():
    def medidor_roto(_):
        raise ConnectionError("base caída")
    c, _ = cadena("gemini/a", {"gemini": [OK]}, medidor=medidor_roto, rapido=True)
    assert c.generar_json("p") == [{"id": 0}]


# ---------- Respuestas y proveedores ----------
@pytest.mark.parametrize("texto", ['[{"id": 0}]', '```json\n[{"id": 0}]\n```', 'Acá está:\n[{"id": 0}]\nListo.'])
def test_json_de_respuesta_tolera_bloques_y_texto(texto):
    assert json_de_respuesta(texto) == [{"id": 0}]


def test_json_de_respuesta_roto_es_error():
    with pytest.raises(ValueError):
        json_de_respuesta("nada que ver")


class FakeResp:
    """Respuesta HTTP leída por partes (stream=True). `pausa` = segundos que avanza el reloj por parte."""
    def __init__(self, status, payload=None, text="", partes=None):
        import json as _json
        self.status_code = status
        cuerpo = _json.dumps(payload).encode() if payload is not None else text.encode()
        self.partes = partes if partes is not None else [cuerpo]
        self.cerrada = False

    def iter_content(self, chunk_size):
        yield from self.partes

    def close(self):
        self.cerrada = True


def respuesta_openai(contenido, finish="stop"):
    return {"choices": [{"message": {"content": contenido}, "finish_reason": finish}]}


def test_proveedor_compatible_con_openai(monkeypatch):
    enviado = {}

    def post(url, headers, json, timeout, stream):
        enviado.update(url=url, headers=headers, body=json, timeout=timeout, stream=stream)
        return FakeResp(200, respuesta_openai(OK))
    monkeypatch.setattr(modelos_ia.requests, "post", post)
    texto = modelos_ia._llamar_openai(Modelo("groq", "m1"), "CLAVE", "prompt", 12, True)
    assert texto == OK
    assert enviado["url"].startswith("https://api.groq.com/") and enviado["timeout"] == (10, 12)
    assert enviado["stream"] and enviado["body"]["max_tokens"] == modelos_ia.MAX_TOKENS_SALIDA
    assert enviado["headers"]["Authorization"] == "Bearer CLAVE" and enviado["body"]["model"] == "m1"


def test_el_plazo_es_total_aunque_lleguen_espacios_de_espera(monkeypatch):
    """OpenRouter manda espacios mientras el modelo piensa: el límite tiene que cortar igual."""
    reloj = [0.0]
    monkeypatch.setattr(modelos_ia.time, "monotonic", lambda: reloj[0])

    def partes():
        for _ in range(100):
            reloj[0] += 10  # 10 s por cada espacio de espera
            yield b" "
    resp = FakeResp(200, partes=partes())
    monkeypatch.setattr(modelos_ia.requests, "post", lambda *a, **k: resp)
    with pytest.raises(ErrorModelo, match=r"tiempo agotado \(60 s\)") as e:
        modelos_ia._llamar_openai(Modelo("openrouter", "m"), "k", "p", 60, True)
    assert e.value.pasajero and resp.cerrada and reloj[0] <= 70


@pytest.mark.parametrize("contenido,finish,mensaje,pasajero", [
    ("", "stop", "vacía", True),
    ('[{"id": 0', "length", "cortada", False),
])
def test_respuesta_vacia_o_cortada_es_error(monkeypatch, contenido, finish, mensaje, pasajero):
    monkeypatch.setattr(modelos_ia.requests, "post", lambda *a, **k: FakeResp(200, respuesta_openai(contenido, finish)))
    with pytest.raises(ErrorModelo, match=mensaje) as e:
        modelos_ia._llamar_openai(Modelo("groq", "m"), "k", "p", 5, False)
    assert e.value.pasajero is pasajero


@pytest.mark.parametrize("status,pasajero", [(429, True), (503, True), (401, False), (404, False)])
def test_errores_http_pasajeros_y_permanentes(monkeypatch, status, pasajero):
    monkeypatch.setattr(modelos_ia.requests, "post", lambda *a, **k: FakeResp(status, text="detalle"))
    with pytest.raises(ErrorModelo) as e:
        modelos_ia._llamar_openai(Modelo("cerebras", "m"), "k", "p", 5, False)
    assert e.value.pasajero is pasajero and str(status) in str(e.value)


def test_tiempo_agotado_es_pasajero(monkeypatch):
    def post(*a, **k):
        raise modelos_ia.requests.Timeout("lento")
    monkeypatch.setattr(modelos_ia.requests, "post", post)
    with pytest.raises(ErrorModelo) as e:
        modelos_ia._llamar_openai(Modelo("openrouter", "m"), "k", "p", 5, False)
    assert e.value.pasajero


# ---------- Avisos del panel de admin ----------
def fila(modelo, periodo, llamadas, errores=0, json_invalido=0, mediana_ms=2000):
    proveedor, _, nombre = modelo.partition("/")
    return dict(proveedor=proveedor, modelo=nombre, periodo=periodo, llamadas=llamadas,
                errores=errores, json_invalido=json_invalido, mediana_ms=mediana_ms)


def test_sin_cambios_no_hay_avisos():
    assert salud_ia.avisos([fila("gemini/a", "ultimas_24h", 20, 1), fila("gemini/a", "previos_7d", 100, 5)]) == []


def test_avisa_cuando_falla_mas_que_antes():
    avisos = salud_ia.avisos([fila("gemini/a", "ultimas_24h", 10, 4), fila("gemini/a", "previos_7d", 100, 5)])
    assert len(avisos) == 1 and "40%" in avisos[0] and "antes 5%" in avisos[0]


def test_avisa_cuando_tarda_el_doble():
    avisos = salud_ia.avisos([fila("gemini/a", "ultimas_24h", 10, mediana_ms=12000),
                              fila("gemini/a", "previos_7d", 100, mediana_ms=4000)])
    assert len(avisos) == 1 and "12.0 s" in avisos[0]


def test_avisa_json_invalido_y_umbrales_sin_historia():
    avisos = salud_ia.avisos([fila("groq/b", "ultimas_24h", 10, errores=3, json_invalido=2, mediana_ms=16000)])
    assert len(avisos) == 3


def test_con_pocas_llamadas_no_avisa():
    assert salud_ia.avisos([fila("groq/b", "ultimas_24h", 3, errores=3)]) == []
