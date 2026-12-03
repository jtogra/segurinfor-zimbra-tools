"""Regresión del aviso JVM en un respaldo ficticio con checksums válidos."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lectura_v3 as core
from datos_v3 import Source
from fixtures_v2 import backup, seal
import test_v2

WARNING = ('[0.001s][warning][perf,memops] Cannot use file '
           '/tmp/hsperfdata_zimbra/12345 because it is locked by another process (errno = 11)\n')


class JvmReaderTests(unittest.TestCase):
    def parse(self, text):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / 'account.attrs'
            path.write_bytes(text.encode('utf-8'))
            return core.attrs_for_single_object(path)

    def test_exact_first_line_matches_plain_attributes(self):
        data = '# name uno@example.invalid\ncn: Persona\n'
        self.assertEqual(self.parse(WARNING + data), self.parse(data))

    def test_unknown_and_altered_warnings_fail(self):
        for prefix in ('texto inesperado\n', WARNING.replace('errno = 11', 'errno = 13'),
                       WARNING.replace('hsperfdata_zimbra', 'otro'),
                       WARNING.rstrip() + ' texto adicional\n', WARNING + WARNING):
            with self.subTest(prefix=prefix), self.assertRaises(core.RestoreError):
                self.parse(prefix + '# name uno@example.invalid\ncn: Persona\n')

    def test_warning_after_header_fails(self):
        with self.assertRaises(core.RestoreError):
            self.parse('# name uno@example.invalid\n' + WARNING + 'cn: Persona\n')

    def test_warning_in_signature_remains_content(self):
        attrs = self.parse('# name Firma\nzimbraPrefMailSignature: Texto\n' + WARNING)
        self.assertIn(WARNING.rstrip(), attrs[0][1])

    def test_preamble_does_not_accept_malformed_attributes(self):
        with self.assertRaises(core.RestoreError):
            self.parse(WARNING + '# name uno@example.invalid\nlínea inválida\n')

    def test_source_preserves_bytes_and_checksums(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            root = Path(directory) / 'backup'
            backup(root)
            path = root / 'zimbra/accounts/00000001/account.attrs'
            path.write_bytes(WARNING.encode() + path.read_bytes())
            seal(root)
            before = (path.read_bytes(), (root / 'SHA256SUMS').read_bytes())
            self.assertEqual(Source(str(root)).account('00000001')['state'], 'active')
            self.assertEqual(before, (path.read_bytes(), (root / 'SHA256SUMS').read_bytes()))


class JvmPipelineTests(unittest.TestCase):
    def test_failed_run_resumes_with_original_journal(self):
        # Reutiliza el escenario real del motor sin heredar toda la suite.
        case = test_v2.V2Tests()
        case.setUp()
        try:
            path = case.backup_dir / 'zimbra/accounts/00000001/account.attrs'
            path.write_bytes(WARNING.encode() + path.read_bytes())
            seal(case.backup_dir)
            case.source = Source(str(case.backup_dir))
            case.runner.source = case.source
            case.state.save('account:00000001', {
                'status': 'failed', 'stage': 'read',
                'code': 'ATRIBUTOS_ORIGEN_NO_INTERPRETABLES', 'done': [], 'maps': {},
            })
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(case.runner.execute(), 0)
            self.assertEqual(case.state.get('account:00000001')['status'], 'complete')
        finally:
            case.tearDown()
