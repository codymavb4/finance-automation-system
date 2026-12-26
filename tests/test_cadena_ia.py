"""IA que se repara sola, parte 2: la cadena de modelos se acomoda sola (sin red ni base)."""
import importlib.util
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import pytest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

from src.data.base import FilaModelo  # noqa: E402
from src.logic import cadena_ia, candidatos_ia, modelos_ia  # noqa: E402
from src.logic.chequeo_ia import FRASES, Resultado  # noqa: E402

AHORA = datetime(2026, 12, 27, 3, 30, tzinfo=timezone.utc)
GLM, GEMINI, GROQ = "openrouter/z-ai/glm-5.3:free", "gemini/gemini-3.8-flash", "groq/openai/gpt-oss-120b"
C20, QWEN, GEMMA, NEMO = cadena_ia.CANDIDATOS


def bien(modelo, modo="bot"):
    return Resultado(modelo, modo, aciertos=len(FRASES))


def mal(modelo, modo="bot", error="HTTP 429 Too Many Requests", reintentado=True, aciertos=0):
    return Resultado(modelo, modo, aciertos=aciertos, error=error, reintentado=reintentado)


def cadena(*nombres, modo="bot"):
    filas, _ = cadena_ia.semilla(modo, nombres, "MODELOS_IA")
    return cadena_ia.agregar_candidatos(filas, [modo])


def fila(filas, modelo, modo="bot"):
    return next(f for f in filas if f.modo == modo and f.modelo == modelo)


def script(nombre):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(RAIZ, "scripts", f"{nombre}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------- Causa en palabras fijas ----------
@pytest.mark.parametrize("r, esperado", [
    (bien("g/x"), "aprobó 8/8"),
    (mal("g/x", error=None, aciertos=6), "respuesta incorrecta (6/8)"),
    (mal("g/x", error="groq/x: HTTP 429 rate limit 'súper 15 lucas'"), "HTTP 429"),
    (mal("g/x", error="503 UNAVAILABLE overloaded"), "HTTP 503"),
    (mal("g/x", error="HTTP 404: model_not_found"), "no existe"),
    (mal("g/x", error="The model has been decommissioned"), "no existe"),
    (mal("g/x", error="tiempo agotado (12 s)"), "demora"),
    (mal("g/x", error="sin clave"), "sin clave"),
    (mal("g/x", error="respuesta vacía o con otro formato"), "respuesta vacía o con otro formato"),
    (mal("g/x", error="algo raro con el texto del usuario"), "error"),
])
def test_causa_sin_textos(r, esperado):
    assert cadena_ia.causa(r) == esperado


# ---------- Semilla y orden ----------
def test_semilla_desde_la_variable_y_candidatos_aparte():
    filas = cadena(GLM, GEMINI, GROQ, GLM)
    assert cadena_ia.orden(filas, "bot") == [GLM, GEMINI, GROQ]          # sin repetidos
    assert [f.modelo for f in filas if f.estado == "candidato"] == list(cadena_ia.CANDIDATOS)
    _, cambios = cadena_ia.semilla("bot", [GLM], "MODELOS_IA")
    assert cambios[0].accion == "semilla" and "MODELOS_IA" in cambios[0].motivo


def test_un_candidato_que_ya_esta_en_la_cadena_no_se_duplica():
    filas = cadena(C20, GROQ)
    assert fila(filas, C20).estado == "activo" and sum(f.modelo == C20 for f in filas) == 1


# ---------- El que falla va al final; el que vuelve recupera su lugar ----------
def test_el_que_falla_en_el_reintento_pasa_al_final_sin_borrarse():
    filas, cambios, necesitan = cadena_ia.aplicar_resultados(
        cadena(GLM, GEMINI, GROQ), [mal(GLM), bien(GEMINI), bien(GROQ)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [GEMINI, GROQ, GLM]
    assert fila(filas, GLM).estado == "fallando" and fila(filas, GLM).fallas_seguidas == 1
    c, = cambios
    assert (c.accion, c.modelo, c.motivo) == ("al_final", GLM, "HTTP 429 también en el reintento")
    assert c.lista_antes == f"{GLM}, {GEMINI}, {GROQ}" and c.lista_despues == f"{GEMINI}, {GROQ}, {GLM}"
    assert necesitan == {"bot": [GLM]}


def test_respuesta_incorrecta_cuenta_como_falla_sin_reintento():
    filas, cambios, _ = cadena_ia.aplicar_resultados(
        cadena(GEMINI, GROQ), [mal(GEMINI, error=None, aciertos=7, reintentado=False), bien(GROQ)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI] and cambios[0].motivo == "respuesta incorrecta (7/8)"


def test_un_candidato_que_aprueba_entra_en_el_lugar_del_que_falla():
    filas, _, necesitan = cadena_ia.aplicar_resultados(cadena(GLM, GEMINI, GROQ), [mal(GLM), bien(GEMINI), bien(GROQ)], AHORA)
    filas, cambios = cadena_ia.colocar_candidatos(filas, "bot", necesitan["bot"], [bien(C20)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [C20, GEMINI, GROQ, GLM]
    c, = cambios
    assert (c.accion, c.modelo, c.reemplaza) == ("entra", C20, GLM) and c.motivo == f"aprobó 8/8, en lugar de {GLM}"


def test_si_vuelve_a_aprobar_recupera_su_lugar_y_el_suplente_vuelve_a_candidato():
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GLM, GEMINI, GROQ), [mal(GLM), bien(GEMINI), bien(GROQ)], AHORA)
    filas, _ = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20)], AHORA)
    filas, cambios, nec = cadena_ia.aplicar_resultados(
        filas, [bien(C20), bien(GEMINI), bien(GROQ), bien(GLM)], AHORA + timedelta(days=1))
    assert cadena_ia.orden(filas, "bot") == [GLM, GEMINI, GROQ]                       # la cadena no crece
    assert fila(filas, C20).estado == "candidato" and fila(filas, C20).posicion is None
    assert [(c.accion, c.modelo) for c in cambios] == [("vuelve", GLM), ("sale", C20)] and nec == {"bot": []}


def test_el_que_ya_estaba_al_final_y_sigue_fallando_no_genera_cambio():
    filas, _, _ = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM), bien(GROQ)], AHORA)
    filas, cambios, nec = cadena_ia.aplicar_resultados(filas, [bien(GROQ), mal(GLM)], AHORA)
    assert cambios == [] and fila(filas, GLM).fallas_seguidas == 2 and nec == {"bot": [GLM]}


def test_si_falla_el_suplente_vuelve_a_candidato_y_el_lugar_queda_libre():
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM), bien(GROQ)], AHORA)
    filas, _ = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20)], AHORA)
    filas, cambios, nec = cadena_ia.aplicar_resultados(filas, [mal(C20), bien(GROQ), mal(GLM)], AHORA)
    assert fila(filas, C20).estado == "candidato" and nec == {"bot": [GLM]}
    assert cambios[0].accion == "sale" and cambios[0].motivo.startswith("falló como suplente")


def test_si_no_aprueba_ninguno_no_se_cambia_nada():
    filas, cambios, nec = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM), mal(GROQ)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [GLM, GROQ] and cambios == [] and nec == {"bot": []}
    assert fila(filas, GLM).fallas_seguidas == 1                                  # pero queda anotado


def test_sin_clave_no_se_toca():
    filas, cambios, _ = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM, error="sin clave"), bien(GROQ)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [GLM, GROQ] and cambios == []


def test_no_existe_dos_dias_seguidos_sale_y_el_suplente_se_queda_con_el_lugar():
    no_existe = dict(error="HTTP 404 model_not_found")
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM, **no_existe), bien(GROQ)], AHORA)
    assert fila(filas, GLM).estado == "fallando"                                  # el primer día, al final
    filas, _ = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20)], AHORA)
    filas, cambios, nec = cadena_ia.aplicar_resultados(filas, [bien(C20), bien(GROQ), mal(GLM, **no_existe)], AHORA)
    assert fila(filas, GLM).estado == "fuera" and cadena_ia.orden(filas, "bot") == [C20, GROQ]
    assert fila(filas, C20).reemplaza is None and cambios[0].motivo.startswith("el proveedor dice que no existe")


def test_cada_modo_tiene_su_cadena():
    filas = cadena(GROQ, GEMINI) + cadena(GROQ, GEMINI, modo="app")
    filas, _, nec = cadena_ia.aplicar_resultados(
        filas, [bien(GROQ), bien(GEMINI), bien(GROQ, "app"), mal(GEMINI, "app", "503 UNAVAILABLE")], AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI] and cadena_ia.orden(filas, "app") == [GROQ, GEMINI]
    assert fila(filas, GEMINI, "app").estado == "fallando" and fila(filas, GEMINI).estado == "activo"
    assert nec == {"bot": [], "app": [GEMINI]}


def test_dos_que_fallan_dos_candidatos():
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GLM, GEMINI, GROQ), [mal(GLM), mal(GEMINI), bien(GROQ)], AHORA)
    filas, cambios = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20), bien(QWEN)], AHORA)
    assert cadena_ia.orden(filas, "bot") == [C20, QWEN, GROQ, GLM, GEMINI]
    assert [(c.modelo, c.reemplaza) for c in cambios] == [(C20, GLM), (QWEN, GEMINI)]


# ---------- Candidatos: solo gratis, en orden, como mucho 2 ----------
def test_candidatos_en_orden_como_mucho_dos_y_solo_permitidos():
    filas = cadena(GROQ)
    assert cadena_ia.candidatos_a_probar(filas, "bot", lambda m: True) == [C20, QWEN]
    solo_or = cadena_ia.candidatos_a_probar(filas, "bot", lambda m: m.startswith("openrouter/"))
    assert solo_or == [GEMMA, NEMO]


def test_los_elegidos_por_juan():
    assert cadena_ia.CANDIDATOS == ("groq/openai/gpt-oss-20b", "groq/qwen/qwen3.8-27b",
                                    "openrouter/google/gemma-4-31b-it:free",
                                    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free")
    assert cadena_ia.MAX_CANDIDATOS_POR_NOCHE == 2


@pytest.mark.parametrize("modelo, datos, permitido", [
    ("groq/openai/gpt-oss-20b", None, True),
    ("openrouter/google/gemma-4-31b-it:free", {"pricing": {"prompt": "0", "completion": "0"}}, True),
    ("openrouter/google/gemma-4-31b-it:free", {"pricing": {"prompt": "0", "completion": "0.000002"}}, False),
    ("openrouter/google/gemma-4-31b-it", {"pricing": {"prompt": "0", "completion": "0"}}, False),
    ("gemini/gemini-3.8-pro", None, False),
    ("cerebras/x", None, False),
    ("groq", None, False),
])
def test_candidato_permitido(modelo, datos, permitido):
    assert candidatos_ia.es_candidato_permitido(modelo, datos) is permitido


def test_filtros_de_las_listas_de_modelos():
    groq = {"data": [{"id": "openai/gpt-oss-20b", "context_window": 131072, "owned_by": "OpenAI"},
                     {"id": "whisper-large-v3"}, {"id": "llama-guard-5"}, {"id": "viejo", "active": False}]}
    assert [d.modelo for d in candidatos_ia.filtrar_groq(groq)] == ["groq/openai/gpt-oss-20b"]
    gratis = {"prompt": "0", "completion": "0"}
    orr = {"data": [
        {"id": "a/b:free", "pricing": gratis, "supported_parameters": ["response_format"]},
        {"id": "a/pago", "pricing": {"prompt": "0.1", "completion": "0.1"}},
        {"id": "a/truco:free", "pricing": {"prompt": "0", "completion": "0.5"}},
        {"id": "a/imagen:free", "pricing": gratis, "architecture": {"output_modalities": ["image"]}},
    ]}
    d, = candidatos_ia.filtrar_openrouter(orr)
    assert (d.modelo, d.nota) == ("openrouter/a/b:free", "JSON")


# ---------- La app y el bot leen la cadena de la base, con respaldo ----------
VARIABLES = {"MODELOS_IA": f"{GLM}, {GEMINI}", "MODELOS_IA_APP": f"{GROQ}, {GEMINI}", "GEMINI_MODEL": ""}


def leer(valores):
    return lambda clave: valores.get(clave, "")


class RepoCadena:
    soporta_modelos_ia = True

    def __init__(self, cadenas=None, falla=False):
        self.cadenas, self.falla, self.lecturas = cadenas or {}, falla, 0

    def cadena_modelos_ia(self, modo):
        self.lecturas += 1
        if self.falla:
            raise OSError("sin base")
        return self.cadenas.get(modo, [])


def etiquetas(modo, valores=VARIABLES):
    return [m.etiqueta for m in modelos_ia.lista_activa(modo, leer(valores))]


def test_sin_base_la_app_usa_modelos_ia_app_y_el_bot_modelos_ia():
    assert etiquetas("app") == [GROQ, GEMINI] and etiquetas("bot") == [GLM, GEMINI]


def test_si_modelos_ia_app_llega_vacia_la_app_usa_modelos_ia():
    assert etiquetas("app", {**VARIABLES, "MODELOS_IA_APP": ""}) == [GLM, GEMINI]


def test_con_base_usa_la_cadena_de_cada_modo():
    assert modelos_ia.usar_cadena_de(RepoCadena({"bot": [GROQ], "app": [C20, GROQ]}))
    assert etiquetas("bot") == [GROQ] and etiquetas("app") == [C20, GROQ]


def test_si_la_base_falla_o_esta_vacia_usa_la_variable(capsys):
    modelos_ia.usar_cadena_de(RepoCadena(falla=True))
    assert etiquetas("app") == [GROQ, GEMINI] and etiquetas("bot") == [GLM, GEMINI]
    assert "se usa la variable" in capsys.readouterr().out
    modelos_ia.usar_cadena_de(RepoCadena({}))
    assert etiquetas("bot") == [GLM, GEMINI]


def test_la_base_se_lee_como_mucho_cada_10_minutos():
    reloj = [0.0]
    repo = RepoCadena({"app": [GROQ]})
    modelos_ia.usar_cadena_de(repo, reloj=lambda: reloj[0])
    for _ in range(5):
        etiquetas("app")
    assert repo.lecturas == 1
    reloj[0] = modelos_ia.CACHE_CADENA_SEG + 1
    repo.cadenas["app"] = [C20]
    assert etiquetas("app") == [C20] and repo.lecturas == 2


def test_un_repo_sin_base_no_registra_fuente():
    class Hoja:
        pass
    assert not modelos_ia.usar_cadena_de(Hoja()) and modelos_ia.FUENTE_CADENA is None


def test_la_cadena_de_la_app_cambia_sin_reiniciar_el_procesador(monkeypatch):
    repo = RepoCadena({"app": [GROQ]})
    modelos_ia.usar_cadena_de(repo, ttl=0)
    c = modelos_ia.CadenaModelos(rapido=True, leer=leer(VARIABLES))
    assert [m.etiqueta for m in c.modelos] == [GROQ]
    repo.cadenas["app"] = [C20]
    assert [m.etiqueta for m in c.modelos] == [C20]                 # la app cachea el procesador para siempre


# ---------- El chequeo acomoda la cadena en la base ----------
class RepoChequeo:
    soporta_modelos_ia = True

    def __init__(self, filas=(), falla_guardar=False):
        self.filas, self.falla_guardar, self.guardado = list(filas), falla_guardar, None
        self.frescas = None             # la cadena al momento de guardar (si cambió mientras corría)

    def modelos_ia(self):
        return list(self.filas)

    def guardar_chequeo_ia(self, corrida, filas, chequeos, cambios, recalcular=None):
        if self.falla_guardar:
            raise OSError("base")
        if recalcular is not None:      # como la base: se recalcula sobre lo que hay al guardar
            filas, cambios = recalcular(list(self.frescas if self.frescas is not None else self.filas))
        self.guardado = dict(corrida=corrida, filas=filas, chequeos=chequeos, cambios=cambios)


def correr_chequeo(monkeypatch, tmp_path, repo, resultados, precios=None, valores=None):
    mod = script("chequeo_ia")
    resumen = tmp_path / "resumen.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumen))
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    valores = valores or VARIABLES
    monkeypatch.setattr(mod, "get_setting", lambda clave: valores.get(clave, ""))
    monkeypatch.setattr(mod, "fragmentos_privados", lambda: [])
    monkeypatch.setattr(mod, "reintentar_pasajeros", lambda rs, probar: rs)
    probados = []

    def chequear(m, modo, *a, **k):
        probados.append((modo, m.etiqueta))
        return resultados.get((modo, m.etiqueta)) or bien(m.etiqueta, modo)
    monkeypatch.setattr(mod, "chequear_modelo", chequear)
    codigo = mod.main([], repo=repo, leer_precios=lambda: precios)
    return codigo, resumen.read_text(encoding="utf-8"), probados


def test_primera_vez_carga_la_cadena_desde_las_variables(monkeypatch, tmp_path):
    repo = RepoChequeo()
    codigo, resumen, probados = correr_chequeo(monkeypatch, tmp_path, repo, {})
    assert codigo == 0 and probados == [("bot", GLM), ("bot", GEMINI), ("app", GROQ), ("app", GEMINI)]
    g = repo.guardado
    assert g["corrida"] == "777" and cadena_ia.orden(g["filas"], "app") == [GROQ, GEMINI]
    assert {(c.modo, c.accion) for c in g["cambios"]} == {("bot", "semilla"), ("app", "semilla")}
    assert len(g["chequeos"]) == 4 and "**Cadena de hoy**" in resumen


def test_glm_falla_entra_un_candidato_de_groq(monkeypatch, tmp_path, capsys):
    repo = RepoChequeo(cadena(GLM, GEMINI, GROQ))
    codigo, resumen, probados = correr_chequeo(monkeypatch, tmp_path, repo, {("bot", GLM): mal(GLM)},
                                              valores={**VARIABLES, "MODELOS_IA_APP": ""})
    assert codigo == 0 and probados[-1] == ("bot", C20)              # alcanzó con el primero
    assert cadena_ia.orden(repo.guardado["filas"], "bot") == [C20, GEMINI, GROQ, GLM]
    assert f"`{C20}` entra" in resumen and f"`{GLM}` pasa al final" in resumen
    assert f"::notice::bot: {C20} entra" in capsys.readouterr().out


def test_candidatos_de_openrouter_solo_con_precio_cero_confirmado(monkeypatch, tmp_path):
    malos = {("bot", GLM): mal(GLM), ("bot", C20): mal(C20), ("bot", QWEN): mal(QWEN)}
    filas = cadena(GLM, GROQ)
    for f in filas:
        if f.modelo in (C20, QWEN):
            f.estado = "fuera"                                        # solo quedan los de OpenRouter
    repo = RepoChequeo(filas)
    _, _, probados = correr_chequeo(monkeypatch, tmp_path, repo, malos, precios=None,
                                    valores={**VARIABLES, "MODELOS_IA_APP": ""})
    assert ("bot", GEMMA) not in probados                             # sin la lista de precios, no se prueba
    precios = {GEMMA.split("/", 1)[1]: {"pricing": {"prompt": "0", "completion": "0"}},
               NEMO.split("/", 1)[1]: {"pricing": {"prompt": "0", "completion": "0.01"}}}
    import copy
    repo = RepoChequeo(copy.deepcopy(filas))
    _, _, probados = correr_chequeo(monkeypatch, tmp_path, repo, malos, precios=precios,
                                    valores={**VARIABLES, "MODELOS_IA_APP": ""})
    assert ("bot", GEMMA) in probados and ("bot", NEMO) not in probados
    assert cadena_ia.orden(repo.guardado["filas"], "bot")[0] == GEMMA


def test_como_mucho_dos_candidatos_por_modo(monkeypatch, tmp_path):
    malos = {("bot", GLM): mal(GLM), ("bot", C20): mal(C20), ("bot", QWEN): mal(QWEN)}
    _, _, probados = correr_chequeo(monkeypatch, tmp_path, RepoChequeo(cadena(GLM, GROQ)), malos,
                                    valores={**VARIABLES, "MODELOS_IA_APP": ""})
    assert [m for modo, m in probados if modo == "bot"] == [GLM, GROQ, C20, QWEN]   # GEMMA ya no


def test_si_no_se_puede_guardar_la_cadena_el_job_queda_en_rojo(monkeypatch, tmp_path, capsys):
    codigo, _, _ = correr_chequeo(monkeypatch, tmp_path, RepoChequeo(cadena(GROQ), falla_guardar=True), {},
                                  valores={**VARIABLES, "MODELOS_IA_APP": ""})
    assert codigo == 1 and "::error::No se pudo guardar la cadena" in capsys.readouterr().out


def test_el_log_del_chequeo_no_muestra_claves(monkeypatch, tmp_path, capsys):
    valores = {**VARIABLES, "GROQ_API_KEY": "gsk_clave_secreta_1234", "DATABASE_URL": "postgresql://u:pw@h/db"}
    _, resumen, _ = correr_chequeo(monkeypatch, tmp_path, RepoChequeo(cadena(GLM, GROQ)), {("bot", GLM): mal(GLM)},
                                   valores=valores)
    salida = capsys.readouterr().out + resumen
    assert "gsk_clave_secreta" not in salida and "pw@h" not in salida


# ---------- El bot no corre dos veces en 12 horas ----------
YA = script("bot_ya_corrio")
AHORA_BOT = datetime(2026, 12, 27, 4, 0, tzinfo=timezone.utc)


def corrida(id_, horas_atras, conclusion="success", evento="workflow_run", status="completed"):
    return {"id": id_, "event": evento, "created_at": (AHORA_BOT - timedelta(hours=horas_atras)).isoformat(),
            "_jobs": [{"name": "control", "conclusion": "success", "status": "completed"},
                      {"name": "run-automation", "conclusion": conclusion, "status": status}]}


def ya(corridas, actual=99):
    return YA.ya_corrio(corridas, lambda i: next(c["_jobs"] for c in corridas if c["id"] == i), actual, AHORA_BOT)


def test_bot_ya_corrio():
    assert ya([corrida(1, 3)]) == 1                                   # chequeo atrasado: no otro bot
    assert ya([corrida(1, 3, conclusion="failure")]) == 1              # corrió (con error): ya contó la noche
    assert ya([corrida(1, 3, conclusion=None, status="in_progress")]) == 1
    assert ya([corrida(1, 11.5)]) == 1                                 # dentro de las 12 h
    assert ya([corrida(1, 13)]) is None                                # pasaron más de 12 h
    assert ya([corrida(1, 21)]) is None                                # ayer
    assert ya([corrida(1, 3, conclusion="skipped")]) is None           # lo frenó el control
    assert ya([corrida(1, 3, conclusion="cancelled")]) is None
    assert ya([corrida(1, 3, evento="workflow_dispatch")]) is None     # a mano de día: no frena la noche
    assert ya([corrida(99, 0)]) is None                                # la corrida actual no cuenta


def test_control_escribe_la_salida_y_a_mano_siempre_corre(monkeypatch, tmp_path):
    salida = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    monkeypatch.setenv("GITHUB_REPOSITORY", "x/y")
    monkeypatch.setenv("GITHUB_RUN_ID", "99")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_run")
    monkeypatch.setenv("CHEQUEO_EVENTO", "schedule")
    corridas = [corrida(1, 2)]

    def pedir(ruta):
        if ruta.endswith("/jobs"):
            return {"jobs": corridas[0]["_jobs"]}
        assert "created=%3E%3D2026-12-26T16:00:00Z" in ruta           # 12 h antes de las 04:00 UTC
        return {"workflow_runs": corridas}
    YA.main(AHORA_BOT, pedir)
    assert salida.read_text().strip() == "correr=false"
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    YA.main(AHORA_BOT, pedir)
    assert salida.read_text().split() == ["correr=false", "correr=true"]


def test_si_la_api_de_github_falla_el_bot_corre_igual(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    YA.main(AHORA_BOT, lambda ruta: (_ for _ in ()).throw(OSError("api")))
    salida = capsys.readouterr().out
    assert "correr=true" in salida and "::warning::" in salida


# ---------- Workflows encadenados ----------
def leer_workflow(nombre):
    texto = open(os.path.join(RAIZ, ".github", "workflows", nombre), encoding="utf-8").read()
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def test_el_bot_arranca_al_terminar_el_chequeo_con_plan_b_y_control():
    bot = leer_workflow("financial_bot.yml")
    assert 'workflows: ["Chequeo de modelos de IA"]' in bot and "types: [completed]" in bot
    assert re.findall(r"cron:\s*'([^']+)'", bot) == ["43 9 * * *"]   # plan B: 06:43 en Argentina
    assert not re.search(r"^\s*push:", bot, re.M)
    assert "needs: control" in bot and "if: needs.control.outputs.correr == 'true'" in bot
    assert "python scripts/bot_ya_corrio.py" in bot and "actions: read" in bot
    assert "group: bot-nocturno" in bot and "cancel-in-progress: false" in bot


def test_el_nombre_del_chequeo_coincide_con_el_disparo_del_bot():
    chequeo = open(os.path.join(RAIZ, ".github", "workflows", "chequeo_ia.yml"), encoding="utf-8").read()
    assert chequeo.splitlines()[0] == "name: Chequeo de modelos de IA"
    assert "  run-automation:" in leer_workflow("financial_bot.yml") and YA.JOB == "run-automation"


def test_el_bot_de_la_manana_no_frena_el_de_la_noche_siguiente():
    """26/12: el bot corrió a las 06:50 (ART) por el horario viejo; el encadenado de esa noche (~00:40)
    tiene que correr. Y el plan B (06:43) tiene que frenarse si el encadenado ya corrió."""
    assert YA.HORAS == 12
    manana = datetime(2026, 12, 26, 9, 50, tzinfo=timezone.utc)        # 06:50 en Argentina
    noche = datetime(2026, 12, 27, 3, 40, tzinfo=timezone.utc)         # 00:40 en Argentina
    plan_b = datetime(2026, 12, 27, 9, 43, tzinfo=timezone.utc)        # 06:43 en Argentina
    trabajos = lambda i: [{"name": "run-automation", "conclusion": "success", "status": "completed"}]
    de_manana = {"id": 1, "event": "schedule", "created_at": manana.isoformat()}
    encadenado = {"id": 2, "event": "workflow_run", "created_at": noche.isoformat()}
    assert YA.ya_corrio([de_manana], trabajos, 2, noche) is None            # corre esta noche
    assert YA.ya_corrio([encadenado, de_manana], trabajos, 3, plan_b) == 2  # el plan B no repite


@pytest.mark.parametrize("evento, chequeo, correr", [
    ("workflow_run", "schedule", "true"),            # chequeo por horario: corre (no hay bot reciente)
    ("workflow_run", "workflow_dispatch", "false"),  # chequeo a mano: no dispara el bot
    ("workflow_run", "", "false"),                   # sin dato: no se arriesga
    ("schedule", "", "true"),                        # plan B: no depende del chequeo
    ("workflow_dispatch", "workflow_dispatch", "true"),   # bot a mano: siempre
])
def test_el_bot_encadenado_corre_solo_si_el_chequeo_fue_por_horario(monkeypatch, tmp_path, evento, chequeo, correr):
    salida = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    monkeypatch.setenv("GITHUB_EVENT_NAME", evento)
    monkeypatch.setenv("CHEQUEO_EVENTO", chequeo)
    consultas = []
    YA.main(AHORA_BOT, lambda ruta: consultas.append(ruta) or {"workflow_runs": []})
    assert salida.read_text().strip() == f"correr={correr}"
    if correr == "false":
        assert consultas == []                       # ni siquiera consulta la API


def test_el_workflow_le_pasa_al_control_como_arranco_el_chequeo():
    bot = leer_workflow("financial_bot.yml")
    assert "CHEQUEO_EVENTO: ${{ github.event.workflow_run.event }}" in bot


# ---------- Parte 3: fijación, fotos y cambios a mano ----------
from src.logic.cadena_ia import CambioInvalido  # noqa: E402


def con_suplente():
    """bot: GROQ 1 activo, GEMINI 2 activo, GLM 3 fallando con C20 de suplente."""
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GROQ, GEMINI, GLM), [bien(GROQ), bien(GEMINI), mal(GLM)], AHORA)
    filas, _ = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20)], AHORA)
    return filas


def test_cada_cambio_guarda_la_cadena_completa_antes_y_despues():
    _, iniciales = cadena_ia.semilla("bot", [GLM, GROQ], "MODELOS_IA")
    assert iniciales[0].cadena_antes == [] and [x["modelo"] for x in iniciales[0].cadena_despues] == [GLM, GROQ]
    _, cambios, _ = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM), bien(GROQ)], AHORA)
    c, = cambios
    assert c.cadena_antes[0] == {"modelo": GLM, "estado": "activo", "posicion": 1, "reemplaza": None}
    assert c.cadena_despues[-1] == {"modelo": GLM, "estado": "fallando", "posicion": 1, "reemplaza": None}
    assert c.autor == "chequeo"


def test_fijado_una_falla_no_lo_mueve_dos_seguidas_si():
    filas, _ = cadena_ia.mover(cadena(GROQ, GLM), "bot", GLM, True, AHORA)          # GLM primero, fijado
    assert cadena_ia.fijado(fila(filas, GLM), AHORA)
    filas, cambios, nec = cadena_ia.aplicar_resultados(filas, [mal(GLM), bien(GROQ)], AHORA)
    assert cambios == [] and cadena_ia.orden(filas, "bot") == [GLM, GROQ] and nec == {"bot": []}
    filas, cambios, _ = cadena_ia.aplicar_resultados(filas, [mal(GLM), bien(GROQ)], AHORA + timedelta(days=1))
    assert [c.accion for c in cambios] == ["al_final"] and fila(filas, GLM).fijo_hasta is None   # se soltó


def test_la_fijacion_vence_a_los_7_dias():
    filas, _ = cadena_ia.mover(cadena(GROQ, GLM), "bot", GLM, True, AHORA)
    assert fila(filas, GLM).fijo_hasta == AHORA + timedelta(days=7)
    filas, cambios, _ = cadena_ia.aplicar_resultados(filas, [mal(GLM), bien(GROQ)], AHORA + timedelta(days=8))
    assert [c.accion for c in cambios] == ["al_final"]                            # ya no está fijado


def test_un_suplente_fijado_no_lo_desplaza_el_titular():
    filas = con_suplente()
    filas, _ = cadena_ia.mover(filas, "bot", C20, True, AHORA)                     # Juan lo sube: queda fijado
    filas, cambios, _ = cadena_ia.aplicar_resultados(filas, [bien(m) for m in (C20, GROQ, GEMINI, GLM)], AHORA)
    assert fila(filas, GLM).estado == "fallando" and fila(filas, C20).estado == "activo" and cambios == []


def test_subir_un_suplente_mueve_tambien_a_su_titular():
    filas, cambio = cadena_ia.mover(con_suplente(), "bot", C20, True, AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, C20, GEMINI, GLM]
    assert fila(filas, C20).posicion == fila(filas, GLM).posicion                 # siguen juntos
    assert cambio.autor == "panel" and cambio.accion == "manual" and cambio.motivo == "subió al lugar 2 (a mano)"
    assert cambio.lista_antes == f"{GROQ}, {GEMINI}, {C20}, {GLM}"
    with pytest.raises(CambioInvalido, match="ya está primero"):
        cadena_ia.mover(filas, "bot", GROQ, True, AHORA)
    with pytest.raises(CambioInvalido, match="Solo se pueden subir"):
        cadena_ia.mover(filas, "bot", GLM, True, AHORA)


def test_sacar_deja_al_suplente_con_el_lugar_y_nunca_vacia():
    filas, cambio = cadena_ia.sacar(con_suplente(), "bot", GLM, AHORA)
    assert fila(filas, GLM).estado == "fuera" and fila(filas, C20).reemplaza is None
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI, C20] and cambio.motivo == "sacado de la cadena (a mano)"
    filas, _ = cadena_ia.sacar(cadena(GROQ, GEMINI), "bot", GROQ, AHORA)
    with pytest.raises(CambioInvalido, match="quedaría sin ningún modelo activo"):
        cadena_ia.sacar(filas, "bot", GEMINI, AHORA)


def test_sacado_a_mano_el_chequeo_no_lo_vuelve_a_sumar():
    filas, _ = cadena_ia.sacar(cadena(GROQ, GEMINI), "bot", GEMINI, AHORA)
    filas = cadena_ia.agregar_candidatos(filas, ["bot"])
    assert fila(filas, GEMINI).estado == "fuera" and cadena_ia.orden(filas, "bot") == [GROQ]


def test_devolver_a_su_lugar_y_meter_en_la_cadena():
    filas, cambio = cadena_ia.devolver(con_suplente(), "bot", GLM, AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI, GLM] and fila(filas, C20).estado == "candidato"
    assert cambio.reemplaza == C20 and cadena_ia.fijado(fila(filas, GLM), AHORA)
    filas, cambio = cadena_ia.meter(filas, "bot", QWEN, AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI, GLM, QWEN] and "lugar 4" in cambio.motivo
    with pytest.raises(CambioInvalido, match="no está fallando"):
        cadena_ia.devolver(filas, "bot", GROQ, AHORA)
    with pytest.raises(CambioInvalido, match="ya está en la cadena"):
        cadena_ia.meter(filas, "bot", GROQ, AHORA)


def test_sumar_candidato_solo_gratis_y_con_formato():
    permitido = lambda m: candidatos_ia.es_candidato_permitido(m, {"pricing": {"prompt": "0", "completion": "0"}})
    filas, cambio = cadena_ia.sumar_candidato(cadena(GROQ), "bot", " groq/llama-nuevo ", permitido)
    assert fila(filas, "groq/llama-nuevo").estado == "candidato" and cambio.lista_antes == cambio.lista_despues
    with pytest.raises(CambioInvalido, match="proveedor/modelo"):
        cadena_ia.sumar_candidato(filas, "bot", "cualquiera", permitido)
    with pytest.raises(CambioInvalido, match="Solo se pueden sumar candidatos gratis"):
        cadena_ia.sumar_candidato(filas, "bot", "openrouter/org/pago", permitido)
    with pytest.raises(CambioInvalido, match="Solo se pueden sumar candidatos gratis"):
        cadena_ia.sumar_candidato(filas, "bot", "gemini/gemini-3.8-pro", permitido)
    with pytest.raises(CambioInvalido, match="ya está"):
        cadena_ia.sumar_candidato(filas, "bot", GROQ, permitido)
    filas = cadena(GROQ, GEMINI)
    fila(filas, C20).estado = "fuera"                                               # sacado antes
    filas, _ = cadena_ia.sumar_candidato(filas, "bot", C20, permitido)
    assert fila(filas, C20).estado == "candidato"


def con_ids(cambios, desde=1):
    for i, c in enumerate(cambios, start=desde):
        c.id = i
    return cambios


def test_volver_atras_deja_la_cadena_como_antes_con_estados_y_suplentes():
    filas = con_suplente()
    filas, bajar = cadena_ia.mover(filas, "bot", GROQ, False, AHORA)              # #1
    filas, sacar = cadena_ia.sacar(filas, "bot", GLM, AHORA)                       # #2
    historial = con_ids([bajar, sacar])
    assert cadena_ia.posteriores(historial, bajar) == [sacar]
    filas, cambio, avisos = cadena_ia.volver_atras(filas, bajar, AHORA)
    assert cadena_ia.orden(filas, "bot") == [GROQ, GEMINI, C20, GLM] and avisos == []
    assert fila(filas, GLM).estado == "fallando" and fila(filas, C20).reemplaza == GLM   # vuelven estado y suplente
    assert cambio.accion == "volver_atras" and cambio.motivo == "vuelve a como estaba antes del cambio #1"


def test_volver_atras_un_modelo_que_ya_no_existe_no_vuelve():
    filas, mover_ = cadena_ia.mover(cadena(GROQ, GLM), "bot", GLM, True, AHORA)
    con_ids([mover_])
    f = fila(filas, GROQ)
    f.estado, f.posicion, f.ultimo_resultado = "fuera", None, cadena_ia.NO_EXISTE
    filas, _, avisos = cadena_ia.volver_atras(filas, mover_, AHORA)
    assert cadena_ia.orden(filas, "bot") == [GLM] and "no existe" in avisos[0]


def test_volver_atras_que_no_se_puede():
    filas, iniciales = cadena_ia.semilla("bot", [GROQ], "MODELOS_IA")
    semilla, = con_ids(iniciales)
    with pytest.raises(CambioInvalido, match="sin ningún modelo activo"):     # antes de la semilla no había nada
        cadena_ia.volver_atras(filas, semilla, AHORA)
    viejo = cadena_ia.CambioModelo("bot", GROQ, "al_final", "x", "a", "b", id=9)
    with pytest.raises(CambioInvalido, match="antes del panel"):
        cadena_ia.volver_atras(filas, viejo, AHORA)
    viejo.cadena_antes, viejo.revertido_en = [], AHORA
    with pytest.raises(CambioInvalido, match="ya se volvió atrás"):
        cadena_ia.volver_atras(filas, viejo, AHORA)


def test_colocar_ignora_lo_que_ya_no_necesita_suplente():
    filas, _, nec = cadena_ia.aplicar_resultados(cadena(GLM, GROQ), [mal(GLM), bien(GROQ)], AHORA)
    filas, _ = cadena_ia.devolver(filas, "bot", GLM, AHORA)                       # desde el panel, mientras corría
    filas, cambios = cadena_ia.colocar_candidatos(filas, "bot", nec["bot"], [bien(C20)], AHORA)
    assert cambios == [] and fila(filas, C20).estado == "candidato"


def test_el_chequeo_recalcula_sobre_la_cadena_que_hay_al_guardar(monkeypatch, tmp_path):
    inicial = cadena(GLM, GEMINI, GROQ)
    repo = RepoChequeo(inicial)
    repo.frescas, _ = cadena_ia.sacar(inicial, "bot", GLM, AHORA)                 # el panel lo sacó mientras corría
    correr_chequeo(monkeypatch, tmp_path, repo, {("bot", GLM): mal(GLM)}, valores={**VARIABLES, "MODELOS_IA_APP": ""})
    g = repo.guardado
    assert fila(g["filas"], GLM).estado == "fuera"                                # no se pisó el cambio a mano
    assert cadena_ia.orden(g["filas"], "bot") == [GEMINI, GROQ]                   # y el candidato ya no hace falta
    assert not any(c.accion == "entra" for c in g["cambios"])
