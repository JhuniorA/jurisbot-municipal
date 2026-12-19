import os
import re
import secrets
import sys
import tempfile
from pathlib import Path


SECRET_DEFAULTS = {
    "SECRET_KEY": "cambia-esto-por-una-clave-larga-y-aleatoria",
    "IP_HASH_SALT": "cambia-esta-sal-aleatoria",
}
API_KEY_PLACEHOLDERS = {"", "pega-aqui-tu-api-key", "your-api-key"}
ASSIGNMENT_PATTERN = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def read_env_values(path):
    values = {}
    path = Path(path)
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


def gemini_key_is_configured(value):
    return bool(value and value.strip().lower() not in API_KEY_PLACEHOLDERS)


def _render_template(template_path, values):
    rendered = []
    seen = set()
    for raw_line in Path(template_path).read_text(encoding="utf-8-sig").splitlines():
        match = ASSIGNMENT_PATTERN.match(raw_line.strip())
        if not match:
            rendered.append(raw_line)
            continue
        name = match.group(1)
        prefix = "export " if raw_line.lstrip().startswith("export ") else ""
        rendered.append(f"{prefix}{name}={values.get(name, '')}")
        seen.add(name)
    for name, value in values.items():
        if name not in seen:
            rendered.append(f"{name}={value}")
    return "\n".join(rendered).rstrip() + "\n"


def _write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temporary_file:
            temporary_file.write(text)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_name, path)
    except OSError:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
        raise


def _resolved_values(root):
    root = Path(root)
    template = root / ".env.example"
    if not template.is_file():
        raise FileNotFoundError("No se encontró .env.example en la carpeta del proyecto.")
    values = read_env_values(template)
    values.update(read_env_values(root / ".env"))
    for name, placeholder in SECRET_DEFAULTS.items():
        value = values.get(name, "")
        if not value or value == placeholder:
            values[name] = secrets.token_hex(32)
    return template, values


def save_gemini_api_key(api_key, root=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    key = api_key.strip() if isinstance(api_key, str) else ""
    if not key:
        raise ValueError("GEMINI_API_KEY no puede estar vacía.")
    if any(character.isspace() or character in "\r\n\0" for character in key):
        raise ValueError("La API Key no puede contener espacios ni saltos de línea.")
    template, values = _resolved_values(root)
    values["GEMINI_API_KEY"] = key
    _write_atomic(root / ".env", _render_template(template, values))


def prepare_env(root=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    template, values = _resolved_values(root)
    _write_atomic(root / ".env", _render_template(template, values))
    return gemini_key_is_configured(values.get("GEMINI_API_KEY", ""))


def main():
    try:
        return 0 if prepare_env() else 10
    except (OSError, ValueError) as error:
        print(f"No se pudo preparar .env: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
