"""Agente de cobros: extrae facturas PDF, concilia con el extracto y redacta reclamaciones.

Reparto de trabajo deliberado:
- El modelo hace lo que es difícil de programar: leer PDFs con formatos distintos y
  escribir una reclamación con el tono adecuado en español o en alemán.
- El código hace lo que tiene que ser exacto y auditable: cuadrar importes, casar
  referencias, decidir qué se reclama y qué va a revisión humana.
"""

from __future__ import annotations

import base64
import csv
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

import anthropic

MODELO = os.environ.get("MODELO", "claude-opus-5-5")
TOLERANCIA = 0.01

ESQUEMA_FACTURA = {
    "type": "object",
    "properties": {
        "numero": {"type": "string"},
        "cliente": {"type": "string"},
        "id_fiscal_cliente": {"type": "string"},
        "fecha_emision": {"type": "string", "description": "AAAA-MM-DD"},
        "vencimiento": {"type": "string", "description": "AAAA-MM-DD"},
        "base": {"type": "number"},
        "iva": {"type": "number"},
        "total": {"type": "number"},
        "idioma": {"type": "string", "enum": ["es", "de", "en"]},
        "dudas": {"type": "string", "description": "Solo problemas de LECTURA: un campo ilegible, ambiguo o que no cuadra. Vacío si todo se lee bien."},
        "observaciones": {"type": "string", "description": "Avisos fiscales o de negocio (menciones legales, tipo de IVA). No bloquean el cobro. Vacío si nada."},
    },
    "required": ["numero", "cliente", "id_fiscal_cliente", "fecha_emision", "vencimiento", "base", "iva",
                 "total", "idioma", "dudas", "observaciones"],
    "additionalProperties": False,
}

ESQUEMA_EMAIL = {
    "type": "object",
    "properties": {"asunto": {"type": "string"}, "cuerpo": {"type": "string"}},
    "required": ["asunto", "cuerpo"],
    "additionalProperties": False,
}


@dataclass
class Movimiento:
    fecha: str
    ordenante: str
    concepto: str
    importe: float
    usado: bool = False


@dataclass
class Resultado:
    factura: dict
    estado: str = "pendiente"  # pagada | parcial | duplicado | revisar | vencida | no_vencida
    cobrado: float = 0.0
    movimientos: list[Movimiento] = field(default_factory=list)
    motivo: str = ""
    email: dict | None = None


def leer_extracto(ruta: Path) -> list[Movimiento]:
    with open(ruta, newline="") as fh:
        return [Movimiento(r["fecha"], r["ordenante"], r["concepto"], float(r["importe"])) for r in csv.DictReader(fh)]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9 ]", " ", t)


def _mismo_cliente(nombre: str, ordenante: str) -> bool:
    a = {p for p in _norm(nombre).split() if len(p) > 3 and p not in {"GMBH", "S L", "S A"}}
    b = set(_norm(ordenante).split())
    return len(a & b) >= max(1, len(a) // 2)


def conciliar(facturas: list[dict], movs: list[Movimiento], hoy: date) -> list[Resultado]:
    """Reglas deterministas. Nada de esto lo decide el modelo."""
    res = [Resultado(f) for f in facturas]
    # 1) Referencia exacta en el concepto.
    for r in res:
        num = r.factura["numero"]
        r.movimientos = [m for m in movs if num in m.concepto and m.importe > 0]
        for m in r.movimientos:
            m.usado = True
    # 2) Sin referencia: mismo ordenante e importe exacto -> probable, pero a revisión humana.
    for r in res:
        if r.movimientos:
            continue
        candidatos = [m for m in movs if not m.usado and m.importe > 0
                      and abs(m.importe - r.factura["total"]) <= TOLERANCIA
                      and _mismo_cliente(r.factura["cliente"], m.ordenante)]
        if len(candidatos) == 1:
            candidatos[0].usado = True
            r.movimientos = candidatos
            r.estado, r.cobrado = "revisar", candidatos[0].importe
            r.motivo = f"Pago del importe exacto sin la referencia correcta (concepto: '{candidatos[0].concepto}'). Confirmar antes de dar por cobrada."
    # 3) Clasificar.
    for r in res:
        if r.estado == "revisar":
            continue
        total = r.factura["total"]
        r.cobrado = round(sum(m.importe for m in r.movimientos), 2)
        venc = date.fromisoformat(r.factura["vencimiento"])
        if r.factura.get("_dudas"):
            r.estado, r.motivo = "revisar", "La extracción no es fiable: " + r.factura["_dudas"]
        elif len(r.movimientos) > 1 and r.cobrado - total > TOLERANCIA:
            r.estado, r.motivo = "duplicado", f"Cobrado {r.cobrado:.2f} sobre {total:.2f}: hay que devolver {r.cobrado - total:.2f}."
        elif abs(r.cobrado - total) <= TOLERANCIA:
            r.estado = "pagada"
        elif r.cobrado > 0:
            r.estado, r.motivo = "parcial", f"Pendiente {total - r.cobrado:.2f} de {total:.2f}."
        elif venc < hoy:
            r.estado, r.motivo = "vencida", f"Vencida hace {(hoy - venc).days} días, sin cobro."
        else:
            r.estado, r.motivo = "no_vencida", f"Vence el {venc.isoformat()}."
    return res


def validar(f: dict) -> str:
    """Comprobaciones aritméticas sobre lo extraído. Devuelve el problema o ''."""
    problemas = []
    if abs(f["base"] + f["iva"] - f["total"]) > TOLERANCIA:
        problemas.append("base + IVA no suma el total")
    try:
        if date.fromisoformat(f["vencimiento"]) < date.fromisoformat(f["fecha_emision"]):
            problemas.append("vence antes de emitirse")
    except ValueError:
        problemas.append("fecha ilegible")
    if f["dudas"].strip():
        problemas.append(f["dudas"].strip())
    return "; ".join(problemas)


class Agente:
    def __init__(self, llamar: Callable[..., Any] | None = None):
        if llamar is None:
            cliente = anthropic.Anthropic()

            def llamar(**kw: Any) -> Any:
                return cliente.beta.messages.create(
                    model=MODELO, betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)

        self._llamar = llamar
        self.tokens = 0

    def _json(self, resp: Any) -> dict:
        uso = getattr(resp, "usage", None)
        self.tokens += (getattr(uso, "input_tokens", 0) or 0) + (getattr(uso, "output_tokens", 0) or 0)
        if resp.stop_reason != "end_turn":
            raise RuntimeError(f"respuesta incompleta: {resp.stop_reason}")
        return json.loads("".join(b.text for b in resp.content if b.type == "text"))

    def extraer(self, pdf: Path) -> dict:
        datos = base64.standard_b64encode(pdf.read_bytes()).decode()
        resp = self._llamar(
            max_tokens=4000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_FACTURA}},
            messages=[{"role": "user", "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": datos}},
                {"type": "text", "text": "Extrae los datos de esta factura emitida por nosotros. Importes como "
                 "número con punto decimal. Fechas en AAAA-MM-DD aunque el documento use otro formato. "
                 "El idioma es el del documento. En 'dudas' anota solo lo que no se lea con claridad; los avisos "
                 "fiscales van en 'observaciones'."},
            ]}],
        )
        f = self._json(resp)
        f["_dudas"] = validar(f)
        return f

    def redactar(self, r: Resultado, hoy: date) -> dict:
        f = r.factura
        situacion = {
            "vencida": f"La factura {f['numero']} de {f['total']:.2f} EUR venció el {f['vencimiento']} y no consta el pago.",
            "parcial": f"De la factura {f['numero']} ({f['total']:.2f} EUR) se ha recibido {r.cobrado:.2f} EUR; quedan {f['total'] - r.cobrado:.2f} EUR.",
            "duplicado": f"La factura {f['numero']} ({f['total']:.2f} EUR) se ha pagado dos veces; hay que devolver {r.cobrado - f['total']:.2f} EUR al cliente.",
        }[r.estado]
        idioma = {"de": "alemán", "en": "inglés"}.get(f["idioma"], "español")
        resp = self._llamar(
            max_tokens=4000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_EMAIL}},
            system="Escribes emails de cuentas a cobrar de Talleres Mecanor S.L. a clientes con los que hay "
                   "relación. Tono cordial y directo, breve (menos de 120 palabras), sin amenazas ni recargos "
                   "que no estén pactados. Firma: Departamento de Administración, Talleres Mecanor. "
                   "Si es un pago duplicado, el email ofrece la devolución y pide la cuenta de destino.",
            messages=[{"role": "user", "content": f"Hoy es {hoy.isoformat()}. Cliente: {f['cliente']}. "
                       f"{situacion} Escribe el email en {idioma}."}],
        )
        return self._json(resp)


def procesar(agente: Agente, carpeta: Path, extracto: Path, hoy: date, al_extraer=None) -> list[Resultado]:
    facturas = []
    for pdf in sorted(carpeta.glob("*.pdf")):
        f = agente.extraer(pdf)
        f["archivo"] = pdf.name
        facturas.append(f)
        if al_extraer:
            al_extraer(f)
    res = conciliar(facturas, leer_extracto(extracto), hoy)
    for r in res:
        if r.estado in ("vencida", "parcial", "duplicado"):
            r.email = agente.redactar(r, hoy)
    return res
