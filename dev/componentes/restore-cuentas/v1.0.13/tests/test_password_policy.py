"""Políticas y secretos efímeros ficticios: nunca se imprimen contraseñas."""
import contextlib
import importlib.util
import io
from pathlib import Path
import string
import sys
import types
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "restaurar_configuracion_cuentas_zimbra10.py"
spec = importlib.util.spec_from_file_location("restore_password_policy_113", SOURCE)
e = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = e
spec.loader.exec_module(e)
UUID = "22222222-2222-2222-2222-222222222222"
OBSERVED = {"zimbraPasswordMinLength":"10", "zimbraPasswordMaxLength":"64",
            "zimbraPasswordMinUpperCaseChars":"1", "zimbraPasswordMinLowerCaseChars":"1",
            "zimbraPasswordMinNumericChars":"1", "zimbraPasswordMinPunctuationChars":"1",
            "zimbraPasswordMinDigitsOrPuncs":"1"}


class PasswordPolicyTests(unittest.TestCase):
    def test_observed_policy_guaranteed_and_not_logged(self):
        with mock.patch.object(e, "emit_event") as events:
            for _ in range(50):
                secret = e.generate_temporary_password(OBSERVED)
                self.assertTrue(e.password_satisfies_policy(secret,OBSERVED))
                self.assertEqual(len(secret),32)
                for pool in (string.ascii_uppercase,string.ascii_lowercase,string.digits,e.TEMP_PUNCTUATION):
                    self.assertTrue(any(c in pool for c in secret))
                self.assertFalse(any(c in secret for c in map(chr, (32, 92, 34, 39, 9, 13, 10))))
        events.assert_not_called()

    def test_length_and_combined_minimums(self):
        for maximum in (12,24,64):
            policy={**OBSERVED,"zimbraPasswordMaxLength":str(maximum)}
            secret=e.generate_temporary_password(policy)
            self.assertLessEqual(len(secret),maximum)
            self.assertTrue(e.password_satisfies_policy(secret,policy))
        policy={**OBSERVED,"zimbraPasswordMinAlphaChars":"20","zimbraPasswordMinDigitsOrPuncs":"15"}
        secret=e.generate_temporary_password(policy)
        self.assertTrue(e.password_satisfies_policy(secret,policy))

    def test_impossible_limits_stop_before_generation(self):
        for updates in ({"zimbraPasswordMaxLength":"5"},{"zimbraPasswordMaxLength":"0"},
                        {"zimbraPasswordMinNumericChars":"64"},{"zimbraPasswordMinLength":"300"}):
            with self.subTest(updates=updates), self.assertRaises(e.ZimbraCommandError):
                e.generate_temporary_password({**OBSERVED,**updates})

    def test_external_regex_rejected_without_execution(self):
        for key in ("zimbraPasswordAllowedChars","zimbraPasswordAllowedPunctuationChars"):
            with self.assertRaises(e.ZimbraCommandError) as caught:
                e.generate_temporary_password({**OBSERVED,key:"PRIVATE_PATTERN"})
            self.assertEqual(caught.exception.code,"POLITICA_REGEX_REQUIERE_REVISION")
            self.assertNotIn("PRIVATE_PATTERN",str(caught.exception))

    def test_malformed_or_missing_numeric_values_rejected(self):
        for value in ("-1","1.5","PRIVATE","99999",None):
            policy={**OBSERVED}
            if value is None:
                del policy["zimbraPasswordMaxLength"]
            else:
                policy["zimbraPasswordMaxLength"]=value
            with self.assertRaises(e.ZimbraCommandError):
                e.generate_temporary_password(policy)

    def test_validator_detects_missing_class(self):
        self.assertFalse(e.password_satisfies_policy("Aa1234567890",OBSERVED))
        self.assertFalse(e.password_satisfies_policy("A!abcdefghijk",OBSERVED))
        self.assertTrue(e.password_satisfies_policy("Aa1!abcdefgh",OBSERVED))

    def test_cos_query_uses_destination_uuid_and_no_writes(self):
        output="zimbraId: " + UUID + "\n" + "\n".join(k+": "+v for k,v in OBSERVED.items())
        with mock.patch.object(e,"zmprov_ok",return_value=output) as query:
            uuid,policy=e.creation_cos_policy("private@example.invalid","default")
        self.assertEqual(uuid,UUID)
        self.assertEqual(policy,OBSERVED)
        self.assertEqual(query.call_args.args[0][:3],["gc","default","zimbraId"])
        self.assertNotIn("private@example.invalid",str(query.call_args))

    def test_no_explicit_cos_uses_domain_then_default(self):
        with mock.patch.object(e,"zmprov_ok",side_effect=["# name example.invalid\n","zimbraId: "+UUID+"\n"]) as query:
            uuid,_=e.creation_cos_policy("private@example.invalid",None)
        self.assertEqual(uuid,UUID)
        self.assertEqual(query.call_args_list[0].args[0],["gd","example.invalid","zimbraDomainDefaultCOSId"])
        self.assertEqual(query.call_args_list[1].args[0][:2],["gc","default"])

    def test_domain_explicit_uuid_used(self):
        with mock.patch.object(e,"zmprov_ok",side_effect=["zimbraDomainDefaultCOSId: "+UUID+"\n","zimbraId: "+UUID+"\n"]) as query:
            e.creation_cos_policy("private@example.invalid",None)
        self.assertEqual(query.call_args_list[1].args[0][:2],["gc",UUID])

    def test_test_policy_command_never_restores_or_reads_backup(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(e,"ensure_root"))
            stack.enter_context(mock.patch.object(e,"creation_cos_policy",return_value=(UUID,OBSERVED)))
            backup=stack.enter_context(mock.patch.object(e,"validate_backup"))
            restore=stack.enter_context(mock.patch.object(e,"run_restore"))
            output=stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(e.execute_command(types.SimpleNamespace(command="test-password-policy",cos="default")),0)
            backup.assert_not_called()
            restore.assert_not_called()
            self.assertIn("ninguna cuenta",output.getvalue())
