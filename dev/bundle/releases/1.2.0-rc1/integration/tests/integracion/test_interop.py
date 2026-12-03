"""Contratos productor/consumidor seleccionados por el bundle; sin servidor real."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

RELEASE = Path(__file__).resolve().parents[2]


def load(name, path):
    """Cargar módulo de contrato sin ejecutar su CLI."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(os.name == "posix" and sys.version_info[:2] >= (3, 10), "Interop de destino Linux3.10+")
class InteroperabilityTests(unittest.TestCase):
    def test_messages_record_versions_match_reader(self):
        with mock.patch.dict(sys.modules):
            folder = RELEASE / "libexec/backup-buzones/2.5.4"
            load("backup_mensajes_v2_stream", folder / "backup_mensajes_v2_stream.py")
            producer = load("backup_mensajes_v2_components", folder / "backup_mensajes_v2_components.py")
            reader = load("interop_mailbox", RELEASE / "libexec/restore-buzones/1.8.0-rc2/zimbra_mailbox_restore.py")
            self.assertEqual(producer.COMPATIBLE_RECORD_VERSIONS, reader.V25_SOURCES)

    def test_resumed_fixture_archive320_is_accepted_by_reader209(self):
        if os.geteuid() != 0:
            self.skipTest("Contrato de extracción root en laboratorio")
        sys.path.insert(0, str(RELEASE / "libexec/restore-cuentas/2.0.10"))
        from datos_v3 import Source
        with tempfile.TemporaryDirectory(prefix="rc5-interop-") as temp:
            work = Path(temp)
            for name in ("work", "lock", "log"):
                (work / name).mkdir(mode=0o700)
            fixture = RELEASE / "libexec/backup-cuentas/3.2.0/tests/fixture_resume.bash"
            base = ["bash", str(fixture), str(work)]
            failed = subprocess.run(base + ["account-failure"], capture_output=True, text=True, timeout=60)
            self.assertNotEqual(failed.returncode, 0)
            [partial] = (work / "work").iterdir()
            result = subprocess.run(base + ["normal", "--resume", partial.name],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            artifact = work / "out" / (partial.name + ".tar.gz")
            destination = work / "extracted"
            destination.mkdir(mode=0o700)
            with tarfile.open(artifact, "r:gz") as archive:
                for member in archive.getmembers():
                    name = Path(member.name)
                    self.assertFalse(name.is_absolute())
                    self.assertNotIn("..", name.parts)
                    self.assertTrue(member.isdir() or member.isfile())
            subprocess.run(["tar", "--extract", "--gzip", "--file", str(artifact), "--directory", str(destination),
                            "--same-owner", "--numeric-owner", "--same-permissions"], check=True, capture_output=True)
            source = Source(str(next(destination.iterdir())))
            self.assertEqual(len(source.accounts), 2)


if __name__ == "__main__":
    unittest.main()
