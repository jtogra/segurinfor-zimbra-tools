"""Respuestas internas y postcondición de creación, sin Zimbra real."""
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
spec = importlib.util.spec_from_file_location("restore_results_113", SOURCE)
e = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = e
spec.loader.exec_module(e)
UUID = "11111111-1111-1111-1111-111111111111"


class ResultsTests(unittest.TestCase):
    def result(self, rc=0, out="", err=""):
        return subprocess.CompletedProcess([], rc, out, err)

    def test_internal_error_zero_return_both_streams(self):
        for output, error in (("prov> ERROR: account.INVALID_PASSWORD (PRIVATE_SECRET)", ""), ("", "ERROR: service.FAILURE (PRIVATE_SECRET)")):
            with self.subTest(output=bool(output)), mock.patch.object(e, "emit_event") as event:
                with self.assertRaises(e.ZimbraCommandError) as caught:
                    e.require_zimbra_success(self.result(out=output, err=error))
                self.assertNotIn("PRIVATE_SECRET", str(caught.exception))
                self.assertNotIn("PRIVATE_SECRET", str(event.call_args_list))

    def test_unknown_error_and_usage_fail_closed(self):
        for out, expected in (("ERROR: private.SECRET_TOKEN (data)", "ZIMBRA_ERROR_NO_CATALOGADO"),
                              ("prov> usage: ca ...", "ZIMBRA_SINTAXIS_O_MODO"),
                              ("Unknown command. Type help", "ZIMBRA_SINTAXIS_O_MODO")):
            self.assertEqual(e.response_issue(self.result(out=out)), expected)

    def test_batch_transport_is_not_interactive_and_does_not_expose_secret(self):
        payload = "ca person@example.invalid PRIVATE_SECRET zimbraAccountStatus locked\n"
        with mock.patch.object(e.subprocess, "run", return_value=self.result()) as run:
            e.run_as_zimbra([], input_text=payload)
        self.assertEqual(run.call_args.args[0][4:7], [str(e.BATCH_PYTHON), "-I", "-c"])
        self.assertEqual(run.call_args.args[0][-1], e.BATCH_RELAY)
        self.assertNotIn("PRIVATE_SECRET", str(run.call_args.args[0]))
        self.assertEqual(run.call_args.kwargs["input"], payload + "exit\n")
        self.assertIsNone(run.call_args.kwargs["stdin"])

    def test_batch_rejects_unknown_operation_or_mixed_arguments(self):
        for arguments, payload in (([], "deleteAccount x\n"), (["ga", "x"], "ma x userPassword PRIVATE\n")):
            with mock.patch.object(e.subprocess, "run") as run, self.assertRaises(e.RestoreError):
                e.run_as_zimbra(arguments, input_text=payload)
            run.assert_not_called()

    def test_existence_only_missing_is_false(self):
        with mock.patch.object(e, "run_as_zimbra", return_value=self.result(2, err="ERROR: account.NO_SUCH_ACCOUNT (PRIVATE)")):
            self.assertFalse(e.zimbra_object_exists(["ga", "person@example.invalid"]))
        with mock.patch.object(e, "run_as_zimbra", return_value=self.result(2, err="ERROR: service.FAILURE (PRIVATE)")):
            with self.assertRaises(e.ZimbraCommandError):
                e.zimbra_object_exists(["ga", "person@example.invalid"])

    def test_verify_locked_id_required(self):
        for output, valid in (("zimbraAccountStatus: locked\nzimbraId: " + UUID + "\n", True),
                              ("zimbraAccountStatus: active\nzimbraId: " + UUID, False),
                              ("", False)):
            with mock.patch.object(e, "zmprov_ok", return_value=output):
                if valid:
                    e.verify_created_account("person@example.invalid")
                else:
                    with self.assertRaises(e.ZimbraCommandError):
                        e.verify_created_account("person@example.invalid")

    def test_hash_internal_error_does_not_pass_as_applied(self):
        with mock.patch.object(e, "run_as_zimbra", return_value=self.result(out="ERROR: account.INVALID_PASSWORD (PRIVATE_HASH)")):
            with self.assertRaises(e.ZimbraCommandError):
                e.restore_password_hash("person@example.invalid", "PRIVATE_HASH")

    def restore_fixture(self, create_result, verification_error=None, policy_error=None):
        """Ejecuta primera cuenta ficticia con creación simulada y captura journal/etapas."""
        backup = types.SimpleNamespace(accounts={"00000001": "person@example.invalid"}, root=Path("/ficticio"))
        journal = mock.Mock()
        journal.done.return_value = False
        errors = []
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            stack.enter_context(mock.patch.object(e, "source_cos_name_map", return_value={UUID: "default"}))
            stack.enter_context(mock.patch.object(e, "zimbra_object_exists", side_effect=lambda c: c[0] == "gc"))
            stack.enter_context(mock.patch.object(e, "attrs_for_single_object", return_value=[("zimbraCOSId", UUID)]))
            stack.enter_context(mock.patch.object(e, "translated_account_attrs", return_value=([], "active", [], set())))
            stack.enter_context(mock.patch.object(e, "creation_cos_policy", return_value=("22222222-2222-2222-2222-222222222222", {"zimbraPasswordMinLength":"10", "zimbraPasswordMaxLength":"64"}), side_effect=policy_error))
            runner = stack.enter_context(mock.patch.object(e, "run_as_zimbra", return_value=create_result))
            verified = stack.enter_context(mock.patch.object(e, "verify_created_account", side_effect=verification_error))
            mutation = stack.enter_context(mock.patch.object(e, "zmprov_ok"))
            stack.enter_context(mock.patch.object(e, "restore_signatures"))
            stack.enter_context(mock.patch.object(e, "restore_identities"))
            stack.enter_context(mock.patch.object(e, "restore_account_memberships"))
            e.restore_accounts(backup, journal, errors, False, {}, 1)
            self.last_create_payload = runner.call_args.kwargs["input_text"] if runner.called else None
            return journal, errors, verified, mutation

    def test_failed_create_blocks_cos_and_records_original_stage(self):
        journal, errors, verified, mutation = self.restore_fixture(self.result(out="ERROR: account.INVALID_PASSWORD (PRIVATE_SECRET)"))
        self.assertEqual(errors, ["account"])
        verified.assert_not_called()
        mutation.assert_not_called()
        self.assertIn("etapa=crear_cuenta", str(journal.record.call_args_list))
        self.assertNotIn("PRIVATE_SECRET", str(journal.record.call_args_list))

    def test_missing_readback_blocks_cos(self):
        journal, errors, verified, mutation = self.restore_fixture(self.result(), e.ZimbraCommandError("account.NO_SUCH_ACCOUNT"))
        verified.assert_called_once()
        mutation.assert_not_called()
        self.assertEqual(errors, ["account"])
        self.assertIn("etapa=verificar_creacion", str(journal.record.call_args_list))

    def test_verified_creation_reaches_cos(self):
        journal, errors, verified, mutation = self.restore_fixture(self.result())
        self.assertEqual(errors, [])
        verified.assert_called_once()
        mutation.assert_any_call(["sac", "person@example.invalid", "default"])
        self.assertIn("restored", str(journal.record.call_args_list))

    def test_creation_contains_target_cos_and_locally_valid_password(self):
        self.restore_fixture(self.result())
        fields = self.last_create_payload.split()
        self.assertEqual(fields[-2:], ["zimbraCOSId", "22222222-2222-2222-2222-222222222222"])
        self.assertTrue(e.password_satisfies_policy(fields[2], {"zimbraPasswordMinLength":"10", "zimbraPasswordMaxLength":"64"}))
        self.assertIn("locked", fields)

    def test_unsupported_policy_prevents_creation(self):
        journal, errors, verified, mutation = self.restore_fixture(self.result(), policy_error=e.ZimbraCommandError("POLITICA_REGEX_REQUIERE_REVISION"))
        self.assertIsNone(self.last_create_payload)
        verified.assert_not_called()
        mutation.assert_not_called()
        self.assertEqual(errors, ["account"])
        self.assertIn("etapa=politica_contrasena", str(journal.record.call_args_list))


if __name__ == "__main__":
    unittest.main()
