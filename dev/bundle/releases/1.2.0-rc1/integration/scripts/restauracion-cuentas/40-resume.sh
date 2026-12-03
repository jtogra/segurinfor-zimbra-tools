#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_value JOB
require_go
require_value RUN_ID
python3 "$CLI" resume --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
