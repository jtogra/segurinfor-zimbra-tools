"""Contratos de exportación y artefactos en Python3.8+, sin datos reales ni red."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

RELEASE = Path(__file__).resolve().parents[2]
HOME = RELEASE / "libexec/backup-buzones/2.5.4"


def load(name, path):
    """Importar helpers explícitos aislados; nunca ejecutar su main."""
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


class BackupLogicTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(sys.modules)
        patch.start()
        self.addCleanup(patch.stop)
        self.stream = load("backup_mensajes_v2_stream", HOME / "backup_mensajes_v2_stream.py")
        self.component = load("backup_mensajes_v2_components", HOME / "backup_mensajes_v2_components.py")
        self.helper = load("backup_mensajes_v2_support", HOME / "backup_mensajes_v2_support.py")
        self.temp = tempfile.TemporaryDirectory(dir=RELEASE / "tests" if os.name == "nt" else None)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def response(self, data=b"fixture", status=200, declared=None):
        """Crear respuesta HTTP en memoria sin cookies/tokens reales."""
        value = io.BytesIO(data)
        value.status = status
        value.getheader = lambda name: declared
        return value

    def test_streaming_response_and_truncation(self):
        output = io.BytesIO()
        self.assertEqual(self.stream.copy_response(self.response(declared="7"), output), (200, 7))
        self.assertEqual(output.getvalue(), b"fixture")
        for length in ("8", "invalid"):
            with self.assertRaises(self.stream.ExportError):
                self.stream.copy_response(self.response(declared=length), io.BytesIO())

    def test_empty_verified_and_http_failures(self):
        self.assertEqual(self.stream.copy_response(self.response(b"", 204), io.BytesIO(), allow_empty=True), (204, 0))
        for status in (401, 403, 500):
            with self.assertRaises(self.stream.ExportError):
                self.stream.copy_response(self.response(b"", status), io.BytesIO())

    def test_https_and_folder_validation(self):
        for endpoint in ("http://mail.example.invalid", "https://a:b@mail.example.invalid", "https://mail.example.invalid/path"):
            with self.assertRaises(self.stream.ExportError):
                self.stream.origin(endpoint)
        for folder in ("/../Inbox", "/Inbox//a", "Inbox", "/Inbox\\bad"):
            with self.assertRaises(self.stream.ExportError):
                self.stream.encoded_folder(folder)
        self.assertEqual(self.stream.encoded_folder("/Inbox/mi carpeta"), "/Inbox/mi%20carpeta")

    def tar(self, name, link=False):
        """Crear solo fixture TGZ controlado; nunca se extrae a filesystem."""
        path = self.root / "fixture.tgz"
        with tarfile.open(path, "w:gz") as archive:
            member = tarfile.TarInfo(name)
            if link:
                member.type = tarfile.SYMTYPE
                member.linkname = "/etc/fixture-no-real"
                archive.addfile(member)
            else:
                member.size = 7
                archive.addfile(member, io.BytesIO(b"fixture"))
        return path

    def test_valid_message_and_literal_backslash(self):
        for name in ("Inbox/message.eml", r"Inbox/uno\dos.eml"):
            self.component.validate_tgz(self.tar(name), require_message=True)

    def test_traversal_link_and_absolute_are_rejected(self):
        for name, link in (("../escape.eml", False), ("/escape.eml", False), ("Inbox/link.eml", True)):
            with self.assertRaises(self.component.CaptureError):
                self.component.validate_tgz(self.tar(name, link), require_message=True)

    def test_requested_accounts_and_exclusion_report(self):
        (self.root / "informes").mkdir()
        requested = self.root / "requested.txt"
        requested.write_text("ana@example.invalid\nmissing@example.invalid\nana@example.invalid\n", encoding="utf-8")
        selected = self.helper.requested_selection(self.root, requested, ["ana@example.invalid"], set(), "")
        self.assertEqual(selected, ["ana@example.invalid"])
        summary = self.helper.requested_summary(self.root)
        self.assertEqual(summary["not_included"], 1)
        self.assertEqual(summary["included"], 1)


if __name__ == "__main__":
    print("Intérprete real: " + sys.version.split()[0])
    unittest.main()
