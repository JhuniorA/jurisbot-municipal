import argparse
import hashlib
import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from collections import defaultdict, deque
from datetime import datetime
from getpass import getpass
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REQUIRED_OPERATIONAL_TABLES = {
    "usuarios",
    "cuotas_uso",
    "cuotas_invitado",
    "normativas",
    "expedientes",
    "conversaciones",
    "mensajes",
    "cache_consultas",
    "auditoria_consultas",
    "eventos_seguridad",
}
OPERATIONAL_TABLES = (
    "mensajes",
    "conversaciones",
    "expedientes",
    "cuotas_uso",
    "cuotas_invitado",
    "cache_consultas",
    "auditoria_consultas",
    "eventos_seguridad",
)
CORPUS_COLUMNS = (
    "id",
    "codigo",
    "titulo",
    "entidad",
    "categoria",
    "texto",
    "busqueda",
    "estado",
    "creado_en",
    "actualizado_en",
)
RESET_DIRECTORIES = ("reports", "uploads_tmp", "logs")
FACTORY_DIRECTORIES = ("backups", "logs", "reports", "uploads_tmp")
PYCACHE_EXCLUDED_DIRECTORIES = {"venv", ".git", "_archivo_respaldos"}


def _read_env_value(path, sought_name):
    env_path = Path(path)
    if not env_path.is_file():
        return ""
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != sought_name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        return value
    return ""


def _database_path(root):
    root = Path(root).resolve()
    override = os.environ.get("JURISBOT_DB") or _read_env_value(root / ".env", "JURISBOT_DB")
    candidate = Path(override) if override else root / "jurisbot.db"
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    expected_path = root / "jurisbot.db"
    expected = expected_path.resolve()
    if resolved != expected:
        raise ValueError("JURISBOT_DB no apunta al jurisbot.db de esta carpeta; el reset se canceló.")
    if _is_link_or_junction(expected_path):
        raise ValueError("jurisbot.db no puede ser un enlace; el reset se canceló.")
    for suffix in ("-wal", "-shm"):
        if _is_link_or_junction(Path(f"{expected_path}{suffix}")):
            raise ValueError(f"El archivo SQLite {suffix} no puede ser un enlace; el reset se canceló.")
    return resolved


def _readonly_connection(path):
    connection = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def _verify_integrity(connection, label):
    result = connection.execute("PRAGMA integrity_check").fetchone()
    if result is None or result[0] != "ok":
        detail = result[0] if result else "sin resultado"
        raise sqlite3.DatabaseError(f"PRAGMA integrity_check falló en {label}: {detail}")


def _table_names(connection):
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
        )
    }


def _validate_operational_schema(connection):
    tables = _table_names(connection)
    missing = sorted(REQUIRED_OPERATIONAL_TABLES - tables)
    if missing:
        raise sqlite3.DatabaseError(
            "No se reconoce el esquema de datos operativos; faltan tablas: " + ", ".join(missing)
        )
    if "normativas_fts" not in tables:
        return False
    return True


def _corpus_rows(connection):
    query = (
        "SELECT id,codigo,titulo,entidad,categoria,texto,busqueda,estado,"
        "creado_por,actualizado_por,creado_en,actualizado_en "
        "FROM normativas ORDER BY id"
    )
    return [dict(row) for row in connection.execute(query)]


def _corpus_signature(rows):
    digest = hashlib.sha256()
    for row in rows:
        values = [row[name] for name in CORPUS_COLUMNS]
        digest.update(repr(values).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _is_link_or_junction(path):
    path = Path(path)
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(is_junction and is_junction())


def _remove_path(path):
    path = Path(path)
    if _is_link_or_junction(path) or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _clear_directory_contents(root, name):
    directory = Path(root) / name
    if not directory.exists():
        return
    if _is_link_or_junction(directory) or not directory.is_dir():
        raise OSError(f"{name} no es una carpeta segura para limpiar.")
    for child in list(directory.iterdir()):
        _remove_path(child)


def _remove_pycache(root):
    root = Path(root)
    for current, directories, _files in os.walk(root, topdown=True):
        directories[:] = [name for name in directories if name not in PYCACHE_EXCLUDED_DIRECTORIES]
        if "__pycache__" in directories:
            cache_path = Path(current) / "__pycache__"
            _remove_path(cache_path)
            directories.remove("__pycache__")


def _quote_identifier(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def _primary_key_columns(connection, table):
    table_identifier = _quote_identifier(table)
    columns = connection.execute(f"PRAGMA table_info({table_identifier})").fetchall()
    primary_key = sorted((row["pk"], row["name"]) for row in columns if row["pk"])
    return tuple(name for _position, name in primary_key) or ("rowid",)


def _is_corpus_table(table):
    name = table.casefold()
    return any(token in name for token in ("normativa", "rag", "corpus", "embedding", "vector"))


def _row_key_predicate(columns, row_count):
    identifiers = tuple(_quote_identifier(column) for column in columns)
    if len(identifiers) == 1:
        return f"{identifiers[0]} IN ({','.join('?' for _ in range(row_count))})"
    row = "(" + ",".join("?" for _ in identifiers) + ")"
    return (
        "(" + ",".join(identifiers) + ") IN ("
        + ",".join(row for _ in range(row_count)) + ")"
    )


def _row_key_parameters(keys):
    return tuple(value for key in keys for value in key)


def _delete_citizen_accounts(connection):
    user_table = "usuarios"
    user_key_columns = _primary_key_columns(connection, user_table)
    selected_keys = ",".join(_quote_identifier(column) for column in user_key_columns)
    citizen_keys = {
        tuple(row)
        for row in connection.execute(
            f"SELECT {selected_keys} FROM usuarios WHERE rol='ciudadano'"
        )
    }
    if not citizen_keys:
        return {}

    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    foreign_keys = defaultdict(list)
    for child in tables:
        grouped = defaultdict(list)
        for row in connection.execute(f"PRAGMA foreign_key_list({_quote_identifier(child)})"):
            grouped[(row["id"], row["table"])].append(row)
        for (_foreign_key_id, parent), rows in grouped.items():
            rows.sort(key=lambda row: row["seq"])
            parent_key_columns = _primary_key_columns(connection, parent)
            parent_columns = tuple(
                row["to"] or parent_key_columns[row["seq"]] for row in rows
            )
            foreign_keys[parent].append(
                (child, tuple(row["from"] for row in rows), parent_columns)
            )

    targets = defaultdict(set)
    targets[user_table].update(citizen_keys)
    processed = defaultdict(set)
    child_tables = defaultdict(set)
    queue = deque([(user_table, tuple(citizen_keys))])

    while queue:
        parent, parent_keys = queue.popleft()
        new_parent_keys = set(parent_keys) - processed[parent]
        if not new_parent_keys:
            continue
        processed[parent].update(new_parent_keys)
        parent_key_columns = _primary_key_columns(connection, parent)
        for child, child_columns, parent_columns in foreign_keys[parent]:
            child_key_columns = _primary_key_columns(connection, child)
            child_identifiers = ", ".join(
                f"c.{_quote_identifier(column)} AS {_quote_identifier(f'key_{index}')}"
                for index, column in enumerate(child_key_columns)
            )
            join = " AND ".join(
                f"c.{_quote_identifier(child_column)} = "
                f"p.{_quote_identifier(parent_column)}"
                for child_column, parent_column in zip(child_columns, parent_columns)
            )
            found = set()
            keys = tuple(new_parent_keys)
            for offset in range(0, len(keys), 200):
                chunk = keys[offset:offset + 200]
                if len(parent_key_columns) == 1:
                    qualified_predicate = (
                        f"p.{_quote_identifier(parent_key_columns[0])} "
                        f"IN ({','.join('?' for _ in chunk)})"
                    )
                else:
                    qualified_columns = ",".join(
                        f"p.{_quote_identifier(column)}" for column in parent_key_columns
                    )
                    row_predicate = "(" + ",".join("?" for _ in parent_key_columns) + ")"
                    qualified_predicate = (
                        f"({qualified_columns}) IN ("
                        + ",".join(row_predicate for _ in chunk) + ")"
                    )
                query = (
                    f"SELECT DISTINCT {child_identifiers} "
                    f"FROM {_quote_identifier(parent)} AS p "
                    f"JOIN {_quote_identifier(child)} AS c ON {join} "
                    f"WHERE {qualified_predicate}"
                )
                found.update(
                    tuple(row)
                    for row in connection.execute(query, _row_key_parameters(chunk))
                )
            if not found:
                continue
            if _is_corpus_table(child) or child == user_table:
                assignments = ", ".join(
                    f"{_quote_identifier(column)}=NULL" for column in child_columns
                )
                found_keys = tuple(found)
                for offset in range(0, len(found_keys), 200):
                    chunk = found_keys[offset:offset + 200]
                    predicate = _row_key_predicate(child_key_columns, len(chunk))
                    connection.execute(
                        f"UPDATE {_quote_identifier(child)} SET {assignments} "
                        f"WHERE {predicate}",
                        _row_key_parameters(chunk),
                    )
                continue
            child_tables[parent].add(child)
            new_child_keys = found - targets[child]
            targets[child].update(found)
            if new_child_keys:
                queue.append((child, tuple(new_child_keys)))

    order = []
    visited = set()
    visiting = set()

    def visit(table):
        if table in visited or table in visiting:
            return
        visiting.add(table)
        for child in child_tables[table]:
            visit(child)
        visiting.remove(table)
        visited.add(table)
        order.append(table)

    for table in targets:
        visit(table)

    deleted = {}
    for table in order:
        key_columns = _primary_key_columns(connection, table)
        keys = tuple(targets[table])
        deleted[table] = 0
        for offset in range(0, len(keys), 200):
            chunk = keys[offset:offset + 200]
            predicate = _row_key_predicate(key_columns, len(chunk))
            cursor = connection.execute(
                f"DELETE FROM {_quote_identifier(table)} WHERE {predicate}",
                _row_key_parameters(chunk),
            )
            deleted[table] += cursor.rowcount
    return deleted


def _internal_password_hashes(root):
    from werkzeug.security import generate_password_hash

    passwords = {}
    for role, variable in (
        ("admin_normativo", "ADMIN_PASSWORD"),
        ("analista_municipal", "ANALISTA_PASSWORD"),
    ):
        password = os.environ.get(variable) or _read_env_value(Path(root) / ".env", variable)
        if not password:
            password = getpass(f"Nueva contrasena para {role}: ")
            confirmation = getpass(f"Confirma la contrasena para {role}: ")
            if not password or password != confirmation:
                raise ValueError(f"La contrasena para {role} esta vacia o no coincide.")
        passwords[role] = generate_password_hash(password)
    return passwords


def operational_reset(root=ROOT):
    root = Path(root).resolve()
    database = _database_path(root)
    if not database.is_file():
        raise FileNotFoundError("No existe jurisbot.db; no se modificó ningún archivo.")

    password_hashes = _internal_password_hashes(root)
    connection = sqlite3.connect(database, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        _verify_integrity(connection, "jurisbot.db antes del reset")
        _validate_operational_schema(connection)
        before_rows = _corpus_rows(connection)
        before_signature = _corpus_signature(before_rows)
        deleted = {}
        connection.execute("BEGIN IMMEDIATE")
        try:
            internal_roles = ("admin_normativo", "analista_municipal")
            for role in internal_roles:
                account_count = connection.execute(
                    "SELECT COUNT(*) FROM usuarios WHERE rol=?", (role,)
                ).fetchone()[0]
                if account_count != 1:
                    raise sqlite3.DatabaseError(
                        f"Se esperaba una cuenta con rol {role}; se revierte el reset."
                    )
            for table in OPERATIONAL_TABLES:
                cursor = connection.execute(f"DELETE FROM {table}")
                deleted[table] = cursor.rowcount
            for table, count in _delete_citizen_accounts(connection).items():
                deleted[table] = deleted.get(table, 0) + count
            for role, password_hash in password_hashes.items():
                cursor = connection.execute(
                    "UPDATE usuarios SET password_hash=? WHERE rol=?",
                    (password_hash, role),
                )
                if cursor.rowcount != 1:
                    raise sqlite3.DatabaseError(
                        f"No se pudo restablecer la cuenta con rol {role}; se revierte el reset."
                    )
            after_signature = _corpus_signature(_corpus_rows(connection))
            if after_signature != before_signature:
                raise sqlite3.DatabaseError("La verificación del corpus no coincide; se revierte la transacción.")
            connection.commit()
        except (sqlite3.Error, OSError, ValueError):
            connection.rollback()
            raise
        _verify_integrity(connection, "jurisbot.db después del reset")
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()

    for directory in RESET_DIRECTORIES:
        _clear_directory_contents(root, directory)
    _remove_pycache(root)
    return {"deleted": deleted, "normativas": len(before_rows)}


def _backup_database(source, root, backup_directory):
    root = Path(root).resolve()
    directory = Path(backup_directory).resolve()
    if directory == root or root in directory.parents:
        raise ValueError("El respaldo completo debe guardarse fuera de la carpeta del proyecto.")
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = directory / f"JurisBot_Fabrica_{timestamp}.db"
    source_connection = _readonly_connection(source)
    destination_connection = sqlite3.connect(backup_path)
    try:
        source_connection.backup(destination_connection)
        _verify_integrity(destination_connection, "respaldo externo")
    except (sqlite3.Error, OSError):
        destination_connection.close()
        source_connection.close()
        if backup_path.exists():
            backup_path.unlink()
        raise
    destination_connection.close()
    source_connection.close()
    return backup_path


def _load_database_module(root, database):
    os.environ["JURISBOT_DB"] = str(database)
    module_name = f"_jurisbot_reset_db_{uuid.uuid4().hex}"
    module_path = Path(root) / "db.py"
    specification = importlib.util.spec_from_file_location(module_name, module_path)
    if specification is None or specification.loader is None:
        raise ImportError("No se pudo cargar db.py para recrear el esquema.")
    module = importlib.util.module_from_spec(specification)
    sys.modules[module_name] = module
    try:
        specification.loader.exec_module(module)
    except (ImportError, OSError, SyntaxError):
        sys.modules.pop(module_name, None)
        raise
    return module_name, module


def _build_corpus_database(root, database, rows):
    previous_override = os.environ.get("JURISBOT_DB")
    module_name = None
    try:
        module_name, db_module = _load_database_module(root, database)
        db_module.ensure_schema()
        connection = db_module.connect()
        try:
            with db_module.transaction(connection) as transaction:
                for row in rows:
                    transaction.execute(
                        "INSERT INTO normativas("
                        "id,codigo,titulo,entidad,categoria,texto,busqueda,estado,"
                        "creado_por,actualizado_por,creado_en,actualizado_en"
                        ") VALUES(?,?,?,?,?,?,?,?,NULL,NULL,?,?)",
                        tuple(row[name] for name in CORPUS_COLUMNS),
                    )
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            connection.close()
    finally:
        if module_name is not None:
            sys.modules.pop(module_name, None)
        if previous_override is None:
            os.environ.pop("JURISBOT_DB", None)
        else:
            os.environ["JURISBOT_DB"] = previous_override

    verification = _readonly_connection(database)
    try:
        _verify_integrity(verification, "base temporal nueva")
        restored_rows = _corpus_rows(verification)
        if _corpus_signature(restored_rows) != _corpus_signature(rows):
            raise sqlite3.DatabaseError("La base temporal no conserva íntegramente el corpus normativo.")
        if "normativas_fts" not in _table_names(verification) and rows:
            raise sqlite3.DatabaseError("La base temporal no conserva el índice normativas_fts.")
    finally:
        verification.close()


def factory_reset(root=ROOT, backup=False, backup_directory=None):
    root = Path(root).resolve()
    database = _database_path(root)
    if not database.is_file():
        raise FileNotFoundError("No existe jurisbot.db; no se modificó ningún archivo.")

    source_connection = _readonly_connection(database)
    try:
        _verify_integrity(source_connection, "jurisbot.db antes del reset total")
        tables = _table_names(source_connection)
        if "normativas" not in tables:
            raise sqlite3.DatabaseError("No se encontró la tabla normativa; se canceló el reset total.")
        rows = _corpus_rows(source_connection)
        corpus_signature = _corpus_signature(rows)
    finally:
        source_connection.close()

    backup_path = None
    if backup:
        destination = backup_directory or tempfile.gettempdir()
        backup_path = _backup_database(database, root, destination)

    temporary_database = database.with_name(f".jurisbot_reset_{uuid.uuid4().hex}.db")
    temporary_sidecars = (Path(f"{temporary_database}-wal"), Path(f"{temporary_database}-shm"))
    try:
        _build_corpus_database(root, temporary_database, rows)
        if _corpus_signature(rows) != corpus_signature:
            raise sqlite3.DatabaseError("La verificación del corpus original falló.")

        old_connection = sqlite3.connect(database, timeout=10)
        try:
            checkpoint = old_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if checkpoint is None or checkpoint[0] != 0:
                raise sqlite3.OperationalError("No se pudo completar el checkpoint WAL de la base original.")
        finally:
            old_connection.close()
        for sidecar in (Path(f"{database}-wal"), Path(f"{database}-shm")):
            if sidecar.exists():
                sidecar.unlink()
        os.replace(temporary_database, database)

        env_file = root / ".env"
        if env_file.exists():
            env_file.unlink()
        for directory in FACTORY_DIRECTORIES:
            _clear_directory_contents(root, directory)
        _remove_pycache(root)
    finally:
        for path in (temporary_database, *temporary_sidecars):
            if path.exists():
                path.unlink()

    return {"normativas": len(rows), "backup": backup_path}


POWERSHELL_STOP_SERVER = r"""
$ErrorActionPreference = 'Stop'
try {
    $panels = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
        $_.Name -match '(?i)^JurisBotPanel\.exe$' -or
        ($_.Name -match '^(?i:pythonw?)\.exe$' -and [string]$_.CommandLine -match '(?i)launcher\.pyw')
    })
    if ($panels.Count -gt 0) {
        foreach ($panel in $panels) {
            Write-Output "Cierra el panel de control $($panel.Name), PID $($panel.ProcessId), antes del reset."
        }
        exit 3
    }
    $connections = @(Get-NetTCPConnection -LocalPort 5001 -State Listen -ErrorAction SilentlyContinue)
    $owners = $connections | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($processId in $owners) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction Stop
        if (-not $process) {
            continue
        }
        $commandLine = [string]$process.CommandLine
        $isWaitress = $commandLine -match '(?i)waitress[-_]serve'
        $isPythonApp = ($process.Name -match '^(?i:pythonw?)\.exe$') -and
            ($commandLine -match '(?i)(app:app|app\.app\.run|(?:^|\s)app\.py(?:\s|$))')
        if ($isWaitress -or $isPythonApp) {
            Write-Output "Deteniendo $($process.Name), PID $processId, asociado al puerto 5001."
            Stop-Process -Id $processId -Force -ErrorAction Stop
        }
        else {
            Write-Output "No se detuvo el proceso no identificado con PID $processId."
        }
    }
    Start-Sleep -Milliseconds 1200
    $remaining = @(Get-NetTCPConnection -LocalPort 5001 -State Listen -ErrorAction SilentlyContinue)
    if ($remaining.Count -gt 0) {
        foreach ($owner in ($remaining | Select-Object -ExpandProperty OwningProcess -Unique)) {
            Write-Output "El puerto 5001 todavía está ocupado por PID $owner."
        }
        exit 2
    }
    Write-Output "Puerto 5001 libre."
    exit 0
}
catch {
    [Console]::Error.WriteLine("No se pudo verificar o detener el servidor del puerto 5001: " + $_.Exception.Message)
    exit 1
}
"""


def stop_server_on_port():
    if os.name != "nt":
        raise OSError("La detección automática del proceso en el puerto 5001 requiere Windows.")
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                POWERSHELL_STOP_SERVER,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("No se pudo verificar el puerto 5001; no se limpiaron datos.") from error
    for line in result.stdout.splitlines():
        print(line)
    for line in result.stderr.splitlines():
        print(line, file=sys.stderr)
    if result.returncode != 0:
        raise RuntimeError("No se limpió ningún dato porque el puerto 5001 no quedó libre.")


def _parser():
    parser = argparse.ArgumentParser(description="Utilidades de reset controlado para JURISBOT MUNICIPAL.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("stop-server", help="Detiene solo el servidor reconocido que escucha en 5001.")
    operational = subparsers.add_parser(
        "operational",
        help="Elimina usuarios ciudadanos y datos operativos; conserva cuentas internas y normas.",
    )
    operational.add_argument("--confirm", choices=("LIMPIAR",), required=True)
    factory = subparsers.add_parser("factory", help="Recrea la base preservando el corpus y limpia datos locales.")
    factory.add_argument("--confirm", choices=("RESETEAR",), required=True)
    factory.add_argument("--backup", action="store_true")
    return parser


def main(argv=None):
    arguments = _parser().parse_args(argv)
    try:
        if arguments.action == "stop-server":
            stop_server_on_port()
            return 0
        if arguments.action == "operational":
            result = operational_reset()
            print(f"Reset operativo completado. Normas preservadas: {result['normativas']}.")
            print("Cuentas internas conservadas y contrasenas restablecidas; usuarios ciudadanos y dependencias eliminados.")
            print("Expedientes, sesiones, cuotas, caché y auditoría limpiados.")
            return 0
        result = factory_reset(backup=arguments.backup)
        print(f"Reset total completado. Normas preservadas: {result['normativas']}.")
        print("Se recreó jurisbot.db sin cuentas operativas y se eliminó .env.")
        if result["backup"] is not None:
            print(f"Respaldo completo externo: {result['backup']}")
        return 0
    except (EOFError, ImportError, OSError, RuntimeError, sqlite3.Error, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
