import collections
import hashlib
import ipaddress
import json
import os
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from setup_env import gemini_key_is_configured, save_gemini_api_key


ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
COLORS = {
    "background": "#F2F4F3",
    "card": "#FFFFFF",
    "blue": "#0F4C81",
    "green": "#1B6B50",
    "terracotta": "#C85A32",
    "ink": "#172B3A",
    "muted": "#667784",
    "line": "#D8E0E5",
    "log": "#111A21",
}
INTERNAL_ROLES = ("admin_normativo", "analista_municipal")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ANSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LOCAL_CONFIG_PATH = ROOT / "launcher_config.json"


def read_env(path):
    values = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[name] = value
    return values


def load_launcher_config(path=LOCAL_CONFIG_PATH):
    defaults = {"network_mode": None, "use_waitress": True}
    if not path.is_file():
        return defaults, None
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return defaults, f"No se pudo leer {path.name}: {error}"
    if not isinstance(config, dict):
        return defaults, f"{path.name} debe contener un objeto JSON."
    network_mode = config.get("network_mode")
    use_waitress = config.get("use_waitress", True)
    if network_mode not in ("local", "lan") or not isinstance(use_waitress, bool):
        return defaults, f"{path.name} contiene opciones inválidas."
    return {"network_mode": network_mode, "use_waitress": use_waitress}, None


def save_launcher_config(config, path=LOCAL_CONFIG_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def detect_lan_ip():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # A UDP connect selects the local route without sending a network packet.
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
        parsed = ipaddress.IPv4Address(address)
        if not parsed.is_loopback and not parsed.is_link_local and not parsed.is_unspecified:
            return address
    except OSError:
        address = ""
    finally:
        probe.close()

    try:
        addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        addresses = []
    for result in addresses:
        address = result[4][0]
        parsed = ipaddress.IPv4Address(address)
        if not parsed.is_loopback and not parsed.is_link_local and not parsed.is_unspecified:
            return address
    return ""


def firewall_rule_command(port):
    return (
        f'netsh advfirewall firewall add rule name="JURISBOT MUNICIPAL TCP {port}" '
        f"dir=in action=allow protocol=TCP localport={port} profile=private"
    )


def detect_network_profile():
    if os.name != "nt":
        return "No disponible"
    command = "Get-NetConnectionProfile | Select-Object -ExpandProperty NetworkCategory"
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            **no_console_options(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return "No disponible"
    if result.returncode != 0:
        return "No disponible"
    profiles = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    if "Public" in profiles:
        return "Public"
    if "Private" in profiles:
        return "Private"
    if "DomainAuthenticated" in profiles:
        return "DomainAuthenticated"
    return "No detectado"


def app_settings():
    env_values = read_env(ROOT / ".env")
    host = os.environ.get("HOST") or env_values.get("HOST") or "0.0.0.0"
    port = os.environ.get("PORT") or env_values.get("PORT") or "5001"
    debug = os.environ.get("DEBUG") or env_values.get("DEBUG") or "False"
    gemini_key = os.environ.get("GEMINI_API_KEY") or env_values.get("GEMINI_API_KEY") or ""
    secret_key = os.environ.get("SECRET_KEY") or env_values.get("SECRET_KEY") or ""
    return {
        "host": host.strip(),
        "port": port.strip(),
        "debug": debug.strip(),
        "gemini_configured": gemini_key_is_configured(gemini_key),
        "env_configured": bool(secret_key.strip()),
        "env_exists": (ROOT / ".env").is_file(),
        "env_values": env_values,
    }


def database_path(settings=None):
    config = settings or app_settings()
    raw_path = os.environ.get("JURISBOT_DB") or config["env_values"].get("JURISBOT_DB") or "jurisbot.db"
    path = Path(raw_path)
    return path if path.is_absolute() else ROOT / path


def corpus_version(conn):
    digest = hashlib.sha256()
    latest = ""
    for row in conn.execute(
        "SELECT id,codigo,actualizado_en,texto FROM normativas WHERE estado='vigente' ORDER BY id"
    ):
        digest.update(f"{row['id']}|{row['codigo']}|{row['actualizado_en']}|{row['texto']}|".encode())
        latest = max(latest, row["actualizado_en"])
    suffix = re.sub(r"[^0-9]", "", latest) or "0"
    return f"{digest.hexdigest()[:12]}-{suffix}"


def _open_existing_database(path, timeout=8):
    if not path.is_file():
        raise FileNotFoundError(f"No existe la base de datos: {path}")
    conn = sqlite3.connect(str(path), timeout=timeout)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=8000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def health_snapshot():
    settings = app_settings()
    try:
        port = int(settings["port"])
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        port = None

    snapshot = {
        "port": port,
        "host": settings["host"],
        "port_open": bool(port and port_is_open(port)),
        "lan_ip": detect_lan_ip(),
        "network_profile": detect_network_profile(),
        "env_exists": settings["env_exists"],
        "env_configured": settings["env_configured"],
        "gemini_configured": settings["gemini_configured"],
        "db_status": "No encontrada",
        "journal_mode": "—",
        "corpus_version": "No disponible",
        "db_path": str(database_path(settings)),
    }
    db_path = Path(snapshot["db_path"])
    if not db_path.is_file():
        return snapshot

    conn = _open_existing_database(db_path, timeout=3)
    try:
        conn.execute("SELECT 1").fetchone()
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        snapshot["journal_mode"] = str(mode).upper()
        snapshot["db_status"] = "Operativa"
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='normativas'"
        ).fetchone()
        if table:
            snapshot["corpus_version"] = corpus_version(conn)
    finally:
        conn.close()
    return snapshot


def port_is_open(port):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.25):
            return True
    except (OSError, ValueError):
        return False


def python_executable():
    candidate = ROOT / "venv" / "Scripts" / "python.exe"
    if candidate.is_file():
        return str(candidate)
    current = Path(sys.executable)
    if current.name.lower().startswith("pythonw"):
        sibling = current.with_name("python.exe")
        if sibling.is_file():
            return str(sibling)
    if getattr(sys, "frozen", False):
        return shutil.which("python.exe") or shutil.which("python")
    return str(current)


def waitress_executable():
    return ROOT / "venv" / "Scripts" / "waitress-serve.exe"


def no_console_options():
    if os.name != "nt":
        return {}
    options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    options["startupinfo"] = startup
    return options


class PasswordDialog(simpledialog.Dialog):
    def __init__(self, parent, title, prompt):
        self.prompt = prompt
        self.password = ""
        super().__init__(parent, title)

    def body(self, master):
        ttk.Label(master, text=self.prompt, wraplength=360).grid(row=0, column=0, sticky="w", pady=(0, 10))
        ttk.Label(master, text="Nueva contraseña").grid(row=1, column=0, sticky="w")
        self.first = ttk.Entry(master, show="•", width=38)
        self.first.grid(row=2, column=0, sticky="ew", pady=(3, 10))
        ttk.Label(master, text="Repite la contraseña").grid(row=3, column=0, sticky="w")
        self.second = ttk.Entry(master, show="•", width=38)
        self.second.grid(row=4, column=0, sticky="ew", pady=(3, 0))
        master.columnconfigure(0, weight=1)
        return self.first

    def validate(self):
        first = self.first.get()
        second = self.second.get()
        if len(first) < 12:
            messagebox.showerror("Contraseña", "Usa al menos 12 caracteres.", parent=self)
            return False
        if first != second:
            messagebox.showerror("Contraseña", "Las contraseñas no coinciden.", parent=self)
            return False
        self.password = first
        return True

    def apply(self):
        self.result = self.password


class ApiKeyDialog(simpledialog.Dialog):
    def __init__(self, parent, title, prompt):
        self.prompt = prompt
        self.api_key = ""
        super().__init__(parent, title)

    def body(self, master):
        ttk.Label(master, text=self.prompt, wraplength=420).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10),
        )
        ttk.Label(master, text="GEMINI_API_KEY").grid(row=1, column=0, columnspan=2, sticky="w")
        self.key_entry = ttk.Entry(master, show="•", width=48)
        self.key_entry.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        self.visibility_button = ttk.Button(master, text="Mostrar", command=self.toggle_visibility)
        self.visibility_button.grid(row=2, column=1, padx=(8, 0), pady=(3, 0))
        master.columnconfigure(0, weight=1)
        return self.key_entry

    def toggle_visibility(self):
        hidden = bool(self.key_entry.cget("show"))
        self.key_entry.configure(show="" if hidden else "•")
        self.visibility_button.configure(text="Ocultar" if hidden else "Mostrar")

    def validate(self):
        candidate = self.key_entry.get().strip()
        if not candidate:
            messagebox.showerror("API Key", "Ingresa GEMINI_API_KEY para continuar.", parent=self)
            return False
        if any(character.isspace() or character in "\r\n\0" for character in candidate):
            messagebox.showerror(
                "API Key",
                "La API Key no puede contener espacios ni saltos de línea.",
                parent=self,
            )
            return False
        self.api_key = candidate
        return True

    def apply(self):
        self.result = self.api_key


class LauncherApp:
    def __init__(self, root):
        self.root = root
        self.root.title("JURISBOT MUNICIPAL — Panel de Control Local")
        self.root.geometry("1120x790")
        self.root.minsize(940, 680)
        self.root.configure(bg=COLORS["background"])
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.server = None
        self.server_state = "Detenido"
        self.runtime_port = None
        self.runtime_host = None
        self.runtime_server_type = "Flask"
        self.lan_ip = ""
        self.network_profile = "No detectado"
        self.restart_after_stop = False
        self.pending_tasks = set()
        self.log_lines = collections.deque(maxlen=2500)
        self.error_filter = tk.BooleanVar(value=False)
        self.log_path = ROOT / "logs" / "launcher.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings = app_settings()
        self.launcher_config, self.config_error = load_launcher_config(ROOT / "launcher_config.json")
        if self.launcher_config["network_mode"] is None:
            configured_host = (
                os.environ.get("HOST")
                or self.settings["env_values"].get("HOST")
                or "127.0.0.1"
            ).strip()
            self.launcher_config["network_mode"] = "lan" if configured_host == "0.0.0.0" else "local"
        self.network_mode_var = tk.StringVar(value=self.launcher_config["network_mode"])
        self.waitress_var = tk.BooleanVar(value=self.launcher_config["use_waitress"])
        self.crest = None

        self._configure_style()
        self._build_layout()
        self._load_crest()
        self._append_log("Panel de control iniciado.")
        self._set_server_state("Detenido")
        self.refresh_users()
        threading.Thread(target=self._health_loop, daemon=True).start()
        self.root.after(120, self._drain_events)
        self.root.after(400, self._refresh_server_state)
        self.root.after(650, self._prompt_for_api_key_if_needed)

    def _configure_style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=COLORS["background"])
        style.configure("Card.TFrame", background=COLORS["card"])
        style.configure("TLabel", background=COLORS["background"], foreground=COLORS["ink"], font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=COLORS["card"], foreground=COLORS["ink"], font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=COLORS["background"], foreground=COLORS["blue"],
                        font=("Segoe UI", 19, "bold"))
        style.configure("Subtitle.TLabel", background=COLORS["background"], foreground=COLORS["muted"],
                        font=("Segoe UI", 10))
        style.configure("Indicator.TLabel", background=COLORS["card"], foreground=COLORS["muted"],
                        font=("Segoe UI", 9))
        style.configure("IndicatorValue.TLabel", background=COLORS["card"], foreground=COLORS["ink"],
                        font=("Segoe UI", 11, "bold"))
        style.configure("Primary.TButton", background=COLORS["blue"], foreground="#FFFFFF",
                        padding=(12, 9), font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Primary.TButton", background=[("disabled", "#93A9B7"), ("active", "#0B3C68")])
        style.configure("Danger.TButton", background=COLORS["terracotta"], foreground="#FFFFFF",
                        padding=(12, 9), font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Danger.TButton", background=[("disabled", "#D7A18D"), ("active", "#A94726")])
        style.configure("Soft.TButton", background="#E7EEF3", foreground=COLORS["blue"],
                        padding=(11, 8), font=("Segoe UI", 9, "bold"), borderwidth=0)
        style.map("Soft.TButton", background=[("active", "#D8E5ED")])
        style.configure("TNotebook", background=COLORS["background"], borderwidth=0)
        style.configure("TNotebook.Tab", padding=(18, 10), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", COLORS["card"])],
                  foreground=[("selected", COLORS["blue"])])
        style.configure("Treeview", rowheight=29, font=("Segoe UI", 9), background="#FFFFFF",
                        fieldbackground="#FFFFFF", foreground=COLORS["ink"])
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#E7EEF3",
                        foreground=COLORS["ink"], padding=7)
        style.map("Treeview", background=[("selected", "#D7E8F3")], foreground=[("selected", COLORS["ink"])])

    def _build_layout(self):
        outer = ttk.Frame(self.root, padding=(22, 16, 22, 12))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.columnconfigure(1, weight=1)
        self.crest_label = tk.Label(header, bg=COLORS["background"])
        self.crest_label.grid(row=0, column=0, rowspan=2, padx=(0, 14), sticky="w")
        ttk.Label(header, text="JURISBOT MUNICIPAL", style="Title.TLabel").grid(row=0, column=1, sticky="sw")
        ttk.Label(header, text="Panel de Control Local · Municipalidad Provincial de Chincha",
                  style="Subtitle.TLabel").grid(row=1, column=1, sticky="nw", pady=(2, 0))
        self.badge = tk.Label(header, text="Detenido", bg="#E7E9EA", fg=COLORS["muted"],
                              font=("Segoe UI", 10, "bold"), padx=15, pady=9)
        self.badge.grid(row=0, column=2, rowspan=2, sticky="e", padx=(14, 0))

        self.indicators = {}
        strip = ttk.Frame(outer)
        strip.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for column, (key, caption) in enumerate((
            ("port", "Puerto local"),
            ("database", "SQLite"),
            ("corpus", "Corpus version"),
            ("environment", ".env / Gemini"),
        )):
            strip.columnconfigure(column, weight=1, uniform="indicators")
            card = ttk.Frame(strip, style="Card.TFrame", padding=(13, 10))
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
            ttk.Label(card, text=caption, style="Indicator.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="Comprobando…", style="IndicatorValue.TLabel")
            value.pack(anchor="w", pady=(4, 0))
            self.indicators[key] = value

        self.tabs = ttk.Notebook(outer)
        self.tabs.grid(row=2, column=0, sticky="nsew")
        self.server_tab = ttk.Frame(self.tabs, padding=16)
        self.config_tab = ttk.Frame(self.tabs, padding=16)
        self.users_tab = ttk.Frame(self.tabs, padding=16)
        self.maintenance_tab = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(self.server_tab, text="Servidor y logs")
        self.tabs.add(self.config_tab, text="Configuración")
        self.tabs.add(self.users_tab, text="Administradores locales")
        self.tabs.add(self.maintenance_tab, text="Mantenimiento")
        self._build_server_tab()
        self._build_config_tab()
        self._build_users_tab()
        self._build_maintenance_tab()

        footer = ttk.Frame(outer)
        footer.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.footer_status = ttk.Label(footer, text="El panel no muestra claves ni contraseñas.")
        self.footer_status.pack(side="left")
        ttk.Button(footer, text="Actualizar indicadores", style="Soft.TButton",
                   command=self.refresh_health).pack(side="right")

    def _build_server_tab(self):
        self.server_tab.columnconfigure(0, weight=1)
        self.server_tab.rowconfigure(2, weight=1)

        controls = ttk.Frame(self.server_tab, style="Card.TFrame", padding=14)
        controls.grid(row=0, column=0, sticky="ew")
        for column in range(5):
            controls.columnconfigure(column, weight=1)
        self.start_button = ttk.Button(controls, text="Iniciar Servidor", style="Primary.TButton",
                                       command=self.start_server)
        self.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 7))
        self.stop_button = ttk.Button(controls, text="Detener", style="Danger.TButton",
                                      command=self.stop_server, state="disabled")
        self.stop_button.grid(row=0, column=1, sticky="ew", padx=7)
        self.restart_button = ttk.Button(controls, text="Reiniciar", style="Soft.TButton",
                                         command=self.restart_server)
        self.restart_button.grid(row=0, column=2, sticky="ew", padx=7)
        self.browser_button = ttk.Button(controls, text="Abrir en el Navegador", style="Soft.TButton",
                                         command=self.open_browser)
        self.browser_button.grid(row=0, column=3, sticky="ew", padx=7)
        self.prepare_button = ttk.Button(controls, text="Preparar dependencias", style="Soft.TButton",
                                         command=self.prepare_environment)
        self.prepare_button.grid(row=0, column=4, sticky="ew", padx=(7, 0))
        self.url_label = ttk.Label(self.server_tab, text="", style="Subtitle.TLabel")
        self.url_label.grid(row=1, column=0, sticky="w", pady=(10, 8))

        log_card = ttk.Frame(self.server_tab, style="Card.TFrame", padding=12)
        log_card.grid(row=2, column=0, sticky="nsew")
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(1, weight=1)
        log_toolbar = ttk.Frame(log_card, style="Card.TFrame")
        log_toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(log_toolbar, text="Consola del servidor", style="Card.TLabel",
                  font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Checkbutton(log_toolbar, text="Solo errores", variable=self.error_filter,
                        command=self._render_logs).pack(side="right", padx=(8, 0))
        ttk.Button(log_toolbar, text="Copiar logs", style="Soft.TButton",
                   command=self.copy_logs).pack(side="right", padx=4)
        ttk.Button(log_toolbar, text="Limpiar logs", style="Soft.TButton",
                   command=self.clear_logs).pack(side="right", padx=4)

        self.log_text = tk.Text(log_card, height=18, bg=COLORS["log"], fg="#DCE5EA",
                                insertbackground="#FFFFFF", selectbackground=COLORS["blue"],
                                font=("Consolas", 9), relief="flat", wrap="none",
                                state="disabled", padx=10, pady=9)
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.tag_configure("error", foreground="#FF9D82")
        self.log_text.tag_configure("warning", foreground="#F5D17A")
        yscroll = ttk.Scrollbar(log_card, orient="vertical", command=self.log_text.yview)
        yscroll.grid(row=1, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=yscroll.set)

    def _build_config_tab(self):
        self.config_tab.columnconfigure(0, weight=1)
        self.config_tab.rowconfigure(1, weight=1)

        mode_card = ttk.Frame(self.config_tab, style="Card.TFrame", padding=16)
        mode_card.grid(row=0, column=0, sticky="ew")
        mode_card.columnconfigure(0, weight=1)
        ttk.Label(mode_card, text="Acceso por Red (LAN)", style="Card.TLabel",
                  font=("Segoe UI", 13, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(
            mode_card,
            text="Elige en qué interfaces escucha el servidor. El cambio se guarda en launcher_config.json, "
                 "sin modificar .env.",
            style="Card.TLabel",
            wraplength=800,
        ).grid(row=1, column=0, sticky="w", pady=(5, 10))
        choices = ttk.Frame(mode_card, style="Card.TFrame")
        choices.grid(row=2, column=0, sticky="w")
        ttk.Radiobutton(
            choices,
            text="Solo este equipo (127.0.0.1)",
            variable=self.network_mode_var,
            value="local",
            command=self.save_launcher_settings,
        ).pack(side="left", padx=(0, 24))
        ttk.Radiobutton(
            choices,
            text="Activar acceso por red LAN (0.0.0.0)",
            variable=self.network_mode_var,
            value="lan",
            command=self.save_launcher_settings,
        ).pack(side="left")
        self.config_status = ttk.Label(mode_card, text="", style="Subtitle.TLabel", wraplength=800)
        self.config_status.grid(row=3, column=0, sticky="w", pady=(8, 0))

        links_card = ttk.Frame(self.config_tab, style="Card.TFrame", padding=16)
        links_card.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        links_card.columnconfigure(1, weight=1)
        ttk.Label(links_card, text="Enlaces de acceso", style="Card.TLabel",
                  font=("Segoe UI", 12, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 12))

        ttk.Label(links_card, text="Acceso local", style="Card.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.local_url_label = ttk.Label(links_card, text="Servidor detenido", style="Card.TLabel")
        self.local_url_label.grid(row=1, column=1, sticky="ew")
        self.copy_local_button = ttk.Button(
            links_card, text="Copiar enlace", style="Soft.TButton",
            command=lambda: self.copy_access_url("local"),
        )
        self.copy_local_button.grid(row=1, column=2, padx=5)
        self.open_local_button = ttk.Button(
            links_card, text="Abrir en navegador", style="Soft.TButton",
            command=lambda: self.open_access_url("local"),
        )
        self.open_local_button.grid(row=1, column=3, padx=(5, 0))

        ttk.Label(links_card, text="Acceso por red (LAN)", style="Card.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 12), pady=(10, 0),
        )
        self.lan_url_label = ttk.Label(links_card, text="Desactivado", style="Card.TLabel")
        self.lan_url_label.grid(row=2, column=1, sticky="ew", pady=(10, 0))
        self.copy_lan_button = ttk.Button(
            links_card, text="Copiar enlace", style="Soft.TButton",
            command=lambda: self.copy_access_url("lan"),
        )
        self.copy_lan_button.grid(row=2, column=2, padx=5, pady=(10, 0))
        self.open_lan_button = ttk.Button(
            links_card, text="Abrir en navegador", style="Soft.TButton",
            command=lambda: self.open_access_url("lan"),
        )
        self.open_lan_button.grid(row=2, column=3, padx=(5, 0), pady=(10, 0))

        self.network_profile_label = ttk.Label(
            links_card, text="Perfil de red: comprobando…", style="Subtitle.TLabel",
        )
        self.network_profile_label.grid(row=3, column=0, columnspan=4, sticky="w", pady=(14, 0))
        self.firewall_button = ttk.Button(
            links_card, text="Permitir puerto en Firewall", style="Soft.TButton",
            command=self.show_firewall_command,
        )
        self.firewall_button.grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Label(
            links_card,
            text="El comando se muestra para ejecutarlo manualmente en PowerShell como administrador; "
                 "el panel no cambia el Firewall sin confirmación elevada.",
            style="Subtitle.TLabel",
            wraplength=790,
        ).grid(row=4, column=1, columnspan=3, sticky="w", padx=(12, 0), pady=(10, 0))

        server_card = ttk.Frame(self.config_tab, style="Card.TFrame", padding=16)
        server_card.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        server_card.columnconfigure(1, weight=1)
        ttk.Label(server_card, text="Servidor WSGI", style="Card.TLabel",
                  font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 14))
        self.waitress_checkbox = ttk.Checkbutton(
            server_card,
            text="Usar Waitress (waitress-serve)",
            variable=self.waitress_var,
            command=self.save_launcher_settings,
        )
        self.waitress_checkbox.grid(row=0, column=1, sticky="w")
        self.waitress_status = ttk.Label(server_card, text="", style="Subtitle.TLabel")
        self.waitress_status.grid(row=1, column=0, columnspan=2, sticky="w", pady=(7, 0))
        self._refresh_waitress_status()

        api_card = ttk.Frame(self.config_tab, style="Card.TFrame", padding=16)
        api_card.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        api_card.columnconfigure(0, weight=1)
        ttk.Label(api_card, text="Configuración de API Gemini", style="Card.TLabel",
                  font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        self.api_key_status_label = ttk.Label(api_card, text="", style="Subtitle.TLabel")
        self.api_key_status_label.grid(row=1, column=0, sticky="w", pady=(5, 0))
        ttk.Button(api_card, text="Actualizar / rotar API Key", style="Soft.TButton",
                   command=self.configure_api_key).grid(row=0, column=1, rowspan=2, padx=(12, 0))
        self._refresh_api_key_status()
        if self.config_error:
            self.config_status.configure(
                text=f"{self.config_error} Elige una opción para guardar una configuración nueva.",
                foreground=COLORS["terracotta"],
            )
        self._render_access_links()

    def _build_users_tab(self):
        self.users_tab.columnconfigure(0, weight=1)
        self.users_tab.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(self.users_tab)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(toolbar, text="Cuentas internas guardadas en la misma base SQLite",
                  font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Button(toolbar, text="Actualizar lista", style="Soft.TButton",
                   command=self.refresh_users).pack(side="right")

        columns = ("name", "email", "role", "state")
        self.user_tree = ttk.Treeview(self.users_tab, columns=columns, show="headings", selectmode="browse")
        for column, title, width in (
            ("name", "Nombre", 250),
            ("email", "Correo", 300),
            ("role", "Rol", 190),
            ("state", "Estado", 180),
        ):
            self.user_tree.heading(column, text=title)
            self.user_tree.column(column, width=width, minwidth=120, anchor="w")
        self.user_tree.grid(row=1, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(self.users_tab, orient="vertical", command=self.user_tree.yview)
        yscroll.grid(row=1, column=1, sticky="ns")
        self.user_tree.configure(yscrollcommand=yscroll.set)

        actions = ttk.Frame(self.users_tab)
        actions.grid(row=2, column=0, sticky="ew", pady=(12, 6))
        ttk.Button(actions, text="Restablecer contraseña", style="Primary.TButton",
                   command=self.reset_password).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Desbloquear cuenta", style="Soft.TButton",
                   command=self.unlock_account).pack(side="left", padx=8)
        ttk.Button(actions, text="Crear administrador de emergencia", style="Danger.TButton",
                   command=self.create_emergency_admin).pack(side="right")
        ttk.Label(self.users_tab, text="Desbloquear no reactiva cuentas desactivadas. Las contraseñas no se muestran.",
                  style="Subtitle.TLabel").grid(row=3, column=0, sticky="w", pady=(3, 0))

    def _build_maintenance_tab(self):
        self.maintenance_tab.columnconfigure(0, weight=1)
        self.maintenance_tab.columnconfigure(1, weight=1)
        buttons = (
            ("Crear respaldo SQLite seguro", self.create_backup, "Primary.TButton"),
            ("Verificar integridad SQLite", self.check_integrity, "Soft.TButton"),
            ("Limpiar caché RAG", self.clear_rag_cache, "Danger.TButton"),
            ("Abrir archivo .env", self.open_env, "Soft.TButton"),
            ("Abrir carpeta de reportes", lambda: self.open_folder("reports"), "Soft.TButton"),
            ("Abrir carpeta de backups", lambda: self.open_folder("backups"), "Soft.TButton"),
            ("Abrir carpeta de logs", lambda: self.open_folder("logs"), "Soft.TButton"),
        )
        for index, (label, action, style) in enumerate(buttons):
            row, column = divmod(index, 2)
            card = ttk.Frame(self.maintenance_tab, style="Card.TFrame", padding=15)
            card.grid(row=row, column=column, sticky="ew", padx=(0 if column == 0 else 8, 8 if column == 0 else 0),
                      pady=6)
            card.columnconfigure(0, weight=1)
            ttk.Button(card, text=label, style=style, command=action).grid(row=0, column=0, sticky="ew")
        note = ttk.Label(
            self.maintenance_tab,
            text="El respaldo usa la API de backup de SQLite para incluir transacciones WAL consistentes. "
                 "La limpieza solo elimina filas de cache_consultas; no toca cuotas ni corpus_version.",
            wraplength=760,
            style="Subtitle.TLabel",
        )
        note.grid(row=4, column=0, columnspan=2, sticky="w", pady=(15, 0))

    def _load_crest(self):
        image_path = ROOT / "static" / "img" / "escudo-chincha.png"
        if not image_path.is_file():
            self.crest_label.configure(text="MPCH", fg=COLORS["blue"], font=("Segoe UI", 13, "bold"))
            return
        try:
            image = tk.PhotoImage(file=str(image_path))
            factor = max(1, (max(image.width(), image.height()) + 59) // 60)
            self.crest = image.subsample(factor, factor)
            self.crest_label.configure(image=self.crest)
        except tk.TclError as error:
            self.crest_label.configure(text="MPCH", fg=COLORS["blue"], font=("Segoe UI", 13, "bold"))
            self._append_log(f"No se pudo cargar el escudo local: {error}")

    def _set_server_state(self, state):
        self.server_state = state
        colors = {
            "Detenido": ("#E7E9EA", COLORS["muted"]),
            "Iniciando": ("#FFF0D6", "#855B0A"),
            "En línea": (COLORS["green"], "#FFFFFF"),
            "Deteniendo": ("#FBE9E3", COLORS["terracotta"]),
        }
        background, foreground = colors.get(state, ("#E7E9EA", COLORS["muted"]))
        self.badge.configure(text=state, bg=background, fg=foreground)
        running = state in ("Iniciando", "En línea", "Deteniendo")
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running and state != "Deteniendo" else "disabled")
        self.restart_button.configure(state="normal" if state != "Deteniendo" else "disabled")
        self._render_access_links()

    def save_launcher_settings(self):
        previous = dict(self.launcher_config)
        updated = {
            "network_mode": self.network_mode_var.get(),
            "use_waitress": bool(self.waitress_var.get()),
        }
        try:
            save_launcher_config(updated, ROOT / "launcher_config.json")
        except OSError as error:
            self.network_mode_var.set(previous["network_mode"])
            self.waitress_var.set(previous["use_waitress"])
            messagebox.showerror("Configuración", f"No se pudo guardar el ajuste local:\n{error}",
                                 parent=self.root)
            return

        changed = updated != previous
        self.launcher_config = updated
        self.config_error = None
        running = self.server is not None and self.server.poll() is None
        if running and changed:
            self.config_status.configure(
                text="Configuración guardada. El servidor actual conserva el ajuste anterior hasta reiniciarlo.",
                foreground=COLORS["terracotta"],
            )
        else:
            self.config_status.configure(
                text="Configuración local guardada. No se modificó .env.",
                foreground=COLORS["green"],
            )
        self._refresh_waitress_status()
        self._render_access_links()
        if running and changed and messagebox.askyesno(
            "Reiniciar servidor",
            "¿Reiniciar ahora para aplicar el modo de red y el servidor WSGI seleccionados?",
            parent=self.root,
        ):
            self.restart_server()

    def _refresh_waitress_status(self):
        available = waitress_executable().is_file()
        self.waitress_checkbox.configure(state="normal" if available else "disabled")
        if available:
            text = "Waitress está instalado en venv. Se usará si la opción está marcada."
            color = COLORS["green"]
        else:
            text = "Waitress no está instalado en venv; se mantendrá el servidor Flask."
            color = COLORS["muted"]
        self.waitress_status.configure(text=text, foreground=color)

    def _render_access_links(self):
        if not hasattr(self, "local_url_label"):
            return
        online = (
            self.server is not None
            and self.server.poll() is None
            and self.server_state == "En línea"
            and self.runtime_port is not None
        )
        if online:
            local_url = f"http://127.0.0.1:{self.runtime_port}"
            self.local_url_label.configure(text=local_url)
            self.copy_local_button.configure(state="normal")
            self.open_local_button.configure(state="normal")
        else:
            self.local_url_label.configure(text="Servidor detenido o iniciando")
            self.copy_local_button.configure(state="disabled")
            self.open_local_button.configure(state="disabled")

        lan_active = online and self.runtime_host == "0.0.0.0"
        if not lan_active:
            self.lan_url_label.configure(text="Desactivado en el modo actual")
            self.copy_lan_button.configure(state="disabled")
            self.open_lan_button.configure(state="disabled")
        elif not self.lan_ip:
            self.lan_url_label.configure(text="No se detectó una dirección IPv4 LAN")
            self.copy_lan_button.configure(state="disabled")
            self.open_lan_button.configure(state="disabled")
        else:
            lan_url = f"http://{self.lan_ip}:{self.runtime_port}"
            self.lan_url_label.configure(text=lan_url)
            self.copy_lan_button.configure(state="normal")
            self.open_lan_button.configure(state="normal")

    def _access_url(self, kind):
        if self.server_state != "En línea" or self.runtime_port is None:
            return ""
        if kind == "local":
            return f"http://127.0.0.1:{self.runtime_port}"
        if kind == "lan" and self.runtime_host == "0.0.0.0" and self.lan_ip:
            return f"http://{self.lan_ip}:{self.runtime_port}"
        return ""

    def copy_access_url(self, kind):
        url = self._access_url(kind)
        if not url:
            messagebox.showinfo("Enlace no disponible", "Inicia el servidor y activa el modo LAN si corresponde.",
                                parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        self.footer_status.configure(text=f"Enlace copiado: {url}")

    def open_access_url(self, kind):
        url = self._access_url(kind)
        if not url:
            messagebox.showinfo("Enlace no disponible", "Inicia el servidor y activa el modo LAN si corresponde.",
                                parent=self.root)
            return
        webbrowser.open(url)

    def show_firewall_command(self):
        try:
            port = int(app_settings()["port"])
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Puerto", "PORT debe ser un número entre 1 y 65535.", parent=self.root)
            return
        command = firewall_rule_command(port)
        if self.network_profile == "Public":
            warning = (
                "AVISO: Windows detecta el perfil Public. La regla se limita al perfil Private; "
                "no habilites el acceso desde redes públicas.\n\n"
            )
        else:
            warning = ""
        if self.network_mode_var.get() != "lan":
            warning += "El modo actual es solo local. Activa LAN y reinicia el servidor para aceptar conexiones de la red.\n\n"
        self.root.clipboard_clear()
        self.root.clipboard_append(command)
        messagebox.showinfo(
            "Regla de Firewall de Windows",
            f"{warning}Comando copiado al portapapeles. Revísalo y ejecútalo manualmente en PowerShell como administrador:\n\n"
            f"{command}",
            parent=self.root,
        )

    def _set_indicator(self, key, value, color=None):
        label = self.indicators[key]
        label.configure(text=value, foreground=color or COLORS["ink"])

    def _append_log(self, message):
        clean = ANSI_PATTERN.sub("", str(message)).rstrip()
        current_settings = app_settings()
        secrets_to_mask = {
            os.environ.get("GEMINI_API_KEY", ""),
            os.environ.get("SECRET_KEY", ""),
            os.environ.get("IP_HASH_SALT", ""),
            current_settings["env_values"].get("GEMINI_API_KEY", ""),
            current_settings["env_values"].get("SECRET_KEY", ""),
            current_settings["env_values"].get("IP_HASH_SALT", ""),
        }
        for secret in secrets_to_mask:
            if secret:
                clean = clean.replace(secret, "[REDACTADO]")
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {clean}"
        self.log_lines.append(line)
        try:
            with self.log_path.open("a", encoding="utf-8") as log_file:
                log_file.write(line + "\n")
        except OSError as error:
            self.footer_status.configure(text=f"No se pudo guardar el log: {error}")
        self._render_logs()

    def _render_logs(self):
        if not hasattr(self, "log_text"):
            return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        for line in self.log_lines:
            is_error = re.search(r"\b(error|exception|traceback|critical|fallo|failed)\b", line, re.I)
            is_warning = re.search(r"\b(warning|advertencia)\b", line, re.I)
            if self.error_filter.get() and not is_error:
                continue
            tag = "error" if is_error else ("warning" if is_warning else None)
            self.log_text.insert("end", line + "\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def copy_logs(self):
        if not self.log_lines:
            messagebox.showinfo("Logs", "No hay logs para copiar.", parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(self.log_lines))
        self.footer_status.configure(text="Logs copiados al portapapeles.")

    def clear_logs(self):
        self.log_lines.clear()
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        try:
            self.log_path.write_text("", encoding="utf-8")
            self.footer_status.configure(text="Logs del panel limpiados.")
        except OSError as error:
            messagebox.showerror("Logs", f"No se pudo limpiar el archivo de logs:\n{error}", parent=self.root)

    def refresh_health(self):
        self._submit_task("health", health_snapshot)

    def _health_loop(self):
        while not self.stop_event.is_set():
            try:
                self.events.put(("health", health_snapshot()))
            except Exception as error:
                self.events.put(("health_error", str(error)))
            self.stop_event.wait(5)

    def _apply_health(self, snapshot):
        self.settings = app_settings()
        self.lan_ip = snapshot["lan_ip"]
        self.network_profile = snapshot["network_profile"]
        if self.network_profile == "Public":
            profile_text = (
                "Perfil activo: Public. El acceso LAN puede exponer el servicio en redes públicas; "
                "se recomienda cambiar a Private."
            )
            profile_color = COLORS["terracotta"]
        else:
            profile_text = f"Perfil de red de Windows: {self.network_profile}."
            profile_color = COLORS["green"] if self.network_profile in ("Private", "DomainAuthenticated") else COLORS["muted"]
        self.network_profile_label.configure(text=profile_text, foreground=profile_color)

        active = self.server is not None and self.server.poll() is None
        port = self.runtime_port if active else snapshot["port"]
        self.firewall_button.configure(
            text=f"Permitir puerto {port} en Firewall" if port else "Permitir puerto en Firewall",
        )
        if port:
            state = "Escuchando" if port_is_open(port) else "Sin respuesta"
            color = COLORS["green"] if state == "Escuchando" else COLORS["muted"]
            self._set_indicator("port", f"{port} · {state}", color)
            self.url_label.configure(text=f"Acceso local: http://127.0.0.1:{port}")
        else:
            self._set_indicator("port", "Puerto inválido", COLORS["terracotta"])
            self.url_label.configure(text="Corrige PORT en .env y actualiza los indicadores.")

        if snapshot["db_status"] == "Operativa":
            db_text = f"Operativa · {snapshot['journal_mode']}"
            db_color = COLORS["green"] if snapshot["journal_mode"] == "WAL" else COLORS["terracotta"]
        else:
            db_text = snapshot["db_status"]
            db_color = COLORS["terracotta"]
        self._set_indicator("database", db_text, db_color)
        self._set_indicator("corpus", snapshot["corpus_version"], COLORS["ink"])

        env_state = "OK" if snapshot["env_exists"] and snapshot["env_configured"] else "Revisar .env"
        api_state = "Gemini configurada" if snapshot["gemini_configured"] else "Falta API Key"
        env_color = COLORS["green"] if env_state == "OK" and snapshot["gemini_configured"] else COLORS["terracotta"]
        self._set_indicator("environment", f"{env_state} · {api_state}", env_color)
        self._refresh_api_key_status()
        if snapshot["db_status"] == "Operativa":
            self.footer_status.configure(text=f"SQLite: {snapshot['db_path']}")
        self._refresh_waitress_status()
        self._render_access_links()

    def _refresh_api_key_status(self):
        if not hasattr(self, "api_key_status_label"):
            return
        settings = app_settings()
        if not settings["env_exists"]:
            text = "Configuración inicial pendiente: no existe .env."
            color = COLORS["terracotta"]
        elif not settings["gemini_configured"]:
            text = "Falta GEMINI_API_KEY. El servidor no se iniciará hasta configurarla."
            color = COLORS["terracotta"]
        else:
            text = "GEMINI_API_KEY configurada. El valor no se muestra en el panel."
            color = COLORS["green"]
        self.api_key_status_label.configure(text=text, foreground=color)

    def _prompt_for_api_key_if_needed(self):
        settings = app_settings()
        if not settings["env_exists"] or not settings["gemini_configured"]:
            self.configure_api_key(initial=True)

    def configure_api_key(self, initial=False):
        title = "Configuración inicial de API" if initial else "Actualizar API Key"
        prompt = (
            "Ingresa la API Key de Gemini. Se guardará de forma local en .env y nunca se escribirá en los logs."
        )
        dialog = ApiKeyDialog(self.root, title, prompt)
        api_key = getattr(dialog, "result", None)
        if not api_key:
            return False
        try:
            save_gemini_api_key(api_key, ROOT)
        except (OSError, ValueError) as error:
            messagebox.showerror(
                "Configuración de API",
                f"No se pudo guardar GEMINI_API_KEY:\n{error}",
                parent=self.root,
            )
            return False

        os.environ["GEMINI_API_KEY"] = api_key
        self.settings = app_settings()
        self._refresh_api_key_status()
        self._append_log("GEMINI_API_KEY guardada o rotada; valor omitido.")
        running = self.server is not None and self.server.poll() is None
        if running:
            if messagebox.askyesno(
                "Reiniciar servidor",
                "La nueva API Key se aplicará al reiniciar. ¿Reiniciar el servidor ahora?",
                parent=self.root,
            ):
                self.restart_server()
            else:
                self.footer_status.configure(text="API Key guardada; reinicia el servidor para aplicarla.")
        else:
            self.footer_status.configure(text="API Key guardada. El servidor ya puede iniciarse.")
        return True

    def _refresh_server_state(self):
        process = self.server
        if process is not None:
            return_code = process.poll()
            if return_code is not None:
                if self.server_state != "Detenido":
                    self._append_log(f"El proceso del servidor terminó (código {return_code}).")
                self.server = None
                self.runtime_port = None
                self.runtime_host = None
                self._set_server_state("Detenido")
            elif self.runtime_port and port_is_open(self.runtime_port):
                if self.server_state != "En línea":
                    self._set_server_state("En línea")
                    self._append_log(
                        f"{self.runtime_server_type} disponible en http://127.0.0.1:{self.runtime_port}"
                    )
            elif self.server_state != "Deteniendo":
                self._set_server_state("Iniciando")
        else:
            self._set_server_state("Detenido")
        self.root.after(500, self._refresh_server_state)

    def start_server(self):
        if self.server is not None and self.server.poll() is None:
            return
        settings = app_settings()
        try:
            port = int(settings["port"])
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Puerto", "PORT debe ser un número entre 1 y 65535.", parent=self.root)
            return
        if not settings["env_exists"] or not settings["gemini_configured"]:
            self.configure_api_key(initial=True)
            settings = app_settings()
            if not settings["env_exists"] or not settings["gemini_configured"]:
                return

        executable = python_executable()
        if not Path(executable).is_file():
            messagebox.showerror(
                "Python",
                "No se encontró Python. Prepara el entorno desde este panel o instala Python para Windows.",
                parent=self.root,
            )
            return
        if port_is_open(port):
            messagebox.showerror(
                "Puerto ocupado",
                f"El puerto {port} ya está ocupado. Cambia PORT en .env o detén el proceso que lo usa.",
                parent=self.root,
            )
            return

        host = "0.0.0.0" if self.network_mode_var.get() == "lan" else "127.0.0.1"
        child_env = os.environ.copy()
        child_env["HOST"] = host
        child_env["PORT"] = str(port)
        child_env["DEBUG"] = settings["debug"] or "False"
        db_override = os.environ.get("JURISBOT_DB") or settings["env_values"].get("JURISBOT_DB")
        if db_override:
            child_env["JURISBOT_DB"] = db_override
        child_env["PYTHONUNBUFFERED"] = "1"
        child_env["PYTHONIOENCODING"] = "utf-8"
        waitress_path = waitress_executable()
        use_waitress = self.waitress_var.get() and waitress_path.is_file()
        if use_waitress:
            command = [
                str(waitress_path),
                f"--host={host}",
                f"--port={port}",
                "--threads=8",
                "app:app",
            ]
            server_type = "Waitress"
        else:
            server_code = (
                "import os; from dotenv import load_dotenv; load_dotenv(); import app; "
                "app.app.run(host=os.environ.get('HOST', '0.0.0.0'), "
                "port=int(os.environ.get('PORT', '5001')), "
                "debug=os.environ.get('DEBUG', 'False').strip().lower() == 'true', "
                "use_reloader=False, threaded=True)"
            )
            command = [executable, "-u", "-c", server_code]
            server_type = "Flask"
            if self.waitress_var.get():
                self._append_log("Waitress ya no está disponible en venv; se iniciará Flask.")
        try:
            self.server = subprocess.Popen(
                command,
                cwd=str(ROOT),
                env=child_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **no_console_options(),
            )
        except OSError as error:
            self.server = None
            messagebox.showerror("Iniciar servidor", str(error), parent=self.root)
            self._append_log(f"No se pudo iniciar Flask: {error}")
            return

        self.runtime_port = port
        self.runtime_host = host
        self.runtime_server_type = server_type
        self._set_server_state("Iniciando")
        self._append_log(f"Iniciando {server_type} en {host}:{port}.")
        threading.Thread(target=self._read_server_output, args=(self.server,), daemon=True).start()

    def _read_server_output(self, process):
        if process.stdout is not None:
            for line in process.stdout:
                self.events.put(("server_log", line.rstrip("\r\n")))
            process.stdout.close()
        self.events.put(("server_exit", process.pid, process.wait()))

    def stop_server(self, restart=False):
        process = self.server
        if process is None or process.poll() is not None:
            self.runtime_port = None
            self.runtime_host = None
            if restart:
                self.start_server()
            else:
                self._set_server_state("Detenido")
            return
        self.restart_after_stop = restart
        self._set_server_state("Deteniendo")
        self._append_log("Deteniendo el servidor…")

        def terminate():
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            return process.returncode

        self._submit_task("restart_stop" if restart else "stop", terminate)

    def restart_server(self):
        if self.server is None or self.server.poll() is not None:
            self.start_server()
            return
        self.stop_server(restart=True)

    def open_browser(self):
        process_running = self.server is not None and self.server.poll() is None
        if not process_running or not self.runtime_port or not port_is_open(self.runtime_port):
            messagebox.showinfo("Servidor detenido", "Inicia el servidor y espera a que el estado diga En línea.",
                                parent=self.root)
            return
        webbrowser.open(f"http://127.0.0.1:{self.runtime_port}")

    def prepare_environment(self):
        if "prepare" in self.pending_tasks:
            return
        self.prepare_button.configure(state="disabled")
        self._append_log("Preparando el entorno Python y las dependencias del proyecto.")
        self._submit_task("prepare", self._prepare_environment)

    def _prepare_environment(self):
        venv_python = ROOT / "venv" / "Scripts" / "python.exe"
        bootstrap = str(venv_python) if venv_python.is_file() else python_executable()
        if not Path(bootstrap).is_file():
            raise FileNotFoundError("No se encontró Python para crear el entorno virtual.")
        if not venv_python.is_file():
            self.events.put(("server_log", "Creando el entorno virtual venv…"))
            self._run_command([bootstrap, "-m", "venv", str(ROOT / "venv")])
        self.events.put(("server_log", "Instalando/verificando requirements.txt…"))
        self._run_command([
            str(venv_python), "-m", "pip", "install", "--disable-pip-version-check",
            "-r", str(ROOT / "requirements.txt"),
        ])
        return "Entorno verificado. Ya puedes iniciar el servidor."

    def _run_command(self, command):
        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **no_console_options(),
        )
        if process.stdout is not None:
            for line in process.stdout:
                self.events.put(("server_log", line.rstrip("\r\n")))
            process.stdout.close()
        result = process.wait()
        if result != 0:
            raise RuntimeError(f"El comando terminó con código {result}: {Path(command[0]).name}")

    def _submit_task(self, name, function):
        if name in self.pending_tasks:
            return
        self.pending_tasks.add(name)

        def work():
            try:
                result = function()
                self.events.put(("task_done", name, result))
            except Exception as error:
                self.events.put(("task_error", name, str(error), traceback.format_exc()))

        threading.Thread(target=work, daemon=True).start()

    def _task_succeeded(self, name, result):
        if name == "health":
            self._apply_health(result)
        elif name == "users":
            self._show_users(result)
        elif name == "integrity":
            self._append_log("PRAGMA integrity_check: ok")
            messagebox.showinfo("Integridad SQLite", "La base de datos pasó PRAGMA integrity_check.", parent=self.root)
        elif name == "backup":
            self._append_log(f"Respaldo verificado: {result}")
            messagebox.showinfo("Respaldo creado", f"Respaldo SQLite creado y verificado:\n{result}", parent=self.root)
        elif name == "clear_cache":
            self._append_log(f"Caché RAG limpiada: {result} filas eliminadas.")
            messagebox.showinfo("Caché RAG", f"Se eliminaron {result} entradas de cache_consultas.", parent=self.root)
        elif name == "reset_password":
            self._append_log("Contraseña local restablecida; no se registró su valor.")
            messagebox.showinfo("Contraseña", "Contraseña actualizada. Comunícala por un canal seguro.", parent=self.root)
            self.refresh_users()
        elif name == "unlock":
            self._append_log("Intentos fallidos y bloqueo temporal reiniciados.")
            messagebox.showinfo("Cuenta", "Se eliminó el bloqueo por intentos. Una cuenta desactivada sigue desactivada.",
                                parent=self.root)
            self.refresh_users()
        elif name == "create_admin":
            self._append_log(f"Administrador de emergencia creado: {result}")
            messagebox.showinfo("Administrador", f"Cuenta creada:\n{result}", parent=self.root)
            self.refresh_users()
        elif name in ("stop", "restart_stop"):
            self.server = None
            self.runtime_port = None
            self.runtime_host = None
            self.restart_after_stop = False
            self._set_server_state("Detenido")
            if name == "restart_stop":
                self.start_server()
        elif name == "prepare":
            self.prepare_button.configure(state="normal")
            self._append_log(result)
            messagebox.showinfo("Dependencias", result, parent=self.root)

    def _task_failed(self, name, error):
        if name in ("stop", "restart_stop"):
            self.restart_after_stop = False
            self._set_server_state("Detenido")
        if name == "prepare":
            self.prepare_button.configure(state="normal")
        messagebox.showerror("Operación no completada", error, parent=self.root)

    def refresh_users(self):
        self._submit_task("users", self._fetch_users)

    def _fetch_users(self):
        path = database_path()
        conn = _open_existing_database(path)
        try:
            rows = conn.execute(
                "SELECT id,nombre,email,rol,activo,intentos_fallidos,bloqueado_hasta "
                "FROM usuarios WHERE rol IN ('admin_normativo','analista_municipal') "
                "ORDER BY CASE rol WHEN 'admin_normativo' THEN 0 ELSE 1 END,nombre COLLATE NOCASE"
            ).fetchall()
            return [tuple(row) for row in rows]
        finally:
            conn.close()

    def _show_users(self, rows):
        for item in self.user_tree.get_children():
            self.user_tree.delete(item)
        for user_id, name, email, role, active, attempts, locked_until in rows:
            if not active:
                state = "Desactivada"
            elif locked_until:
                state = f"Bloqueada hasta {locked_until}"
            elif attempts:
                state = f"Intentos fallidos: {attempts}"
            else:
                state = "Activa"
            role_label = "Administrador" if role == "admin_normativo" else "Analista"
            self.user_tree.insert("", "end", iid=str(user_id), values=(name, email, role_label, state))
        self.footer_status.configure(text=f"Cuentas internas cargadas: {len(rows)}.")

    def _selected_user(self):
        selection = self.user_tree.selection()
        if not selection:
            messagebox.showinfo("Selecciona una cuenta", "Selecciona un administrador o analista de la lista.",
                                parent=self.root)
            return None
        item = self.user_tree.item(selection[0])
        return int(selection[0]), item["values"][0], item["values"][1], item["values"][2]

    def reset_password(self):
        selected = self._selected_user()
        if not selected:
            return
        user_id, name, email, role_label = selected
        if not messagebox.askyesno("Restablecer contraseña",
                                   f"¿Asignar una contraseña nueva a {name} ({email})?",
                                   parent=self.root):
            return
        dialog = PasswordDialog(self.root, "Restablecer contraseña",
                                "La contraseña tendrá al menos 12 caracteres y no se guardará en logs.")
        if not dialog.result:
            return
        self._submit_task("reset_password", lambda: self._reset_password(user_id, dialog.result))

    def _reset_password(self, user_id, password):
        password_hash = self._make_password_hash(password)
        conn = _open_existing_database(database_path())
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id,email,rol FROM usuarios WHERE id=? AND rol IN (?,?)",
                (user_id, *INTERNAL_ROLES),
            ).fetchone()
            if row is None:
                raise ValueError("La cuenta ya no existe o no es una cuenta interna.")
            conn.execute(
                "UPDATE usuarios SET password_hash=?,intentos_fallidos=0,bloqueado_hasta=NULL WHERE id=?",
                (password_hash, user_id),
            )
            self._write_security_event(conn, "launcher_password_reset", user_id, f"email={row['email']}")
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
        return True

    def unlock_account(self):
        selected = self._selected_user()
        if not selected:
            return
        user_id, name, email, _ = selected
        if not messagebox.askyesno("Desbloquear cuenta",
                                   f"¿Reiniciar los intentos fallidos y el bloqueo de {email}?",
                                   parent=self.root):
            return
        self._submit_task("unlock", lambda: self._unlock_account(user_id))

    def _unlock_account(self, user_id):
        conn = _open_existing_database(database_path())
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id,email FROM usuarios WHERE id=? AND rol IN (?,?)",
                (user_id, *INTERNAL_ROLES),
            ).fetchone()
            if row is None:
                raise ValueError("La cuenta ya no existe o no es una cuenta interna.")
            conn.execute("UPDATE usuarios SET intentos_fallidos=0,bloqueado_hasta=NULL WHERE id=?", (user_id,))
            self._write_security_event(conn, "launcher_account_unlocked", user_id, f"email={row['email']}")
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
        return True

    def create_emergency_admin(self):
        email = simpledialog.askstring("Administrador de emergencia", "Correo de la nueva cuenta:",
                                       parent=self.root)
        if email is None:
            return
        email = email.strip().lower()
        if not EMAIL_PATTERN.fullmatch(email):
            messagebox.showerror("Correo", "Escribe un correo válido.", parent=self.root)
            return
        name = simpledialog.askstring("Administrador de emergencia", "Nombre completo:",
                                      parent=self.root)
        if name is None:
            return
        name = name.strip()
        if not name or len(name) > 150:
            messagebox.showerror("Nombre", "El nombre es obligatorio y no debe superar 150 caracteres.",
                                 parent=self.root)
            return
        if not messagebox.askyesno(
            "Confirmar administrador",
            f"Se creará una cuenta con permisos administrativos completos para:\n{email}\n\n¿Continuar?",
            parent=self.root,
        ):
            return
        dialog = PasswordDialog(self.root, "Nueva contraseña de administrador",
                                "Usa una contraseña fuerte de al menos 12 caracteres.")
        if not dialog.result:
            return
        self._submit_task("create_admin",
                          lambda: self._create_admin(email, name, dialog.result))

    def _create_admin(self, email, name, password):
        password_hash = self._make_password_hash(password)
        now = datetime.now().isoformat(timespec="seconds")
        conn = _open_existing_database(database_path())
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "INSERT INTO usuarios(email,nombre,password_hash,rol,acepto_privacidad,"
                "acepto_privacidad_en,creado_en) VALUES(?,?,?,'admin_normativo',1,?,?)",
                (email, name, password_hash, now, now),
            )
            user_id = cursor.lastrowid
            self._write_security_event(conn, "launcher_admin_created", user_id, f"email={email}")
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
        return email

    def _make_password_hash(self, password):
        python = python_executable()
        script = (
            "import sys; from werkzeug.security import generate_password_hash; "
            "sys.stdout.write(generate_password_hash(sys.stdin.read()))"
        )
        result = subprocess.run(
            [python, "-c", script],
            input=password,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            cwd=str(ROOT),
            **no_console_options(),
        )
        if result.returncode != 0 or not result.stdout.strip():
            error = result.stderr.strip() or "Werkzeug no pudo generar el hash."
            raise RuntimeError(error)
        return result.stdout.strip()

    @staticmethod
    def _write_security_event(conn, event_type, user_id, detail):
        conn.execute(
            "INSERT INTO eventos_seguridad(fecha,tipo,usuario_id,ip_hash,detalle) VALUES(?,?,?,NULL,?)",
            (datetime.now().isoformat(timespec="seconds"), event_type, user_id, detail[:300]),
        )

    def create_backup(self):
        self._submit_task("backup", self._create_backup)

    def _create_backup(self):
        source_path = database_path()
        if not source_path.is_file():
            raise FileNotFoundError(f"No existe la base SQLite: {source_path}")
        backup_dir = ROOT / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        final_path = backup_dir / f"jurisbot_{stamp}.sqlite3"
        temp_path = backup_dir / f"jurisbot_{stamp}.sqlite3.tmp"
        source = sqlite3.connect(str(source_path), timeout=15)
        target = sqlite3.connect(str(temp_path), timeout=15)
        try:
            source.execute("PRAGMA busy_timeout=15000")
            source.backup(target, pages=128, sleep=0.05)
            result = target.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise sqlite3.DatabaseError(f"La comprobación del respaldo falló: {result}")
            target.close()
            source.close()
            os.replace(temp_path, final_path)
        except Exception:
            target.close()
            source.close()
            if temp_path.exists():
                temp_path.unlink()
            raise
        return str(final_path)

    def check_integrity(self):
        self._submit_task("integrity", self._check_integrity)

    def _check_integrity(self):
        conn = _open_existing_database(database_path(), timeout=20)
        try:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
            failures = [row[0] for row in rows if row[0] != "ok"]
            if failures:
                raise sqlite3.DatabaseError("\n".join(failures[:10]))
            return "ok"
        finally:
            conn.close()

    def clear_rag_cache(self):
        path = database_path()
        if not path.is_file():
            messagebox.showerror("Caché RAG", f"No existe la base de datos:\n{path}", parent=self.root)
            return
        conn = _open_existing_database(path)
        try:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cache_consultas'"
            ).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM cache_consultas").fetchone()[0] if exists else 0
        finally:
            conn.close()
        if not messagebox.askyesno(
            "Limpiar caché RAG",
            f"Se eliminarán {count} respuestas cacheadas. No se modificarán cuotas ni corpus_version. ¿Continuar?",
            parent=self.root,
        ):
            return
        self._submit_task("clear_cache", self._clear_rag_cache)

    def _clear_rag_cache(self):
        conn = _open_existing_database(database_path())
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cache_consultas'"
            ).fetchone()
            if not exists:
                conn.rollback()
                return 0
            cursor = conn.execute("DELETE FROM cache_consultas")
            count = cursor.rowcount
            conn.commit()
            return count
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def open_env(self):
        path = ROOT / ".env"
        try:
            subprocess.Popen(["notepad.exe", str(path)], cwd=str(ROOT), **no_console_options())
        except OSError as error:
            messagebox.showerror("Abrir .env", str(error), parent=self.root)

    def open_folder(self, name):
        folders = {"reports": ROOT / "reports", "backups": ROOT / "backups", "logs": ROOT / "logs"}
        path = folders[name]
        try:
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(str(path))
        except (OSError, AttributeError) as error:
            messagebox.showerror("Abrir carpeta", str(error), parent=self.root)

    def _drain_events(self):
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "server_log":
                self._append_log(event[1])
            elif kind == "health":
                self._apply_health(event[1])
            elif kind == "health_error":
                self._set_indicator("database", "Error de lectura", COLORS["terracotta"])
                self._append_log(f"Fallo al comprobar el estado local: {event[1]}")
            elif kind == "server_exit":
                _, pid, code = event
                if self.server is not None and self.server.pid == pid and self.server.poll() is not None:
                    self._append_log(f"El servidor finalizó con código {code}.")
                    self.server = None
                    self.runtime_port = None
                    self.runtime_host = None
                    self._set_server_state("Detenido")
            elif kind == "task_done":
                _, name, result = event
                self.pending_tasks.discard(name)
                self._task_succeeded(name, result)
            elif kind == "task_error":
                _, name, error, details = event
                self.pending_tasks.discard(name)
                self._append_log(f"{name}: {error}")
                self._append_log(details.strip())
                self._task_failed(name, error)
        self.root.after(120, self._drain_events)

    def close(self):
        process = self.server
        if process is not None and process.poll() is None:
            choice = messagebox.askyesnocancel(
                "Cerrar panel",
                "¿Detener el servidor antes de cerrar?\n\nSí: detenerlo y cerrar.\nNo: dejarlo en línea.",
                parent=self.root,
            )
            if choice is None:
                return
            if choice:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
        self.stop_event.set()
        self.root.destroy()


def main():
    root = tk.Tk()
    LauncherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
