"""Progreso con datos ficticios, sin Zimbra ni importaciones reales."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import restore_progress as p
import zimbra_mailbox_restore as engine


class ProgressTests(unittest.TestCase):
    def test_hash_and_sanitized_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            secret = path / "private-account@example.test"
            secret.write_bytes(b"abc" * 1000000)
            sink = io.StringIO()
            reporter = p.Reporter(path / "events.jsonl", "inspect", 1, sink)
            p.ACTIVE = reporter
            try:
                self.assertEqual(engine.sha256_file(secret), hashlib.sha256(secret.read_bytes()).hexdigest())
            finally:
                p.ACTIVE = None
                reporter.close("fin")
            rows = [json.loads(x) for x in (path / "events.jsonl").read_text().splitlines()]
            hashed = next(row for row in rows if row["event"] == "fin-hash")
            self.assertEqual(hashed["bytes"], 3000000)
            self.assertEqual(hashed["percent"], 100)
            self.assertNotIn(secret.name, (path / "events.jsonl").read_text())
            self.assertNotIn(secret.name, sink.getvalue())

    def test_existing_log_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "log"
            target.write_text("evidence")
            with self.assertRaises(FileExistsError):
                p.Reporter(target, "inspect")
            self.assertEqual(target.read_text(), "evidence")

    def test_heartbeat_and_nested_context(self):
        with tempfile.TemporaryDirectory() as directory:
            r = p.Reporter(Path(directory) / "log", "restore", .03, io.StringIO())
            p.ACTIVE = r
            try:
                r.emit("inicio", activity="importacion")
                with p.activity("sha256"):
                    time.sleep(.08)
                self.assertEqual(r.state, {"activity": "importacion"})
                r.emit("resultado-unidad", status="restored")
                r.emit("omitida")
                r.emit("resultado-unidad", status="failed")
            finally:
                p.ACTIVE = None
                r.close("fallo")
            rows = [json.loads(x) for x in (Path(directory) / "log").read_text().splitlines()]
            self.assertTrue(any(x["event"] == "activo" for x in rows))
            self.assertEqual(rows[-1]["results"], {"completed": 1, "skipped": 1, "failed": 1})

    def test_phases_json_and_failure(self):
        for phase in ("inspect", "plan", "precheck", "restore", "resume", "verify", "reconcile", "status"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory:
                output = io.StringIO()
                def operation(engine, args):
                    print('{"result": "unchanged"}')
                    return 2 if phase == "verify" else 0
                with mock.patch("sys.stdout", output), mock.patch("sys.stderr", io.StringIO()):
                    code = p.main(engine, operation, [phase, "--progress-log", str(Path(directory) / "log")])
                self.assertEqual(json.loads(output.getvalue()), {"result": "unchanged"})
                rows = [json.loads(x) for x in (Path(directory) / "log").read_text().splitlines()]
                self.assertEqual(rows[-1]["event"], "fallo" if code else "fin")
                self.assertIsNone(p.ACTIVE)

    def test_invalid_interval_no_execution(self):
        callback = mock.Mock()
        for value in ("nan", "inf", "0", "301"):
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(p.main(engine, callback, ["inspect", "--progress-interval", value]), 2)
        callback.assert_not_called()

    def test_interruption(self):
        with tempfile.TemporaryDirectory() as directory:
            callback = mock.Mock(side_effect=KeyboardInterrupt)
            with mock.patch("sys.stderr", io.StringIO()):
                code = p.main(engine, callback, ["restore", "--progress-log", str(Path(directory) / "log")])
            self.assertEqual(code, 130)
            self.assertEqual(json.loads((Path(directory) / "log").read_text().splitlines()[-1])["event"], "interrumpido")

    def test_write_failure_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            r = p.Reporter(Path(directory) / "log", "inspect", 1, io.StringIO())
            r.failure = OSError("disk full")
            try:
                with self.assertRaises(OSError):
                    r.emit("avance")
            finally:
                r.failure = None
                r.close("fallo")

    def test_help_no_log(self):
        callback = mock.Mock(return_value=0)
        with mock.patch("sys.stderr", io.StringIO()), mock.patch.object(p, "Reporter") as reporter:
            self.assertEqual(p.main(engine, callback, ["inspect", "--help"]), 0)
            reporter.assert_not_called()


if __name__ == "__main__":
    unittest.main()
