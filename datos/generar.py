"""Genera 20 facturas PDF ficticias, el extracto bancario y la verdad para evaluar.

    uv run python -m datos.generar

Todo es inventado: emisor, clientes, NIF y cuentas. Las discrepancias están puestas a propósito.
"""

import csv
import json
from datetime import date, timedelta
from pathlib import Path

from fpdf import FPDF

AQUI = Path(__file__).resolve().parent
HOY = date(2026, 12, 14)
EMISOR = ("Talleres Mecanor S.L.", "B00000000", "Pol. Ind. Las Fronteras, 28850 Torrejón de Ardoz")

# cliente, id fiscal, país, base, días desde emisión, caso
CLIENTES = [
    ("Construcciones Alba S.A.", "A11111111", "ES", 4200.00, 40, "pagada"),
    ("Hidráulica del Ebro S.L.", "B22222222", "ES", 1850.50, 35, "pagada"),
    ("Kessler Maschinenbau GmbH", "DE111111111", "DE", 9600.00, 50, "pagada"),
    ("Ferretería Industrial Ruiz S.L.", "B33333333", "ES", 620.00, 20, "pagada"),
    ("Montajes Navarra S.L.", "B44444444", "ES", 3075.00, 33, "pagada"),
    ("Baumann Antriebstechnik GmbH", "DE222222222", "DE", 12400.00, 45, "pagada"),
    ("Estructuras Levante S.L.", "B55555555", "ES", 2290.00, 31, "pagada"),
    ("Agro Mecánica Duero S.L.", "B66666666", "ES", 1340.00, 28, "pagada"),
    ("Logística Centro S.A.", "A77777777", "ES", 5800.00, 38, "pagada"),
    ("Weber Fördertechnik GmbH", "DE333333333", "DE", 7150.00, 42, "pagada"),
    ("Talleres Cantábricos S.L.", "B88888888", "ES", 980.00, 25, "pagada"),
    ("Grúas del Sur S.L.", "B99999999", "ES", 4460.00, 36, "pagada"),
    ("Mecanizados Rioja S.L.", "B10101010", "ES", 2730.00, 30, "pagada"),
    ("Schmidt Hydraulik GmbH", "DE444444444", "DE", 3390.00, 34, "pagada"),
    ("Calderería Asturiana S.L.", "B12121212", "ES", 6100.00, 44, "parcial"),
    ("Vogel Industrieservice GmbH", "DE555555555", "DE", 8240.00, 47, "referencia_erronea"),
    ("Instalaciones Turia S.L.", "B13131313", "ES", 1575.00, 39, "duplicado"),
    ("Neumann Stahlbau GmbH", "DE666666666", "DE", 10980.00, 52, "impagada_vencida"),
    ("Suministros Mancha S.L.", "B14141414", "ES", 2150.00, 61, "impagada_vencida"),
    ("Prensas Aragón S.L.", "B15151515", "ES", 3600.00, 12, "impagada_no_vencida"),
]

TXT = {
    "ES": dict(titulo="FACTURA", num="Nº factura", fecha="Fecha", venc="Vencimiento", cliente="Cliente",
               concepto="Concepto", base="Base imponible", iva="IVA 21 %", total="TOTAL", pago="Forma de pago: transferencia a ES00 0000 0000 0000 0000 0000 indicando el nº de factura."),
    "DE": dict(titulo="RECHNUNG", num="Rechnungsnr.", fecha="Rechnungsdatum", venc="Fällig am", cliente="Kunde",
               concepto="Leistung", base="Nettobetrag", iva="USt. 0 % - Steuerschuldnerschaft des Leistungsempfängers (Reverse Charge, Art. 196 MwStSystRL)", total="GESAMTBETRAG", pago="Zahlung per Überweisung auf ES00 0000 0000 0000 0000 0000 unter Angabe der Rechnungsnummer."),
}


def fmt_fecha(d: date, pais: str) -> str:
    return d.strftime("%d.%m.%Y") if pais == "DE" else d.strftime("%d/%m/%Y")


def fmt_eur(x: float, pais: str) -> str:
    s = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} EUR" if pais == "DE" else f"{s} €"


def factura_pdf(n: int, c: tuple, emision: date) -> dict:
    nombre, nif, pais, base, _, caso = c
    t = TXT[pais]
    iva = round(base * 0.21, 2) if pais == "ES" else 0.0
    total = round(base + iva, 2)
    venc = emision + timedelta(days=30)
    numero = f"F-2026-{n:04d}"
    pdf = FPDF()
    pdf.add_page()
    pdf.add_font("DejaVu", "", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf") if Path(
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf").exists() else None
    fuente = "DejaVu" if "dejavu" in pdf.fonts else "Helvetica"
    pdf.set_font(fuente, size=18)
    pdf.cell(0, 12, t["titulo"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(fuente, size=10)
    for linea in (EMISOR[0], f"NIF {EMISOR[1]}", EMISOR[2], ""):
        pdf.cell(0, 5, linea, new_x="LMARGIN", new_y="NEXT")
    for k, v in ((t["num"], numero), (t["fecha"], fmt_fecha(emision, pais)), (t["venc"], fmt_fecha(venc, pais)),
                 (t["cliente"], f"{nombre} ({nif})")):
        pdf.cell(45, 6, k + ":")
        pdf.cell(0, 6, v, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    concepto = "Mantenimiento y repuestos de maquinaria" if pais == "ES" else "Wartung und Ersatzteile für Maschinen"
    pdf.cell(130, 7, f"{t['concepto']}: {concepto}")
    pdf.cell(0, 7, fmt_eur(base, pais), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(130, 7, t["base"])
    pdf.cell(0, 7, fmt_eur(base, pais), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(130, 7, t["iva"])
    pdf.cell(0, 7, fmt_eur(iva, pais), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(fuente, size=12)
    pdf.cell(130, 9, t["total"])
    pdf.cell(0, 9, fmt_eur(total, pais), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(fuente, size=9)
    pdf.ln(6)
    pdf.multi_cell(0, 5, t["pago"])
    pdf.output(str(AQUI / "facturas" / f"{numero}.pdf"))
    return {"numero": numero, "cliente": nombre, "id_fiscal": nif, "pais": pais, "emision": emision.isoformat(),
            "vencimiento": venc.isoformat(), "base": base, "iva": iva, "total": total, "caso": caso}


def main() -> None:
    (AQUI / "facturas").mkdir(exist_ok=True)
    verdad, movs = [], []
    for n, c in enumerate(CLIENTES, start=1):
        emision = HOY - timedelta(days=c[4])
        f = factura_pdf(n, c, emision)
        verdad.append(f)
        pago = emision + timedelta(days=min(c[4] - 2, 28))
        if f["caso"] == "pagada":
            movs.append((pago, f["cliente"].upper(), f"PAGO FRA {f['numero']}", f["total"]))
        elif f["caso"] == "parcial":
            movs.append((pago, f["cliente"].upper(), f"PAGO FRA {f['numero']} A CUENTA", round(f["total"] * 0.6, 2)))
        elif f["caso"] == "referencia_erronea":
            movs.append((pago, f["cliente"].upper(), "RECHNUNG F-2062-0016", f["total"]))
        elif f["caso"] == "duplicado":
            movs.append((pago, f["cliente"].upper(), f"TRANSF {f['numero']}", f["total"]))
            movs.append((pago + timedelta(days=1), f["cliente"].upper(), f"TRANSF {f['numero']}", f["total"]))
    movs.append((HOY - timedelta(days=3), "COMISION MANTENIMIENTO", "COMISION CUENTA", -12.0))
    movs.sort()
    with open(AQUI / "extracto.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["fecha", "ordenante", "concepto", "importe"])
        for d, o, cpt, imp in movs:
            w.writerow([d.isoformat(), o, cpt, f"{imp:.2f}"])
    (AQUI / "verdad.json").write_text(json.dumps({"hoy": HOY.isoformat(), "facturas": verdad}, ensure_ascii=False, indent=2))
    print(f"{len(verdad)} facturas, {len(movs)} movimientos")


if __name__ == "__main__":
    main()
