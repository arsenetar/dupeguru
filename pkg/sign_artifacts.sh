#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

set -euo pipefail

if [[ "$#" -ne 1 ]]; then
    echo "Usage: $0 <artifact-directory>" >&2
    exit 2
fi

if [[ -z "${GPG_PRIVATE_KEY:-}" ]]; then
    echo "GPG_PRIVATE_KEY is not set; skipping artifact signatures"
    exit 0
fi

if ! command -v gpg >/dev/null 2>&1; then
    echo "GPG_PRIVATE_KEY is set but gpg is not available" >&2
    exit 1
fi

printf '%s\n' "$GPG_PRIVATE_KEY" | gpg --batch --import

signed_count=0
while IFS= read -r -d '' file; do
    if [[ -n "${GPG_PASSPHRASE:-}" ]]; then
        printf '%s' "$GPG_PASSPHRASE" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --detach-sign --output "${file}.sig" "$file"
    else
        gpg --batch --yes --pinentry-mode loopback --detach-sign --output "${file}.sig" "$file"
    fi
    signed_count=$((signed_count + 1))
done < <(find "$1" -type f ! -name '*.sig' -print0)

if [[ "$signed_count" -eq 0 ]]; then
    echo "No artifacts found to sign in $1" >&2
    exit 1
fi
