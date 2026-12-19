import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from setup_env import gemini_key_is_configured, read_env_values, save_gemini_api_key


class SetupEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.template = self.root / ".env.example"
        self.template.write_text(
            "SECRET_KEY=cambia-esto-por-una-clave-larga-y-aleatoria\n"
            "GEMINI_API_KEY=pega-aqui-tu-api-key\n"
            "HOST=0.0.0.0\n"
            "PORT=5001\n"
            "DEBUG=False\n"
            "IP_HASH_SALT=cambia-esta-sal-aleatoria\n"
            "CIUDADANO_CUOTA_CONSULTAS=10\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_initial_key_setup_generates_secrets_and_keeps_template_defaults(self):
        save_gemini_api_key("sample_api_key_123", self.root)
        values = read_env_values(self.root / ".env")

        self.assertEqual(values["GEMINI_API_KEY"], "sample_api_key_123")
        self.assertEqual(values["HOST"], "0.0.0.0")
        self.assertEqual(values["PORT"], "5001")
        self.assertEqual(values["DEBUG"], "False")
        self.assertEqual(values["CIUDADANO_CUOTA_CONSULTAS"], "10")
        self.assertRegex(values["SECRET_KEY"], r"^[0-9a-f]{64}$")
        self.assertRegex(values["IP_HASH_SALT"], r"^[0-9a-f]{64}$")
        self.assertFalse(list(self.root.glob(".env.*.tmp")))

    def test_rotation_preserves_secrets_and_custom_settings(self):
        save_gemini_api_key("first_api_key", self.root)
        original = read_env_values(self.root / ".env")
        original["GEMINI_MODEL"] = "custom-model"
        (self.root / ".env").write_text(
            "\n".join(f"{name}={value}" for name, value in original.items()) + "\n",
            encoding="utf-8",
        )

        save_gemini_api_key("rotated_api_key", self.root)
        values = read_env_values(self.root / ".env")

        self.assertEqual(values["GEMINI_API_KEY"], "rotated_api_key")
        self.assertEqual(values["SECRET_KEY"], original["SECRET_KEY"])
        self.assertEqual(values["IP_HASH_SALT"], original["IP_HASH_SALT"])
        self.assertEqual(values["GEMINI_MODEL"], "custom-model")

    def test_api_key_validation_and_placeholder_detection(self):
        with self.assertRaises(ValueError):
            save_gemini_api_key("invalid\nkey", self.root)
        self.assertFalse((self.root / ".env").exists())
        self.assertFalse(gemini_key_is_configured("pega-aqui-tu-api-key"))
        self.assertFalse(gemini_key_is_configured(""))
        self.assertTrue(gemini_key_is_configured("configured-key"))

    def test_launcher_defaults_to_port_5001_when_env_is_absent(self):
        launcher_path = Path(__file__).resolve().parents[1] / "launcher.pyw"
        loader = importlib.machinery.SourceFileLoader("launcher_setup_test", str(launcher_path))
        specification = importlib.util.spec_from_loader(loader.name, loader)
        launcher = importlib.util.module_from_spec(specification)
        loader.exec_module(launcher)
        launcher.ROOT = self.root

        with patch.dict(
            os.environ,
            {"HOST": "", "PORT": "", "DEBUG": "", "GEMINI_API_KEY": "", "SECRET_KEY": ""},
        ):
            settings = launcher.app_settings()

        self.assertEqual(settings["port"], "5001")
        self.assertFalse(settings["env_exists"])
        self.assertFalse(settings["gemini_configured"])
        sys.modules.pop(loader.name, None)


if __name__ == "__main__":
    unittest.main()
