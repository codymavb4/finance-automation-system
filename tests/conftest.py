"""Configuración común de los tests."""
import pytest

# Lo que cambia qué modelos de IA se usan: los tests no dependen del .env de cada máquina.
VARIABLES_IA = ("MODELOS_IA", "MODELOS_IA_APP", "GEMINI_MODEL", "GROQ_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY",
                "IA_TIMEOUT_APP", "IA_TIMEOUT_BOT", "IA_PLAZO_APP")


@pytest.fixture(autouse=True)
def sin_configuracion_de_ia_local(monkeypatch):
    for nombre in VARIABLES_IA:
        monkeypatch.delenv(nombre, raising=False)
    # La cadena de la base (parte 2) es global: ningún test hereda la de otro
    from src.logic import modelos_ia
    monkeypatch.setattr(modelos_ia, "FUENTE_CADENA", None)
