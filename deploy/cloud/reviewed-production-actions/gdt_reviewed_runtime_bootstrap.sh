#!/usr/bin/env bash
# Nonactivated reviewed production candidate: no acquisition, provider access,
# upload, secrets or release. Caller must separately provision exact archive.
set -Eeuo pipefail
umask 077
test "$(id -u)" -ne 0 && test "$(uname -s)" = Linux && test "$(uname -m)" = x86_64 || exit 3
base="${RUNNER_TEMP:?}"
input="$base/gdt-reviewed-runtime-input"
archive="$input/GDT-offline-Python3.12.16-linux-x86_64.zip"
expected=04e987c7c764a00ee27ceb2fc9fa553d249da16a955c1687083cf9e2f23e8db5
if [ ! -d "$input" ] || [ -L "$input" ] || [ ! -f "$archive" ] || [ -L "$archive" ] || [ "$(stat -c %s -- "$archive")" != 121090547 ]; then
  echo "REVIEWED_RUNTIME_EXACT_INPUT_NOT_PROVISIONED"; exit 3
fi
if ! printf '%s  %s\n' "$expected" "$archive" | sha256sum --status -c -; then
  echo "REVIEWED_RUNTIME_PIN_MISMATCH"; exit 3
fi
# Archive is already independently hash pinned and reviewed; never unzip an
# arbitrary supplied file or alter system/tool-cache interpreter.
work="$(mktemp -d "$base/gdt-reviewed-python-XXXXXXXX")"
mkdir -m 700 "$work/package"
unzip -q "$archive" -d "$work/package"
(cd "$work/package" && sh install.sh "$work/runtime")
py="$work/runtime/python/bin/python3.12"
test -x "$py"
"$py" -I -B -c 'import sys; assert sys.version_info[:3] == (3,12,16)'
"$py" -I -B "$work/package/verify.py"
"$py" -I -B -m pip check
"$py" -I -B -c 'import importlib.metadata as m; from pathlib import Path; req=[s.split("==") for s in Path("requirements.lock").read_text().splitlines() if s and not s.startswith("#")]; assert len(req)==7 and all(m.version(k)==v for k,v in req)'
# GitHub-managed environment only; path is not a credential. No data reads,
# dispatch, claim or transaction occur in this bootstrap.
printf 'GDT_REVIEWED_PYTHON=%s\n' "$py" >> "${GITHUB_ENV:?}"
