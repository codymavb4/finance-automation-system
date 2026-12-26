"""
Quién está pidiendo: verificación del ID token de Firebase (el mismo login de la app).

El token lo firma Google con RS256. Se verifica sin llamar a nadie más que a la lista pública
de claves de Google (se guarda en memoria lo que dice su Cache-Control):
  - firma con la clave pública de ese `kid`
  - `aud` = id del proyecto de Firebase y `iss` = https://securetoken.google.com/<proyecto>
  - no vencido (`exp`), emitido en el pasado (`iat`, `auth_time`), con `sub` (el uid)
  - `email_verified` verdadero: la app exige verificar el email para entrar

Nunca se imprime ni se guarda el token.
"""
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

import jwt

URL_CLAVES = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
MARGEN_RELOJ = 60          # segundos de tolerancia entre relojes
CACHE_POR_DEFECTO = 3600   # si Google no dice cuánto guardar las claves


class TokenInvalido(Exception):
    """El token no sirve. `motivo` es corto y no incluye el token."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class Identidad:
    uid: str
    email: str


def claves_de_google(timeout: float = 5.0) -> Tuple[Dict[str, str], float]:
    """{kid: certificado PEM} y cuántos segundos se pueden guardar."""
    import requests
    r = requests.get(URL_CLAVES, timeout=timeout)
    r.raise_for_status()
    edad = re.search(r"max-age=(\d+)", r.headers.get("Cache-Control", ""))
    return r.json(), float(edad.group(1)) if edad else CACHE_POR_DEFECTO


def _clave_publica(pem: str):
    from cryptography.x509 import load_pem_x509_certificate
    return load_pem_x509_certificate(pem.encode()).public_key()


class VerificadorFirebase:
    def __init__(self, proyecto: str, obtener_claves: Callable[[], Tuple[Dict[str, str], float]] = claves_de_google,
                 reloj: Callable[[], float] = time.time):
        if not proyecto:
            raise ValueError("Falta FIREBASE_PROJECT_ID (el id del proyecto de Firebase) en el .env o en secrets.")
        self.proyecto = proyecto
        self._obtener, self._reloj = obtener_claves, reloj
        self._claves: Dict[str, object] = {}
        self._vence = 0.0
        self._lock = threading.Lock()

    def _clave(self, kid: str):
        with self._lock:
            # Google rota las claves: un kid nuevo fuerza a pedirlas de nuevo
            if self._reloj() >= self._vence or kid not in self._claves:
                try:
                    pems, edad = self._obtener()
                except Exception:
                    if kid in self._claves:      # Google no respondió: sirven las que ya había
                        return self._claves[kid]
                    raise TokenInvalido("no se pudieron leer las claves de Google")
                self._claves = {k: _clave_publica(v) for k, v in pems.items()}
                self._vence = self._reloj() + edad
            if kid not in self._claves:
                raise TokenInvalido("firmado con una clave desconocida")
            return self._claves[kid]

    def verificar(self, token: Optional[str]) -> Identidad:
        if not token:
            raise TokenInvalido("falta el token")
        try:
            cabecera = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise TokenInvalido("token mal formado")
        if cabecera.get("alg") != "RS256" or not cabecera.get("kid"):
            raise TokenInvalido("token mal firmado")
        try:
            datos = jwt.decode(
                token, self._clave(cabecera["kid"]), algorithms=["RS256"], audience=self.proyecto,
                issuer=f"https://securetoken.google.com/{self.proyecto}", leeway=MARGEN_RELOJ,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.ExpiredSignatureError:
            raise TokenInvalido("token vencido")
        except jwt.InvalidAudienceError:
            raise TokenInvalido("token de otro proyecto")
        except jwt.InvalidIssuerError:
            raise TokenInvalido("token de otro emisor")
        except jwt.PyJWTError:
            raise TokenInvalido("token inválido")
        ahora = self._reloj() + MARGEN_RELOJ
        if datos["iat"] > ahora or datos.get("auth_time", 0) > ahora:
            raise TokenInvalido("token emitido en el futuro")
        uid = str(datos.get("sub") or "")
        if not uid or len(uid) > 128:
            raise TokenInvalido("token sin usuario")
        if datos.get("email_verified") is not True or not datos.get("email"):
            raise TokenInvalido("email sin verificar")
        return Identidad(uid=uid, email=str(datos["email"]).strip().lower())
