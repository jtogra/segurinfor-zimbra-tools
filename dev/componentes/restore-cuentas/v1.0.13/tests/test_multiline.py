"""Regresión con firmas y filtros ficticios; no conecta a Zimbra."""
import ast
import importlib.util
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest import mock

ENGINE = Path(__file__).resolve().parents[1] / "restaurar_configuracion_cuentas_zimbra10.py"
spec = importlib.util.spec_from_file_location("restore_multiline_113", ENGINE)
engine = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = engine
spec.loader.exec_module(engine)


class MultilineTests(unittest.TestCase):
    def parse(self, text):
        """Lee un archivo temporal ficticio y elimina el temporal al terminar."""
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / "account.attrs"
            with path.open("w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            return engine.parse_attrs(path)

    def test_text_signature_and_adjacent_preferences(self):
        text = "zimbraPrefMailSignature: Persona ficticia\nAsistente\n\n  Organización ficticia\nTelef: 000\nzimbraPrefMailSignatureStyle: internet\n"
        attrs = dict(self.parse(text)[0][1])
        self.assertEqual(attrs["zimbraPrefMailSignature"], "Persona ficticia\nAsistente\n\n  Organización ficticia\nTelef: 000")
        self.assertEqual(attrs["zimbraPrefMailSignatureStyle"], "internet")
        self.assertNotIn("Telef", attrs)

    def test_html_eof_and_command_text_are_literal(self):
        value = '<p>Ejemplo</p>\n# comentario de firma\nma usuario@example.invalid zimbraIsAdminAccount TRUE\n$(false) "comillas"'
        attrs = self.parse("zimbraPrefMailSignatureHTML: " + value)[0][1]
        self.assertEqual(attrs, [("zimbraPrefMailSignatureHTML", value)])
        with mock.patch.object(engine, "zmprov_ok") as call:
            engine.apply_attrs("ma", "usuario@example.invalid", attrs)
        self.assertIn(value, call.call_args.args[0])

    def test_boundaries_and_multiple_objects(self):
        blocks = self.parse("# name uno@example.invalid\nzimbraPrefMailSignature: Uno\nuid: uno\n# name dos@example.invalid\nzimbraPrefMailSignature: Dos\nzimbraPrefMailSignatureStyle: internet\n")
        self.assertEqual(len(blocks), 2)
        self.assertEqual(dict(blocks[0][1])["uid"], "uno")
        self.assertEqual(dict(blocks[1][1])["zimbraPrefMailSignature"], "Dos")

    def test_unknown_continuation_outside_signature_fails_without_value(self):
        with self.assertRaises(engine.ParseError) as caught:
            self.parse("zimbraPrefMailItemsPerPage: 25\nTEXTO_PRIVADO\n")
        self.assertNotIn("TEXTO_PRIVADO", str(caught.exception))

    def test_signature_size_limit_initial_and_continuation(self):
        with mock.patch.object(engine, "MAX_MULTILINE_BYTES", 5):
            for value in ("123456", "123\n456", "ééé"):
                with self.subTest(value=value), self.assertRaises(engine.ParseError):
                    self.parse("zimbraPrefMailSignature: " + value)

    def test_nul_rejected_without_disclosure(self):
        with self.assertRaises(engine.ParseError) as caught:
            self.parse("zimbraPrefMailSignature: SECRETO\n\x00")
        self.assertNotIn("SECRETO", str(caught.exception))

    def test_base64_and_pem_remain_omitted(self):
        for value in ("zimbraPrefMailSignature:: YQ==\n", "zimbraPrefMailSignature: -----BEGIN CERTIFICATE-----\nYQ==\n-----END CERTIFICATE-----\n"):
            attrs = dict(self.parse(value + "zimbraPrefMailSignatureStyle: internet\n")[0][1])
            self.assertIn(attrs["zimbraPrefMailSignature"], {engine.PEM_OMITTED, engine.ENCODED_OMITTED})
            self.assertEqual(attrs["zimbraPrefMailSignatureStyle"], "internet")

    def test_python38_grammar_and_version(self):
        ast.parse(ENGINE.read_text(encoding="utf-8"), feature_version=(3, 8))
        self.assertEqual(engine.SCRIPT_VERSION, "1.0.13")


class SieveTests(unittest.TestCase):
    parse = MultilineTests.parse
    """Fixtures equivalentes en estructura a los incidentes, sin datos reales."""

    def test_sieve_actions_comments_and_following_attributes(self):
        for action in ('fileinto "Inbox/Prueba/Nivel 2";', 'discard;', 'keep;', 'stop;'):
            with self.subTest(action=action):
                value = ('require ["fileinto", "copy"];\n\n# Regla ficticia\n'
                         'if allof (address :all :contains ["from"] "persona@example.invalid",\n'
                         '  header :is ["subject"] "Prueba") {\n    ' + action + '\n    stop;\n}\n')
                attrs = dict(self.parse('zimbraMailSieveScript: ' + value +
                             '\nzimbraMailSignatureMaxLength: 10240\nzimbraMailStatus: enabled\n')[0][1])
                self.assertEqual(attrs['zimbraMailSieveScript'], value)
                self.assertEqual(attrs['zimbraMailSignatureMaxLength'], '10240')
                self.assertEqual(attrs['zimbraMailStatus'], 'enabled')

    def test_two_rules_and_signature_in_one_account(self):
        sieve = 'require ["fileinto"];\n# Uno\nif anyof (body :contains "@") {\n  discard;\n}\n\n# Dos\nif true {\n  keep;\n  stop;\n}'
        attrs = dict(self.parse('zimbraMailSieveScript: ' + sieve +
                     '\nzimbraMailSignatureMaxLength: 10240\nzimbraPrefMailSignature: Persona ficticia\nÁrea ficticia\nTelef: 000\nzimbraPrefMailSignatureHTML: <p>Ejemplo</p>\n<p>Otra línea</p>\nzimbraPrefMailSignatureStyle: internet\n')[0][1])
        self.assertEqual(attrs['zimbraMailSieveScript'], sieve)
        self.assertEqual(attrs['zimbraPrefMailSignature'], 'Persona ficticia\nÁrea ficticia\nTelef: 000')
        self.assertEqual(attrs['zimbraPrefMailSignatureHTML'], '<p>Ejemplo</p>\n<p>Otra línea</p>')
        self.assertEqual(attrs['zimbraPrefMailSignatureStyle'], 'internet')

    def test_sieve_eof_and_utf8(self):
        value = 'require ["fileinto"];\n# Área ficticia\nif true { fileinto "Inbox/Pruebas"; }'
        self.assertEqual(self.parse('zimbraMailSieveScript: ' + value)[0][1], [('zimbraMailSieveScript', value)])

    def test_sieve_nul_and_size_limits(self):
        for value in ('123456', '123\n456', 'ééé', 'x\n\x00'):
            with self.subTest(value=value), mock.patch.object(engine, 'MAX_MULTILINE_BYTES', 5):
                with self.assertRaises(engine.ParseError):
                    self.parse('zimbraMailSieveScript: ' + value)

    def test_sieve_survives_policy_and_reaches_process_as_single_argument(self):
        value = 'require ["fileinto"];\n# ficticio\nif true { fileinto "Inbox/Prueba con espacios"; stop; }\n# $(false)'
        attrs = self.parse('zimbraMailSieveScript: ' + value)[0][1]
        accepted, omitted = engine.usable_attrs('account', attrs)
        self.assertEqual(accepted, [('zimbraMailSieveScript', value)])
        self.assertEqual(omitted, set())
        translated, _, _, _ = engine.translated_account_attrs(attrs, {})
        self.assertEqual(translated, accepted)
        result = mock.Mock(returncode=0, stdout='', stderr='')
        with mock.patch.object(engine.subprocess, 'run', return_value=result) as call:
            engine.apply_attrs('ma', 'usuario@example.invalid', translated)
        call.assert_called_once()
        argv = call.call_args.args[0]
        self.assertEqual(argv[-4:], ['ma', 'usuario@example.invalid', 'zimbraMailSieveScript', value])
        self.assertIsInstance(argv, list)
        self.assertFalse(call.call_args.kwargs.get('shell', False))
        self.assertIsNone(call.call_args.kwargs['input'])

    def test_sieve_encoded_and_pem_are_not_restored(self):
        for value in ('zimbraMailSieveScript:: YQ==\n', 'zimbraMailSieveScript: -----BEGIN CERTIFICATE-----\nYQ==\n-----END CERTIFICATE-----\n'):
            attrs = self.parse(value + 'zimbraMailStatus: enabled\n')[0][1]
            accepted, omitted = engine.usable_attrs('account', attrs)
            self.assertIn('zimbraMailSieveScript', omitted)
            self.assertEqual(accepted, [('zimbraMailStatus', 'enabled')])

    def test_crlf_normalization(self):
        attrs = self.parse('zimbraMailSieveScript: require [];\r\n# Regla\r\nkeep;\r\nzimbraMailStatus: enabled\r\n')[0][1]
        self.assertEqual(dict(attrs)['zimbraMailSieveScript'], 'require [];\n# Regla\nkeep;')

    def test_object_boundary_after_sieve(self):
        blocks = self.parse('# name uno@example.invalid\nzimbraMailSieveScript: keep;\n# name dos@example.invalid\nzimbraMailStatus: enabled\n')
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0][1], [('zimbraMailSieveScript', 'keep;')])
        self.assertEqual(blocks[1][1], [('zimbraMailStatus', 'enabled')])

    def test_sensitive_attributes_stay_separate_and_denied(self):
        attrs = self.parse('zimbraMailSieveScript: keep;\nuserPassword: FICTICIO\nzimbraIsAdminAccount: TRUE\n')[0][1]
        accepted, omitted = engine.usable_attrs('account', attrs)
        self.assertEqual(accepted, [('zimbraMailSieveScript', 'keep;')])
        self.assertEqual(omitted, {'userPassword', 'zimbraIsAdminAccount'})


class InformationOptionsTests(unittest.TestCase):
    def test_global_version_does_not_require_backup(self):
        result = subprocess.run([sys.executable, '-B', str(ENGINE), '--version'], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1.0.13')

    def test_global_help_lists_subcommands(self):
        for option in ('--help', '-h'):
            with self.subTest(option=option):
                result = subprocess.run([sys.executable, '-B', str(ENGINE), option], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('inspect', result.stdout)
                self.assertIn('restore', result.stdout)


if __name__ == '__main__':
    unittest.main()
