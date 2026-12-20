# Agente de cobros: extracción, conciliación y reclamaciones

> [English version](README.md)

El agente lee 20 facturas PDF (en español y en alemán, con formatos de fecha y de importe distintos) y las cruza con el extracto bancario. Para cada factura decide si está pagada, pagada a medias, pagada dos veces, vencida o pendiente de revisión humana. Para las que hay que reclamar, redacta el email en el idioma del cliente.

**Reparto del trabajo**
- **Claude** hace lo que cuesta programar:
  - leer PDFs heterogéneos con salida estructurada;
  - avisar de problemas fiscales;
  - escribir la reclamación en español o en alemán.
- **El código** hace lo que tiene que ser exacto y auditable:
  - comprobar que base + IVA = total;
  - casar referencias e importes;
  - detectar pagos parciales y duplicados;
  - decidir qué va a revisión humana. Un pago del importe exacto pero con la referencia mal puesta no se da por cobrado sin que lo confirme una persona.
- **Los emails son borradores.** No se envía nada sin revisión humana.

Todos los datos son ficticios y se generan con `datos/generar.py`.

## Cómo se prueba

```bash
ant auth login                    # o define ANTHROPIC_API_KEY
uv run pytest -q                  # reglas de conciliación contra la verdad, sin red
uv run python -m evals.ejecutar   # pipeline completo con Claude
uv run uvicorn app:app --port 8767
```

| Resultado (14/12/2026, claude-opus-5-5, esfuerzo low) | |
|---|---|
| Campos extraídos correctamente | 140/140 |
| Estado de cobro correcto | 20/20 |
| Reclamaciones redactadas (2 vencidas, 1 parcial, 1 duplicado) | 4 |
| A revisión humana (referencia errónea) | 1 |
| Tiempo, 20 facturas en paralelo | 17 s |

**Lo que enseñó la primera pasada.** Dio 15/20. En 5 facturas alemanas el modelo avisó de algo que era verdad: las facturas de prueba que yo había generado mezclaban mantenimiento (un servicio) con la mención "entrega intracomunitaria de bienes". El aviso iba en el campo de dudas de lectura y bloqueaba la conciliación. Lo arreglé en dos sitios:
- separé las *observaciones fiscales*, que se muestran pero no bloquean, de las *dudas de lectura*, que mandan la factura a revisión;
- corregí la mención legal en las facturas para usar la inversión del sujeto pasivo.
