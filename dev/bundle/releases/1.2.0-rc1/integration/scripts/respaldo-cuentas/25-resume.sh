#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"

[[ "$#" -eq 1 ]] || { printf 'Uso: %s --dry-run|--apply\n' "$0" >&2; exit 2; }
require_value RUN_ID
require_value GPG_RECIPIENT
load_capture_args
case "$1" in
  --dry-run) CAPTURE_ARGS+=(--dry-run) ;;
  --apply) require_go ;;
  *) printf 'Indique --dry-run o --apply.\n' >&2; exit 2 ;;
esac
python3 "$CLI" "${CAPTURE_ARGS[@]}" --resume "$RUN_ID"
