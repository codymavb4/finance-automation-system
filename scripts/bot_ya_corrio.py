"""
¿Ya corrió el bot nocturno en las últimas 12 horas? Lo usa .github/workflows/financial_bot.yml
antes de arrancar, en los disparos automáticos (al terminar el chequeo y el plan B de la mañana):
así un chequeo atrasado o el plan B no disparan un segundo bot, que les contaría dos noches a las
cargas pendientes. A mano (Run workflow) siempre corre.

Cuenta como "ya corrió" una corrida AUTOMÁTICA del job run-automation terminada (bien o con error)
o en curso. No cuentan las canceladas, las que este mismo control frenó ni las corridas a mano
(una prueba de día no frena la de la noche). Si la API de GitHub no responde,
corre igual (avisa): es peor una noche sin bot que una noche contada dos veces.

Disparado por el chequeo (workflow_run), el bot corre solo si ese chequeo arrancó por horario
(CHEQUEO_EVENTO = 'schedule'): un chequeo corrido a mano no dispara el bot.

Escribe correr=true|false en GITHUB_OUTPUT. Nunca imprime el token.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

# 12 h: entre el bot encadenado al chequeo (00:17) y el plan B (06:43) hay como mucho unas 6 h y media,
# así que se evita el repetido; y un bot de la mañana (por ejemplo el plan B) no frena el de la noche siguiente.
HORAS = 12
JOB = "run-automation"
WORKFLOW = "financial_bot.yml"
API = "https://api.github.com"


def _fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def ya_corrio(corridas: List[Dict[str, Any]], trabajos_de: Callable[[int], List[Dict[str, Any]]],
              actual: Optional[int], ahora: datetime, horas: int = HORAS) -> Optional[int]:
    """El id de una corrida del bot de las últimas `horas` (que no sea esta) en la que el bot corrió."""
    for c in corridas:
        if (c.get("id") == actual or c.get("event") == "workflow_dispatch"
                or ahora - _fecha(c["created_at"]) > timedelta(hours=horas)):
            continue
        for j in trabajos_de(c["id"]):
            if j.get("name") != JOB:
                continue
            if j.get("conclusion") in ("success", "failure") or j.get("status") in ("in_progress", "queued"):
                return c["id"]
    return None


def _salida(correr: bool) -> None:
    linea = f"correr={'true' if correr else 'false'}"
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    print(linea)


def main(ahora: Optional[datetime] = None, pedir: Optional[Callable[[str], Dict[str, Any]]] = None) -> int:
    evento = os.getenv("GITHUB_EVENT_NAME", "")
    if evento == "workflow_dispatch":
        print(">>> A mano: el bot corre sin mirar las corridas anteriores.")
        _salida(True)
        return 0
    if evento == "workflow_run":
        chequeo = os.getenv("CHEQUEO_EVENTO", "")
        if chequeo != "schedule":
            print(f"::notice::El chequeo no arrancó por horario ({chequeo or 'evento desconocido'}): "
                  "no se corre el bot. A mano: Actions > Financial Automation Bot > Run workflow.")
            _salida(False)
            return 0
    ahora = ahora or datetime.now(timezone.utc)
    repo = os.getenv("GITHUB_REPOSITORY", "")
    actual = int(os.getenv("GITHUB_RUN_ID") or 0) or None

    if pedir is None:
        import requests
        token = os.getenv("GITHUB_TOKEN", "")

        def pedir(ruta: str) -> Dict[str, Any]:
            r = requests.get(f"{API}{ruta}", timeout=20, headers={
                "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
            r.raise_for_status()
            return r.json()

    desde = (ahora - timedelta(hours=HORAS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        corridas = pedir(f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page=30&created=%3E%3D{desde}")
        previa = ya_corrio(corridas.get("workflow_runs") or [],
                           lambda i: pedir(f"/repos/{repo}/actions/runs/{i}/jobs").get("jobs") or [],
                           actual, ahora)
    except Exception as e:
        print(f"::warning::No se pudo consultar si el bot ya corrió ({type(e).__name__}): corre igual.")
        _salida(True)
        return 0
    if previa:
        print(f"::notice::El bot ya corrió en las últimas {HORAS} horas (corrida {previa}): no se corre otra vez.")
        _salida(False)
    else:
        print(f">>> El bot no corrió en las últimas {HORAS} horas ({evento or 'sin evento'}): corre.")
        _salida(True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
