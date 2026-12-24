"""Tests del chequeo diario de modelos de IA (sin red: los modelos están simulados)."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import chequeo_ia  # noqa: E402
from src.logic.chequeo_ia import FRASES, Resultado, chequear_modelo, evaluar, listas_sin_aprobados  # noqa: E402
from src.logic.modelos_ia import Modelo  # noqa: E402

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def correcta():
    """La respuesta perfecta, como la devolvería el parser."""
    res = []
    for i, f in enumerate(FRASES):
        res.append({"id": i, "descripcion": f.texto.title(), "amount": f.monto, "categoria": f.categoria,
                    "tipo": f.tipo, "is_investment": bool(f.tipo_activo), "tipo_activo": f.tipo_activo})
    return res


def indice(texto):
    return next(i for i, f in enumerate(FRASES) if f.texto == texto)


# ---------- Las frases ----------
def test_hay_frases_con_lucas_y_con_k_para_atrapar_errores_de_mil():
    textos = [f.texto for f in FRASES]
    assert any("lucas" in t for t in textos)
    assert any(re.search(r"\d+(,\d+)?k\b", t) for t in textos)
    assert any(f.tipo_activo for f in FRASES) and any(f.tipo == "Ingreso" for f in FRASES)


# ---------- Evaluación ----------
def test_respuesta_perfecta_no_tiene_fallas():
    assert evaluar(correcta()) == []


@pytest.mark.parametrize("monto", [15, 15000000, 15000.5, -15000, "15 lucas", None])
def test_el_monto_tiene_que_coincidir_exacto_y_positivo(monto):
    res = correcta()
    res[indice("súper 15 lucas")]["amount"] = monto
    fallas = evaluar(res)
    assert len(fallas) == 1 and "monto" in fallas[0] and "súper 15 lucas" in fallas[0]


def test_monto_como_texto_numerico_vale():
    res = correcta()
    res[indice("súper 15 lucas")]["amount"] = "15000"
    assert evaluar(res) == []


def test_k_con_decimales():
    res = correcta()
    res[indice("uber 4,5k")]["amount"] = 4.5
    assert "esperado 4500" in evaluar(res)[0]


def test_categoria_tipo_y_activo():
    res = correcta()
    res[indice("farmacia 7500")]["categoria"] = "Varios"
    res[indice("cobré el sueldo 850000")]["tipo"] = "Gasto"
    res[indice("compré 100 dólares blue")]["tipo_activo"] = "Dolar Oficial"
    res[indice("luz 32 lucas")]["is_investment"] = True
    fallas = " | ".join(evaluar(res))
    assert "categoría 'Varios'" in fallas and "tipo 'Gasto'" in fallas
    assert "activo 'Dolar Oficial'" in fallas and "lo tomó como inversión" in fallas


def test_faltan_respuestas_o_vienen_mal():
    res = correcta()
    del res[0]
    assert evaluar(res) == [f"[0] {FRASES[0].texto}: sin respuesta"]
    assert evaluar({"no": "lista"}) == ["la respuesta no es una lista"]
    assert len(evaluar([])) == len(FRASES)


# ---------- Un modelo ----------
class Parser:
    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.items = respuesta, error, None

    def parse_batch(self, items):
        self.items = items
        if self.error:
            raise self.error
        return self.respuesta


def leer_con_claves(clave):
    return "clave" if clave in ("GEMINI_API_KEY", "GROQ_API_KEY") else ""


def test_modelo_que_acierta_todo_aprueba_y_recibe_todas_las_frases_juntas():
    parser = Parser(correcta())
    r = chequear_modelo(Modelo("gemini", "x"), "bot", lambda cadena: parser, leer_con_claves)
    assert r.aprobado and (r.aciertos, r.total) == (len(FRASES), len(FRASES)) and r.segundos is not None
    assert [it["texto"] for it in parser.items] == [f.texto for f in FRASES]   # una sola llamada


def test_modelo_que_multiplica_por_mil_no_aprueba():
    res = correcta()
    for r in res:
        r["amount"] = r["amount"] * 1000
    r = chequear_modelo(Modelo("groq", "x"), "app", lambda cadena: Parser(res), leer_con_claves)
    assert not r.aprobado and r.aciertos == 0 and r.error is None


def test_modelo_que_no_responde_o_sin_clave():
    r = chequear_modelo(Modelo("groq", "x"), "bot", lambda c: Parser(error=RuntimeError("Ningún modelo respondió")),
                        leer_con_claves)
    assert not r.aprobado and "Ningún modelo respondió" in r.error
    r = chequear_modelo(Modelo("openrouter", "x"), "bot", lambda c: pytest.fail("no debe llamar"), leer_con_claves)
    assert r.error == "sin clave"
    r = chequear_modelo(Modelo("gemini", "x"), "bot", lambda c: Parser([]), leer_con_claves)
    assert "vacía" in r.error


def test_la_cadena_de_prueba_tiene_un_solo_modelo_y_el_modo_correcto():
    vistas = []
    chequear_modelo(Modelo("gemini", "x"), "app", lambda cadena: vistas.append(cadena) or Parser(correcta()),
                    leer_con_claves)
    assert [m.etiqueta for m in vistas[0].modelos] == ["gemini/x"] and vistas[0].rapido


# ---------- Resumen y resultado del job ----------
def test_solo_falla_el_job_si_en_una_lista_no_aprobo_nadie():
    ok = Resultado("gemini/a", "bot", aciertos=len(FRASES))
    mal = Resultado("groq/b", "bot", aciertos=3)
    app_mal = Resultado("groq/b", "app", error="sin clave", aciertos=0)
    assert listas_sin_aprobados([ok, mal]) == []
    assert listas_sin_aprobados([ok, mal, app_mal]) == ["app"]
    tabla = chequeo_ia.resumen_markdown([ok, app_mal])
    assert "✅ aprobado" in tabla and "⚠️ sin clave" in tabla


# ---------- Reintento de errores pasajeros ----------

@pytest.mark.parametrize("error", [
    'Ningún modelo respondió. openrouter/z-ai/glm:free (intento 1): openrouter HTTP 429: "temporarily rate-limited"',
    "Ningún modelo respondió. groq/x (intento 2): groq HTTP 503: overloaded",
    "Ningún modelo respondió. gemini/x (intento 1): gemini: ServerError: 504 DEADLINE_EXCEEDED",
    "Ningún modelo respondió. gemini/x (intento 1): gemini: ClientError: 429 RESOURCE_EXHAUSTED",
    "Ningún modelo respondió. groq/x (intento 1): groq: tiempo agotado (300 s)",
    "Ningún modelo respondió a tiempo. gemini/x: sin tiempo (plazo de 25 s)",
    "Ningún modelo respondió. cerebras/x (intento 1): cerebras: ReadTimeout",
])
def test_errores_pasajeros(error):
    assert chequeo_ia.es_error_pasajero(error)
    assert Resultado("m", "bot", error=error).pasajero


@pytest.mark.parametrize("error", [
    "sin clave",
    "respuesta vacía o con otro formato",
    "Ningún modelo respondió. groq/x (intento 1): groq HTTP 401: invalid api key",
    "Ningún modelo respondió. gemini/x (intento 1): gemini: ClientError: 404 NOT_FOUND model",
    "Ningún modelo respondió. groq/x (intento 1): groq: respuesta cortada por largo",
])
def test_errores_que_no_se_reintentan(error):
    assert not Resultado("m", "bot", error=error).pasajero


def test_respondio_mal_no_es_pasajero():
    assert not Resultado("m", "bot", aciertos=3).pasajero          # 3/8 sin error: falla de verdad
    assert not Resultado("m", "bot", aciertos=len(FRASES)).pasajero


def test_reintenta_una_sola_vez_y_solo_los_pasajeros():
    ok = Resultado("a", "bot", aciertos=len(FRASES))
    mal = Resultado("b", "bot", aciertos=3)
    limite = Resultado("c", "bot", error="openrouter HTTP 429: rate-limited")
    app_lento = Resultado("c", "app", error="groq: tiempo agotado (12 s)")
    esperas, probados = [], []

    def probar(r):
        probados.append((r.modo, r.modelo))
        return Resultado(r.modelo, r.modo, aciertos=len(FRASES)) if r.modo == "bot" else \
            Resultado(r.modelo, r.modo, error="groq: tiempo agotado (12 s)")

    nuevos = chequeo_ia.reintentar_pasajeros([ok, mal, limite, app_lento], probar, esperas.append, segundos=120)
    assert esperas == [120]                                    # una sola espera para todos
    assert probados == [("bot", "c"), ("app", "c")]            # el que respondió mal no se reintenta
    assert [r.aprobado for r in nuevos] == [True, False, True, False]
    assert [r.reintentado for r in nuevos] == [False, False, True, True]
    tabla = chequeo_ia.resumen_markdown(nuevos)
    assert "✅ aprobado (en el reintento)" in tabla and "tiempo agotado (12 s) (en el reintento)" in tabla


def test_sin_pasajeros_no_espera(monkeypatch):
    monkeypatch.setenv("CHEQUEO_ESPERA_REINTENTO", "5")
    esperas = []
    res = [Resultado("a", "bot", aciertos=len(FRASES)), Resultado("b", "bot", error="sin clave")]
    assert chequeo_ia.reintentar_pasajeros(res, pytest.fail, esperas.append) == res and esperas == []
    res.append(Resultado("c", "bot", error="groq HTTP 500: x"))
    chequeo_ia.reintentar_pasajeros(res, lambda r: Resultado(r.modelo, r.modo), esperas.append)
    assert esperas == [5.0]                                    # la espera se cambia con la variable


def test_la_espera_por_defecto_entra_en_el_tiempo_del_job():
    with open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "chequeo_ia.yml"),
              encoding="utf-8") as f:
        minutos = int(re.search(r"timeout-minutes:\s*(\d+)", f.read()).group(1))
    assert chequeo_ia.ESPERA_REINTENTO <= 180 and minutos >= 30


# ---------- Workflow ----------
def test_workflow_solo_a_mano_y_horario_en_utc_antes_del_bot():
    texto = open(os.path.join(RAIZ, ".github", "workflows", "chequeo_ia.yml"), encoding="utf-8").read()
    bot = open(os.path.join(RAIZ, ".github", "workflows", "financial_bot.yml"), encoding="utf-8").read()
    activas = [l for l in texto.splitlines() if not l.lstrip().startswith("#")]
    assert any(l.strip().startswith("workflow_dispatch") for l in activas)
    crons = [re.search(r"cron:\s*'([^']+)'", l).group(1) for l in activas if "cron:" in l]
    # Hasta el 25/12/2026 no hay horario. Cuando se active: 00:00 UTC (21 h en Argentina),
    # antes del bot (03:00 UTC, 00 h en Argentina).
    assert crons in ([], ["0 0 * * *"])
    assert "cron: '0 3 * * *'" in bot
    assert "cron: '0 0 * * *'" in texto   # el horario previsto queda escrito (comentado)


def test_workflow_por_push_solo_en_su_rama():
    texto = open(os.path.join(RAIZ, ".github", "workflows", "chequeo_ia.yml"), encoding="utf-8").read()
    activas = "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))
    bloque = re.search(r"push:\s*\n\s*branches:\s*\n((?:\s*-\s*\S+\s*\n)+)", activas)
    assert bloque, "falta el disparador por push"
    ramas = re.findall(r"-\s*(\S+)", bloque.group(1))
    assert ramas == ["chequeo-ia-diario"]           # nunca main ni otra rama


# ---------- El log no muestra contenido privado ----------
PRIVADO = "Regla secreta: 'gambas' son cien pesos argentinos"


def test_limpiar_tapa_lo_privado_y_recorta():
    assert chequeo_ia.limpiar(f"groq HTTP 400: {PRIVADO} etc", [PRIVADO]) == "groq HTTP 400: [contenido privado] etc"
    assert len(chequeo_ia.limpiar("x" * 500, [])) == chequeo_ia.MAX_ERROR + 1


def test_lo_que_imprime_la_cadena_y_el_error_salen_limpios(capsys):
    class ParserQueImprime:
        def parse_batch(self, items):
            print(f"[WARN] IA: groq/x falló (intento 1): eco del pedido: {PRIVADO}")
            raise RuntimeError(f"Ningún modelo respondió. groq HTTP 400: {PRIVADO}")
    r = chequear_modelo(Modelo("groq", "x"), "bot", lambda c: ParserQueImprime(), leer_con_claves,
                        fragmentos=[PRIVADO])
    assert capsys.readouterr().out == ""                       # nada sale directo al log
    assert PRIVADO not in r.error and "[contenido privado]" in r.error
    assert r.log and all(PRIVADO not in l for l in r.log)


def test_un_valor_obtenido_largo_se_recorta():
    res = correcta()
    res[0]["categoria"] = "x" * 300
    falla = evaluar(res)[0]
    assert len(falla) < 150 and "…" in falla


def test_fragmentos_privados_toma_las_lineas_del_contenido_privado(monkeypatch):
    from src.logic import private_content
    monkeypatch.setattr(private_content, "_load",
                        lambda var, *a: (PRIVADO + "\ncorta", f"privado (variable {var})"))
    frag = chequeo_ia.fragmentos_privados()
    assert PRIVADO in frag and "corta" not in frag             # las líneas muy cortas no se tapan (darían falsos positivos)



# ---------- Aviso si la lista de la app llega vacía ----------

def correr_script(monkeypatch, tmp_path, lista_app):
    import importlib.util
    spec = importlib.util.spec_from_file_location("script_chequeo", os.path.join(RAIZ, "scripts", "chequeo_ia.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    resumen = tmp_path / "resumen.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumen))
    valores = {"MODELOS_IA": "groq/x", "MODELOS_IA_APP": lista_app, "GEMINI_MODEL": ""}
    monkeypatch.setattr(script, "get_setting", lambda clave: valores.get(clave, ""))
    monkeypatch.setattr(script, "fragmentos_privados", lambda: [])
    monkeypatch.setattr(script, "chequear_modelo",
                        lambda m, modo, *a, **k: Resultado(m.etiqueta, modo, aciertos=len(FRASES)))
    codigo = script.main([])
    return codigo, resumen.read_text(encoding="utf-8")


def test_lista_de_la_app_vacia_avisa_en_el_resumen(monkeypatch, tmp_path, capsys):
    codigo, resumen = correr_script(monkeypatch, tmp_path, "")
    assert codigo == 0                                         # avisa, no pone el job en rojo
    assert "La lista de la app llegó vacía" in resumen and resumen.index("vacía") < resumen.index("| Modo")
    assert "::warning::La lista de la app llegó vacía" in capsys.readouterr().out


def test_lista_de_la_app_cargada_no_avisa_y_suma_filas_app(monkeypatch, tmp_path):
    codigo, resumen = correr_script(monkeypatch, tmp_path, "gemini/y")
    assert codigo == 0 and "vacía" not in resumen
    assert "| app | `gemini/y` |" in resumen and "| bot | `groq/x` |" in resumen
