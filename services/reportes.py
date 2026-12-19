"""Reportes de gestión. Sin contenidos de chats, diagnósticos ni perfiles privados."""
import csv
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from flask import Blueprint, abort, g, jsonify, render_template, request, send_file
import db
from services import rag

bp = Blueprint("reportes", __name__, url_prefix="/admin/reportes")
ROOT = Path(__file__).resolve().parents[1]
TITLES = {
    "ejecutivo":"Resumen ejecutivo",
    "solicitudes":"Solicitudes y expedientes",
    "multas":"Multas y consultas RAG",
    "uso":"Auditoría, cuotas y uso B2G",
}
ROLES = {"admin_normativo":"Administrador", "analista_municipal":"Analista",
         "ciudadano":"Ciudadano","invitado":"Invitado"}
ESTADOS = {"ok":"Con respaldo","abstencion":"Abstención","error_api":"Error de API"}
BLOQUEOS = {"cuenta_bloqueada","usuario_bloqueado_admin"}
PAGE = 15
ESCUDO = ROOT/"static"/"img"/"escudo-chincha.png"
MUNI = "Municipalidad Provincial de Chincha"

@bp.before_request
def solo_admin():
    if not g.get("user") or g.user["rol"]!="admin_normativo":
        abort(403)

def existe(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='registro_escritos'").fetchone()

def registrar(doc,modo):
    """Un evento por operación de escritorio, sin el texto del escrito."""
    with db.transaction() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS registro_escritos(
          id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          tipo TEXT NOT NULL, area TEXT NOT NULL, estado TEXT NOT NULL, version TEXT NOT NULL)""")
        c.execute("INSERT INTO registro_escritos(fecha,usuario_id,tipo,area,estado,version) VALUES(?,?,?,?,?,?)",
                  (datetime.now().isoformat(timespec="seconds"),g.user["id"],doc["titulo"],doc["destino"],modo,doc["version"]))

def defaults():
    return dict(tipo="ejecutivo",desde=(date.today()-timedelta(days=29)).isoformat(),hasta=date.today().isoformat(),
                estado="",area="",usuario="",rol="")

def filtros():
    f=defaults()
    for key in f:
        f[key]=request.form.get(key,f[key]).strip()
        if len(f[key])>220:
            abort(400)
    try:
        start,end=date.fromisoformat(f["desde"]),date.fromisoformat(f["hasta"])
    except ValueError:
        abort(400)
    if start>end or end==date.max or f["tipo"] not in TITLES or (f["rol"] and f["rol"] not in ROLES):
        abort(400)
    if f["usuario"] and not re.fullmatch("[0-9]{1,15}",f["usuario"]):
        abort(400)
    f.update(desde=start.isoformat(),hasta=end.isoformat())
    return f

def sanitize(value):
    return re.sub(r"[\x00-\x08\x0b-\x1f]","",str(value or "")).strip()

def display_role(role):
    return ROLES.get(role,role)

def records(c,f):
    """Extrae solo columnas operativas. Los registros sin identidad quedan fuera del filtro personal."""
    bounds=(f["desde"],(date.fromisoformat(f["hasta"])+timedelta(days=1)).isoformat())
    def query(sql):
        return c.execute(sql,bounds)
    kind=f["tipo"]
    if kind in ("ejecutivo","solicitudes","multas"):
        for x in query("""SELECT e.id,e.usuario_id,e.tipo_documento,e.entidad,e.codigo_cuis,e.monto,
                   e.fecha_limite,e.creado_en,u.nombre,u.rol FROM expedientes e JOIN usuarios u ON u.id=e.usuario_id
                   WHERE e.creado_en>=? AND e.creado_en<?"""):
            due=x["fecha_limite"]
            status="Sin plazo" if not due else ("Vencido" if due<f["hasta"] else "En plazo")
            yield dict(fecha=x["creado_en"],clase="Expediente",uid=x["usuario_id"],usuario=x["nombre"],rol=x["rol"],
                       area=x["entidad"] or "",estado=status,detalle=x["tipo_documento"] or "Documento",
                       codigo="EXP-"+str(x["id"]),cuis=x["codigo_cuis"] or "",monto=x["monto"],plazo=due)
    if kind in ("ejecutivo","solicitudes") and existe(c):
        for x in query("""SELECT r.*,u.nombre,u.rol FROM registro_escritos r JOIN usuarios u ON u.id=r.usuario_id
                        WHERE fecha>=? AND fecha<?"""):
            yield dict(fecha=x["fecha"],clase="Solicitud",uid=x["usuario_id"],usuario=x["nombre"],rol=x["rol"],
                       area=x["area"],estado=x["estado"],detalle=x["tipo"],codigo="BOR-"+str(x["id"]),version=x["version"])
    if kind in ("ejecutivo","multas","uso") and not f["usuario"] and not f["area"]:
        for x in query("""SELECT fecha,rol,estado_respuesta,latencia_ms,desde_cache,normas_citadas,corpus_version
                          FROM auditoria_consultas WHERE fecha>=? AND fecha<?"""):
            yield dict(fecha=x["fecha"],clase="RAG",rol=x["rol"],estado=ESTADOS.get(x["estado_respuesta"],x["estado_respuesta"]),
                       ms=x["latencia_ms"],cache=x["desde_cache"],version=x["corpus_version"],fuentes=x["normas_citadas"],
                       confianza="No registrada",consultas=1)
    if kind in ("ejecutivo","uso") and not f["area"]:
        for x in query("""SELECT q.*,u.rol,u.nombre FROM cuotas_uso q JOIN usuarios u ON u.id=q.usuario_id
                         WHERE fecha>=? AND fecha<?"""):
            yield dict(fecha=x["fecha"],clase="Cuota",rol=x["rol"],uid=x["usuario_id"],usuario=x["nombre"],
                       estado="Consumo",usadas=x["consultas"],ocr=x["ocr"])
        if not f["usuario"]:
            for x in query("""SELECT fecha,sum(consultas) n FROM cuotas_invitado
                            WHERE fecha>=? AND fecha<? GROUP BY fecha"""):
                yield dict(fecha=x["fecha"],clase="Cuota",rol="invitado",estado="Consumo",usadas=x["n"],ocr=0)
        for x in query("""SELECT e.fecha,e.tipo,e.usuario_id,e.detalle,u.nombre,u.rol FROM eventos_seguridad e
                         LEFT JOIN usuarios u ON u.id=e.usuario_id WHERE e.fecha>=? AND e.fecha<?
                         AND e.tipo NOT IN ('reporte_exportado','reporte_impreso')"""):
            uid,role,name=x["usuario_id"],x["rol"],x["nombre"]
            if x["tipo"] in ("usuario_bloqueado_admin","usuario_activo","cuotas_editadas"):
                m=re.fullmatch(r"uid=(\d+)",x["detalle"] or "")
                target=c.execute("SELECT id,rol,nombre FROM usuarios WHERE id=?",(m[1],)).fetchone() if m else None
                uid,role,name=tuple(target) if target else (None,None,None)
            yield dict(fecha=x["fecha"],clase="B2G" if x["tipo"]=="vista_b2g" else "Seguridad",rol=role or "",uid=uid,usuario=name,
                       estado="Bloqueo" if x["tipo"] in BLOQUEOS else ("Vista B2G" if x["tipo"]=="vista_b2g" else "Evento"),detalle=x["tipo"])

FIELDS={
 "solicitudes":[("fecha","Fecha"),("codigo","Registro"),("detalle","Documento"),("usuario","Solicitante / cuenta"),
                ("rol","Rol"),("area","Área o entidad"),("estado","Estado"),("plazo","Plazo orientativo"),("version","Corpus")],
 "multas":[("fecha","Fecha"),("clase","Tipo"),("rol","Rol"),("estado","Estado"),("detalle","Documento"),
           ("cuis","CUIS"),("monto","Monto S/"),("plazo","Plazo"),("fuentes","Fuentes"),("confianza","Confianza"),("version","Corpus")],
 "uso":[("fecha","Fecha"),("clase","Tipo"),("rol","Rol"),("usuario","Cuenta"),("estado","Estado"),("detalle","Evento"),
        ("usadas","Cuota chat"),("ocr","Cuota OCR"),("ms","Latencia ms"),("cache","Caché"),("version","Corpus")],
 "ejecutivo":[("fecha","Día"),("rol","Rol"),("sol","Escritos"),("exp","Expedientes"),("rag","Consultas RAG"),("ab","Abstenciones"),
              ("cache_n","Caché"),("ms","Media ms"),("usadas","Cuota chat"),("ocr","Cuota OCR"),("bloq","Bloqueos")]
}
NOTES={
 "solicitudes":"Una fila por expediente o generación de borrador desde la instalación. No acredita presentación. Los plazos se comparan con el fin del periodo.",
 "multas":"Se incluyen documentos OCR y consultas. Los plazos son orientativos. No se registra confianza numérica. Las fuentes corresponden a las citas del RAG.",
 "uso":"La cuota es consumo diario, separado de la auditoría RAG. En bloqueos manuales se muestra la cuenta afectada. No se incluyen las exportaciones del propio reporte.",
 "ejecutivo":"Agrupación por día y rol. Las generaciones de escritos no equivalen a solicitudes presentadas. El consumo de cuota no se suma a las consultas RAG."
}
def build(f):
    c=db.get_db()
    kind=f["tipo"]
    details=[]
    groups=defaultdict(Counter)
    totals=Counter()
    states=set()
    areas=set()
    chart=Counter()
    c.execute("BEGIN")
    try:
        version=rag.corpus_version(c)
        for row in records(c,f):
            status=row["estado"]
            area=sanitize(row.get("area"))
            states.add(status)
            if area:areas.add(area)
            if (f["estado"] and status!=f["estado"]) or (f["area"] and f["area"].casefold() not in area.casefold()):
                continue
            if (f["rol"] and f["rol"]!=row["rol"]) or (f["usuario"] and str(row.get("uid"))!=f["usuario"]):
                continue
            role=display_role(row["rol"]) or "Sin identificar"
            day=row["fecha"][:10]
            cls=row["clase"]
            m=dict(sol=int(cls=="Solicitud"),exp=int(cls=="Expediente"),rag=int(cls=="RAG"),
                   ab=int(status=="Abstención"),cache_n=row.get("cache",0),lat=row.get("ms",0),
                   usadas=row.get("usadas",0),ocr=row.get("ocr",0),bloq=int(status=="Bloqueo"),
                   late=int(status=="Vencido"),cuis=int(bool(row.get("cuis"))))
            totals.update(m)
            groups[(day,role)].update(m)
            if kind=="ejecutivo":
                chart[day]+=m["rag"]
            elif kind=="uso":
                chart[role]+=m["usadas"]+m["ocr"]
            else:
                chart[status]+=1
            if kind!="ejecutivo":
                row["rol"]=role
                row["fecha"]=row["fecha"].replace("T"," ")[:19]
                if "cache" in row:row["cache"]="Sí" if row["cache"] else "No"
                details.append(row)
        cutoff=datetime.now().isoformat(sep=" ",timespec="seconds")
    finally:
        c.rollback()
    def avg(t):
        return round(t["lat"]/t["rag"],1) if t["rag"] else None
    if kind=="ejecutivo":
        for (day,role),t in groups.items():
            details.append(dict(t,fecha=day,rol=role,ms=avg(t)))
        chart=dict(sorted(chart.items()))
    kpis={"ejecutivo":[("Consultas RAG",totals["rag"]),("Escritos",totals["sol"]),("Expedientes",totals["exp"]),("Bloqueos",totals["bloq"])],
          "solicitudes":[("Escritos",totals["sol"]),("Expedientes",totals["exp"]),("Plazos vencidos",totals["late"]),("Documentos con CUIS",totals["cuis"])],
          "multas":[("Documentos con CUIS",totals["cuis"]),("Plazos vencidos",totals["late"]),("Consultas RAG",totals["rag"]),("Abstenciones",totals["ab"])],
          "uso":[("Cuota chat usada",totals["usadas"]),("Análisis OCR",totals["ocr"]),("Bloqueos",totals["bloq"]),("Latencia media · ms",avg(totals) if totals["rag"] else "—"),("Desde caché",totals["cache_n"])]}[kind]
    details.sort(key=lambda x:x["fecha"],reverse=True)
    fields=FIELDS[kind]
    rows=[[r.get(k) if r.get(k) not in (None,"") else "—" for k,label in fields] for r in details]
    note=NOTES[kind]
    if f["usuario"] or f["area"]:note+=" Se excluyen las consultas anónimas y los registros sin el dato filtrado."
    if kind=="ejecutivo" and len(chart)>31:
        monthly=Counter()
        for day,n in chart.items():monthly[day[:7]]+=n
        chart=monthly
    return dict(title=TITLES[kind],filters=f,cutoff=cutoff,version=version,headers=[label for _,label in fields],rows=rows,
                total=len(rows),kpis=kpis,chart=dict(chart),chart_title={"ejecutivo":"Consultas RAG por periodo","uso":"Consumo de cuotas por rol"}.get(kind,"Registros por estado"),
                note=note,states=sorted(states),areas=sorted(areas)[:150])

def safe(x):
    if not isinstance(x,str):return x
    x=sanitize(x).lstrip("\ufeff").strip()
    return "'"+x if x.startswith(("=","+","-","@")) else x

def csvfile(data):
    output=io.StringIO(newline="")
    writer=csv.writer(output,delimiter=";",lineterminator="\r\n")
    writer.writerow(data["headers"])
    for row in data["rows"]:writer.writerow([safe(x) for x in row])
    return output.getvalue().encode("utf-8-sig")

def summary(data):
    f=data["filters"]
    return [("Municipalidad",MUNI),("Reporte",data["title"]),("Periodo",f["desde"]+" al "+f["hasta"]),
            ("Corte",data["cutoff"]),("corpus_version",data["version"]),("Filas",data["total"])]+[
            (name,f[key] or "Todos") for key,name in (("estado","Estado"),("area","Área"),("usuario","ID de usuario"),("rol","Rol"))]+data["kpis"]+[("Alcance",data["note"])]

def excel(data):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb=Workbook()
    sh=wb.active
    sh.title="Resumen"
    sh.append(["JURISBOT MUNICIPAL","Reportes · Chincha"])
    for row in summary(data):sh.append([safe(x) for x in row])
    rows=wb.create_sheet("Datos")
    rows.append(data["headers"])
    for values in data["rows"]:rows.append([safe(x) for x in values])
    rows.auto_filter.ref=rows.dimensions
    for sheet in (sh,rows):
        sheet.freeze_panes="A2"
        sheet.sheet_view.showGridLines=False
        sheet.print_title_rows="1:1"
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        sheet.page_setup.fitToWidth=1
        sheet.page_setup.fitToHeight=0
        sheet.page_setup.orientation="landscape"
        for j,col in enumerate(sheet.columns,1):
            width=(29 if j==1 else 80) if sheet==sh else min(48,max(16,max(len(str(c.value)) for c in col)+3))
            sheet.column_dimensions[get_column_letter(j)].width=width
            for cell in col:
                head=cell.row==1
                cell.font=Font(name="Calibri",size=11,bold=head or (sheet==sh and j==1),color="FFFFFF" if head else "143353")
                cell.fill=PatternFill("solid",fgColor="0F4C81" if head else ("EFF5FA" if cell.row%2==0 else "FFFFFF"))
                cell.alignment=Alignment(vertical="center",wrap_text=True)
                rh=sheet.row_dimensions[cell.row]
                rh.height=max(rh.height or 0,30 if head else 20*(1+len(str(cell.value))//max(1,int(width*.82))))
    out=io.BytesIO()
    wb.save(out)
    return out.getvalue()

# Exportaciones PDF
def pdf(data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,LongTable,Paragraph,TableStyle,Spacer
    output=io.BytesIO()
    width,height=landscape(A4)
    blue=colors.HexColor("#0F4C81")
    pale=colors.HexColor("#EFF5FA")
    muted=colors.HexColor("#475569")
    doc=SimpleDocTemplate(output,pagesize=(width,height),leftMargin=30,rightMargin=30,topMargin=97,bottomMargin=42,
                          title=data["title"],author=MUNI)
    def header(canvas,document):
        canvas.saveState()
        canvas.drawImage(str(ESCUDO),32,height-72,width=30,height=52,preserveAspectRatio=True,mask="auto")
        canvas.setFillColor(blue)
        canvas.setFont("Helvetica-Bold",11)
        canvas.drawString(75,height-32,MUNI.upper())
        canvas.setFont("Times-Bold",19)
        canvas.drawString(75,height-56,data["title"])
        canvas.setFont("Helvetica",9)
        canvas.setFillColor(muted)
        canvas.drawRightString(width-32,height-31,"Corte: "+data["cutoff"])
        canvas.drawRightString(width-32,height-47,"Periodo: "+data["filters"]["desde"]+" al "+data["filters"]["hasta"])
        canvas.setFont("Courier",8)
        canvas.drawRightString(width-32,height-64,"corpus_version: "+data["version"])
        canvas.setStrokeColor(blue)
        canvas.line(32,height-82,width-32,height-82)
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(32,33,width-32,33)
        canvas.setFont("Helvetica",8)
        canvas.drawString(32,19,"JurisBot Municipal   /   Uso interno   /   "+str(data["total"])+" filas")
        canvas.drawRightString(width-32,19,"Pág. "+str(document.page))
        canvas.restoreState()
    def para(value,size=8,head=False):
        style=ParagraphStyle("cell",fontName="Helvetica-Bold" if head else "Helvetica",fontSize=size,leading=size+2,
                             textColor=colors.white if head else muted,splitLongWords=True)
        return Paragraph(escape(sanitize(str(value))).replace("\n","<br/>"),style)
    story=[]
    n=len(data["kpis"])
    k=LongTable([[para(f"{label}: {value}",10,True) for label,value in data["kpis"]]],colWidths=[(doc.width-12)/n]*n)
    k.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),blue),("TOPPADDING",(0,0),(-1,-1),10),
                           ("BOTTOMPADDING",(0,0),(-1,-1),10),("VALIGN",(0,0),(-1,-1),"MIDDLE")]))
    story.extend([k,Spacer(1,9),para("   |   ".join(str(k)+": "+str(v) for k,v in summary(data)[6:10]),9),
                  Spacer(1,5),para(data["note"],9),Spacer(1,10)])
    if data["chart"] and max(data["chart"].values())>0:
        from reportlab.graphics.shapes import Drawing, Rect, String
        vals=list(data["chart"].items())[-12:]
        draw=Drawing(doc.width-12,95)
        draw.add(String(0,84,data["chart_title"]+(" · últimos 12 intervalos" if len(data["chart"])>12 else ""),fontName="Helvetica-Bold",fontSize=10,fillColor=blue))
        step=(doc.width-12)/len(vals)
        for i,(label,value) in enumerate(vals):
            h=45*value/max(v for _,v in vals)
            x=step*(i+.5)
            draw.add(Rect(x-14,20,28,h,fillColor=blue,strokeColor=None))
            draw.add(String(x,h+24,str(value),fontName="Helvetica",fontSize=8,fillColor=muted,textAnchor="middle"))
            draw.add(String(x,7,label,fontName="Helvetica",fontSize=8,fillColor=muted,textAnchor="middle"))
        story.extend([draw,Spacer(1,8)])
    if data["rows"]:
        sizes=[max(10,min(26,max(len(str(x[i])) for x in data["rows"][:200]+[data["headers"]]))) for i in range(len(data["headers"]))]
        rows=[[para(h,8,True) for h in data["headers"]]]+[[para(v) for v in row] for row in data["rows"]]
        table=LongTable(rows,colWidths=[(doc.width-12)*s/sum(sizes) for s in sizes],repeatRows=1,splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),blue),("VALIGN",(0,0),(-1,-1),"TOP"),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,pale]),("TOPPADDING",(0,0),(-1,-1),6),
            ("BOTTOMPADDING",(0,0),(-1,-1),6),("LEFTPADDING",(0,0),(-1,-1),4),("RIGHTPADDING",(0,0),(-1,-1),4)]))
        story.append(table)
    else:
        story.append(para("No se encontraron registros para estos filtros.",11))
    doc.build(story,onFirstPage=header,onLaterPages=header)
    return output.getvalue()

def audit(fmt,data):
    db.write("INSERT INTO eventos_seguridad(fecha,tipo,usuario_id,detalle) VALUES(?,?,?,?)",
             (datetime.now().isoformat(timespec="seconds"),"reporte_impreso" if fmt=="print" else "reporte_exportado",
              g.user["id"],json.dumps({"formato":fmt,"tipo":data["filters"]["tipo"],"desde":data["filters"]["desde"],
              "hasta":data["filters"]["hasta"],"filas":data["total"],"version":data["version"]})))

@bp.get("")
def pagina():
    users=db.get_db().execute("SELECT id,nombre FROM usuarios ORDER BY nombre,id").fetchall()
    return render_template("reportes.html",titulos=TITLES,roles=ROLES,usuarios=users,initial=defaults())

@bp.post("/datos")
def datos():
    f=filtros()
    data=build(f)
    pages=max(1,(data["total"]+PAGE-1)//PAGE)
    page=min(pages,max(1,request.form.get("pagina",1,type=int)))
    data.update(page=page,pages=pages,rows=data["rows"][(page-1)*PAGE:page*PAGE])
    return jsonify(data)

@bp.post("/imprimir")
def imprimir():
    data=build(filtros())
    audit("print",data)
    return render_template("reportes.html",printed=data)

@bp.post("/descargar/<fmt>")
def descargar(fmt):
    formats={"xlsx":(excel,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
             "csv":(csvfile,"text/csv"),"pdf":(pdf,"application/pdf"),
             "json":(lambda d:json.dumps(d,ensure_ascii=False,indent=2).encode("utf-8"),"application/json")}
    if fmt not in formats:abort(404)
    f=filtros()
    data=build(f)
    func,mime=formats[fmt]
    content=func(data)
    audit(fmt,data)
    return send_file(io.BytesIO(content),as_attachment=True,mimetype=mime,
                     download_name=f"Chincha-{f['tipo']}-{f['desde']}-{f['hasta']}.{fmt}")
