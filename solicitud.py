from datetime import date
from pathlib import Path
import re
from io import BytesIO
from docx import Document
from docx.shared import Mm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from perfiles import texto

VACIO="[Por completar]"
MUNICIPIO="MUNICIPALIDAD PROVINCIAL DE CHINCHA"
DESTINO="SEÑOR ALCALDE DE LA "+MUNICIPIO
PIE="Municipalidad Provincial de Chincha — Plaza de Armas S/N, Chincha Alta — Portal de Trámites JurisBot"
CIERRE="POR TANTO: Solicito a usted acceder a lo peticionado por ser de justicia."
MESES="enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()

def anexos(d,extra):
    seleccion=d.get("comunes",[])
    if not isinstance(seleccion,list) or len(seleccion)>12:
        raise ValueError("Revisa la selección de anexos.")
    items=[]
    for line in seleccion+extra.splitlines():
        if not isinstance(line,str) or len(line)>1500:
            raise ValueError("Revisa el texto de los anexos.")
        limpio=re.sub(r"^\s*(?:[•☐☑✓*-]|\d+[.)])\s+","",line).strip()
        if limpio and limpio.casefold() not in {item.casefold() for item in items}:
            items.append(limpio)
    if len(items)>50 or sum(map(len,items))>2100:
        raise ValueError("Reduce la lista a 50 anexos y 2100 caracteres.")
    return items

def preparar(d,version,exp=None):
    limites=dict(tipo=55,fecha=10,entidad=200,autoridad=100,asunto=180,ref=140,nombre=150,tipo_doc=3,dni=12,
                 domicilio=250,provincia=100,departamento=100,celular=22,email=120,pedido=3500,hechos=6000,
                 derecho=6000,anexos=1500)
    v={k:texto(d,k,n) for k,n in limites.items()}
    tipos=("Solicitud","Recurso de reconsideración","Descargo","Solicitud de información",
           "Escrito de Descargo de Multa","Recurso de Reconsideración","Solicitud de Licencia - FUT",
           "Reclamo por Cobro Indebido","Solicitud de Fraccionamiento de Multa")
    if v["tipo"] not in tipos:
        raise ValueError("Selecciona el tipo de escrito.")
    if v["tipo_doc"] not in ("DNI","CE","RUC"):
        raise ValueError("Selecciona el tipo de documento.")
    if any(not v[k] for k in ("nombre","pedido","hechos","entidad","asunto")):
        raise ValueError("Completa los campos obligatorios.")
    try:
        dia=date.fromisoformat(v["fecha"])
    except ValueError:
        raise ValueError("Revisa la fecha.") from None
    if v["dni"] and not re.fullmatch({"DNI":"[0-9]{8}","RUC":"[0-9]{11}","CE":"[0-9a-zA-Z]{6,12}"}[v["tipo_doc"]],v["dni"]):
        raise ValueError("Verifica el número de DNI (8 dígitos), RUC (11 dígitos) o CE (6 a 12 caracteres).")
    tipo="C.E." if v["tipo_doc"]=="CE" else v["tipo_doc"]
    identidad=tipo+": "+(v["dni"] or VACIO)
    contacto=" · ".join(x for x in (v["celular"],v["email"]) if x)
    if v["autoridad"]:
        destino=f"{v['autoridad']} DE LA {v['entidad']}".upper()
    else:
        destino=DESTINO if v["entidad"].upper()==MUNICIPIO else v["entidad"].upper()
    lista=anexos(d,v["anexos"])
    derecho=v["derecho"] or "[Sustento jurídico por completar]"
    intro=(f"Yo, {v['nombre']}, identificado(a) con {tipo} N.° {v['dni'] or VACIO}, "
           f"con domicilio en {v['domicilio'] or VACIO}, provincia de {v['provincia'] or VACIO}, "
           f"departamento de {v['departamento'] or VACIO}, ante usted respetuosamente me presento y digo:")
    return dict(titulo="SOLICITUD ADMINISTRATIVA" if v["tipo"] in ("Solicitud","Solicitud de información") else v["tipo"].upper(),
        subtitulo="Mesa de Partes Virtual / Trámite Documentario",municipio=MUNICIPIO,
        fecha=f"Fecha: Chincha, {dia.day} de {MESES[dia.month-1]} de {dia.year}",version=version,
        fecha_lugar=f"Chincha Alta, {dia.day} de {MESES[dia.month-1]} de {dia.year}.",
        asunto=v["asunto"],destino=destino,referencia=v["ref"],intro=intro,
        persona=[("user","Nombres y Apellidos",v["nombre"]),("id","DNI / RUC / C.E.",v["dni"] or VACIO),
                 ("pin","Domicilio",v["domicilio"] or VACIO),("phone","Teléfono / Correo",contacto or VACIO)],
        secciones=[("file","I. FUNDAMENTOS DE HECHO",v["hechos"]),("scale","II. FUNDAMENTOS DE DERECHO",derecho),
                   ("file","III. PETITORIO",v["pedido"]),("clip","IV. DOCUMENTOS ANEXOS",lista)],
        nombre=v["nombre"],identidad=identidad,cierre=CIERRE,pie=PIE)

def expediente(exp,perfil,version):
    import json
    monto="S/ %.2f"%exp["monto"] if exp["monto"] is not None else VACIO
    hechos=[f"Documento: {exp['tipo_documento'] or VACIO}. Monto: {monto}.",
            "Fecha de notificación: "+(exp["fecha_notificacion"] or VACIO)+".",
            "Plazo orientativo por verificar: "+(exp["fecha_limite"] or VACIO)+"."]
    hechos.extend(str(x) for x in json.loads(exp["inconsistencias"] or "[]"))
    data=dict(perfil,tipo="Descargo",fecha=date.today().isoformat(),entidad=exp["entidad"] or "Municipalidad Provincial de Chincha",
              asunto="Revisión del documento notificado",ref="CUIS "+(exp["codigo_cuis"] or VACIO),
              pedido="Solicito que se revisen los hechos y documentos indicados en este escrito.",hechos="\n".join(hechos))
    return preparar(data,version,exp)

def word(v):
    doc=Document()
    sec=doc.sections[0]
    sec.page_width,sec.page_height=Mm(210),Mm(297)
    sec.top_margin,sec.bottom_margin=Mm(17),Mm(20)
    sec.left_margin=sec.right_margin=Mm(19)
    sec.footer_distance=Mm(10)
    style=doc.styles["Normal"]
    style.font.name="Times New Roman"
    style.font.size=Pt(10.5)
    style.font.color.rgb=RGBColor.from_string("0F172A")
    style.paragraph_format.space_after=Pt(5)
    style.paragraph_format.line_spacing=1.13
    style.paragraph_format.widow_control=True
    def run(p,t,size=10.5,color="0F172A",bold=False,font="Times New Roman"):
        a=p.add_run(t)
        a.font.size=Pt(size)
        a.font.name=font
        a.font.color.rgb=RGBColor.from_string(color)
        a.bold=bold
    def tag(name,**attrs):
        el=OxmlElement("w:"+name)
        for k,val in attrs.items():
            el.set(qn("w:"+k),val)
        return el
    def borders(table,accent=False):
        edges=tag("tblBorders")
        for edge in ("top","bottom","left","right","insideV","insideH"):
            blue=accent and edge=="left"
            edges.append(tag(edge,val="single",sz="16" if blue else "6",color="0F4C81" if blue else "E2E8F0"))
        table._tbl.tblPr.append(edges)
        pad=tag("tblCellMar")
        for side in ("top","bottom","left","right"):
            pad.append(tag(side,w="155" if side in ("left","right") else "95",type="dxa"))
        table._tbl.tblPr.append(pad)
    def line(p,color="E2E8F0",edge="bottom"):
        node=tag("pBdr")
        node.append(tag(edge,val="single",sz="7",space="6",color=color))
        p._p.get_or_add_pPr().append(node)
    def celltext(cell):
        p=cell.paragraphs[0]
        p.paragraph_format.space_after=Pt(0)
        return p
    mast=doc.add_table(rows=1,cols=3)
    mast.autofit=False
    for i,w in enumerate([14,75,83]):
        mast.columns[i].width=Mm(w)
        mast.cell(0,i).width=Mm(w)
        mast.cell(0,i).vertical_alignment=1
    celltext(mast.cell(0,0)).add_run().add_picture(str(Path(__file__).resolve().parent/'static/img/escudo-chincha.png'),height=Mm(16))
    run(celltext(mast.cell(0,1)),MUNICIPIO,9,"0F4C81",True)
    p=celltext(mast.cell(0,2))
    p.alignment=2
    run(p,v["fecha"],9,"475569",False,"Consolas")
    rule=tag("tblBorders")
    rule.append(tag("bottom",val="single",sz="9",color="0F4C81"))
    mast._tbl.tblPr.append(rule)
    p=doc.add_paragraph()
    p.alignment=1
    p.paragraph_format.space_before=Pt(12)
    p.paragraph_format.space_after=Pt(12)
    run(p,v["titulo"],19,"0F172A",True,"Georgia")
    run(p,"\n"+v["subtitulo"],10,"475569")
    grid=doc.add_table(rows=1,cols=2)
    borders(grid)
    grid.rows[0]._tr.get_or_add_trPr().append(tag("cantSplit"))
    p=grid.cell(0,0).paragraphs[0]
    run(p,"SUMILLA\n",9,"0F4C81",True)
    run(p,v["asunto"],10)
    p=grid.cell(0,0).add_paragraph()
    run(p,"DESTINATARIO\n",9,"0F4C81",True)
    run(p,v["destino"],9.5)
    if v["referencia"]:
        run(p,"\nRef. "+v["referencia"],9,"475569",False,"Consolas")
    for i,(_,label,value) in enumerate(v["persona"]):
        cell=grid.cell(0,1)
        p=cell.add_paragraph() if i else cell.paragraphs[0]
        run(p,label+": ",9,"475569",True)
        run(p,value,9.5)
    p=doc.add_paragraph(v["intro"])
    p.paragraph_format.space_before=Pt(10)
    for icon,title,value in v["secciones"]:
        table=doc.add_table(rows=1,cols=1)
        borders(table,True)
        if len(str(value))<380:
            table.rows[0]._tr.get_or_add_trPr().append(tag("cantSplit"))
        cell=table.cell(0,0)
        p=cell.paragraphs[0]
        p.paragraph_format.keep_with_next=True
        run(p,title,10,"0F4C81",True)
        if icon=="clip":
            for item in value or ["Sin anexos declarados."]:
                cell.add_paragraph(("• " if value else "")+item)
        else:
            cell.add_paragraph(value)
        p=doc.add_paragraph()
        p.paragraph_format.line_spacing=Pt(3)
    p=doc.add_paragraph()
    p.paragraph_format.keep_with_next=True
    run(p,v["cierre"].split(": ",1)[0]+": ",10,"0F4C81",True)
    run(p,v["cierre"].split(": ",1)[1],10)
    p=doc.add_paragraph()
    p.alignment=2
    p.paragraph_format.space_before=Pt(12)
    run(p,v.get("fecha_lugar",v["fecha"]),10)
    p=doc.add_paragraph()
    p.alignment=1
    p.paragraph_format.space_before=Pt(33)
    p.paragraph_format.keep_together=True
    run(p,"__________________________________\nFirma del Solicitante",10,bold=True)
    run(p,"\n"+v["nombre"]+"\n"+v["identidad"],9,"475569")
    p=sec.footer.paragraphs[0]
    line(p,edge="top")
    from docx.enum.text import WD_TAB_ALIGNMENT
    p.paragraph_format.tab_stops.add_tab_stop(Mm(171),WD_TAB_ALIGNMENT.RIGHT)
    run(p,v["pie"]+"\tPág. ",7.4,"475569")
    p._p.append(tag("fldSimple",instr="PAGE"))
    run(p," de ",7.4,"475569")
    p._p.append(tag("fldSimple",instr="NUMPAGES"))
    b=BytesIO()
    doc.save(b)
    b.seek(0)
    return b
