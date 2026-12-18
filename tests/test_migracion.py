"""
Fase 3, Paso 3: script que copia las hojas a Supabase (scripts/migrar_a_supabase.py).
La lógica pura corre siempre; la migración de punta a punta, solo contra Supabase
(ECONO_TEST_DB=1) y dentro de una transacción que se deshace.
"""
import os
import sys
from decimal import Decimal

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tests.test_fase1  # noqa: E402,F401  (stubs si faltan librerías)
from scripts import migrar_a_supabase as mig  # noqa: E402
from src.data.base import Meta  # noqa: E402
from tests.test_postgres import db, repo  # noqa: E402,F401  (fixture contra Supabase)


def mov(desc="Super", monto="-15000", tipo="", cantidad="", cotizacion="", simbolo="", fecha="2026-01-21"):
    return {"Fecha_Registro": f"{fecha} 22:24:10", "Fecha_Movimiento": fecha, "Descripción": desc,
            "Categoría": "Varios", "Monto": monto, "Mes_Año": fecha[:7], "Tipo_Activo": tipo,
            "Cantidad_Activo": cantidad, "Cotizacion_Compra": cotizacion, "Simbolo": simbolo}


# ---------- Lógica pura ----------
@pytest.mark.parametrize("tipo,desc,esperado", [
    ("USD", "Compra Dolares Oficial", "Dolar Oficial"),
    ("USD", "compra dólares blue", "Dolar Blue"),
    ("USD", "Dolar MEP para ahorro", "Dolar MEP"),
    ("USD", "Compra Usd Ahorro", "USD"),             # no dice cuál: no se inventa
    ("Dolar Blue", "Compra Oficial", "Dolar Blue"),   # ya tiene nombre real: no se toca
    ("CEDEAR", "Cedears oficial", "CEDEAR"),
    ("", "Pago oficial", ""),
])
def test_corregir_activo_viejo(tipo, desc, esperado):
    assert mig.corregir_activo_viejo(tipo, desc) == esperado


@pytest.mark.parametrize("estado,esperado", [("", "activo"), ("Activo", "activo"), ("pausado", "pausado"),
                                             ("baja", "pausado")])
def test_estado_en_base(estado, esperado):
    assert mig.estado_en_base(estado) == esperado


def test_preparar_filas_saltea_vacias_y_anota_correcciones():
    vacia = {k: "" for k in mov()}
    filas, notas = mig.preparar_filas([mov(), vacia, mov("Compra Dolares Oficial", "-40000", "USD", "26,66666667", "1500")])
    assert len(filas) == 2 and filas[1][6] == "Dolar Oficial"
    assert notas == ["fila 4: Tipo_Activo 'USD' -> 'Dolar Oficial' (por la descripción)"]


def test_resumen_y_comparar():
    hoja = mig.resumen([mov(), mov("Usd", "-40000", "USD", "26,66666667", "1500")])
    assert hoja["movimientos"] == 2 and hoja["total_montos"] == Decimal("-55000")
    assert hoja["cantidades"] == {("USD", ""): Decimal("26.66666667")}
    base = mig.resumen([mov(), mov("Usd", "-40000", "USD", "26.66666667", "1500")])
    assert mig.comparar(hoja, base) == []
    otra = mig.resumen([mov()])
    assert len(mig.comparar(hoja, otra)) == 3  # cantidad de filas, total y dólares


def test_meta_igual_compara_fechas_por_valor():
    assert mig.meta_igual(Meta("Auto", 5000, "25/12/2026"), Meta("Auto", 5000.0, "2026-12-25"))
    assert not mig.meta_igual(Meta("Auto", 5000), None)
    assert mig.meta_igual(None, None)


# ---------- Contra Supabase (se deshace) ----------
REGISTRO = {"email": "prueba-mig@test.com", "nombre": "Prueba", "sheet_id": "HOJA_MIG", "estado": "",
            "fecha_alta": "2026-01-20 10:00"}
MOVS = [mov("Sueldo Enero", "400000"), mov("Compras Super", "-30000"),
        mov("Compra Dolares Oficial", "-40000", "USD", "26,66666667", "1500"),
        mov("Compra Cedears Apple", "-150000", "CEDEAR", "10", "15000", "AAPL", fecha="2026-12-14")]


@db
def test_migra_un_cliente_y_coincide(repo):  # noqa: F811
    r = mig.migrar_cliente(repo, REGISTRO, MOVS, Meta("Viaje", 500000, "2027-01-31"))
    assert r["movimientos"] == 4 and r["total_montos"] == Decimal("180000")
    with repo._tx() as cur:
        cur.execute("select estado, sheet_id, fecha_alta from usuarios where id = %s", (r["usuario_id"],))
        u = cur.fetchone()
        cur.execute("select distinct origen from movimientos where usuario_id = %s", (r["usuario_id"],))
        assert [x["origen"] for x in cur.fetchall()] == ["migracion"]
    assert (u["estado"], u["sheet_id"], u["fecha_alta"].year) == ("activo", "HOJA_MIG", 2026)
    assert r["cantidades"][("Dolar Oficial", "")] == Decimal("26.66666667")
    assert r["cantidades"][("CEDEAR", "AAPL")] == Decimal("10")


@db
def test_segunda_corrida_reemplaza_sin_duplicar(repo):  # noqa: F811
    mig.migrar_cliente(repo, REGISTRO, MOVS, None)
    r = mig.migrar_cliente(repo, {**REGISTRO, "estado": "pausado"}, MOVS[:2], Meta("Auto", 1000))
    assert r["movimientos"] == 2
    with repo._tx() as cur:
        cur.execute("select count(*) as n from usuarios where email = %s", (REGISTRO["email"],))
        assert cur.fetchone()["n"] == 1
        cur.execute("select estado from usuarios where id = %s", (r["usuario_id"],))
        assert cur.fetchone()["estado"] == "pausado"


@db
def test_no_pisa_movimientos_cargados_sobre_la_base(repo):  # noqa: F811
    r = mig.migrar_cliente(repo, REGISTRO, MOVS[:1], None)
    from src.data.base import Cliente
    cliente = Cliente(email=REGISTRO["email"], id=r["usuario_id"])
    repo.guardar_movimientos(cliente, [["2026-12-14 10:00:00", "2026-12-14", "Café", "Varios", -2000, "2026-12"]],
                             origen="app")
    with pytest.raises(mig.MigracionInvalida, match="no se pisa"):
        mig.migrar_cliente(repo, REGISTRO, MOVS, None)


# ---------- Exclusión de clientes (--excluir) ----------
def test_excluido_sin_importar_mayusculas_ni_espacios():
    from scripts.migrar_a_supabase import excluido
    assert excluido({"email": " Cliente@Gmail.com "}, ["cliente@gmail.com"])
    assert not excluido({"email": "otro@gmail.com"}, ["cliente@gmail.com"])
    assert not excluido({"email": ""}, [""])  # una fila sin email no se confunde con un excluido vacío


def test_email_oculto_en_el_log():
    from scripts.migrar_a_supabase import ocultar_email
    assert ocultar_email("cliente@gmail.com") == "cli***@gmail.com"
    assert ocultar_email("") == "***"
