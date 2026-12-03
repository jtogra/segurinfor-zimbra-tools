"""Resultados de migración y emails ficticios autorizados; sin servidor."""
import contextlib
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from consolidado import outcome, rows_for, markdown_table
from progreso import Progress


class MemoryState:
    """Journal ficticio mínimo para probar clasificación sin permisos del sistema."""
    def __init__(self, record):
        self.objects = {'account:00000001': record}

    def get(self, key):
        """Devuelve el registro solicitado del caso de prueba."""
        return self.objects[key]


class ConsolidatedTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {'selected_ids': ['00000001'], 'job': {'restore_password_hashes': True}}
        self.emails = {'00000001': 'persona@example.invalid'}
        self.state = MemoryState({'status': 'complete', 'uuid': 'fixture', 'done': ['hash', 'final'], 'final_state': 'active'})

    def test_completed_with_incidents_has_distinct_result(self):
        self.state.objects['account:00000001']['status'] = 'credential_pending'
        self.assertEqual(outcome(True, self.state, []), 'completa_con_novedades')
        self.assertEqual(outcome(False, self.state, []), 'incompleta')

    def test_clean_and_conflicted_closures(self):
        self.assertEqual(outcome(True, self.state, []), 'completa')
        self.assertEqual(outcome(True, self.state, [{'code': 'fixture'}]), 'completa_con_novedades')

    def test_hash_verified_is_described_without_secret(self):
        row = rows_for(self.manifest, self.state, self.emails)[0]
        self.assertEqual(row['email'], self.emails['00000001'])
        self.assertEqual(row['creacion'], 'creada')
        self.assertEqual(row['estado_cuenta'], 'active')
        self.assertEqual(row['password_origen'], 'origen_verificada')
        self.assertNotIn('userPassword', markdown_table([row]))

    def test_absent_hash_and_identity_both_reported(self):
        self.state.objects['account:00000001'].update(status='credential_pending', credential_missing=True,
            identity_pending=[{'identity': 1}], done=[], final_state='locked', code='HASH_ORIGEN_AUSENTE')
        row = rows_for(self.manifest, self.state, self.emails)[0]
        self.assertEqual(row['password_origen'], 'ausente_en_respaldo')
        self.assertIn('IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION', row['notas'])

    def test_existing_account_does_not_claim_password_or_state(self):
        self.state.objects['account:00000001'] = {'status': 'skipped', 'done': []}
        row = rows_for(self.manifest, self.state, self.emails)[0]
        self.assertEqual(row['creacion'], 'existente_omitida')
        self.assertEqual(row['password_origen'], 'no_modificada')
        self.assertEqual(row['estado_cuenta'], 'no_verificado')

    def test_failed_creation_does_not_claim_account_created(self):
        self.state.objects['account:00000001'] = {'status': 'failed', 'intent': True, 'done': [], 'code': 'account.INVALID_PASSWORD'}
        row = rows_for(self.manifest, self.state, self.emails)[0]
        self.assertEqual(row['creacion'], 'creacion_no_confirmada')
        self.assertEqual(row['estado_cuenta'], 'no_verificado')
        self.assertIn('account.INVALID_PASSWORD', row['notas'])

    def test_email_context_only_for_account_not_list(self):
        rows = []
        progress = Progress(lambda event, **fields: rows.append(fields))
        progress.emails = self.emails
        with contextlib.redirect_stdout(io.StringIO()) as screen:
            progress('contexto_operativo', phase='cuentas', object_id='00000001', kind='account')
            progress('cuenta_fin', object_id='00000001', status='complete')
            progress('contexto_operativo', phase='listas', object_id='00000001', kind='list')
        self.assertIn(self.emails['00000001'], screen.getvalue())
        self.assertEqual(rows[1]['email'], self.emails['00000001'])
        self.assertNotIn('email', rows[-1])

    def test_verify_drift_is_visible_without_changing_historical_journal(self):
        self.manifest['last_conflicts'] = [{'id': '00000001', 'kind': 'account', 'code': 'HASH_NO_COINCIDE'}]
        row = rows_for(self.manifest, self.state, self.emails)[0]
        self.assertEqual(row['password_origen'], 'discrepancia_detectada')
        self.assertIn('HASH_NO_COINCIDE', row['notas'])
        self.assertEqual(self.state.get('account:00000001')['status'], 'complete')

    def test_markdown_escapes_cells(self):
        row = rows_for(self.manifest, self.state, self.emails)[0]
        row['notas'] = '<dato>|otra\nfila'
        text = markdown_table([row])
        self.assertIn('&lt;dato&gt;&#124;otra fila', text)


if __name__ == '__main__':
    unittest.main()
