import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import reset_tool
from services import rag


class ResetToolTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary_directory.name)
        self.root = self.workspace / "project"
        self.root.mkdir()
        shutil.copyfile(Path(reset_tool.__file__).resolve().parent / "db.py", self.root / "db.py")
        self.database = self.root / "jurisbot.db"
        self._create_database()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def _create_database(self):
        with patch.dict(os.environ, {"JURISBOT_DB": str(self.database)}):
            module_name, db_module = reset_tool._load_database_module(self.root, self.database)
            try:
                db_module.ensure_schema()
                connection = db_module.connect()
                try:
                    with db_module.transaction(connection) as transaction:
                        transaction.execute(
                            "INSERT INTO usuarios(email,nombre,password_hash,rol,acepto_privacidad,creado_en) "
                            "VALUES(?,?,?,?,1,?)",
                            ("test@example.invalid", "Test User", "hashed", "ciudadano", "2026-01-01"),
                        )
                        user_id = transaction.execute(
                            "SELECT id FROM usuarios WHERE email=?",
                            ("test@example.invalid",),
                        ).fetchone()["id"]
                        transaction.execute(
                            "INSERT INTO normativas("
                            "codigo,titulo,entidad,categoria,texto,busqueda,estado,creado_por,actualizado_por,"
                            "creado_en,actualizado_en"
                            ") VALUES(?,?,?,?,?,?,'vigente',?,?,?,?)",
                            (
                                "TEST-NORMA",
                                "Norma de prueba",
                                "Municipalidad",
                                "Ley",
                                "Texto de norma para prueba.",
                                "ley ejemplo",
                                user_id,
                                user_id,
                                "2026-01-01",
                                "2026-01-01",
                            ),
                        )
                        transaction.execute(
                            "INSERT INTO cuotas_uso(usuario_id,fecha,consultas,ocr) VALUES(?,?,?,?)",
                            (user_id, "2026-01-01", 2, 1),
                        )
                        transaction.execute(
                            "INSERT INTO cuotas_invitado(ip_hash,fecha,consultas) VALUES(?,?,?)",
                            ("test-hash", "2026-01-01", 1),
                        )
                        transaction.execute(
                            "INSERT INTO expedientes(usuario_id,diagnostico_json,creado_en) VALUES(?,?,?)",
                            (user_id, "{}", "2026-01-01"),
                        )
                        expediente_id = transaction.execute(
                            "SELECT id FROM expedientes WHERE usuario_id=?",
                            (user_id,),
                        ).fetchone()["id"]
                        transaction.execute(
                            "INSERT INTO conversaciones(usuario_id,titulo,expediente_id,creado_en,actualizado_en) "
                            "VALUES(?,?,?,?,?)",
                            (user_id, "Prueba", expediente_id, "2026-01-01", "2026-01-01"),
                        )
                        conversacion_id = transaction.execute(
                            "SELECT id FROM conversaciones WHERE usuario_id=?",
                            (user_id,),
                        ).fetchone()["id"]
                        transaction.execute(
                            "INSERT INTO mensajes(conversacion_id,rol,contenido,creado_en) VALUES(?,?,?,?)",
                            (conversacion_id, "usuario", "Consulta de prueba", "2026-01-01"),
                        )
                        transaction.execute(
                            "INSERT INTO cache_consultas(clave,corpus_version,pregunta_norm,respuesta_json,creado_en) "
                            "VALUES(?,?,?,?,?)",
                            ("cache-key", "version", "consulta", "{}", "2026-01-01"),
                        )
                        transaction.execute(
                            "INSERT INTO auditoria_consultas(fecha,rol,estado_respuesta) VALUES(?,?,?)",
                            ("2026-01-01", "ciudadano", "ok"),
                        )
                        transaction.execute(
                            "INSERT INTO eventos_seguridad(fecha,tipo,usuario_id) VALUES(?,?,?)",
                            ("2026-01-01", "login", user_id),
                        )
                finally:
                    connection.close()
            finally:
                sys.modules.pop(module_name, None)

    def _create_files(self, directory_names):
        for directory_name in directory_names:
            directory = self.root / directory_name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "temporary.txt").write_text("temporary", encoding="utf-8")
        cache = self.root / "services" / "__pycache__"
        cache.mkdir(parents=True)
        (cache / "temporary.pyc").write_bytes(b"cache")

    def test_operational_reset_preserves_accounts_and_corpus(self):
        self._create_files(("reports", "uploads_tmp", "logs"))
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        expected_corpus_version = rag.corpus_version(connection)
        connection.close()
        with patch.dict(os.environ, {"JURISBOT_DB": str(self.database)}):
            result = reset_tool.operational_reset(self.root)

        self.assertEqual(result["normativas"], 1)
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        try:
            self.assertEqual(rag.corpus_version(connection), expected_corpus_version)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM normativas").fetchone()[0], 1)
            for table in reset_tool.OPERATIONAL_TABLES:
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM normativas_fts WHERE normativas_fts MATCH 'ley'"
                ).fetchone()[0],
                1,
            )
        finally:
            connection.close()
        for directory_name in ("reports", "uploads_tmp", "logs"):
            self.assertEqual(list((self.root / directory_name).iterdir()), [])
        self.assertFalse((self.root / "services" / "__pycache__").exists())

    def test_factory_reset_recreates_database_with_corpus_and_optional_external_backup(self):
        self._create_files(("backups", "logs", "reports", "uploads_tmp"))
        (self.root / ".env").write_text("GEMINI_API_KEY=not-a-real-key\n", encoding="utf-8")
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        expected_corpus_version = rag.corpus_version(connection)
        connection.close()
        external_backup_directory = self.workspace / "external-backups"
        with patch.dict(os.environ, {"JURISBOT_DB": str(self.database)}):
            result = reset_tool.factory_reset(
                self.root,
                backup=True,
                backup_directory=external_backup_directory,
            )

        self.assertEqual(result["normativas"], 1)
        self.assertTrue(self.database.is_file())
        self.assertTrue(result["backup"].is_file())
        self.assertFalse((self.root / ".env").exists())
        for directory_name in ("backups", "logs", "reports", "uploads_tmp"):
            self.assertEqual(list((self.root / directory_name).iterdir()), [])

        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        try:
            self.assertEqual(rag.corpus_version(connection), expected_corpus_version)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM normativas").fetchone()[0], 1)
            self.assertIsNone(connection.execute("SELECT creado_por FROM normativas").fetchone()[0])
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM normativas_fts WHERE normativas_fts MATCH 'ley'"
                ).fetchone()[0],
                1,
            )
        finally:
            connection.close()

        backup_connection = sqlite3.connect(result["backup"])
        try:
            self.assertEqual(backup_connection.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0], 1)
            self.assertEqual(backup_connection.execute("SELECT COUNT(*) FROM normativas").fetchone()[0], 1)
        finally:
            backup_connection.close()

    def test_factory_reset_rejects_backup_inside_project(self):
        with self.assertRaises(ValueError):
            reset_tool._backup_database(self.database, self.root, self.root / "backups")


if __name__ == "__main__":
    unittest.main()
