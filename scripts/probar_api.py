"""
Prueba a mano la API local con tu usuario real de Firebase.

    # en una terminal:  .\.venv\Scripts\python.exe -m uvicorn src.api.main:app --reload
    # en otra:          .\.venv\Scripts\python.exe scripts\probar_api.py [--copiar] [--url http://localhost:8000]

Pide email y contraseña (la contraseña no se ve al escribirla), saca el ID token con el mismo
login de la app y llama a cada endpoint. Muestra códigos y cantidades, no montos ni textos.
Nunca imprime el token. Con --copiar lo deja en el portapapeles para pegarlo en /docs → Authorize
(dura 1 hora).
"""
import argparse
import getpass
import os
import subprocess
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import requests  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--copiar", action="store_true", help="copia el token al portapapeles (Windows)")
    args = p.parse_args()

    from src.services.authentication import FirebaseAuth
    email = input("Email: ").strip()
    login = FirebaseAuth().login(email, getpass.getpass("Contraseña: "))
    if not login["success"]:
        print(f"No se pudo entrar: {login['error']}")
        return 1
    token = login["data"]["idToken"]
    if args.copiar:
        subprocess.run("clip", input=token, text=True, check=True)
        print("Token copiado al portapapeles (dura 1 hora).")
    h = {"Authorization": f"Bearer {token}"}

    def pedir(ruta, con_token=True):
        r = requests.get(args.url + ruta, headers=h if con_token else {}, timeout=30)
        return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else None)

    print("/salud           ", *pedir("/salud", con_token=False))
    print("/yo sin token    ", pedir("/yo", con_token=False)[0], "(tiene que ser 401)")
    codigo, yo = pedir("/yo")
    print("/yo              ", codigo, {k: yo[k] for k in ("id", "estado")} if codigo == 200 else yo)
    codigo, pagina = pedir("/movimientos?limite=5")
    print("/movimientos     ", codigo, f"{len(pagina['movimientos'])} en la primera página, "
          f"{'hay más' if pagina['siguiente'] else 'no hay más'}" if codigo == 200 else pagina)
    if codigo == 200 and pagina["movimientos"]:
        primero = pagina["movimientos"][0]["id"]
        print(f"/movimientos/{primero}".ljust(17), pedir(f"/movimientos/{primero}")[0])
    print("/movimientos/1   ", pedir("/movimientos/1")[0], "(404 si no es tuyo)")
    codigo, meta = pedir("/metas/actual")
    print("/metas/actual    ", codigo, "con meta" if meta else "sin meta")
    codigo, pat = pedir("/patrimonio")
    print("/patrimonio      ", codigo, f"{len(pat['tenencias'])} tenencias" if codigo == 200 else pat)
    return 0


if __name__ == "__main__":
    sys.exit(main())
