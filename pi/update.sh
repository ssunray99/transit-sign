#!/usr/bin/env bash
# Fetches the latest version of the sign and applies it. Run as root by
# transit-sign-update.service: nightly, after start-up, and from the setup page's
# "Update now" button. git and pip run as the sign's own user.
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OWNER="$(stat -c %U "$APP_DIR")"
as_owner() { runuser -u "$OWNER" -- "$@"; }

# Asked for from the setup page? Clear the request first so it fires only once.
requested=no
if [ -e "$APP_DIR/.update-request" ]; then
  requested=yes
  rm -f "$APP_DIR/.update-request"
fi
uptime_s="$(cut -d. -f1 /proc/uptime)"

updated=no
before="$(as_owner git -C "$APP_DIR" rev-parse HEAD)"
if as_owner git -C "$APP_DIR" pull --ff-only --quiet; then
  after="$(as_owner git -C "$APP_DIR" rev-parse HEAD)"
  if [ "$before" != "$after" ]; then
    updated=yes
    echo "Updated ${before:0:7} -> ${after:0:7}"
    as_owner "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt" || echo "pip install failed; keeping the old packages"
  else
    echo "Already up to date (${after:0:7})"
  fi
else
  echo "git pull failed (offline?); keeping the current version"
fi

# Re-apply the service definitions every time, so changes to them reach the Pi too.
bash "$APP_DIR/pi/services.sh" "$APP_DIR" "$OWNER" || echo "services.sh failed; keeping the current services"

if [ "$updated" = yes ]; then
  systemctl restart transit-sign-app.service
  systemctl restart transit-sign.service
elif [ "$requested" = no ] && [ "$uptime_s" -gt 3600 ]; then
  # Nightly run: a fresh browser once a day keeps a 1 GB Pi from slowing down.
  systemctl restart transit-sign.service
fi
