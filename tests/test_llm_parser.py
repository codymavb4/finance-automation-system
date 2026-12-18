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
    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "config": config, "contents": contents})
        return types.SimpleNamespace(text='[{"id": 0, "descripcion": "Super", "amount": 15000}]')


def test_usa_el_cliente_nuevo_y_pide_json(monkeypatch):
    fake = types.SimpleNamespace(models=FakeModels())
    monkeypatch.setattr(llm_parser.genai, "Client", lambda api_key: fake)
    monkeypatch.setattr(llm_parser.types, "GenerateContentConfig", lambda **k: k)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")

    parser = llm_parser.LLMTransactionParser(Config())
    out = parser.parse_batch([{"id": 0, "texto": "super 15 lucas"}])

    assert out == [{"id": 0, "descripcion": "Super", "amount": 15000}]
    call = fake.models.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"] == {"response_mime_type": "application/json", "thinking_config": None}
    assert '"texto": "super 15 lucas"' in call["contents"]


def test_modo_rapido_apaga_el_razonamiento_y_el_normal_no(monkeypatch):
    """La carga en la app usa rapido=True (~5 s); el bot, el modo normal."""
    fake = types.SimpleNamespace(models=FakeModels())
    monkeypatch.setattr(llm_parser.genai, "Client", lambda api_key: fake)
    monkeypatch.setattr(llm_parser.types, "GenerateContentConfig", lambda **k: k)
    monkeypatch.setattr(llm_parser.types, "ThinkingConfig", lambda **k: k)
    llm_parser.LLMTransactionParser(Config(), rapido=True).parse_batch([{"id": 0, "texto": "x"}])
    llm_parser.LLMTransactionParser(Config()).parse_batch([{"id": 0, "texto": "x"}])
    rapida, normal = fake.models.calls
    assert rapida["config"]["thinking_config"] == {"thinking_budget": 0}
    assert normal["config"]["thinking_config"] is None


def test_sin_api_key_no_llama_a_gemini():
    class SinKey(Config):
        GOOGLE_API_KEY = None
    parser = llm_parser.LLMTransactionParser(SinKey())
    assert not parser.is_active() and parser.parse_batch(["algo"]) == []


def test_modelo_por_defecto_si_la_variable_esta_vacia(monkeypatch):
    # En GitHub, una variable sin definir llega como texto vacío
    monkeypatch.setattr(llm_parser.genai, "Client", lambda api_key: None)
    monkeypatch.setenv("GEMINI_MODEL", "")
    assert llm_parser.LLMTransactionParser(Config()).model_name == llm_parser.MODELO_POR_DEFECTO
    assert "latest" not in llm_parser.MODELO_POR_DEFECTO


def test_error_de_gemini_sube_con_su_causa(monkeypatch):
    import pytest

    class ModeloInexistente:
        def generate_content(self, **k):
            raise Exception("404 NOT_FOUND models/x is not found")
    monkeypatch.setattr(llm_parser.genai, "Client", lambda api_key: types.SimpleNamespace(models=ModeloInexistente()))
    monkeypatch.setattr(llm_parser.types, "GenerateContentConfig", lambda **k: k)
    parser = llm_parser.LLMTransactionParser(Config())
    with pytest.raises(RuntimeError, match="404 NOT_FOUND"):
        parser.parse_batch([{"id": 0, "texto": "super 15 lucas"}])
