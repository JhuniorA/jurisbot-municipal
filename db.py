"""Acceso a SQLite: WAL, synchronous=NORMAL, busy_timeout, foreign_keys, lock en escrituras, FTS5 con fallback."""
import os
import sqlite3
import threading
from contextlib import contextmanager

from flask import g, has_app_context

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("JURISBOT_DB") or os.path.join(BASE_DIR, "jurisbot.db")
write_lock = threading.Lock()


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=5, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_db():
    if not has_app_context():
        return connect()
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@contextmanager
def transaction(conn=None):
    """Escritura atómica protegida por threading.Lock + BEGIN IMMEDIATE."""
    conn = conn or get_db()
    with write_lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise


def write(sql, params=(), conn=None):
    """Una sola escritura; devuelve lastrowid."""
    with transaction(conn) as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  nombre TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  rol TEXT NOT NULL CHECK(rol IN ('ciudadano','analista_municipal','admin_normativo')),
  activo INTEGER NOT NULL DEFAULT 1,
  intentos_fallidos INTEGER NOT NULL DEFAULT 0,
  bloqueado_hasta TEXT,
  acepto_privacidad INTEGER NOT NULL DEFAULT 0,
  acepto_privacidad_en TEXT,
  cuota_consultas INTEGER,
  cuota_ocr INTEGER,
  creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cuotas_uso(
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  fecha TEXT NOT NULL,
  consultas INTEGER NOT NULL DEFAULT 0,
  ocr INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(usuario_id, fecha)
);
CREATE TABLE IF NOT EXISTS cuotas_invitado(
  ip_hash TEXT NOT NULL,
  fecha TEXT NOT NULL,
  consultas INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(ip_hash, fecha)
);
CREATE TABLE IF NOT EXISTS normativas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  codigo TEXT NOT NULL UNIQUE,
  titulo TEXT NOT NULL,
  entidad TEXT NOT NULL DEFAULT '',
  categoria TEXT NOT NULL DEFAULT 'Otro',
  texto TEXT NOT NULL,
  busqueda TEXT NOT NULL DEFAULT '',
  estado TEXT NOT NULL DEFAULT 'vigente' CHECK(estado IN ('vigente','derogada')),
  creado_por INTEGER REFERENCES usuarios(id),
  actualizado_por INTEGER REFERENCES usuarios(id),
  creado_en TEXT NOT NULL,
  actualizado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_normativas_estado ON normativas(estado, categoria);
CREATE TABLE IF NOT EXISTS expedientes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  tipo_documento TEXT,
  entidad TEXT,
  codigo_cuis TEXT,
  monto REAL,
  fecha_notificacion TEXT,
  fecha_limite TEXT,
  inconsistencias TEXT NOT NULL DEFAULT '[]',
  resumen TEXT,
  diagnostico_json TEXT NOT NULL,
  creado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exp_usuario ON expedientes(usuario_id);
CREATE TABLE IF NOT EXISTS conversaciones(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  titulo TEXT NOT NULL,
  normas_previas TEXT NOT NULL DEFAULT '[]',
  expediente_id INTEGER REFERENCES expedientes(id) ON DELETE SET NULL,
  creado_en TEXT NOT NULL,
  actualizado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_usuario ON conversaciones(usuario_id, actualizado_en);
CREATE TABLE IF NOT EXISTS mensajes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversacion_id INTEGER NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
  rol TEXT NOT NULL CHECK(rol IN ('usuario','asistente')),
  contenido TEXT NOT NULL,
  normas TEXT NOT NULL DEFAULT '[]',
  estado_respuesta TEXT,
  creado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON mensajes(conversacion_id, id);
CREATE TABLE IF NOT EXISTS cache_consultas(
  clave TEXT PRIMARY KEY,
  corpus_version TEXT NOT NULL,
  pregunta_norm TEXT NOT NULL,
  respuesta_json TEXT NOT NULL,
  creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auditoria_consultas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fecha TEXT NOT NULL,
  rol TEXT NOT NULL,
  pregunta_anonima TEXT,
  estado_respuesta TEXT NOT NULL,
  sin_respaldo INTEGER NOT NULL DEFAULT 0,
  desde_cache INTEGER NOT NULL DEFAULT 0,
  normas_citadas TEXT NOT NULL DEFAULT '',
  latencia_ms INTEGER NOT NULL DEFAULT 0,
  corpus_version TEXT
);
CREATE INDEX IF NOT EXISTS idx_aud_fecha ON auditoria_consultas(fecha);
CREATE TABLE IF NOT EXISTS eventos_seguridad(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fecha TEXT NOT NULL,
  tipo TEXT NOT NULL,
  usuario_id INTEGER,
  ip_hash TEXT,
  detalle TEXT
);
"""

FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS normativas_fts USING fts5(
  codigo, titulo, busqueda, content='normativas', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS normativas_ai AFTER INSERT ON normativas BEGIN
  INSERT INTO normativas_fts(rowid,codigo,titulo,busqueda) VALUES(new.id,new.codigo,new.titulo,new.busqueda);
END;
CREATE TRIGGER IF NOT EXISTS normativas_ad AFTER DELETE ON normativas BEGIN
  INSERT INTO normativas_fts(normativas_fts,rowid,codigo,titulo,busqueda) VALUES('delete',old.id,old.codigo,old.titulo,old.busqueda);
END;
CREATE TRIGGER IF NOT EXISTS normativas_au AFTER UPDATE ON normativas BEGIN
  INSERT INTO normativas_fts(normativas_fts,rowid,codigo,titulo,busqueda) VALUES('delete',old.id,old.codigo,old.titulo,old.busqueda);
  INSERT INTO normativas_fts(rowid,codigo,titulo,busqueda) VALUES(new.id,new.codigo,new.titulo,new.busqueda);
END;
"""


def ensure_schema():
    """Crea tablas (idempotente). Devuelve True si FTS5 quedó disponible."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        try:
            conn.executescript(FTS_SQL)
            conn.execute("INSERT INTO normativas_fts(normativas_fts) VALUES('rebuild')")
            return True
        except sqlite3.OperationalError:
            return False
    finally:
        conn.close()


def has_fts(conn):
    r = conn.execute("SELECT 1 FROM sqlite_master WHERE name='normativas_fts'").fetchone()
    return r is not None
