"""Borradores de escrito (.docx y vista imprimible) precargados desde un expediente."""
import io
import json
from datetime import date, datetime, timedelta

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

PLAZO_DIAS_HABILES = 15


def sumar_dias_habiles(inicio, n):
    """Suma días hábiles (lun-vie). No considera feriados: el resultado es ORIENTATIVO."""
    d = inicio
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def calcular_fecha_limite(fecha_iso):
    try:
        return sumar_dias_habiles(date.fromisoformat(fecha_iso), PLAZO_DIAS_HABILES).isoformat()
    except (TypeError, ValueError):
        return None


def contexto_borrador(exp, usuario):
    incons = json.loads(exp["inconsistencias"] or "[]")
    monto = f"S/ {exp['monto']:.2f}" if exp["monto"] is not None else "[monto no legible]"
    ctx = {
        "solicitante": usuario["nombre"],
        "email": usuario["email"],
        "entidad": exp["entidad"] or "Municipalidad Provincial de Cañete",
        "tipo_documento": exp["tipo_documento"] or "documento municipal",
        "cuis": exp["codigo_cuis"] or "[código no legible]",
        "monto": monto,
        "fecha_notificacion": exp["fecha_notificacion"] or "[fecha no legible]",
        "fecha_limite": exp["fecha_limite"] or "[no calculada]",
        "inconsistencias": incons,
        "hoy": date.today().strftime("%d/%m/%Y"),
    }
    ctx["parrafos"] = _parrafos(ctx)
    return ctx


def _parrafos(c):
    p = [
        f"Yo, {c['solicitante']}, identificado(a) con DNI N.° [COMPLETAR], con domicilio en [COMPLETAR], "
        f"correo {c['email']}, ante usted me presento y expongo:",
        f"1. Que he sido notificado(a) con el/la {c['tipo_documento']} con código/CUIS {c['cuis']}, "
        f"por un monto de {c['monto']}, con fecha de notificación {c['fecha_notificacion']}.",
    ]
    if c["inconsistencias"]:
        p.append("2. Que, de la revisión del documento, se observan las siguientes inconsistencias, "
                 "que solicito sean evaluadas:")
        p.extend(f"   - {i}" for i in c["inconsistencias"])
    else:
        p.append("2. Que no estoy de acuerdo con lo resuelto y solicito la revisión del caso: [DETALLAR FUNDAMENTOS].")
    p += [
        "3. Que presento este escrito dentro del plazo previsto por la normativa del procedimiento administrativo "
        f"(fecha límite orientativa: {c['fecha_limite']}; verifique el plazo exacto en Mesa de Partes).",
        "POR LO EXPUESTO: solicito que se admita a trámite el presente recurso y se disponga la revisión del acto "
        "administrativo señalado.",
        "OTROSÍ: adjunto copia del documento notificado y copia de mi DNI.",
    ]
    return p


def construir_docx(ctx):
    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(11)
    t = d.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("BORRADOR – RECURSO ADMINISTRATIVO")
    r.bold = True
    r.font.size = Pt(14)
    d.add_paragraph(f"SEÑOR(A) GERENTE / JEFE DE LA {ctx['entidad'].upper()}").runs[0].bold = True
    d.add_paragraph(f"Cañete, {ctx['hoy']}")
    for par in ctx["parrafos"]:
        d.add_paragraph(par)
    d.add_paragraph("\n\n______________________________\nFirma\n" + ctx["solicitante"])
    nota = d.add_paragraph("Documento generado por JurisBot Municipal como borrador orientativo. "
                           "No constituye asesoría legal; revise y complete los campos [COMPLETAR].")
    nota.runs[0].italic = True
    nota.runs[0].font.size = Pt(8)
    buf = io.BytesIO()
    d.save(buf)
    buf.seek(0)
    return buf
