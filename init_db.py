"""Inicializa jurisbot.db: tablas, FTS5 (si existe), usuarios internos y normas de DEMOSTRACIÓN."""
import os
import secrets
from datetime import datetime

from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()
import db as dbm  # noqa: E402
from services import rag  # noqa: E402

AVISO = "[Extracto orientativo de DEMOSTRACIÓN: reemplazar por el texto oficial desde el panel admin.] "

NORMAS = [
    ("TUO-LPAG", "TUO de la Ley N.° 27444, Ley del Procedimiento Administrativo General (D.S. N.° 004-2019-JUS)",
     "Estado Peruano", "Ley",
     AVISO + "Los recursos administrativos son el recurso de reconsideración y el recurso de apelación. El plazo para "
     "interponerlos es de quince (15) días hábiles perentorios contados desde la notificación del acto. El recurso de "
     "reconsideración se presenta ante el mismo órgano que dictó el acto y debe sustentarse en nueva prueba. El recurso "
     "de apelación se presenta cuando la impugnación se sustenta en diferente interpretación de las pruebas o en "
     "cuestiones de puro derecho, y se dirige a la misma autoridad que emitió el acto para que eleve lo actuado al superior."),
    ("LEY-27972", "Ley N.° 27972, Ley Orgánica de Municipalidades", "Estado Peruano", "Ley",
     AVISO + "Las municipalidades provinciales y distritales son órganos de gobierno local con autonomía política, "
     "económica y administrativa en los asuntos de su competencia. Pueden establecer infracciones y sanciones "
     "administrativas, incluidas multas, por el incumplimiento de las disposiciones municipales."),
    ("LEY-29733", "Ley N.° 29733, Ley de Protección de Datos Personales", "Estado Peruano", "Ley",
     AVISO + "El tratamiento de datos personales requiere consentimiento libre, previo, expreso, inequívoco e informado "
     "del titular. El titular tiene derechos de acceso, rectificación, cancelación y oposición sobre sus datos."),
    ("TUPA-DEMO-01", "Procedimiento (DEMO): Impugnación de multa administrativa municipal",
     "Municipalidad Provincial de Cañete", "TUPA",
     "[PROCEDIMIENTO DE DEMOSTRACIÓN: reemplazar por el TUPA vigente de la Municipalidad.] La persona sancionada con "
     "una multa administrativa puede impugnarla presentando un escrito de reconsideración o apelación en Mesa de Partes "
     "dentro de quince (15) días hábiles desde la notificación. Se adjunta copia del documento de sanción y copia del DNI. "
     "Si el plazo venció, debe consultar en Mesa de Partes las alternativas disponibles."),
]


def crear_usuario(c, email, nombre, rol, pwd):
    generado = False
    if not pwd:
        pwd, generado = secrets.token_urlsafe(10), True
    ahora = datetime.now().isoformat(timespec="seconds")
    cur = c.execute("INSERT OR IGNORE INTO usuarios(email,nombre,password_hash,rol,acepto_privacidad,"
                    "acepto_privacidad_en,creado_en) VALUES(?,?,?,?,1,?,?)",
                    (email, nombre, generate_password_hash(pwd), rol, ahora, ahora))
    if cur.rowcount:
        print(f"  {rol}: {email}  contraseña: {pwd}" + ("  (generada: guárdala)" if generado else ""))
    else:
        print(f"  {rol}: {email} ya existía (sin cambios)")


def main():
    fts = dbm.ensure_schema()
    print(f"Base de datos: {dbm.DB_PATH}")
    print("FTS5:", "activo" if fts else "NO disponible -> se usará fallback LIKE")
    c = dbm.connect()
    print("Usuarios internos:")
    crear_usuario(c, "admin@canete.local", "Admin Normativo", "admin_normativo", os.getenv("ADMIN_PASSWORD"))
    crear_usuario(c, "analista@canete.local", "Analista Municipal", "analista_municipal", os.getenv("ANALISTA_PASSWORD"))
    admin_id = c.execute("SELECT id FROM usuarios WHERE email='admin@canete.local'").fetchone()["id"]
    ahora = datetime.now().isoformat(timespec="seconds")
    nuevas = 0
    for cod, tit, ent, cat, txt in NORMAS:
        cur = c.execute("INSERT OR IGNORE INTO normativas(codigo,titulo,entidad,categoria,texto,busqueda,estado,"
                        "creado_por,actualizado_por,creado_en,actualizado_en) VALUES(?,?,?,?,?,?, 'vigente',?,?,?,?)",
                        (cod, tit, ent, cat, txt, rag.busqueda_texto(cod, tit, txt), admin_id, admin_id, ahora, ahora))
        nuevas += cur.rowcount
    print(f"Normas de demostración insertadas: {nuevas}")
    print("corpus_version:", rag.corpus_version(c))
    c.close()
    print("Listo. Ejecuta: python app.py")


if __name__ == "__main__":
    main()
