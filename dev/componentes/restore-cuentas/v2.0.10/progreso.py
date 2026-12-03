"""Contexto operativo privado y avisos de espera; nunca recibe argumentos de Zimbra."""
from contextlib import contextmanager
import threading
import time


class Progress:
    """Serializa eventos y presenta solo metadatos internos seleccionados en consola."""
    def __init__(self, sink):
        self.sink = sink
        self.context = {}
        self.emails = {}
        self.operation_number = 0
        self.lock = threading.RLock()

    def __call__(self, event, **fields):
        """Enriquece procesos con fase/objeto y vacía cada línea visible inmediatamente."""
        with self.lock:
            if event == 'fase_inicio':
                self.context = {'pipeline_phase': fields['phase']}
            if event == 'contexto_operativo':
                self.context = {'pipeline_phase': fields['phase'],
                                **{key: fields[key] for key in ('object_id', 'kind', 'current', 'total') if key in fields}}
            if event == 'comando_inicio':
                self.operation_number += 1
                self.context.update(operation=fields['operation'], operation_id=self.operation_number)
            row = {**self.context, **fields}
            if row.get('kind') == 'account' and row.get('object_id') in self.emails:
                row['email'] = self.emails[row['object_id']]
            self.sink(event, **row)
            if event in {'fase_inicio', 'fase_fin'}:
                print('Fase {}: {}'.format('inicio' if event == 'fase_inicio' else 'fin', fields['phase']) + (' | estado=' + fields['status'] if 'status' in fields else ''), flush=True)
            elif event == 'progreso_objeto':
                print('{} {}/{} | ID {} | {}'.format(row['pipeline_phase'], row['current'], row['total'],
                                                     row['object_id'], fields['status']) + (' | email=' + row['email'] if row.get('email') else ''), flush=True)
            elif event == 'cuenta_fin':
                print('Cuenta ID={} | email={} | resultado={}'.format(row['object_id'], row.get('email', 'no_disponible'), fields['status']), flush=True)
            elif event == 'objeto_error':
                print('Fallo | fase={} | ID={} | código={}'.format(
                    row.get('pipeline_phase', fields.get('phase', '-')), row.get('object_id', '-'),
                    fields['reason_code']) + (' | email=' + row['email'] if row.get('email') else ''), flush=True)
            elif event == 'proceso_espera':
                print('Esperando respuesta | fase={} | ID={} | operación={} | {} s transcurridos'.format(
                    row.get('pipeline_phase', row.get('phase', 'consulta')), row.get('object_id', '-'),
                    row.get('operation', '-'), fields['duration_ms'] // 1000), flush=True)


@contextmanager
def waiting(event, phase, started, interval=15.0):
    """Emite espera periódica durante una operación; termina el hilo incluso ante fallo."""
    stop = threading.Event()
    failures = []

    def observe():
        """Solo reloj y evento, sin procesos ni lecturas del servidor."""
        while not stop.wait(interval):
            try:
                event('proceso_espera', phase=phase, duration_ms=int((time.monotonic() - started) * 1000))
            except Exception as exc:
                failures.append(exc)
                return

    thread = threading.Thread(target=observe, name='restore-progreso', daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
    if failures:
        raise failures[0]
