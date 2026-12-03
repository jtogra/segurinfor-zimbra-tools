"""Visibilidad y redacción con eventos ficticios; sin Zimbra real."""
import contextlib
import io
from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from progreso import Progress, waiting


class ProgressTests(unittest.TestCase):
    def test_context_and_operation_are_attached_without_arguments(self):
        rows = []
        progress = Progress(lambda event, **fields: rows.append((event, fields)))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            progress('fase_inicio', phase='finalizar_cuentas')
            progress('contexto_operativo', phase='finalizar_cuentas', object_id='00000001', kind='account', current=1, total=2)
            progress('progreso_objeto', status='ready')
            progress('comando_inicio', operation='ga')
            progress('proceso_fin', phase='consulta', returncode=0, duration_ms=4500)
        row = rows[-1][1]
        self.assertEqual(row['pipeline_phase'], 'finalizar_cuentas')
        self.assertEqual(row['object_id'], '00000001')
        self.assertEqual(row['operation'], 'ga')
        self.assertEqual(row['operation_id'], 1)
        self.assertIn('finalizar_cuentas 1/2 | ID 00000001', output.getvalue())
        self.assertNotIn('@', output.getvalue())

    def test_phase_change_clears_previous_object(self):
        rows = []
        progress = Progress(lambda event, **fields: rows.append(fields))
        with contextlib.redirect_stdout(io.StringIO()):
            progress('contexto_operativo', phase='cuentas', object_id='00000001')
            progress('fase_inicio', phase='generar_reportes')
        self.assertNotIn('object_id', rows[-1])

    def test_wait_is_periodic_and_stops_on_exit(self):
        seen = threading.Event()
        rows = []
        def event(label, **fields):
            """Captura únicamente campos controlados para sincronizar la prueba."""
            rows.append((label, fields))
            seen.set()
        with waiting(event, 'consulta', time.monotonic(), interval=0.01):
            self.assertTrue(seen.wait(1))
        count = len(rows)
        time.sleep(0.03)
        self.assertEqual(len(rows), count)
        self.assertEqual(rows[0][0], 'proceso_espera')
        self.assertFalse(any(thread.name == 'restore-progreso' for thread in threading.enumerate()))

    def test_wait_log_failure_propagates(self):
        called = threading.Event()
        def failure(*args, **kwargs):
            """Falla ficticia del destino del log, sin mensajes arbitrarios."""
            called.set()
            raise OSError('fixture')
        with self.assertRaises(OSError):
            with waiting(failure, 'consulta', time.monotonic(), interval=0.01):
                self.assertTrue(called.wait(1))

    def test_wait_does_not_mask_original_exception(self):
        with self.assertRaisesRegex(ValueError, 'fixture'):
            with waiting(lambda *args, **kwargs: None, 'consulta', time.monotonic()):
                raise ValueError('fixture')

    def test_wait_message_identifies_wait_not_server_health(self):
        progress = Progress(lambda *args, **kwargs: None)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            progress('contexto_operativo', phase='listas_miembros', object_id='00000002')
            progress('comando_inicio', operation='adlm')
            progress('proceso_espera', phase='batch', duration_ms=15000)
        self.assertIn('Esperando respuesta', output.getvalue())
        self.assertIn('listas_miembros', output.getvalue())
        self.assertIn('15 s', output.getvalue())


if __name__ == '__main__':
    unittest.main()
