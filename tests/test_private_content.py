"""Tests de la carga del contenido privado del parser (prompt y palabras clave)."""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logic import private_content as pc  # noqa: E402


def fresh(monkeypatch, private_dir, env=None):
    monkeypatch.setattr(pc, "PRIVATE_DIR", str(private_dir))
    for var in ("PARSER_RULES", "KEYWORDS_JSON"):
        monkeypatch.delenv(var, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    pc.parser_rules.cache_clear()
    pc.keywords.cache_clear()


def test_sin_privado_usa_el_ejemplo_generico(monkeypatch, tmp_path):
    fresh(monkeypatch, tmp_path / "no_existe")
    reglas, origen = pc.parser_rules()
    assert "EJEMPLO" in origen and "ejemplo genérico" in reglas
    kw, origen_kw = pc.keywords()
    assert "EJEMPLO" in origen_kw and kw["standard"]["sueldo"] == "Ingresos"


def test_archivo_privado_tiene_prioridad_sobre_el_ejemplo(monkeypatch, tmp_path):
    (tmp_path / "parser_rules.md").write_text("15 lucas = 15000", encoding="utf-8")
    (tmp_path / "keywords.json").write_text(json.dumps({"priority": {}, "standard": {"coto": "Supermercado"}}), encoding="utf-8")
    fresh(monkeypatch, tmp_path)
    assert pc.parser_rules() == ("15 lucas = 15000", "privado (private/parser_rules.md)")
    assert pc.keywords()[0]["standard"] == {"coto": "Supermercado"}


def test_variable_de_entorno_tiene_prioridad_sobre_el_archivo(monkeypatch, tmp_path):
    (tmp_path / "parser_rules.md").write_text("archivo", encoding="utf-8")
    fresh(monkeypatch, tmp_path, {"PARSER_RULES": "secret de GitHub"})
    assert pc.parser_rules()[0] == "secret de GitHub"


def test_el_log_muestra_el_origen_pero_no_el_contenido(monkeypatch, tmp_path):
    fresh(monkeypatch, tmp_path, {"PARSER_RULES": "REGLA SECRETA", "KEYWORDS_JSON": '{"standard": {}}'})
    texto = pc.describe_sources()
    assert "REGLA SECRETA" not in texto and "variable PARSER_RULES" in texto
