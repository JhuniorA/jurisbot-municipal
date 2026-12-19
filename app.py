"""JURISBOT MUNICIPAL – Municipalidad Provincial de Chincha (piloto). Servidor Flask para LAN."""
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta
from functools import wraps

from dotenv import load_dotenv

load_dotenv()

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for)
from PIL import Image, UnidentifiedImageError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import db as dbm
import chincha
import perfiles, solicitud, sqlite3
from services import docs, gemini_service, privacy, rag
from services.gemini_service import GeminiError


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return int(default)


if not os.getenv("SECRET_KEY"):
    raise RuntimeError("Falta SECRET_KEY en .env (copia .env.example a .env y edítalo).")

MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 5)
CUOTA_INVITADO = _int("INVITADO_CUOTA_DIARIA", 5)
CUOTA_CONSULTAS = _int("CIUDADANO_CUOTA_CONSULTAS", 10)
CUOTA_OCR = _int("CIUDADANO_CUOTA_OCR", 3)
MAX_INTENTOS, MINUTOS_BLOQUEO = 5, 15
UMBRAL_ALERTA = 5
TMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads_tmp")
os.makedirs(TMP_DIR, exist_ok=True)

from services import reportes
app = Flask(__name__)
app.register_blueprint(reportes.bp)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    MAX_CONTENT_LENGTH=(MAX_UPLOAD_MB + 1) * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
app.teardown_appcontext(dbm.close_db)
dbm.ensure_schema()


class ApiError(Exception):
    def __init__(self, status, msg):
        self.status, self.msg = status, msg


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error=e.msg, mensaje=e.msg), e.status


@app.errorhandler(413)
def _too_big(_e):
    return jsonify(error=f"El archivo supera {MAX_UPLOAD_MB} MB."), 413


def now():
    return datetime.now().isoformat(timespec="seconds")


def hoy():
    return date.today().isoformat()


def ip_h():
    return privacy.hash_ip(request.remote_addr or "0.0.0.0")


def log_event(tipo, detalle="", usuario_id=None):
    try:
        dbm.write("INSERT INTO eventos_seguridad(fecha,tipo,usuario_id,ip_hash,detalle) VALUES(?,?,?,?,?)",
                  (now(), tipo, usuario_id if usuario_id is not None else (g.user["id"] if g.get("user") else None),
                   ip_h(), (detalle or "")[:300]))
    except Exception:  # noqa: BLE001 - nunca romper la petición por el log
        return None


# ---------------------------------------------------------------- sesión / CSRF
@app.before_request
def _antes():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = dbm.get_db().execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
        if u and u["activo"]:
            g.user = u
        else:
            session.clear()
    if request.blueprint=="reportes":
        reportes.solo_admin()
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        esperado = session.get("csrf")
        recibido = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
        if not esperado or not recibido or not secrets.compare_digest(esperado, recibido):
            log_event("csrf_invalido", request.path)
            if request.path.startswith("/api/"):
                raise ApiError(400, "Sesión expirada o token inválido. Recarga la página.")
            abort(400)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


URL_TRANSPARENCIA = os.getenv("URL_TRANSPARENCIA", "https://www.transparencia.gob.pe/")
URL_MUNICIPALIDAD = os.getenv("URL_MUNICIPALIDAD", "")


@app.context_processor
def _ctx():
    u = g.get("user")
    return {"user": u, "url_transparencia": URL_TRANSPARENCIA, "url_sitio": URL_MUNICIPALIDAD,
            "panel_url": url_for(home_de(u["rol"])) if u else "/"}


def fecha_es(v):
    """'2026-12-18T09:00:00' -> '18/12/2026'."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v or "")
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else ""


app.jinja_env.filters["fecha_es"] = fecha_es


def meta_corpus():
    """Versión de normativa y fecha de corte (última actualización de normas vigentes)."""
    c = dbm.get_db()
    r = c.execute("SELECT MAX(actualizado_en) m FROM normativas WHERE estado='vigente'").fetchone()
    return {"corpus_version": rag.corpus_version(c), "corte": r["m"] or ""}


@app.after_request
def _cabeceras(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    if g.get("user") or request.path.startswith("/api/") or request.path=="/login":
        r.headers["Cache-Control"] = "no-store"
    return r


def role_required(*roles):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                if request.path.startswith("/api/"):
                    raise ApiError(401, "Debes iniciar sesión.")
                return redirect(url_for("login"))
            if g.user["rol"] not in roles:
                log_event("acceso_denegado", f"{request.path} rol={g.user['rol']}")
                if request.path.startswith("/api/"):
                    raise ApiError(403, "No tienes permiso para esta acción.")
                abort(403)
            return f(*a, **k)
        return w
    return deco


def home_de(rol):
    return {"ciudadano": "ciudadano_page", "analista_municipal": "analista_page",
            "admin_normativo": "admin_page"}[rol]


def get_owned(tabla, rid):
    """Anti-IDOR: devuelve la fila solo si pertenece al usuario en sesión."""
    if tabla not in ("conversaciones", "expedientes"):
        raise ValueError(tabla)
    try:
        rid = int(rid)
    except (TypeError, ValueError):
        raise ApiError(400, "Identificador inválido.")
    r = dbm.get_db().execute(f"SELECT * FROM {tabla} WHERE id=?", (rid,)).fetchone()
    if r is None:
        raise ApiError(404, "No encontrado.")
    if r["usuario_id"] != g.user["id"]:
        log_event("idor_intento", f"{tabla}:{rid}")
        raise ApiError(404, "No encontrado.")
    return r


# ---------------------------------------------------------------- cuotas
def usar_cuota_invitado():
    with dbm.transaction() as c:
        r = c.execute("SELECT consultas FROM cuotas_invitado WHERE ip_hash=? AND fecha=?", (ip_h(), hoy())).fetchone()
        if r and r["consultas"] >= CUOTA_INVITADO:
            return False
        c.execute("INSERT INTO cuotas_invitado(ip_hash,fecha,consultas) VALUES(?,?,1) "
                  "ON CONFLICT(ip_hash,fecha) DO UPDATE SET consultas=consultas+1", (ip_h(), hoy()))
    return True


def devolver_cuota_invitado():
    dbm.write("UPDATE cuotas_invitado SET consultas=MAX(consultas-1,0) WHERE ip_hash=? AND fecha=?", (ip_h(), hoy()))


def limite_usuario(u, campo):
    if campo == "consultas":
        return u["cuota_consultas"] if u["cuota_consultas"] is not None else CUOTA_CONSULTAS
    return u["cuota_ocr"] if u["cuota_ocr"] is not None else CUOTA_OCR


def usar_cuota_usuario(campo):
    assert campo in ("consultas", "ocr")
    lim = limite_usuario(g.user, campo)
    with dbm.transaction() as c:
        r = c.execute(f"SELECT {campo} FROM cuotas_uso WHERE usuario_id=? AND fecha=?", (g.user["id"], hoy())).fetchone()
        if r and r[campo] >= lim:
            return False
        c.execute(f"INSERT INTO cuotas_uso(usuario_id,fecha,{campo}) VALUES(?,?,1) "
                  f"ON CONFLICT(usuario_id,fecha) DO UPDATE SET {campo}={campo}+1", (g.user["id"], hoy()))
    return True


def devolver_cuota_usuario(campo):
    assert campo in ("consultas", "ocr")
    dbm.write(f"UPDATE cuotas_uso SET {campo}=MAX({campo}-1,0) WHERE usuario_id=? AND fecha=?", (g.user["id"], hoy()))


def cuotas_de(u):
    r = dbm.get_db().execute("SELECT consultas,ocr FROM cuotas_uso WHERE usuario_id=? AND fecha=?",
                             (u["id"], hoy())).fetchone()
    uc, uo = (r["consultas"], r["ocr"]) if r else (0, 0)
    return {"consultas": {"usadas": uc, "limite": limite_usuario(u, "consultas")},
            "ocr": {"usadas": uo, "limite": limite_usuario(u, "ocr")}}


# ---------------------------------------------------------------- núcleo RAG
MSG_ABSTENCION = ("No encontré respaldo normativo vigente en la base de datos del sistema para responder esto con "
                  "seguridad. Por favor acude a Mesa de Partes de la Municipalidad Provincial de Chincha para recibir "
                  "orientación oficial.")
MSG_ERROR_API = ("El asistente de IA no está disponible en este momento. Este mensaje NO es una respuesta jurídica: "
                 "intenta nuevamente en unos minutos o acude a Mesa de Partes.")


def _normas_json(filas):
    return [{"codigo": n["codigo"], "titulo": n["titulo"], "entidad": n["entidad"], "categoria": n["categoria"]}
            for n in filas]


def contexto_expediente_txt(exp):
    if not exp:
        return ""
    inc = json.loads(exp["inconsistencias"] or "[]")
    return (f"Documento: {exp['tipo_documento']}; CUIS: {exp['codigo_cuis']}; monto: {exp['monto']}; "
            f"notificado: {exp['fecha_notificacion']}; fecha límite orientativa: {exp['fecha_limite']}; "
            f"inconsistencias: {'; '.join(inc) if inc else 'ninguna detectada'}; resumen: {exp['resumen']}")


gemini_service.SYS_RESPUESTA = ("Eres JurisBot Municipal de la Municipalidad Provincial de Chincha (Perú). "
                                + gemini_service.SYS_RESPUESTA.partition(". ")[2])

gemini_service.SYS_RESPUESTA += (
    " En respuesta escribe primero una conclusión breve. Después, solo cuando corresponda, "
    "usa encabezados como Requisitos:, Pasos:, Plazos: o Restricciones: en líneas separadas. "
    "Pon cada requisito, alternativa o prohibición en una línea independiente con guion. "
    "No añadas requisitos, plazos ni excepciones sin evidencia."
)

def procesar_consulta(pregunta, rol, conv=None, exp=None):
    t0 = time.perf_counter()
    c = dbm.get_db()
    cv = rag.corpus_version(c)
    hist = rag.historial(c, conv["id"]) if conv else []
    estandar = pregunta
    if hist:
        try:
            estandar = gemini_service.reescribir_pregunta(hist, pregunta)
        except GeminiError:
            estandar = rag.reescritura_heuristica(hist, pregunta)
    categoria = "TUPA" if rol == "invitado" else None
    scope = "tupa" if rol == "invitado" else "general"
    clave = rag.cache_key(cv, "chincha-v2-"+scope, estandar)
    cacheable = exp is None and not (conv and conv["expediente_id"])
    res = {"estado": None, "respuesta": "", "normas": [], "requiere_mesa_partes": False,
           "desde_cache": False, "corpus_version": cv, "sin_respaldo": 0}

    cached = rag.cache_get(c, clave, cv) if cacheable else None
    if cached:
        filas = [c.execute("SELECT * FROM normativas WHERE codigo=? AND estado='vigente'", (cod,)).fetchone()
                 for cod in cached["normas"]]
        filas = [f for f in filas if f and chincha.eligible(f)]
        if filas:
            res.update(estado="ok", respuesta=cached["respuesta"], normas=_normas_json(filas),
                       requiere_mesa_partes=cached["requiere_mesa_partes"], desde_cache=True)
    if res["estado"] is None:
        previas = json.loads(conv["normas_previas"]) if conv else []
        consulta_busqueda = estandar + (" " + (exp["tipo_documento"] or "") if exp else "")
        normas = [n for n in rag.buscar(c, chincha.expand(consulta_busqueda), categoria, previas, 10) if chincha.eligible(n)][:5]
        if not normas:
            res.update(estado="abstencion", respuesta=MSG_ABSTENCION, requiere_mesa_partes=True, sin_respaldo=1)
        else:
            try:
                out = gemini_service.responder(estandar, normas, contexto_expediente_txt(exp))
                validos = {n["codigo"]: n for n in normas}
                citadas = [x for x in out.get("normas_citadas", []) if x in validos]
                if not out.get("hay_respaldo") or not citadas or not (out.get("respuesta") or "").strip():
                    res.update(estado="abstencion", respuesta=MSG_ABSTENCION, requiere_mesa_partes=True, sin_respaldo=1)
                else:
                    res.update(estado="ok", respuesta=out["respuesta"].strip(),
                               normas=_normas_json([validos[x] for x in citadas]),
                               requiere_mesa_partes=bool(out.get("requiere_mesa_partes")))
                    if cacheable:
                        rag.cache_set(clave, cv, estandar, {"respuesta": res["respuesta"],
                                                           "normas": citadas,
                                                           "requiere_mesa_partes": res["requiere_mesa_partes"]})
            except GeminiError as e:
                log_event("gemini_error", f"{e.kind}")
                res.update(estado="error_api", respuesta=MSG_ERROR_API, requiere_mesa_partes=True)
    res["latencia_ms"] = int((time.perf_counter() - t0) * 1000)
    dbm.write("INSERT INTO auditoria_consultas(fecha,rol,pregunta_anonima,estado_respuesta,sin_respaldo,desde_cache,"
              "normas_citadas,latencia_ms,corpus_version) VALUES(?,?,?,?,?,?,?,?,?)",
              (now(), rol, privacy.anonymize(estandar), res["estado"], res["sin_respaldo"], int(res["desde_cache"]),
               ",".join(n["codigo"] for n in res["normas"]), res["latencia_ms"], cv))
    return res



def orientacion_local(pregunta):
    """Solo intercepta saludos y temas ajenos inequívocos. Mantiene las repreguntas."""
    q = pregunta.lower().strip(" ¿?¡!.")
    simple = rag.norm(q)
    if simple in {"hola","buenos dias","buenas tardes","buenas noches","gracias","ayuda","que puedes hacer"}:
        estado = "bienvenida"
        intro = "Puedo orientarte sobre trámites de Chincha. Elige un tema para empezar."
    elif (re.fullmatch(r"(?:(?:cu[aá]nto (?:es|da)|calcula|resuelve|suma)\s*)?[\d\s(),.]+(?:[+*/×÷x^%-]|m[aá]s|menos|por|entre)[\d\s(),.+*/×÷x^%-]+",q)
          or (re.search(r"\b(futbol|horoscopo|receta de (?:cocina|torta|pastel|ceviche|pizza)|capital de (?:francia|italia|argentina)|clima de hoy|signo zodiacal|como cocinar|como preparar (?:arroz|pizza|ceviche)|quien es messi|programar en python|dime un chiste|cuanto es dos mas dos|cuentame un chiste|escribe un poema|videojuegos|raiz cuadrada|tabla de multiplicar|quien gano el mundial)\b",simple)
              and not re.search(r"municip|licencia|multa|tribut|permiso|ordenanza|arbitrio|expediente|tramite|local|negocio|tupa|fiscaliz",simple))):
        estado = "fuera_de_tema"
        intro = "Esa pregunta queda fuera de la orientación municipal. Puedo ayudarte con estos temas de Chincha."
    else:
        return None
    result = dict(estado=estado,respuesta=intro+"\n- Reconsideración de multas\n- Licencias de funcionamiento\n- Cambio de giro\n- Acceso a información pública",
                  normas=[],requiere_mesa_partes=False,desde_cache=False,sin_respaldo=0)
    if g.user and g.user["rol"] in ("ciudadano","admin_normativo"):
        result["cuotas"]=cuotas_de(g.user)
    return jsonify(result)


@app.get("/chat")
def chat_publico():
    if g.user and g.user["rol"] in ("ciudadano","admin_normativo"):
        return redirect(url_for("ciudadano_page",_anchor="consulta"))
    if g.user:
        return redirect(url_for(home_de(g.user["rol"])))
    return render_template("chat.html",cuota=CUOTA_INVITADO)


def leer_pregunta(data):
    p = re.sub(r"[\x00-\x08\x0b-\x1f]", "", (data.get("pregunta") or "")).strip()
    if not 3 <= len(p) <= 800:
        raise ApiError(400, "La pregunta debe tener entre 3 y 800 caracteres.")
    return p


def respuesta_http(res):
    return jsonify(res), (503 if res["estado"] == "error_api" else 200)


# ---------------------------------------------------------------- páginas públicas / auth
@app.get("/")
def index():
    c = dbm.get_db()
    avisos = c.execute("SELECT codigo,titulo,entidad,categoria,estado,actualizado_en FROM normativas "
                       "ORDER BY actualizado_en DESC, id DESC LIMIT 6").fetchall()
    tramites = c.execute("SELECT codigo,titulo,entidad FROM normativas WHERE estado='vigente' AND categoria='TUPA' "
                         "ORDER BY titulo LIMIT 8").fetchall()
    pulse = c.execute("SELECT COUNT(CASE WHEN estado='vigente' THEN 1 END) AS v, "
                      "COUNT(CASE WHEN estado='derogada' THEN 1 END) AS d FROM normativas "
                      "WHERE categoria='Ordenanza' AND lower(trim(entidad)) IN ('municipalidad provincial de chincha','mpch','municipalidad provincial de chincha - mpch')").fetchone()
    local = {n["codigo"]:n for n in c.execute("SELECT * FROM normativas WHERE estado='vigente' AND categoria='TUPA' AND lower(entidad) LIKE '%chincha%'") if chincha.eligible(n)}
    return render_template("index.html", biblioteca=chincha.PUBLICACIONES, local=local,
                           tupa_url=chincha.TUPA, orden_url=chincha.ORD, pulse=pulse, avisos=avisos, tramites=tramites, meta=meta_corpus(),
                           cuota=CUOTA_INVITADO, max_mb=MAX_UPLOAD_MB)


@app.get("/api/portal/buscar")
def api_portal_buscar():
    """Buscador público de trámites/ordenanzas: solo normas vigentes, sin IA y sin consumir cuota."""
    q = re.sub(r"\s+", " ", request.args.get("q", "")).strip()
    if not 3 <= len(q) <= 100:
        raise ApiError(400, "Escribe entre 3 y 100 caracteres.")
    filas = [n for n in rag.buscar(dbm.get_db(), chincha.expand(q), None, (), 12) if chincha.eligible(n)][:6]
    return jsonify({"q": q, "corpus_version": rag.corpus_version(dbm.get_db()),
                    "resultados": [{"codigo": n["codigo"], "titulo": n["titulo"], "entidad": n["entidad"],
                                    "categoria": n["categoria"], "estado": n["estado"],
                                    "extracto": n["texto"][:220].strip()} for n in filas]})


EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def autenticar(email, pwd):
    """Valida credenciales con bloqueo por intentos. Devuelve (usuario|None, mensaje, categoria)."""
    u = dbm.get_db().execute("SELECT * FROM usuarios WHERE email=?", (email,)).fetchone()
    if u is None:
        check_password_hash(generate_password_hash("x"), pwd)
        log_event("login_fallido", "usuario inexistente")
        return None, "Credenciales incorrectas.", "danger"
    if u["bloqueado_hasta"] and u["bloqueado_hasta"] > now():
        log_event("login_bloqueado", "", u["id"])
        return None, f"Cuenta bloqueada temporalmente. Intenta después de {u['bloqueado_hasta'][11:16]}.", "warning"
    if not u["activo"]:
        return None, "Tu cuenta está desactivada. Contacta a la municipalidad.", "warning"
    if check_password_hash(u["password_hash"], pwd):
        dbm.write("UPDATE usuarios SET intentos_fallidos=0,bloqueado_hasta=NULL WHERE id=?", (u["id"],))
        return u, "", "success"
    n = u["intentos_fallidos"] + 1
    if n >= MAX_INTENTOS:
        hasta = (datetime.now() + timedelta(minutes=MINUTOS_BLOQUEO)).isoformat(timespec="seconds")
        dbm.write("UPDATE usuarios SET intentos_fallidos=0,bloqueado_hasta=? WHERE id=?", (hasta, u["id"]))
        log_event("cuenta_bloqueada", f"{MAX_INTENTOS} intentos fallidos", u["id"])
        return None, "Demasiados intentos. Cuenta bloqueada por 15 minutos.", "danger"
    dbm.write("UPDATE usuarios SET intentos_fallidos=? WHERE id=?", (n, u["id"]))
    log_event("login_fallido", f"intento {n}", u["id"])
    return None, "Credenciales incorrectas.", "danger"


def iniciar_sesion(u):
    session.clear()
    session["uid"] = u["id"]
    session.permanent = True
    csrf_token()


def registrar_ciudadano(d):
    if not isinstance(d,dict):
        return None,"Formulario inválido."
    try:
        nombre,datos=perfiles.validar(d)
        email=perfiles.texto(d,"email",120).lower()
        pwd=d.get("password")
        if not EMAIL_RX.fullmatch(email):
            raise ValueError("Comprueba tu correo.")
        if not isinstance(pwd,str) or not 8<=len(pwd)<=128 or not any(c.isalpha() for c in pwd) or not any(c.isdigit() for c in pwd):
            raise ValueError("Usa entre 8 y 128 caracteres con letras y números.")
        if pwd!=d.get("confirmar"):
            raise ValueError("Las contraseñas no coinciden.")
        if not (d.get("acepto_privacidad") is True or d.get("acepto_privacidad")=="on"):
            raise ValueError("Acepta la política de privacidad.")
        ts=now()
        hashed=generate_password_hash(pwd)
        with dbm.transaction() as c:
            uid=c.execute("INSERT INTO usuarios(email,nombre,password_hash,rol,acepto_privacidad,acepto_privacidad_en,creado_en) VALUES(?,?,?,'ciudadano',1,?,?)",
                          (email,nombre,hashed,ts,ts)).lastrowid
            perfiles.guardar(c,uid,datos,ts)
    except ValueError as err:
        return None,str(err)
    except sqlite3.IntegrityError:
        return None,"No se pudo registrar con ese correo."
    return uid,None


@app.post("/api/ciudadano/perfil")
@role_required("ciudadano", "admin_normativo")
def actualizar_perfil():
    data=request.get_json(silent=True)
    if not isinstance(data,dict):
        raise ApiError(400,"Perfil inválido.")
    if perfiles.leer(g.user).get("error"):
        raise ApiError(409,"Se necesita la clave original del perfil.")
    try:
        nombre,datos=perfiles.validar(data)
    except ValueError as err:
        raise ApiError(400,str(err)) from None
    with dbm.transaction() as c:
        c.execute("UPDATE usuarios SET nombre=? WHERE id=?",(nombre,g.user["id"]))
        perfiles.guardar(c,g.user["id"],datos,now())
    return jsonify(nombre=nombre,**datos)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for(home_de(g.user["rol"])))
    if request.method == "POST":
        u, msg, cat = autenticar((request.form.get("email") or "").strip().lower(), request.form.get("password") or "")
        if u:
            iniciar_sesion(u)
            return redirect(url_for(home_de(u["rol"])))
        flash(msg, cat)
    return render_template("login.html")


@app.post("/registro")
def registro():
    _uid, err = registrar_ciudadano(request.form)
    if err:
        flash(err, "danger")
    else:
        flash("Cuenta creada. Ya puedes iniciar sesión.", "success")
    return redirect(url_for("login"))


@app.post("/api/auth/login")
def api_auth_login():
    """Login desde el modal del portal (misma lógica, bloqueo y auditoría que /login)."""
    d = request.get_json(silent=True) or {}
    u, msg, cat = autenticar((d.get("email") or "").strip().lower(), d.get("password") or "")
    if not u:
        raise ApiError(401 if cat == "danger" else 423, msg)
    iniciar_sesion(u)
    return jsonify(ok=True, rol=u["rol"], redirect=url_for(home_de(u["rol"])))


@app.post("/api/auth/registro")
def api_auth_registro():
    """Registro desde el modal del portal; inicia sesión para continuar la acción pendiente."""
    d = request.get_json(silent=True) or {}
    uid, err = registrar_ciudadano(d)
    if err:
        raise ApiError(400, err)
    iniciar_sesion(dbm.get_db().execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone())
    return jsonify(ok=True, rol="ciudadano", redirect=url_for("ciudadano_page")), 201


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------------------------------------------------------------- invitado
@app.post("/api/invitado/consulta")
def api_invitado():
    pregunta = leer_pregunta(request.get_json(silent=True) or {})
    local = orientacion_local(pregunta)
    if local is not None:
        return local
    if not usar_cuota_invitado():
        log_event("cuota_invitado_agotada")
        raise ApiError(429, f"Llegaste al límite diario de {CUOTA_INVITADO} consultas como invitado. "
                            "Regístrate gratis para más consultas, historial y análisis de documentos.")
    res = procesar_consulta(pregunta, "invitado")
    if res["estado"] == "error_api":
        devolver_cuota_invitado()
    return respuesta_http(res)


# ---------------------------------------------------------------- ciudadano
@app.get("/ciudadano")
@role_required("ciudadano", "admin_normativo")
def ciudadano_page():
    return render_template("ciudadano.html", meta=meta_corpus(),perfil=perfiles.leer(g.user), max_mb=MAX_UPLOAD_MB)


def datos_escrito():
    d=request.get_json(silent=True)
    if not isinstance(d,dict):
        raise ApiError(400,"Escrito inválido.")
    exp=get_owned("expedientes",d["eid"]) if d.get("eid") else None
    version=rag.corpus_version(dbm.get_db())
    if d.get("version") and d["version"]!=version:
        raise ApiError(409,"Cambió la normativa. Vuelve a previsualizar el escrito.")
    try:
        return solicitud.preparar(d,version,exp)
    except ValueError as err:
        raise ApiError(400,str(err)) from None


@app.post("/api/ciudadano/escrito/preview")
@role_required("ciudadano", "admin_normativo")
def vista_escrito():
    doc=datos_escrito()
    reportes.registrar(doc,"Previsualizado")
    return jsonify(html=render_template("hoja.html",doc=doc),version=doc["version"])


@app.post("/api/ciudadano/escrito.docx")
@role_required("ciudadano", "admin_normativo")
def exportar_escrito():
    doc=datos_escrito()
    buf=solicitud.word(doc)
    reportes.registrar(doc,"Word generado")
    return send_file(buf,as_attachment=True,download_name="Escrito-Chincha.docx")


@app.get("/api/ciudadano/cuotas")
@role_required("ciudadano", "admin_normativo")
def api_cuotas():
    return jsonify(cuotas_de(g.user))


@app.get("/api/ciudadano/conversaciones")
@role_required("ciudadano", "admin_normativo")
def api_convs():
    filas = dbm.get_db().execute("SELECT id,titulo,actualizado_en FROM conversaciones WHERE usuario_id=? "
                                 "ORDER BY actualizado_en DESC, id DESC", (g.user["id"],)).fetchall()
    return jsonify([dict(f) for f in filas])


@app.get("/api/ciudadano/conversaciones/<int:cid>")
@role_required("ciudadano", "admin_normativo")
def api_conv(cid):
    conv = get_owned("conversaciones", cid)
    msgs = dbm.get_db().execute("SELECT rol,contenido,normas,estado_respuesta,creado_en FROM mensajes "
                                "WHERE conversacion_id=? ORDER BY id", (cid,)).fetchall()
    return jsonify({"id": conv["id"], "titulo": conv["titulo"], "expediente_id": conv["expediente_id"],
                    "mensajes": [{**dict(m), "normas": json.loads(m["normas"])} for m in msgs]})


@app.post("/api/ciudadano/consulta")
@role_required("ciudadano", "admin_normativo")
def api_consulta():
    data = request.get_json(silent=True) or {}
    pregunta = leer_pregunta(data)
    conv = get_owned("conversaciones", data["conversacion_id"]) if data.get("conversacion_id") else None
    eid = data.get("expediente_id") or (conv["expediente_id"] if conv else None)
    exp = get_owned("expedientes", eid) if eid else None
    local = orientacion_local(pregunta)
    if local is not None:
        return local
    if not usar_cuota_usuario("consultas"):
        raise ApiError(429, "Alcanzaste tu cuota diaria de consultas. Vuelve mañana o contacta a la municipalidad.")
    if conv is None:
        cid = dbm.write("INSERT INTO conversaciones(usuario_id,titulo,expediente_id,creado_en,actualizado_en) "
                        "VALUES(?,?,?,?,?)", (g.user["id"], pregunta[:60], exp["id"] if exp else None, now(), now()))
        conv = get_owned("conversaciones", cid)
    res = procesar_consulta(pregunta, g.user["rol"], conv, exp)
    if res["estado"] == "error_api":
        devolver_cuota_usuario("consultas")
    with dbm.transaction() as c:
        c.execute("INSERT INTO mensajes(conversacion_id,rol,contenido,creado_en) VALUES(?,?,?,?)",
                  (conv["id"], "usuario", pregunta, now()))
        c.execute("INSERT INTO mensajes(conversacion_id,rol,contenido,normas,estado_respuesta,creado_en) "
                  "VALUES(?,?,?,?,?,?)", (conv["id"], "asistente", res["respuesta"],
                                          json.dumps(res["normas"], ensure_ascii=False), res["estado"], now()))
        previas = json.loads(conv["normas_previas"])
        for n in res["normas"]:
            if n["codigo"] in previas:
                previas.remove(n["codigo"])
            previas.append(n["codigo"])
        c.execute("UPDATE conversaciones SET normas_previas=?,actualizado_en=? WHERE id=?",
                  (json.dumps(previas[-6:]), now(), conv["id"]))
    res["conversacion_id"] = conv["id"]
    res["cuotas"] = cuotas_de(g.user)
    return respuesta_http(res)


# ---- OCR / expedientes
FORMATOS_OK = {"JPEG", "PNG", "WEBP"}


def borrado_seguro(path):
    try:
        if os.path.exists(path):
            tam = os.path.getsize(path)
            with open(path, "r+b") as f:
                f.write(b"\x00" * tam)
                f.flush()
                os.fsync(f.fileno())
            os.remove(path)
    except OSError:
        return None


@app.post("/api/ciudadano/ocr")
@role_required("ciudadano", "admin_normativo")
def api_ocr():
    f = request.files.get("imagen")
    if not f or not f.filename:
        raise ApiError(400, "Adjunta una foto del documento.")
    if not (f.mimetype or "").startswith("image/"):
        log_event("subida_rechazada", f"mime={f.mimetype}")
        raise ApiError(400, "Solo se permiten imágenes (JPG, PNG o WEBP).")
    data = f.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ApiError(413, f"La imagen supera {MAX_UPLOAD_MB} MB.")
    if not data:
        raise ApiError(400, "Archivo vacío.")
    if not usar_cuota_usuario("ocr"):
        raise ApiError(429, "Alcanzaste tu cuota diaria de análisis de documentos.")
    tmp = os.path.join(TMP_DIR, f"{secrets.token_hex(12)}.bin")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        try:
            with Image.open(tmp) as im:
                im.verify()
            with Image.open(tmp) as im:
                if im.format not in FORMATOS_OK:
                    raise ValueError("formato")
                im = im.convert("RGB")
                im.thumbnail((1600, 1600))
                import io
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=85)
                jpeg = buf.getvalue()
        except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
            devolver_cuota_usuario("ocr")
            log_event("subida_rechazada", "contenido no es imagen válida")
            raise ApiError(400, "El archivo no es una imagen válida (JPG, PNG o WEBP).")
        try:
            diag = gemini_service.analizar_documento(jpeg)
        except GeminiError as e:
            devolver_cuota_usuario("ocr")
            log_event("gemini_error", f"ocr:{e.kind}")
            raise ApiError(503, MSG_ERROR_API)
    finally:
        borrado_seguro(tmp)
    if not diag.get("es_documento_municipal"):
        devolver_cuota_usuario("ocr")
        raise ApiError(422, "La imagen no parece un documento municipal legible. Toma otra foto con buena luz.")
    fnot = diag.get("fecha_notificacion") or ""
    try:
        date.fromisoformat(fnot)
    except ValueError:
        fnot = ""
    monto = diag.get("monto")
    monto = float(monto) if isinstance(monto, (int, float)) and monto >= 0 else None
    incons = [str(x)[:250] for x in (diag.get("inconsistencias") or [])][:10]
    eid = dbm.write(
        "INSERT INTO expedientes(usuario_id,tipo_documento,entidad,codigo_cuis,monto,fecha_notificacion,fecha_limite,"
        "inconsistencias,resumen,diagnostico_json,creado_en) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], (diag.get("tipo_documento") or "")[:100], (diag.get("entidad") or "")[:150],
         (diag.get("codigo_cuis") or "")[:60], monto, fnot or None, docs.calcular_fecha_limite(fnot),
         json.dumps(incons, ensure_ascii=False), (diag.get("resumen") or "")[:600],
         json.dumps(diag, ensure_ascii=False), now()))
    return jsonify({"expediente": exp_dict(get_owned("expedientes", eid)), "cuotas": cuotas_de(g.user)})


def exp_dict(e):
    d = dict(e)
    d["inconsistencias"] = json.loads(d["inconsistencias"] or "[]")
    d.pop("diagnostico_json", None)
    d.pop("usuario_id", None)
    if d.get("fecha_limite"):
        d["dias_restantes"] = (date.fromisoformat(d["fecha_limite"]) - date.today()).days
    return d


@app.get("/api/ciudadano/expedientes")
@role_required("ciudadano", "admin_normativo")
def api_exps():
    filas = dbm.get_db().execute("SELECT * FROM expedientes WHERE usuario_id=? ORDER BY id DESC LIMIT 50",
                                 (g.user["id"],)).fetchall()
    return jsonify([exp_dict(e) for e in filas])


@app.get("/api/ciudadano/plazos")
@role_required("ciudadano", "admin_normativo")
def api_plazos():
    filas = dbm.get_db().execute("SELECT * FROM expedientes WHERE usuario_id=? AND fecha_limite IS NOT NULL "
                                 "ORDER BY fecha_limite", (g.user["id"],)).fetchall()
    return jsonify([{k: exp_dict(e).get(k) for k in ("id", "codigo_cuis", "tipo_documento", "fecha_limite", "dias_restantes")}
                    for e in filas])


@app.get("/ciudadano/expediente/<int:eid>/borrador.docx")
@role_required("ciudadano", "admin_normativo")
def borrador_docx(eid):
    exp = get_owned("expedientes", eid)
    doc=solicitud.expediente(exp, perfiles.leer(g.user),rag.corpus_version(dbm.get_db()))
    buf=solicitud.word(doc)
    reportes.registrar(doc,"Word generado")
    return send_file(buf, as_attachment=True, download_name=f"borrador_expediente_{eid}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.get("/ciudadano/expediente/<int:eid>/imprimir")
@role_required("ciudadano", "admin_normativo")
def borrador_imprimir(eid):
    exp = get_owned("expedientes", eid)
    doc=solicitud.expediente(exp,perfiles.leer(g.user),rag.corpus_version(dbm.get_db()))
    reportes.registrar(doc,"Previsualizado")
    return render_template("borrador.html", eid=eid,doc=doc)


# ---------------------------------------------------------------- B2G (analista + admin)
def datos_b2g():
    c = dbm.get_db()
    tot = c.execute("SELECT COUNT(*) n, COALESCE(SUM(estado_respuesta='abstencion'),0) ab, "
                    "COALESCE(SUM(estado_respuesta='error_api'),0) er, COALESCE(SUM(desde_cache),0) ca, "
                    "COALESCE(AVG(latencia_ms),0) lat FROM auditoria_consultas").fetchone()
    desde = (date.today() - timedelta(days=13)).isoformat()
    dias = {r["d"]: r for r in c.execute(
        "SELECT substr(fecha,1,10) d, COUNT(*) n, SUM(estado_respuesta='abstencion') ab FROM auditoria_consultas "
        "WHERE fecha>=? GROUP BY d", (desde,))}
    serie = []
    for i in range(14):
        d = (date.today() - timedelta(days=13 - i)).isoformat()
        r = dias.get(d)
        serie.append({"fecha": d, "consultas": r["n"] if r else 0, "abstenciones": (r["ab"] or 0) if r else 0})
    conteo = {}
    for r in c.execute("SELECT normas_citadas FROM auditoria_consultas WHERE normas_citadas<>'' AND fecha>=?",
                       ((date.today() - timedelta(days=30)).isoformat(),)):
        for cod in r["normas_citadas"].split(","):
            conteo[cod] = conteo.get(cod, 0) + 1
    top = sorted(conteo.items(), key=lambda x: -x[1])[:8]
    abst = [dict(r) for r in c.execute("SELECT fecha,pregunta_anonima FROM auditoria_consultas "
                                       "WHERE estado_respuesta='abstencion' ORDER BY id DESC LIMIT 15")]
    n = tot["n"] or 0
    tasa = round(100 * tot["ab"] / n, 1) if n else 0
    alertas = [f"Alto volumen de dudas sobre «{cod}» ({k} consultas en 30 días): evaluar simplificar el trámite o "
               f"publicar una guía clara." for cod, k in top if k >= UMBRAL_ALERTA]
    if n >= 10 and tasa >= 30:
        alertas.append(f"La tasa de abstención es {tasa}%: faltan normas o TUPA en la base. Revisar preguntas sin respaldo.")
    return {"total": n, "abstenciones": tot["ab"], "tasa_abstencion": tasa, "errores_api": tot["er"],
            "desde_cache": tot["ca"], "latencia_prom_ms": int(tot["lat"]), "serie": serie,
            "estados": {"ok": n - tot["ab"] - tot["er"], "abstencion": tot["ab"], "error_api": tot["er"]},
            "top_normas": [{"codigo": k, "consultas": v} for k, v in top], "abstenciones_recientes": abst,
            "alertas": alertas, "corpus_version": rag.corpus_version(c)}


@app.get("/analista")
@role_required("analista_municipal", "admin_normativo")
def analista_page():
    return render_template("analista.html")


@app.get("/api/b2g")
@role_required("analista_municipal", "admin_normativo")
def api_b2g():
    log_event("vista_b2g")
    return jsonify(datos_b2g())


# ---------------------------------------------------------------- admin normativo
@app.get("/admin")
@role_required("admin_normativo")
def admin_page():
    return render_template("admin.html")


CATEGORIAS = ("TUPA", "Ordenanza", "Ley", "Decreto", "Resolución", "Otro")


def validar_norma(d, parcial=False):
    out = {}
    for campo, mx in (("codigo", 60), ("titulo", 250), ("entidad", 150), ("texto", 20000)):
        if campo in d or not parcial:
            v = (d.get(campo) or "").strip()
            if campo in ("codigo", "titulo", "texto") and not v:
                raise ApiError(400, f"El campo «{campo}» es obligatorio.")
            if len(v) > mx:
                raise ApiError(400, f"«{campo}» excede {mx} caracteres.")
            out[campo] = v
    if "categoria" in d or not parcial:
        if d.get("categoria", "Otro") not in CATEGORIAS:
            raise ApiError(400, "Categoría inválida.")
        out["categoria"] = d.get("categoria", "Otro")
    if "estado" in d or not parcial:
        if d.get("estado", "vigente") not in ("vigente", "derogada"):
            raise ApiError(400, "Estado inválido.")
        out["estado"] = d.get("estado", "vigente")
    return out


def tras_cambio_normativo():
    rag.purgar_cache(rag.corpus_version(dbm.get_db()))


@app.get("/api/admin/normativas")
@role_required("admin_normativo")
def adm_normas():
    filas = dbm.get_db().execute("SELECT id,codigo,titulo,entidad,categoria,texto,estado,actualizado_en,"
                                 "(SELECT email FROM usuarios WHERE id=actualizado_por) AS actualizado_por "
                                 "FROM normativas ORDER BY estado, codigo").fetchall()
    return jsonify({"normativas": [dict(f) for f in filas], "corpus_version": rag.corpus_version(dbm.get_db())})


@app.post("/api/admin/normativas")
@role_required("admin_normativo")
def adm_norma_crear():
    d = validar_norma(request.get_json(silent=True) or {})
    try:
        nid = dbm.write("INSERT INTO normativas(codigo,titulo,entidad,categoria,texto,busqueda,estado,creado_por,"
                        "actualizado_por,creado_en,actualizado_en) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (d["codigo"], d["titulo"], d["entidad"], d["categoria"], d["texto"],
                         rag.busqueda_texto(d["codigo"], d["titulo"], d["texto"]), d["estado"],
                         g.user["id"], g.user["id"], now(), now()))
    except Exception:  # noqa: BLE001 - UNIQUE(codigo)
        raise ApiError(409, "Ya existe una norma con ese código.")
    tras_cambio_normativo()
    log_event("norma_creada", d["codigo"])
    return jsonify(id=nid, corpus_version=rag.corpus_version(dbm.get_db())), 201


@app.put("/api/admin/normativas/<int:nid>")
@role_required("admin_normativo")
def adm_norma_editar(nid):
    c = dbm.get_db()
    act = c.execute("SELECT * FROM normativas WHERE id=?", (nid,)).fetchone()
    if not act:
        raise ApiError(404, "Norma no encontrada.")
    d = validar_norma(request.get_json(silent=True) or {}, parcial=True)
    m = {**dict(act), **d}
    try:
        dbm.write("UPDATE normativas SET codigo=?,titulo=?,entidad=?,categoria=?,texto=?,busqueda=?,estado=?,"
                  "actualizado_por=?,actualizado_en=? WHERE id=?",
                  (m["codigo"], m["titulo"], m["entidad"], m["categoria"], m["texto"],
                   rag.busqueda_texto(m["codigo"], m["titulo"], m["texto"]), m["estado"], g.user["id"], now(), nid))
    except Exception:  # noqa: BLE001
        raise ApiError(409, "Ya existe una norma con ese código.")
    tras_cambio_normativo()
    log_event("norma_editada", f"{m['codigo']} -> {m['estado']}")
    return jsonify(ok=True, corpus_version=rag.corpus_version(dbm.get_db()))


@app.delete("/api/admin/normativas/<int:nid>")
@role_required("admin_normativo")
def adm_norma_borrar(nid):
    n = dbm.get_db().execute("SELECT codigo FROM normativas WHERE id=?", (nid,)).fetchone()
    if not n:
        raise ApiError(404, "Norma no encontrada.")
    dbm.write("DELETE FROM normativas WHERE id=?", (nid,))
    tras_cambio_normativo()
    log_event("norma_eliminada", n["codigo"])
    return jsonify(ok=True)


@app.get("/api/admin/usuarios")
@role_required("admin_normativo")
def adm_usuarios():
    filas = dbm.get_db().execute(
        "SELECT u.id,u.email,u.nombre,u.rol,u.activo,u.intentos_fallidos,u.bloqueado_hasta,u.cuota_consultas,"
        "u.cuota_ocr,COALESCE(c.consultas,0) AS consultas_hoy,COALESCE(c.ocr,0) AS ocr_hoy FROM usuarios u "
        "LEFT JOIN cuotas_uso c ON c.usuario_id=u.id AND c.fecha=? ORDER BY u.id", (hoy(),)).fetchall()
    return jsonify({"usuarios": [dict(f) for f in filas], "defecto": {"consultas": CUOTA_CONSULTAS, "ocr": CUOTA_OCR}})


@app.post("/api/admin/usuarios/<int:uid>/estado")
@role_required("admin_normativo")
def adm_usuario_estado(uid):
    d = request.get_json(silent=True) or {}
    if uid == g.user["id"]:
        raise ApiError(400, "No puedes bloquear tu propia cuenta.")
    activo = 1 if d.get("activo") else 0
    dbm.write("UPDATE usuarios SET activo=?,intentos_fallidos=0,bloqueado_hasta=NULL WHERE id=?", (activo, uid))
    log_event("usuario_activo" if activo else "usuario_bloqueado_admin", f"uid={uid}")
    return jsonify(ok=True)


@app.post("/api/admin/usuarios/<int:uid>/cuotas")
@role_required("admin_normativo")
def adm_usuario_cuotas(uid):
    d = request.get_json(silent=True) or {}
    vals = []
    for k in ("cuota_consultas", "cuota_ocr"):
        v = d.get(k)
        if v in (None, ""):
            vals.append(None)
        else:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ApiError(400, "Las cuotas deben ser números enteros.")
            if not 0 <= v <= 1000:
                raise ApiError(400, "Cuota fuera de rango (0-1000).")
            vals.append(v)
    dbm.write("UPDATE usuarios SET cuota_consultas=?,cuota_ocr=? WHERE id=? AND rol='ciudadano'", (*vals, uid))
    log_event("cuotas_editadas", f"uid={uid}")
    return jsonify(ok=True)


@app.get("/api/admin/auditoria")
@role_required("admin_normativo")
def adm_auditoria():
    filas = dbm.get_db().execute("SELECT * FROM auditoria_consultas ORDER BY id DESC LIMIT 150").fetchall()
    return jsonify([dict(f) for f in filas])


@app.get("/api/admin/eventos")
@role_required("admin_normativo")
def adm_eventos():
    filas = dbm.get_db().execute("SELECT * FROM eventos_seguridad ORDER BY id DESC LIMIT 150").fetchall()
    return jsonify([dict(f) for f in filas])


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=_int("PORT", 5000),
            debug=os.getenv("DEBUG", "False").lower() == "true", threaded=True)

