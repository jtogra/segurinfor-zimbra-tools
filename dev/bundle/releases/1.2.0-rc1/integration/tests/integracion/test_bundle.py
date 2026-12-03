"""Pruebas públicas rc4 con fixtures; jamás consulta ni modifica un servidor Zimbra."""
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import zipfile

RELEASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RELEASE / "lib"))
from common import runtime
DEFINITION = runtime.composition(RELEASE)


def load(name, path):
    """Importar un adaptador de prueba sin ejecutar su bloque CLI."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class PublicEntryTests(unittest.TestCase):
    @unittest.skipUnless(sys.version_info[:2] >= (3, 10), "Entrada de destino3.10+")
    def test_configuration_help_only_exposes_configuration(self):
        result = subprocess.run([sys.executable, "-B", str(RELEASE / "bin/szt-restore-configuracion"), "--help"],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("NO PROBADA", result.stdout)
        self.assertNotIn("{configuration,accounts}", result.stdout)
        self.assertNotIn("--restore-password-hashes", result.stdout)
    def test_engine_path_cannot_escape_release(self):
        definition = json.loads(json.dumps(DEFINITION))
        definition["components"]["backup-cuentas"]["engine"] = "../../escape.bash"
        with self.assertRaises(ValueError):
            runtime.build_command("backup-cuentas", [], RELEASE, definition)
    def test_selected_engine_constants_match_composition(self):
        for name, item in DEFINITION["components"].items():
            engine = RELEASE / "libexec" / name / item["version"] / item["engine"]
            matches = re.findall(r'''(?m)^(?:readonly )?(?:SCRIPT_VERSION|TOOL_VERSION|VERSION)\s*=\s*['"]([^'"]+)['"]''',
                                 engine.read_text(encoding="utf-8"))
            self.assertTrue(matches, name)
            self.assertEqual(matches[0], item["version"], name)

    def test_administration_version(self):
        result = subprocess.run([sys.executable, "-B", str(RELEASE / "bin/szt-permisos"), "--version"],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), DEFINITION["administration"]["szt-permisos"])

    def test_public_versions_and_layout(self):
        for name, item in DEFINITION["components"].items():
            command = [sys.executable, "-B", str(RELEASE / "bin" / ("szt-" + name))]
            result = subprocess.run(command + ["--version"], capture_output=True, text=True, timeout=20)
            if sys.version_info[:2] < tuple(item["minimum_python"]):
                self.assertEqual(result.returncode, 2)
                continue
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), item["version"])
            if name == "restore-configuracion":
                self.assertIn("NO PROBADA", result.stderr)
            layout = subprocess.run(command + ["--bundle-layout"], capture_output=True, text=True, timeout=20)
            self.assertEqual(json.loads(layout.stdout)["bundle"], "1.2.0-rc1")

    @unittest.skipUnless(os.name == "posix", "Ayuda de motores solo en Ubuntu")
    def test_real_public_help(self):
        for name, item in DEFINITION["components"].items():
            if sys.version_info[:2] < tuple(item["minimum_python"]):
                continue
            result = subprocess.run([sys.executable, "-B", str(RELEASE / "bin" / ("szt-" + name)), "--help"],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, name + result.stderr)

    def test_backup_entries_parse_as_python38(self):
        files = [RELEASE / "lib/common/runtime.py"]
        files += [RELEASE / "bin" / ("szt-" + n) for n in ("backup-cuentas", "backup-buzones")]
        files += list((RELEASE / "libexec/backup-buzones/2.5.4").glob("*.py"))
        for path in files:
            ast.parse(path.read_text(encoding="utf-8"), feature_version=8)

    def test_backups_dispatch_on_python38_and_restores_block(self):
        for name, item in DEFINITION["components"].items():
            fake_os = types.SimpleNamespace(name="posix", execv=mock.Mock())
            with mock.patch.object(runtime.sys, "version_info", (3, 8, 10)), \
                 mock.patch.object(runtime, "os", fake_os), \
                 contextlib.redirect_stderr(io.StringIO()):
                execute = fake_os.execv
                code = runtime.dispatch(name, ["--help"], RELEASE)
                if name.startswith("backup-"):
                    execute.assert_called_once()
                    self.assertIn(item["engine"], execute.call_args[0][1][1])
                else:
                    execute.assert_not_called()
                    self.assertEqual(code, 2)

    def test_configuration_cannot_restore_accounts_or_abbreviate_scope(self):
        for args in (["plan", "--scope", "accounts"], ["restore", "--scope=accounts"],
                     ["plan", "--sc", "accounts"], ["menu"], ["test-password-policy"],
                     ["restore", "--restore-password-hashes"], ["plan", "--scope", "configuration", "--scope=accounts"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                runtime.build_command("restore-configuracion", args, RELEASE, DEFINITION)
        command = runtime.build_command("restore-configuracion", ["plan", "--backup-dir", "/fixture"], RELEASE, DEFINITION)
        self.assertEqual(command[-2:], ["--scope", "configuration"])

    def test_all_components_self_contained(self):
        required = ("README.md", "CHANGES.md", "INSTALACION.md", "GUIA-DE-USO.md", "CONFIGURACION.md",
                    "DISENO.md", "VALIDACION.md", "change.log", "config/variables.example.sh")
        for name, item in DEFINITION["components"].items():
            folder = RELEASE / "libexec" / name / item["version"]
            if name == "restore-buzones":
                for file in required[:8]:
                    self.assertTrue((folder / file).is_file(), name + "/" + file)
                self.assertTrue((folder / "examples/fases/comun.bash").is_file())
                self.assertTrue((folder / "examples/fases/variables_restauracion.example.txt").is_file())
                continue
            for file in required:
                self.assertTrue((folder / file).is_file(), name + "/" + file)
            common = (folder / "examples/fases/common.sh").read_text(encoding="utf-8")
            self.assertIn('CLI="$RELEASE/bin/szt-' + name + '"', common)
            self.assertNotIn("mktemp", common)

    @unittest.skipUnless(os.name == "posix", "Bash requerido")
    def test_shell_syntax(self):
        files = list(RELEASE.rglob("*.sh")) + list(RELEASE.rglob("*.bash"))
        for path in files:
            result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, str(path) + result.stderr)

    @unittest.skipUnless(os.name == "posix", "Script Bash requiere Linux")
    def test_phase_rejects_configuration_outside_protected_root(self):
        if os.geteuid() != 0:
            self.skipTest("Operador restore root")
        script = RELEASE / "scripts/restauracion-mensajes/completo/40-restore.sh"
        with tempfile.TemporaryDirectory() as private:
            config = Path(private) / "variables.sh"
            config.write_text("exit 99\n", encoding="utf-8")
            config.chmod(0o600)
            result = subprocess.run(["bash", str(script), str(config)], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Padre escribible", result.stderr)

    def test_backup_helpers_import_and_run_fixtures(self):
        folder = RELEASE / "libexec/backup-buzones/2.5.4"
        with mock.patch.dict(sys.modules):
            stream = load("backup_mensajes_v2_stream", folder / "backup_mensajes_v2_stream.py")
            component = load("backup_mensajes_v2_components", folder / "backup_mensajes_v2_components.py")
            helper = load("backup_mensajes_v2_support", folder / "backup_mensajes_v2_support.py")
            self.assertEqual(stream.origin("https://mail.example.invalid:7071"), ("mail.example.invalid", 7071))
            with tempfile.TemporaryDirectory(dir=RELEASE / "tests" if os.name == "nt" else None) as temp:
                path = Path(temp)
                component.atomic_text(path / "fixture", "fixture\n")
                self.assertEqual((path / "fixture").read_bytes(), b"fixture\n")
                (path / "RUN_CONFIG.tsv").write_text("scope\tfull\n", encoding="utf-8")
                self.assertEqual(helper.config(path)["scope"], "full")

    def test_sha_verifier_success_and_corruption(self):
        utility = RELEASE / "libexec/backup-cuentas/3.2.0/examples/fases/verificar_integridad.py"
        with tempfile.TemporaryDirectory(dir=RELEASE / "tests" if os.name == "nt" else None) as temp:
            path = Path(temp) / "fixture.tar.gz"
            path.write_bytes(b"fixture-only")
            Path(str(path) + ".sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "  fixture.tar.gz\n", encoding="utf-8")
            command = [sys.executable, "-B", str(utility), "file", str(path)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["restore_test"], "not-tested")
            path.write_bytes(b"corrupt-fixture")
            self.assertNotEqual(subprocess.run(command, capture_output=True, timeout=15).returncode, 0)


@unittest.skipUnless(os.name == "posix", "Instalador y permisos son Linux")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.installer = load("installer_rc4", RELEASE / "examples/instalacion/instalar_release.py")

    def archive(self, extra=None):
        """Crear ZIP mínimo ficticio con catálogo; no instala código real."""
        payload = {"RELEASE.json": b'{"bundle":"1.2.0-rc1"}\n', "README.md": b"fixture\n"}
        payload["SHA256SUMS"] = "".join(hashlib.sha256(data).hexdigest() + "  " + name + "\n" for name, data in payload.items()).encode()
        if extra:
            payload.update(extra)
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, data in payload.items():
                archive.writestr(self.installer.PREFIX + name, data)
        return stream.getvalue()

    def test_archive_and_wrong_hash(self):
        data = self.archive()
        payload = self.installer.read_archive(io.BytesIO(data), hashlib.sha256(data).hexdigest())
        self.assertEqual(payload["README.md"], b"fixture\n")
        with self.assertRaises(ValueError):
            self.installer.read_archive(io.BytesIO(data), "0" * 64)

    def test_traversal_rejected(self):
        data = self.archive({"../escape": b"fixture"})
        with self.assertRaises(ValueError):
            self.installer.read_archive(io.BytesIO(data), hashlib.sha256(data).hexdigest())

    def test_install_is_parallel_and_never_overwrites(self):
        if os.geteuid() != 0:
            self.skipTest("Ensayo de propietario root requiere laboratorio root")
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            # Solo sustituye validación de ancestros de /tmp privado del fixture.
            with mock.patch.object(self.installer, "validate_parent"):
                result = self.installer.install_payload({"README.md": b"fixture"}, parent, os.getgid())
                self.assertEqual((result / "README.md").stat().st_mode & 0o777, 0o640)
                with self.assertRaises(FileExistsError):
                    self.installer.install_payload({"README.md": b"other"}, parent, os.getgid())
                self.assertEqual((result / "README.md").read_bytes(), b"fixture")

    def test_installer_lock_directory_requires_root_and_sticky_if_writable(self):
        if os.geteuid() != 0:
            self.skipTest("Ensayo de propietario root requiere laboratorio root")
        installer = load("installer_bundle", RELEASE / "examples/instalacion/instalar_bundle.py")
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(installer, "trusted_parent"):
            lock = Path(temp) / "lock"
            lock.mkdir()
            lock.chmod(0o1777)
            installer.installer_lock_directory(lock)
            lock.chmod(0o777)
            with self.assertRaises(ValueError):
                installer.installer_lock_directory(lock)
            alias = Path(temp) / "alias"
            alias.symlink_to(lock, target_is_directory=True)
            with self.assertRaises(ValueError):
                installer.installer_lock_directory(alias)


if __name__ == "__main__":
    print("Intérprete real: " + sys.version.split()[0])
    unittest.main()
