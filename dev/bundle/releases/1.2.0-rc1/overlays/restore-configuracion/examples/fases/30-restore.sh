#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_go
for variable in BACKUP_DIR PLAN_FILE PLAN_HASH CHECKPOINT_ID APPROVER WINDOW_ID; do require_value "$variable"; done
python3 "$CLI" restore --backup-dir "$BACKUP_DIR" --scope configuration --approved-plan "$PLAN_FILE" --approved-plan-sha256 "$PLAN_HASH" --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID" --work-root "$WORK_ROOT" --journal "$WORK_ROOT/configuracion.jsonl" --log-dir "$LOG_DIR" --stop-after-errors 1 --max-changes "$MAX_CHANGES"
