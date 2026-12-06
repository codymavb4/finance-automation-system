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
    assert call["config"] == {"response_mime_type": "application/json"}
    assert '"texto": "super 15 lucas"' in call["contents"]


def test_sin_api_key_no_llama_a_gemini():
    class SinKey(Config):
        GOOGLE_API_KEY = None
    parser = llm_parser.LLMTransactionParser(SinKey())
    assert not parser.is_active() and parser.parse_batch(["algo"]) == []
