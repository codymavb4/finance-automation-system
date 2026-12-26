r"""
Prueba a mano la API local con tu usuario real de Firebase.

    # en una terminal:  .\.venv\Scripts\python.exe -m uvicorn src.api.main:app --reload
    # en otra:          .\.venv\Scripts\python.exe scripts\probar_api.py [--copiar] [--url http://localhost:8000]
    #                   ... scripts\probar_api.py --cargar "compré 0.01 BTC" [--borrar]

Pide email y contraseña (la contraseña no se ve al escribirla), saca el ID token con el mismo
login de la app y llama a cada endpoint. Muestra códigos y cantidades, no montos ni textos.
Nunca imprime el token. Con --copiar lo deja en el portapapeles para pegarlo en /docs -> Authorize
(dura 1 hora).

Con --cargar: manda ese texto a POST /cargas y muestra la confirmación (lo que entendió la IA), lo
vuelve a mandar con la misma clave (tiene que decir "repetida") y edita la descripción del primer
movimiento. Con --borrar, al final borra lo que cargó.
"""
import argparse
import getpass
import os
import subprocess
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import requests  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(errors="replace")   # la terminal de Windows a veces no tiene "−" ni otros signos
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--copiar", action="store_true", help="copia el token al portapapeles (Windows)")
    p.add_argument("--cargar", metavar="TEXTO", help="prueba POST /cargas, la clave repetida y PATCH con ese texto")
    p.add_argument("--borrar", action="store_true", help="con --cargar: borra al final lo que cargó")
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
    if args.cargar:
        import uuid
        cuerpo = {"texto": args.cargar, "clave_envio": str(uuid.uuid4())}
        r = requests.post(args.url + "/cargas", json=cuerpo, headers=h, timeout=90)
        j = r.json()
        print("POST /cargas     ", r.status_code, j.get("estado") or j.get("detail"))
        for linea in j.get("confirmacion", []):
            print("                  ", linea)
        r2 = requests.post(args.url + "/cargas", json=cuerpo, headers=h, timeout=90)
        print("misma clave      ", r2.status_code, r2.json().get("estado"), "(tiene que ser repetida)")
        ids = [m["id"] for m in j.get("movimientos", []) if m.get("id")]
        if ids:
            r3 = requests.patch(f"{args.url}/movimientos/{ids[0]}", headers=h, timeout=30,
                                json={"descripcion": j["movimientos"][0]["descripcion"] + " (editado)"})
            print(f"PATCH /movimientos/{ids[0]}", r3.status_code)
        if args.borrar:
            for i in ids:
                print(f"DELETE /movimientos/{i}", requests.delete(f"{args.url}/movimientos/{i}", headers=h, timeout=30).status_code)
    return 0


if __name__ == "__main__":
    sys.exit(main())
