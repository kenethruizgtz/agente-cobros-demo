"""Las reglas de conciliación, contra la verdad generada, sin red."""

import json
from datetime import date
from pathlib import Path

from agente.cobros import conciliar, leer_extracto, validar

DATOS = Path(__file__).resolve().parent.parent / "datos"
ESPERADO = {"pagada": "pagada", "parcial": "parcial", "duplicado": "duplicado", "referencia_erronea": "revisar",
            "impagada_vencida": "vencida", "impagada_no_vencida": "no_vencida"}


def facturas_perfectas():
    v = json.loads((DATOS / "verdad.json").read_text())
    fs = [{**f, "fecha_emision": f["emision"], "_dudas": ""} for f in v["facturas"]]
    return fs, date.fromisoformat(v["hoy"])


def test_conciliacion_con_extraccion_perfecta():
    fs, hoy = facturas_perfectas()
    res = conciliar(fs, leer_extracto(DATOS / "extracto.csv"), hoy)
    for r in res:
        assert r.estado == ESPERADO[r.factura["caso"]], (r.factura["numero"], r.estado)


def test_comision_bancaria_no_se_asigna():
    fs, hoy = facturas_perfectas()
    movs = leer_extracto(DATOS / "extracto.csv")
    conciliar(fs, movs, hoy)
    assert [m.concepto for m in movs if not m.usado] == ["COMISION CUENTA"]


def test_extraccion_dudosa_va_a_revision():
    fs, hoy = facturas_perfectas()
    fs[0]["_dudas"] = "base + IVA no suma el total"
    assert conciliar(fs, leer_extracto(DATOS / "extracto.csv"), hoy)[0].estado == "revisar"


def test_validar_detecta_aritmetica():
    f = {"base": 100.0, "iva": 21.0, "total": 120.0, "fecha_emision": "2026-11-01", "vencimiento": "2026-12-01", "dudas": ""}
    assert "no suma" in validar(f)
    assert validar({**f, "total": 121.0}) == ""
