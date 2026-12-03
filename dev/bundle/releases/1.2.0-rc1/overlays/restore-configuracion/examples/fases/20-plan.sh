#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_value BACKUP_DIR
python3 "$CLI" plan --backup-dir "$BACKUP_DIR" --scope configuration --plan-dir "$REPORT_DIR" --log-dir "$LOG_DIR"
