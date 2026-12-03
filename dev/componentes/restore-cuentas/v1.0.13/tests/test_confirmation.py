"""Confirmación con entradas ficticias y restore simulado, sin Zimbra."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import subprocess
import tempfile
import types
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "restaurar_configuracion_cuentas_zimbra10.py"
spec = importlib.util.spec_from_file_location("restore_confirmation_113", SOURCE)
engine = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = engine
spec.loader.exec_module(engine)
SHA = "a" * 64
EXACT = "RESTAURAR " + SHA


class ConfirmationTests(unittest.TestCase):
    def test_accept_on_each_attempt(self):
        for attempt in (1, 2, 3):
            with self.subTest(attempt=attempt):
                with mock.patch("builtins.input", side_effect=["incorrecta"] * (attempt - 1) + [EXACT]) as question:
                    with mock.patch.object(engine, "emit_event") as event, contextlib.redirect_stderr(io.StringIO()):
                        engine.confirm_restore(SHA)
                self.assertEqual(question.call_count, attempt)
                self.assertEqual(event.call_args.args[0], "confirmacion_aceptada")
                self.assertEqual(event.call_args.kwargs["current"], attempt)
                self.assertNotIn(EXACT, str(event.call_args_list))

    def test_three_failures_stop(self):
        with mock.patch("builtins.input", return_value="incorrecta") as question:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(engine.RestoreError, "3 intentos"):
                engine.confirm_restore(SHA)
        self.assertEqual(question.call_count, 3)

    def test_eof_stops_without_three_questions(self):
        with mock.patch("builtins.input", side_effect=EOFError) as question:
            with self.assertRaisesRegex(engine.RestoreError, "Entrada cerrada"):
                engine.confirm_restore(SHA)
        self.assertEqual(question.call_count, 1)

    def test_interrupt_propagates(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                engine.confirm_restore(SHA)

    def test_outer_whitespace_and_horizontal_separators_accepted(self):
        with mock.patch("builtins.input", side_effect=[" \t" + EXACT + " "]), contextlib.redirect_stderr(io.StringIO()):
            engine.confirm_restore(SHA)

    def test_no_mutation_until_accept_and_no_replanning_between_attempts(self):
        for valid in (True, False):
            with self.subTest(valid=valid), tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
                args = types.SimpleNamespace(scope="accounts", restore_password_hashes=False,
                    checkpoint_id="CKPT-FICTICIO", approver="OPERADOR-FICTICIO", window_id="VENTANA-FICTICIA",
                    max_changes=10, stop_after_errors=1, work_root=directory,
                    journal=str(Path(directory) / "journal.jsonl"), approved_plan_sha256=SHA)
                plan = {"target": {"hostname": "host.example.invalid", "zimbra_version": "FICTICIA"},
                        "actions": [], "mailhost_map": {}}
                answers = iter(["incorrecta", "incorrecta", EXACT if valid else "incorrecta"])
                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(engine, "preflight_destination", return_value=("FICTICIA", "host.example.invalid")))
                    planning = stack.enter_context(mock.patch.object(engine, "plan_accounts", return_value=[]))
                    restore = stack.enter_context(mock.patch.object(engine, "restore_accounts"))
                    stack.enter_context(mock.patch.object(engine, "ensure_private_directory"))
                    stack.enter_context(mock.patch.object(engine, "Journal"))
                    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                    def answer(prompt):
                        restore.assert_not_called()
                        return next(answers)
                    stack.enter_context(mock.patch("builtins.input", side_effect=answer))
                    if valid:
                        self.assertEqual(engine.run_restore(args, types.SimpleNamespace(), plan), 0)
                        restore.assert_called_once()
                    else:
                        with self.assertRaises(engine.RestoreError):
                            engine.run_restore(args, types.SimpleNamespace(), plan)
                        restore.assert_not_called()
                    planning.assert_called_once()


class TerminalConfirmationTests(unittest.TestCase):
    def test_reported_hash_exact_is_accepted(self):
        sha = "ee0d4b7c6b824f310c0bc762ec14a3b1ec0eea114ad874e3a94aae0b75df6063"
        self.assertEqual(engine.confirmation_reason("RESTAURAR " + sha, sha), "aceptada")

    def test_horizontal_spaces_and_bracketed_paste(self):
        for separator in (" ", "  ", "\t", "\u00a0", "\u202f"):
            value = "RESTAURAR" + separator + SHA.upper()
            for text in (value, "\x1b[200~" + value + "\x1b[201~"):
                with self.subTest(text=text):
                    self.assertEqual(engine.confirmation_reason(text, SHA), "aceptada")

    def test_reject_invisible_hash_and_terminal_controls(self):
        for text in ("RESTAURAR " + SHA[:4] + "\u200b" + SHA[4:],
                     "\x1b[200~" + EXACT, EXACT + "\x00", EXACT + "; keep", "RESTAURAR " + "b" * 64):
            with self.subTest(text=text):
                self.assertNotEqual(engine.confirmation_reason(text, SHA), "aceptada")

    def test_rejection_logs_reason_without_input(self):
        with mock.patch("builtins.input", side_effect=["PRIVATE_INPUT", EXACT]), mock.patch.object(engine, "emit_event") as event:
            with contextlib.redirect_stderr(io.StringIO()):
                engine.confirm_restore(SHA)
        self.assertNotIn("PRIVATE_INPUT", str(event.call_args_list))
        rejected = [c for c in event.call_args_list if c.args[0] == "confirmacion_rechazada"]
        self.assertEqual(rejected[0].kwargs["reason_code"], "formato_o_caracter_no_admitido")

    def test_invalid_expected_hash_does_not_prompt(self):
        with mock.patch("builtins.input") as question, self.assertRaises(engine.RestoreError):
            engine.confirm_restore("not-a-hash")
        question.assert_not_called()

    def test_test_command_never_reads_backup_or_zimbra(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            with contextlib.ExitStack() as stack:
                backup = stack.enter_context(mock.patch.object(engine, "validate_backup"))
                zimbra = stack.enter_context(mock.patch.object(engine, "preflight_destination"))
                restore = stack.enter_context(mock.patch.object(engine, "run_restore"))
                stack.enter_context(mock.patch("builtins.input", return_value=EXACT))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                self.assertEqual(engine.main(["test-confirmation", "--approved-plan-sha256", SHA, "--log-dir", str(Path(directory)/"logs")]), 0)
                backup.assert_not_called()
                zimbra.assert_not_called()
                restore.assert_not_called()

    def test_test_command_real_process(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            result = subprocess.run([sys.executable, "-B", str(SOURCE), "test-confirmation",
                "--approved-plan-sha256", SHA, "--log-dir", str(Path(directory)/"logs")],
                input="incorrecta\n" + EXACT + "\n", text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Intento 2/3", result.stdout)
        self.assertIn("no se ejecutó restauración", result.stdout)

    def test_child_stdin_isolated_and_explicit_input_preserved(self):
        result = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(engine.subprocess, "run", return_value=result) as run:
            engine.run_as_zimbra(["ga", "ficticio@example.invalid"])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            engine.run_as_zimbra([], input_text="ma ficticio@example.invalid description FICTICIO\n")
            self.assertIsNone(run.call_args.kwargs["stdin"])
            self.assertEqual(run.call_args.kwargs["input"], "ma ficticio@example.invalid description FICTICIO\nexit\n")


if __name__ == "__main__":
    unittest.main()
