"""Relay ejecutado con módulos simulados, sin crear cuentas ni necesitar root."""
import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "restaurar_configuracion_cuentas_zimbra10.py"
spec = importlib.util.spec_from_file_location("restore_relay_113", SOURCE)
e = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = e
spec.loader.exec_module(e)
UUID = "11111111-1111-1111-1111-111111111111"


class RelayTests(unittest.TestCase):
    def run_relay(self, payload, run_error=None):
        stderr = io.StringIO()
        def leave(code):
            raise SystemExit(code)
        fake_sys = types.SimpleNamespace(stdin=types.SimpleNamespace(buffer=io.BytesIO(payload)), stderr=stderr, exit=leave)
        run = mock.Mock(return_value=types.SimpleNamespace(returncode=0), side_effect=run_error)
        fake_subprocess = types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)
        with mock.patch.dict(sys.modules, {"sys": fake_sys, "subprocess": fake_subprocess}):
            with self.assertRaises(SystemExit) as stopped:
                exec(e.BATCH_RELAY, {})
        return stopped.exception.code, run, stderr.getvalue()

    def test_relay_runs_fixed_zmprov_and_new_input_pipe(self):
        payload = b"gc default zimbraId\nexit\n"
        code, run, stderr = self.run_relay(payload)
        self.assertEqual(code, 0)
        self.assertEqual(run.call_args.args[0], ["/opt/zimbra/bin/zmprov", "-l", "-f", "/dev/stdin"])
        self.assertEqual(run.call_args.kwargs["input"], payload)
        self.assertNotIn("stdin", run.call_args.kwargs)
        self.assertNotIn(payload.decode(), str(run.call_args.args[0]))
        self.assertEqual(stderr, "")

    def test_relay_limit_and_empty_fail_without_starting_zimbra(self):
        for payload in (b"", b"x"*16385):
            code, run, stderr = self.run_relay(payload)
            self.assertEqual(code, 64)
            run.assert_not_called()
            self.assertIn("relay.PAYLOAD_INVALID", stderr)

    def test_relay_timeout_and_launch_errors_safe(self):
        for error, expected, marker in ((subprocess.TimeoutExpired([],110),124,"relay.TIMEOUT"), (OSError("PRIVATE"),70,"relay.START_FAILED")):
            code, run, stderr = self.run_relay(b"SECRET", error)
            self.assertEqual(code, expected)
            self.assertIn(marker, stderr)
            self.assertNotIn("PRIVATE", stderr)
            self.assertNotIn("SECRET", stderr)

    def test_batch_test_reads_only_cos(self):
        with mock.patch.object(e, "ensure_root"), mock.patch.object(e, "zmprov_ok", return_value="zimbraId: " + UUID + "\n") as query:
            with mock.patch.object(e, "validate_backup") as backup, mock.patch.object(e, "run_restore") as restore:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(e.execute_command(types.SimpleNamespace(command="test-batch-input")), 0)
                backup.assert_not_called()
                restore.assert_not_called()
        query.assert_called_once_with([], input_text="gc default zimbraId\n")

    def test_batch_test_does_not_accept_empty_response(self):
        with mock.patch.object(e, "ensure_root"), mock.patch.object(e, "zmprov_ok", return_value=""):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(e.RestoreError):
                e.execute_command(types.SimpleNamespace(command="test-batch-input"))
