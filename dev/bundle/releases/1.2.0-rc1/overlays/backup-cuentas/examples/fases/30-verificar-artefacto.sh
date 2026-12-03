#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_value ARTIFACT
python3 "$PHASE_DIR/verificar_integridad.py" file "$ARTIFACT"
