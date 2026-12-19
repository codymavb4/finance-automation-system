"""Tests del parser con el SDK nuevo google-genai (Gemini simulado, sin red)."""
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tests.test_fase1  # noqa: E402,F401  (registra los stubs si faltan librerías)
from src.logic import llm_parser  # noqa: E402


class Config:
    GOOGLE_API_KEY = "KEY"
    PRIORITY_KEYWORDS = {"a": "Impuestos"}
    STANDARD_KEYWORDS = {"super": "Supermercado"}


class FakeModels:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "config": config, "contents": contents})
        if self.error:
            raise self.error
        return types.SimpleNamespace(text='[{"id": 0, "descripcion": "Super", "amount": 15000}]')


def gemini_simulado(monkeypatch, settings=None, error=None):
    """Gemini falso (sin red) y secrets controlados. Devuelve los modelos falsos para ver las llamadas."""
    from google import genai
    from google.genai import types as gtypes
    import src.services.secrets_helper as sh
    fake = FakeModels(error)
    monkeypatch.setattr(genai, "Client", lambda api_key: types.SimpleNamespace(models=fake))
    for nombre in ("GenerateContentConfig", "ThinkingConfig", "HttpOptions"):
        monkeypatch.setattr(gtypes, nombre, lambda **k: k)
    monkeypatch.setattr(sh, "get_setting", lambda k: (settings or {}).get(k, ""))
    return fake


def test_usa_gemini_y_pide_json(monkeypatch):
    fake = gemini_simulado(monkeypatch, {"GEMINI_MODEL": "gemini-test"})
    out = llm_parser.LLMTransactionParser(Config()).parse_batch([{"id": 0, "texto": "super 15 lucas"}])

    assert out == [{"id": 0, "descripcion": "Super", "amount": 15000}]
    call = fake.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"]["response_mime_type"] == "application/json"
    assert '"texto": "super 15 lucas"' in call["contents"]


def test_modo_rapido_apaga_el_razonamiento_y_espera_menos(monkeypatch):
    """La carga en la app usa rapido=True; el bot, el modo normal (más tiempo y razonamiento)."""
    fake = gemini_simulado(monkeypatch)
    llm_parser.LLMTransactionParser(Config(), rapido=True).parse_batch([{"id": 0, "texto": "x"}])
    llm_parser.LLMTransactionParser(Config()).parse_batch([{"id": 0, "texto": "x"}])
    rapida, normal = fake.calls
    assert rapida["config"]["thinking_config"] == {"thinking_budget": 0}
    assert rapida["config"]["http_options"] == {"timeout": 12000}
    assert normal["config"]["thinking_config"] is None
    assert normal["config"]["http_options"] == {"timeout": 300000}


def test_sin_api_key_no_llama_a_la_ia(monkeypatch):
    fake = gemini_simulado(monkeypatch)

    class SinKey(Config):
        GOOGLE_API_KEY = None
    parser = llm_parser.LLMTransactionParser(SinKey())
    assert not parser.is_active() and parser.parse_batch(["algo"]) == []
    assert fake.calls == []


def test_modelo_por_defecto_si_la_variable_esta_vacia(monkeypatch):
    # En GitHub, una variable sin definir llega como texto vacío
    gemini_simulado(monkeypatch, {"GEMINI_MODEL": ""})
    assert llm_parser.LLMTransactionParser(Config()).model_name == llm_parser.MODELO_POR_DEFECTO
    assert "latest" not in llm_parser.MODELO_POR_DEFECTO


def test_error_de_gemini_sube_con_su_causa_y_no_se_reintenta_si_es_permanente(monkeypatch):
    import pytest
    fake = gemini_simulado(monkeypatch, error=Exception("404 NOT_FOUND models/x is not found"))
    parser = llm_parser.LLMTransactionParser(Config())
    with pytest.raises(RuntimeError, match="404 NOT_FOUND"):
        parser.parse_batch([{"id": 0, "texto": "super 15 lucas"}])
    assert len(fake.calls) == 1  # un modelo inexistente no mejora reintentando


def test_el_contrato_pide_corregir_tipeo_y_avisar_las_dudas(monkeypatch):
    """La descripción sale corregida; la IA dice qué corrigió y si dudó (el diccionario lo usa para aprender)."""
    fake = gemini_simulado(monkeypatch)
    llm_parser.LLMTransactionParser(Config()).parse_batch([{"id": 0, "texto": "asafo 2000"}])
    prompt = fake.calls[0]["contents"]
    assert '"correcciones"' in prompt and '"correccion_dudosa"' in prompt
    assert '"correcciones": [{"de": "asafo", "a": "asado"}]' in prompt   # ejemplo con llaves simples (no {{ }})
    assert "dejá la palabra como vino" in prompt
