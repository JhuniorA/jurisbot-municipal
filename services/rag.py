"""RAG sobre SQLite: búsqueda FTS5 (fallback LIKE), re-escritura, corpus_version y caché versionado."""
import hashlib
import json
import re
import sqlite3
import unicodedata
from datetime import datetime

import db as dbm

STOP = set("""de la que el en y a los del se las por un para con no una su al lo como mas pero sus le ya o este si
porque esta entre cuando muy sin sobre tambien me hasta hay donde quien desde todo nos durante todos uno les ni contra
otros ese eso ante ellos e esto mi antes algunos que cual cuales cuanto cuantos puedo puede pueden debo hacer hago tengo
tiene tienen ser son fue ha han si es mis tu tus""".split())


def norm(t):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def tokens(q):
    vistos, out = set(), []
    for w in norm(q).split():
        if len(w) > 2 and w not in STOP and w not in vistos:
            vistos.add(w)
            out.append(w)
    return out[:14]


def busqueda_texto(codigo, titulo, texto):
    return norm(f"{codigo} {titulo} {texto}")


def corpus_version(conn):
    """Hash de normas vigentes (id, código, fecha, texto) + última fecha de actualización."""
    h = hashlib.sha256()
    ultima = ""
    for r in conn.execute("SELECT id,codigo,actualizado_en,texto FROM normativas WHERE estado='vigente' ORDER BY id"):
        h.update(f"{r['id']}|{r['codigo']}|{r['actualizado_en']}|{r['texto']}|".encode())
        ultima = max(ultima, r["actualizado_en"])
    return f"{h.hexdigest()[:12]}-{re.sub(r'[^0-9]', '', ultima) or '0'}"


def _fts(conn, toks, categoria, limit):
    q = " OR ".join(f'"{t}"*' for t in toks)
    sql = ("SELECT n.* FROM normativas_fts f JOIN normativas n ON n.id=f.rowid "
           "WHERE normativas_fts MATCH ? AND n.estado='vigente'")
    p = [q]
    if categoria:
        sql += " AND n.categoria=?"
        p.append(categoria)
    sql += " ORDER BY bm25(normativas_fts, 5.0, 3.0, 1.0) LIMIT ?"
    p.append(limit)
    return conn.execute(sql, p).fetchall()


def _like(conn, toks, categoria, limit):
    cond = " OR ".join("busqueda LIKE ?" for _ in toks)
    sql = f"SELECT * FROM normativas WHERE estado='vigente' AND ({cond})"
    p = [f"%{t}%" for t in toks]
    if categoria:
        sql += " AND categoria=?"
        p.append(categoria)
    filas = conn.execute(sql, p).fetchall()
    filas.sort(key=lambda r: -sum(r["busqueda"].count(t) for t in toks))
    return filas[:limit]


def buscar(conn, pregunta, categoria=None, codigos_previos=(), limit=4):
    """Devuelve normas vigentes relevantes. Las normas previas del hilo (si siguen vigentes) van primero."""
    toks = tokens(pregunta)
    res = []
    if toks:
        usado = False
        if dbm.has_fts(conn):
            try:
                res = _fts(conn, toks, categoria, limit)
                usado = True
            except sqlite3.OperationalError:
                usado = False
        if not usado:
            res = _like(conn, toks, categoria, limit)
    previas = []
    for cod in codigos_previos or ():
        sql = "SELECT * FROM normativas WHERE codigo=? AND estado='vigente'"
        p = [cod]
        if categoria:
            sql += " AND categoria=?"
            p.append(categoria)
        r = conn.execute(sql, p).fetchone()
        if r:
            previas.append(r)
    final, vistos = [], set()
    for r in list(previas) + list(res):
        if r["id"] not in vistos:
            vistos.add(r["id"])
            final.append(r)
    # Si solo hay normas "previas" y ninguna coincidencia nueva, se conserva el contexto del hilo.
    return final[:limit + 1]


def historial(conn, conv_id, n=6):
    filas = conn.execute(
        "SELECT rol,contenido FROM mensajes WHERE conversacion_id=? AND estado_respuesta IS NOT 'error_api' "
        "ORDER BY id DESC LIMIT ?", (conv_id, n)).fetchall()
    return [{"rol": r["rol"], "contenido": r["contenido"][:600]} for r in reversed(filas)]


def reescritura_heuristica(hist, pregunta):
    """Fallback local si la re-escritura con IA falla: antepone la última pregunta del ciudadano."""
    previas = [m["contenido"] for m in hist if m["rol"] == "usuario"]
    return f"{previas[-1]} {pregunta}" if previas else pregunta


def cache_key(cv, scope, pregunta_std):
    return hashlib.sha256(f"{cv}|{scope}|{norm(pregunta_std)}".encode()).hexdigest()


def cache_get(conn, clave, cv):
    r = conn.execute("SELECT respuesta_json FROM cache_consultas WHERE clave=? AND corpus_version=?",
                     (clave, cv)).fetchone()
    return json.loads(r["respuesta_json"]) if r else None


def cache_set(clave, cv, pregunta_std, payload):
    dbm.write("INSERT OR REPLACE INTO cache_consultas(clave,corpus_version,pregunta_norm,respuesta_json,creado_en) "
              "VALUES(?,?,?,?,?)",
              (clave, cv, norm(pregunta_std)[:300], json.dumps(payload, ensure_ascii=False),
               datetime.now().isoformat(timespec="seconds")))


def purgar_cache(cv_vigente):
    dbm.write("DELETE FROM cache_consultas WHERE corpus_version<>?", (cv_vigente,))
