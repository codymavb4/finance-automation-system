"""Tests de la verificación de email con Firebase (sin red)."""
import importlib
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


class Resp:
    def __init__(self, status, payload):
        self.status_code, self._p = status, payload

    def json(self):
        return self._p


def load_auth(monkeypatch, responses):
    monkeypatch.setitem(sys.modules, "streamlit", types.SimpleNamespace(secrets={"FIREBASE_API_KEY": "K"}))
    monkeypatch.delitem(sys.modules, "src.services.authentication", raising=False)  # importarlo con el streamlit falso
    mod = importlib.import_module("src.services.authentication")
    calls = []

    def fake_post(url, json):
        calls.append((url.split("accounts:")[1].split("?")[0], json))
        return responses.pop(0)

    monkeypatch.setattr(mod.requests, "post", fake_post)
    return mod.FirebaseAuth(), calls


def test_registro_manda_mail_de_verificacion(monkeypatch):
    auth, calls = load_auth(monkeypatch, [Resp(200, {"idToken": "TOK"}), Resp(200, {})])
    res = auth.register_user("ana@gmail.com", "123456")
    assert res["success"] and res["data"]["verification_sent"]
    assert calls[1] == ("sendOobCode", {"requestType": "VERIFY_EMAIL", "idToken": "TOK"})


def test_email_no_verificado(monkeypatch):
    auth, _ = load_auth(monkeypatch, [Resp(200, {"users": [{"emailVerified": False}]})])
    assert auth.is_email_verified("TOK") is False


def test_email_verificado(monkeypatch):
    auth, _ = load_auth(monkeypatch, [Resp(200, {"users": [{"emailVerified": True}]})])
    assert auth.is_email_verified("TOK") is True


def test_error_de_firebase_cuenta_como_no_verificado(monkeypatch):
    auth, _ = load_auth(monkeypatch, [Resp(400, {"error": {"message": "INVALID_ID_TOKEN"}})])
    assert auth.is_email_verified("TOK") is False
