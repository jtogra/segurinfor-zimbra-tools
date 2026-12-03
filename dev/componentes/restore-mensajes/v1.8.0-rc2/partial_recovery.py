# SPDX-License-Identifier: MPL-2.0
"""Recuperación explícita de cuentas OK; no altera metadatos del backup."""


def validate_global(engine, root, manifest):
    """Exigir snapshot final coherente de 2.5.x; rechazar ejecución en curso."""
    state_path = root / "RUN_STATE"
    engine.require_regular_file(state_path, 1024)
    state = state_path.read_text(encoding="utf-8").strip()
    if state not in ("complete", "partial", "interrupted"):
        raise engine.RestoreError("Recuperación OK requiere backup detenido; RUN_STATE no admisible")
    count, successful, pending = (manifest.get(key) for key in ("accounts", "successful", "pending"))
    if (any(type(value) is not int for value in (count, successful, pending)) or count < 1
            or not 0 <= successful <= count or pending != count - successful):
        raise engine.RestoreError("Conteos globales incoherentes para recuperación OK")
    capture = manifest.get("capture_status")
    if capture not in ("complete", "partial") or (capture == "complete" and pending):
        raise engine.RestoreError("capture_status contradice las cuentas incompletas")
    if (state == "complete") != (capture == "complete"):
        raise engine.RestoreError("RUN_STATE contradice capture_status")
    if capture == "partial" and pending == 0:
        summary = manifest.get("requested_accounts", {})
        requested = summary.get("not_included") if isinstance(summary, dict) else None
        if type(requested) is not int or requested <= 0:
            raise engine.RestoreError("Backup parcial sin cuentas pendientes ni exclusiones declaradas")


def classify(engine, root, manifest, accounts):
    """Leer estados/markers con límites, contar OK y generar huella de elegibilidad."""
    records = {}
    for row in accounts:
        state = root / "estado/cuentas" / (row["id"] + ".tsv")
        marker = root / "estado/cuentas" / (row["id"] + ".ok")
        item = {"account_id": row["id"], "account": row["account"], "state": "pending",
                "reason": "missing-state", "state_sha256": None, "marker_sha256": None}
        for path in (state, marker):
            if path.is_symlink():
                raise engine.RestoreError("Estado o marcador no puede ser enlace simbólico")
            try:
                path.resolve().relative_to(root)
            except ValueError:
                raise engine.RestoreError("Estado fuera de la raíz del backup")
        if state.exists():
            engine.require_regular_file(state, 1024 * 1024)
            lines = state.read_text(encoding="utf-8").splitlines()
            status = lines[0].split("\t")[0].lower() if lines else ""
            if status not in ("ok", "failed", "pending", "invalid"):
                raise engine.RestoreError("Estado de cuenta inválido: {}".format(row["id"]))
            item.update(state=status, reason="backup-" + status, state_sha256=engine.sha256_file(state))
        if marker.exists():
            engine.require_regular_file(marker, 1024)
            item["marker_sha256"] = engine.sha256_file(marker)
        if item["state"] == "ok" and item["marker_sha256"] is None:
            raise engine.RestoreError("Cuenta declarada OK sin marcador: {}".format(row["id"]))
        records[row["id"]] = item
    if len(accounts) != manifest["accounts"] or sum(r["state"] == "ok" for r in records.values()) != manifest["successful"]:
        raise engine.RestoreError("Estados de cuentas contradicen los conteos del manifest")
    return records


def verification_paths(catalog, records, accounts):
    """Omitir únicamente artefactos de cuentas explícitamente no OK; globales se verifican."""
    excluded_prefixes = []
    excluded_states = set()
    for row in accounts:
        if records[row["id"]]["state"] != "ok":
            excluded_prefixes.append("dominios/{}/usuarios/{}/".format(row["domain"], row["user_path_id"]))
            excluded_states.update(("estado/cuentas/" + row["id"] + suffix for suffix in (".tsv", ".ok")))
    return {name for name in catalog if name not in excluded_states and
            not any(name.startswith(prefix) for prefix in excluded_prefixes)}


def exclusions(backup, selected):
    """Declarar cuentas del inventario fuera del plan, distinguiendo no OK/no seleccionadas."""
    chosen = {row["id"] for row in selected}
    records = backup.get("recovery_records", {})
    result = []
    for row in backup["accounts"]:
        if row["id"] in chosen:
            continue
        source = records.get(row["id"], {})
        reason = source.get("reason", "backup-incomplete") if not backup["account_status"][row["id"]]["ok"] else "not-selected"
        result.append({"account_id": row["id"], "source_account": row["account"],
                       "backup_state": "ok" if backup["account_status"][row["id"]]["ok"] else source.get("state", "unknown"), "reason": reason,
                       "restore_status": "excluded"})
    return result
