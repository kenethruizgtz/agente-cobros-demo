"""Ejecuta el agente sobre las 20 facturas y lo compara con la verdad.

    uv run python -m evals.ejecutar

Escribe resultados/ejecucion.json (lo que enseña el panel).
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

from agente.cobros import Agente, conciliar, leer_extracto

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
ESPERADO = {"pagada": "pagada", "parcial": "parcial", "duplicado": "duplicado", "referencia_erronea": "revisar",
            "impagada_vencida": "vencida", "impagada_no_vencida": "no_vencida"}
CAMPOS = [("numero", "numero"), ("id_fiscal_cliente", "id_fiscal"), ("fecha_emision", "emision"),
          ("vencimiento", "vencimiento"), ("base", "base"), ("iva", "iva"), ("total", "total")]


def main() -> None:
    verdad = json.loads((DATOS / "verdad.json").read_text())
    hoy = date.fromisoformat(verdad["hoy"])
    por_num = {f["numero"]: f for f in verdad["facturas"]}
    agente = Agente()
    inicio = time.time()
    pdfs = sorted((DATOS / "facturas").glob("*.pdf"))
    with ThreadPoolExecutor(5) as pool:
        facturas = list(pool.map(agente.extraer, pdfs))
    for f, p in zip(facturas, pdfs):
        f["archivo"] = p.name
    res = conciliar(facturas, leer_extracto(DATOS / "extracto.csv"), hoy)
    a_reclamar = [r for r in res if r.estado in ("vencida", "parcial", "duplicado")]
    with ThreadPoolExecutor(5) as pool:
        for r, email in zip(a_reclamar, pool.map(lambda r: agente.redactar(r, hoy), a_reclamar)):
            r.email = email

    campos_ok = campos_total = estados_ok = 0
    filas = []
    for r in res:
        v = por_num.get(r.factura["numero"]) or por_num.get(r.factura["archivo"].removesuffix(".pdf"))
        errores = []
        for k_ext, k_v in CAMPOS:
            campos_total += 1
            a, b = r.factura.get(k_ext), v[k_v]
            ok = abs(float(a) - float(b)) <= 0.01 if isinstance(b, float) else str(a).strip() == str(b)
            campos_ok += ok
            if not ok:
                errores.append(f"{k_ext}: {a!r} ≠ {b!r}")
        esperado = ESPERADO[v["caso"]]
        estados_ok += r.estado == esperado
        filas.append({**asdict(r), "esperado": esperado, "acierto": r.estado == esperado, "errores_extraccion": errores})

    salida = {
        "fecha": time.strftime("%Y-%m-%d %H:%M"), "facturas": len(res),
        "campos_correctos": campos_ok, "campos_totales": campos_total,
        "estados_correctos": estados_ok, "emails": len(a_reclamar),
        "a_revision": sum(r.estado == "revisar" for r in res),
        "tokens": agente.tokens, "segundos": round(time.time() - inicio, 1), "filas": filas,
    }
    (RAIZ / "resultados").mkdir(exist_ok=True)
    (RAIZ / "resultados" / "ejecucion.json").write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=str))
    print(f"campos {campos_ok}/{campos_total} · estados {estados_ok}/{len(res)} · {len(a_reclamar)} emails · "
          f"{salida['a_revision']} a revisión · {agente.tokens} tokens · {salida['segundos']} s")
    for f in filas:
        if not f["acierto"] or f["errores_extraccion"]:
            print(f"  ✗ {f['factura']['numero']}: {f['estado']} (esperado {f['esperado']}) {f['errores_extraccion']} {f['motivo']}")


if __name__ == "__main__":
    main()
