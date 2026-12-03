import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import restore_progress as p


class DescriptiveTests(unittest.TestCase):
    def test_wait_and_heartbeat_do_not_claim_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            sink = io.StringIO()
            r = p.Reporter(Path(tmp) / "log", "restore", 300, sink, stall_seconds=60)
            try:
                r.emit("importacion", activity="importacion-zmmailbox", status="running")
                since = r.last_evidence
                with mock.patch.object(p.time, "monotonic", return_value=since + 65):
                    r.emit("activo")
                    r.emit("activo")
                self.assertEqual(r.last_evidence, since)
                row = json.loads((Path(tmp) / "log").read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(row["observation"], "sin-avance-observable")
                self.assertEqual(row["seconds_without_evidence"], 65)
                self.assertIn("no demuestra bloqueo", row["message"])
                self.assertIn("no ofrece porcentaje", row["message"])
                self.assertEqual(row["restored_units"], 0)
            finally:
                r.close("fin")

    def test_nested_context_and_separate_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = p.Reporter(Path(tmp) / "log", "restore", 300, io.StringIO())
            p.ACTIVE = r
            try:
                r.emit("cuenta-precheck", activity="validacion-cuenta", current=144, total=294)
                with p.activity("preparacion-artefacto"):
                    with p.activity("sha256"):
                        r.emit("fin-hash", bytes=100, total_bytes=100, percent=100)
                        row = json.loads((Path(tmp) / "log").read_text(encoding="utf-8").splitlines()[-1])
                        self.assertEqual(row["current"], 144)
                        self.assertIn("archivo actual", row["message"])
                        self.assertEqual(row["restored_units"], 0)
                self.assertNotIn("bytes", r.state)
                r.emit("cuenta-validada", completed_accounts=144)
                self.assertIn("49.0% de validación", (Path(tmp) / "log").read_text(encoding="utf-8"))
                r.emit("resultado-unidad", status="restored")
                r.emit("resultado-unidad", status="verified")  # origen vacío
                r.emit("resultado-verificacion", status="verified")
                r.emit("resultado-unidad", status="failed")
                r.emit("omitida")
                row = json.loads((Path(tmp) / "log").read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(row["restored_units"], 1)
                self.assertEqual(row["verified_units"], 1)
                self.assertEqual(row["results"]["failed"], 1)
            finally:
                p.ACTIVE = None
                r.close("fin")

    def test_invalid_stall_no_execution(self):
        callback = mock.Mock()
        for value in ("nan", "inf", "0", "59", "86401"):
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(p.main(None, callback, ["restore", "--progress-stall-seconds", value]), 2)
        callback.assert_not_called()
