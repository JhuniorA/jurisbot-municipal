"""Catálogo editorial del piloto. Importación explícita, sin sustituir ediciones locales."""
from datetime import datetime
from pathlib import Path
import sqlite3
import db
from services import rag

ENTITY = "Municipalidad Provincial de Chincha"
TUPA = "https://www.gob.pe/institucion/munichincha/informes-publicaciones/7805778-tupa-2025-municipalidad-provincial-de-chincha"
ORD = "https://busquedas.elperuano.pe/dispositivo/NL/2487264-1"
FICHAS = [
    ("MPCH-TUPA-045","Reconsideración de multas administrativas","45",
     "Para impugnar mediante reconsideración, la ficha solicita un escrito fundamentado con identificación, domicilio, datos de la multa y argumentos. Revisa las firmas y la acreditación del poder si hay representante. El trámite figura como gratuito. Los 30 días hábiles indicados corresponden a la atención, no al plazo para presentar el recurso. Confirma el plazo aplicable y los requisitos actualizados en Mesa de Partes."),
    ("MPCH-TUPA-037","Licencia de funcionamiento de riesgo bajo","37–38",
     "Para abrir un negocio clasificado de riesgo bajo, la ficha indica solicitud jurada con RUC e identificación, acreditación de representación cuando corresponda y declaración de seguridad. Pueden exigirse condiciones sectoriales, profesionales o patrimoniales. La ITSE es posterior. No extrapolar a otros niveles de riesgo."),
    ("MPCH-TUPA-026","Cambio de giro de un negocio","26",
     "Para un establecimiento con licencia de funcionamiento de riesgo bajo o medio, se comunica el cambio de giro por declaración jurada. Las adecuaciones deben mantener la seguridad y no elevar el riesgo a alto o muy alto. Verifica la clasificación de tu local."),
    ("MPCH-TUPA-022","Acceso a información pública","22–23",
     "Para solicitar información pública bajo control municipal se admite formulario o escrito equivalente. La entrega por correo electrónico figura sin costo. Puede cobrarse la reproducción física. La atención ordinaria indicada es de diez días hábiles, con posibilidad de ampliación justificada y comunicada conforme a la ficha.")
]
PUBLICACIONES = [
    ("001","Interés moratorio municipal","Obligaciones tributarias que administra o recauda la municipalidad.","7790195-001-2026-mpch"),
    ("002","Impuesto predial de Chincha Alta","Pago mínimo del impuesto predial para el ejercicio 2026.","7790197-002-2026-mpch"),
    ("03","Predial y arbitrios","Calendario tributario de 2026. Comprueba posibles prórrogas.","7790198-03-2026-mpch")
]
SOURCES = {code:TUPA for code,title,page,summary in FICHAS}
SOURCES["OM-036-2025-MPCH"]=ORD

def expand(query):
    aliases = {"licencias":"licencia","multas":"multa","negocios":"negocio","descargo":"reconsideración","impugnar":"reconsideración"}
    return query+" "+" ".join(aliases[k] for k in rag.tokens(query) if k in aliases)

def eligible(row):
    return "DEMO" not in row["codigo"].upper() and "DEMOSTRACIÓN" not in row["texto"][:160].upper()

def load():
    if not Path(db.DB_PATH).is_file():
        raise SystemExit("Primero inicializa la base municipal.")
    c=db.connect()
    stamp=datetime.now().isoformat(timespec="seconds")
    backup=Path(db.DB_PATH).with_name("antes_chincha_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".db")
    with sqlite3.connect(backup) as dest:
        c.backup(dest)
    dest.close()
    records=[(code,title,"TUPA",f"Resumen orientativo. TUPA 2025 de Chincha, pág. {page}. {summary} Fuente: {TUPA}") for code,title,page,summary in FICHAS]
    records.append(("OM-036-2025-MPCH","Modificación del TUPA municipal de Chincha","Ordenanza",
        "La Ordenanza Municipal 036-2025-MPCH modifica el TUPA de Chincha. La portada del TUPA identifica la ordenanza 36 del 17 de diciembre de 2025. Consulta el anexo para cada procedimiento. Fuente: "+ORD))
    with db.transaction(c):
        for code,title,kind,body in records:
            cur=c.execute("INSERT INTO normativas(codigo,titulo,entidad,categoria,texto,busqueda,estado,creado_en,actualizado_en) VALUES(?,?,?,?,?,?,'vigente',?,?) ON CONFLICT(codigo) DO NOTHING",
                (code,title,ENTITY,kind,body,rag.busqueda_texto(code,title,body),stamp,stamp))
            if cur.rowcount:
                c.execute("INSERT INTO eventos_seguridad(fecha,tipo,detalle) VALUES(?,?,?)",(stamp,"importacion_chincha",code))
    print("Fichas presentes:",sum(bool(c.execute("SELECT 1 FROM normativas WHERE codigo=?",(r[0],)).fetchone()) for r in records))
    print("Respaldo:",backup.name)
    c.close()

if __name__=="__main__":
    load()
