#!/usr/bin/env bash
# Nightly: fetch the latest version of the sign, then restart it with a fresh browser.
# Run by transit-sign-update.timer as root; git runs as the sign's own user.
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OWNER="$(stat -c %U "$APP_DIR")"
as_owner() { runuser -u "$OWNER" -- "$@"; }

before="$(as_owner git -C "$APP_DIR" rev-parse HEAD)"
if as_owner git -C "$APP_DIR" pull --ff-only --quiet; then
  after="$(as_owner git -C "$APP_DIR" rev-parse HEAD)"
  if [ "$before" != "$after" ]; then
    echo "Updated ${before:0:7} -> ${after:0:7}"
    as_owner "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt" || echo "pip install failed; keeping the old packages"
    systemctl restart transit-sign-app.service
  fi
else
  echo "git pull failed (offline?); keeping the current version"
fi

# A fresh browser once a day keeps a 1 GB Pi from slowing down over weeks.
systemctl restart transit-sign.service
