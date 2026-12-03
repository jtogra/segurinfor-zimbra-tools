"""Tabla operativa con emails autorizados; no lee ni publica secretos."""
from infraestructura import csv_report, atomic_text

FIELDS = ['id', 'email', 'creacion', 'estado_cuenta', 'password_origen', 'resultado', 'notas']


def outcome(finished, state, conflicts):
    """Clasifica cierre real del recorrido sin reinterpretar interrupciones como éxito."""
    if not finished:
        return 'incompleta'
    incidents = any(record.get('status') in {'failed', 'credential_pending', 'identity_pending'}
                    for record in state.objects.values())
    return 'completa_con_novedades' if incidents or conflicts else 'completa'


def rows_for(manifest, state, emails):
    """Combina evidencias del journal con inventario validado; no presume estado online."""
    rows = []
    for object_id in manifest['selected_ids']:
        record = state.get('account:' + object_id)
        status = record.get('status', 'pending')
        created = ('creada' if record.get('uuid') else
                   'existente_omitida' if status == 'skipped' else
                   'creacion_no_confirmada' if record.get('intent') else 'no_creada')
        if status == 'skipped':
            password = 'no_modificada'
        elif record.get('credential_missing'):
            password = 'ausente_en_respaldo'
        elif 'hash' in record.get('done', []):
            password = 'origen_verificada'
        elif manifest.get('job', {}).get('restore_password_hashes'):
            password = 'pendiente_o_no_verificada'
        else:
            password = 'no_solicitada'
        account_state = record.get('final_state') or ('locked' if record.get('uuid') and
                         status != 'created_unverified' else 'no_verificado')
        if status == 'failed':
            account_state = 'no_verificado'
        notes = [record['code']] if record.get('code') else []
        notes.extend(item['code'] for item in manifest.get('last_conflicts', [])
                     if item.get('id') == object_id and item.get('kind') == 'account')
        if 'HASH_NO_COINCIDE' in notes:
            password = 'discrepancia_detectada'
        if any(code in notes for code in ('ESTADO_FINAL_CAMBIO', 'UUID_PROPIEDAD_CAMBIO', 'COS_CUENTA_CAMBIO')):
            account_state = 'no_verificado'
        if record.get('credential_missing') and 'HASH_ORIGEN_AUSENTE' not in notes:
            notes.append('HASH_ORIGEN_AUSENTE')
        if record.get('identity_pending'):
            notes.append('IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION')
        if status == 'skipped':
            notes.append('CUENTA_EXISTENTE_NO_MODIFICADA_ESTADO_NO_VERIFICADO')
        rows.append(dict(zip(FIELDS, [object_id, emails.get(object_id, 'no_disponible'), created,
                                     account_state, password, status, '; '.join(dict.fromkeys(notes))])))
    return rows


def markdown_table(rows):
    """Escapa delimitadores para que los valores no alteren la tabla de Markdown."""
    def cell(value):
        """Normaliza una celda sin permitir HTML ni saltos que rompan la tabla."""
        return str(value).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('|', '&#124;').replace('\n', ' ').replace('\r', ' ')
    return '\n'.join(['| ' + ' | '.join(FIELDS) + ' |', '| ' + ' | '.join(['---'] * len(FIELDS)) + ' |'] +
                     ['| ' + ' | '.join(cell(row[field]) for field in FIELDS) + ' |' for row in rows]) + '\n'


def consolidated_report(directory, manifest, state, emails):
    """Escribe CSV/Markdown privados y devuelve filas para la tabla final de consola."""
    rows = rows_for(manifest, state, emails)
    csv_report(directory / 'consolidado-cuentas.csv', FIELDS, rows)
    text = '# Consolidado de restauración de cuentas\n\nResultado operativo: ' + manifest.get('resultado_operativo', 'sin_clasificar').replace('_', ' ')
    text += '\n\nEstado según journal; no sustituye verify, autenticación ni prueba de correo.\n\n'
    atomic_text(directory / 'consolidado-cuentas.md', text + markdown_table(rows))
    return rows
