#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_go
require_value GPG_RECIPIENT
load_capture_args
python3 "$CLI" "${CAPTURE_ARGS[@]}"
