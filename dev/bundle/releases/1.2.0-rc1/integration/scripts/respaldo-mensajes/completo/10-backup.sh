#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
set -Eeuo pipefail
umask 077
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=common.sh
source "$PHASE_DIR/common.sh"
require_go
require_value GPG_RECIPIENT
args=(--backup-root "$BACKUP_ROOT" --scope "$SCOPE" --components "${COMPONENTS:-all}" --protection gpg --gpg-recipient "$GPG_RECIPIENT")
if [[ "$SCOPE" == days ]]; then args+=(--days "$DAYS"); fi
python3 "$CLI" "${args[@]}"
