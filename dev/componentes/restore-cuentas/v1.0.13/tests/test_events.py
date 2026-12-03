"""Eventos con fixtures ficticios; sin Zimbra ni secretos reales."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ENGINE = Path(__file__).resolve().parents[1] / "restaurar_configuracion_cuentas_zimbra10.py"
spec = importlib.util.spec_from_file_location("restore_events_113", ENGINE)
engine = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = engine
spec.loader.exec_module(engine)


class EventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.temp.name)
        self.log = engine.EventLog(self.root / "logs")
        engine.EVENT_LOG = self.log

    def tearDown(self):
        engine.EVENT_LOG = None
        self.log.close()
        self.temp.cleanup()

    def events(self):
        return [json.loads(line) for line in self.log.path.read_text(encoding="utf-8").splitlines()]

    def test_unique_private_lf_files_and_schema(self):
        engine.emit_event("ejecucion_inicio", phase="plan")
        other = engine.EventLog(self.root / "logs")
        other.close()
        self.assertNotEqual(other.path, self.log.path)
        row = self.events()[0]
        self.assertEqual(row["version"], "1.0.13")
        self.assertTrue(row["time_utc"].endswith("Z"))
        self.assertIn("run_id", row)
        self.assertNotIn(b"\r", self.log.path.read_bytes())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.log.path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.log.path.parent.stat().st_mode), 0o700)

    def test_reject_relative_and_parent_paths(self):
        for directory in (Path("relative"), self.root / ".." / "otra"):
            with self.subTest(directory=directory), self.assertRaises(engine.RestoreError):
                engine.EventLog(directory)

    @unittest.skipUnless(os.name == "posix", "Validación de permisos POSIX requiere Linux")
    def test_reject_symlinks_and_open_directory(self):
        link = self.root / "link"
        link.symlink_to(self.root / "logs", target_is_directory=True)
        with self.assertRaises(engine.RestoreError):
            engine.EventLog(link / "nested")
        open_dir = self.root / "open"
        open_dir.mkdir(mode=0o755)
        with self.assertRaises(engine.RestoreError):
            engine.EventLog(open_dir)
        self.assertEqual(stat.S_IMODE(open_dir.stat().st_mode), 0o755)

    def test_size_cap_and_unknown_fields_fail_closed(self):
        with mock.patch.object(engine, "MAX_EVENT_LOG_BYTES", 1):
            with self.assertRaises(engine.RestoreError):
                engine.emit_event("inicio")
        with self.assertRaises(engine.RestoreError):
            engine.emit_event("inicio", password="NO_LOG")
        self.assertEqual(self.log.path.read_text(encoding="utf-8"), "")

    def test_write_error_is_controlled(self):
        stream = self.log.stream
        fake = mock.Mock()
        fake.write.side_effect = OSError("NO_LOG")
        self.log.stream = fake
        try:
            with self.assertRaises(engine.RestoreError):
                engine.emit_event("inicio")
        finally:
            self.log.stream = stream

    def test_queries_log_metadata_without_arguments_or_output(self):
        response = types.SimpleNamespace(returncode=0, stdout="PRIVATE_OUTPUT", stderr="PRIVATE_ERROR")
        with mock.patch.object(engine.subprocess, "run", return_value=response):
            engine.run_as_zimbra([], input_text="ma private@example.invalid userPassword PRIVATE_HASH PRIVATE_INPUT\n")
        rows = self.events()
        self.assertEqual([row["event"] for row in rows], ["consulta_inicio", "consulta_fin"])
        self.assertEqual(rows[1]["operation"], "ma")
        self.assertEqual(rows[1]["returncode"], 0)
        text = self.log.path.read_text(encoding="utf-8")
        for value in ("private@example.invalid", "PRIVATE_HASH", "PRIVATE_INPUT", "PRIVATE_OUTPUT", "PRIVATE_ERROR"):
            self.assertNotIn(value, text)

    def test_timeout_and_launch_error(self):
        for error, event in ((subprocess.TimeoutExpired(["SECRET"], 1), "consulta_timeout"), (OSError("SECRET"), "consulta_error")):
            with mock.patch.object(engine.subprocess, "run", side_effect=error):
                with self.assertRaises(engine.RestoreError):
                    engine.run_as_zimbra(["ga", "private@example.invalid"])
            self.assertEqual(self.events()[-1]["event"], event)
        self.assertNotIn("SECRET", self.log.path.read_text(encoding="utf-8"))

    def fake_backup(self):
        accounts = {"00000001": "one@example.invalid", "00000002": "two@example.invalid"}
        for object_id in accounts:
            folder = self.root / "zimbra/accounts" / object_id
            folder.mkdir(parents=True)
            (folder / "data-sources.attrs").write_bytes(b"")
        return types.SimpleNamespace(accounts=accounts, root=self.root)

    def test_plan_accounts_progress_and_actions_unchanged(self):
        backup = self.fake_backup()
        with mock.patch.object(engine, "source_cos_name_map", return_value={}):
            with mock.patch.object(engine, "attrs_for_single_object", return_value=[]):
                with mock.patch.object(engine, "zimbra_object_exists", side_effect=lambda command: command[0] == "gd"):
                    with contextlib.redirect_stderr(io.StringIO()) as output:
                        actions = engine.plan_accounts(backup, False)
        self.assertEqual([row["action"] for row in actions], ["create", "create"])
        rows = self.events()
        self.assertEqual([row["event"] for row in rows], ["cuenta_inicio", "cuenta_fin"] * 2)
        self.assertEqual(rows[-1]["current"], 2)
        self.assertIn("2/2", output.getvalue())
        self.assertNotIn("example.invalid", self.log.path.read_text(encoding="utf-8"))

    def test_plan_blocked_is_finished_and_parse_error_has_id_line(self):
        backup = self.fake_backup()
        with mock.patch.object(engine, "source_cos_name_map", return_value={}):
            with mock.patch.object(engine, "zimbra_object_exists", return_value=False):
                with contextlib.redirect_stderr(io.StringIO()):
                    engine.plan_accounts(backup, False)
        self.assertEqual(self.events()[-1]["status"], "blocked")
        with mock.patch.object(engine, "source_cos_name_map", return_value={}):
            with mock.patch.object(engine, "zimbra_object_exists", return_value=True):
                with mock.patch.object(engine, "attrs_for_single_object", side_effect=engine.ParseError("account.attrs:206 PRIVATE_TEXT")):
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(engine.ParseError):
                        engine.plan_accounts(backup, False)
        last = self.events()[-1]
        self.assertEqual(last["event"], "cuenta_error")
        self.assertEqual(last["object_id"], "00000001")
        self.assertEqual(last["line"], 206)
        self.assertNotIn("PRIVATE_TEXT", self.log.path.read_text(encoding="utf-8"))

    def test_main_success_failure_and_interrupt_close_events(self):
        engine.EVENT_LOG = None
        for exc, expected in ((None, "ejecucion_fin"), (engine.RestoreError("PRIVATE"), "ejecucion_error"), (KeyboardInterrupt(), "ejecucion_interrumpida")):
            directory = self.root / ("run-" + expected)
            with mock.patch.object(engine, "execute_command", return_value=0, side_effect=exc):
                with contextlib.redirect_stderr(io.StringIO()):
                    if exc is None:
                        self.assertEqual(engine.main(["inspect", "--backup-dir", str(self.root), "--log-dir", str(directory)]), 0)
                    else:
                        with self.assertRaises(type(exc)):
                            engine.main(["inspect", "--backup-dir", str(self.root), "--log-dir", str(directory)])
            text = next(directory.glob("*.jsonl")).read_text(encoding="utf-8")
            self.assertEqual(json.loads(text.splitlines()[-1])["event"], expected)
            self.assertNotIn("PRIVATE", text)
            self.assertIsNone(engine.EVENT_LOG)

    def test_validation_phase_order(self):
        args = types.SimpleNamespace(command="inspect", backup_dir=str(self.root))
        backup = types.SimpleNamespace(accounts={})
        with mock.patch.object(engine, "validate_backup", return_value=backup):
            with mock.patch.object(engine, "print_inspection"):
                self.assertEqual(engine.execute_command(args), 0)
        rows = self.events()
        self.assertEqual([row["event"] for row in rows], ["fase_inicio", "fase_fin"])
        self.assertEqual(rows[0]["phase"], "validar_respaldo")

    def test_log_directory_open_failure_prevents_command(self):
        engine.EVENT_LOG = None
        with mock.patch.object(engine.os, "open", side_effect=OSError("PRIVATE")):
            with mock.patch.object(engine, "execute_command") as command:
                with self.assertRaises(engine.RestoreError):
                    engine.main(["inspect", "--backup-dir", str(self.root), "--log-dir", str(self.root / "failed")])
        command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
