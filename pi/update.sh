#!/usr/bin/env bash
# Fetches the latest *tested* version of the sign and applies it, safely. Run as root by
# transit-sign-update.service: nightly, after start-up, and from the setup page's
# "Update now" button. git and pip run as the sign's own user.
#
# Safety:
#  - Installs only the "stable" branch, which GitHub moves forward only after the tests
#    pass (see .github/workflows/tests.yml).
#  - After updating, checks that the sign still answers. If it doesn't, goes back to the
#    previous version and remembers the bad one so it isn't tried again.
#  - Writes the outcome to .update-status, which the setup page shows.
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OWNER="$(stat -c %U "$APP_DIR")"
PORT="${PORT:-8000}"
BRANCH="${SIGN_BRANCH:-stable}"
HEALTH_TRIES="${HEALTH_TRIES:-45}"   # 2 s apart: up to 90 s for the app to come back
STATUS="$APP_DIR/.update-status"
BAD="$APP_DIR/.update-bad"
as_owner() { runuser -u "$OWNER" -- "$@"; }
short() { as_owner git -C "$APP_DIR" rev-parse --short "$1" 2>/dev/null; }

# result: ok | up_to_date | rolled_back | skipped | offline | waiting
status() {
  printf 'result=%s\nat=%s\nversion=%s\nmessage=%s\n' "$1" "$(date -Iseconds)" "$(short HEAD)" "$2" \
    | as_owner tee "$STATUS" >/dev/null
  echo "$2"
}

# The app is up and every page answers. /api/arrivals runs the board code itself, so a
# version that starts but breaks while building the board also counts as broken.
healthy() {
  for _ in $(seq "$HEALTH_TRIES"); do
    if curl -sf -o /dev/null --max-time 5 "http://127.0.0.1:${PORT}/" &&
       curl -sf -o /dev/null --max-time 5 "http://127.0.0.1:${PORT}/api/version" &&
       curl -sf -o /dev/null --max-time 40 "http://127.0.0.1:${PORT}/api/arrivals"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

apply_current() {   # packages + services for whatever version is checked out, then restart the app
  as_owner "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt" || return 1
  bash "$APP_DIR/pi/services.sh" "$APP_DIR" "$OWNER" || return 1
  systemctl restart transit-sign-app.service
}

# Asked for from the setup page? Clear the request first so it fires only once.
requested=no
if [ -e "$APP_DIR/.update-request" ]; then
  requested=yes
  rm -f "$APP_DIR/.update-request"
fi
uptime_s="$(cut -d. -f1 /proc/uptime)"

before="$(as_owner git -C "$APP_DIR" rev-parse HEAD)"
updated=no
# A copy of the project without the tests workflow has no "stable" branch: use main there.
as_owner git -C "$APP_DIR" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1
if [ $? -eq 2 ]; then
  echo "No '$BRANCH' branch on GitHub; using main."
  BRANCH=main
fi
if ! as_owner git -C "$APP_DIR" fetch --quiet origin "$BRANCH" 2>/dev/null; then
  status offline "Couldn't reach GitHub (offline?); keeping version $(short HEAD)."
  target=""
else
  target="$(as_owner git -C "$APP_DIR" rev-parse FETCH_HEAD)"
fi

if [ -z "$target" ]; then
  :
elif [ "$target" = "$before" ]; then
  status up_to_date "Up to date (version $(short HEAD))."
elif [ -f "$BAD" ] && grep -qx "$target" "$BAD"; then
  status skipped "Version $(short "$target") broke the sign before, so it was skipped. Keeping $(short HEAD)."
elif ! as_owner git -C "$APP_DIR" merge-base --is-ancestor "$before" "$target"; then
  status waiting "This sign is ahead of the latest tested version; waiting for the next one."
else
  as_owner git -C "$APP_DIR" merge --ff-only --quiet "$target"
  echo "Updating $(short "$before") -> $(short "$target")"
  if apply_current && healthy; then
    updated=yes
    status ok "Updated to version $(short HEAD)."
  else
    echo "Version $(short "$target") didn't work; going back to $(short "$before")."
    as_owner git -C "$APP_DIR" reset --hard --quiet "$before"
    echo "$target" | as_owner tee -a "$BAD" >/dev/null
    apply_current || echo "Couldn't fully restore the previous version; see the log above."
    updated=yes   # the kiosk still needs a fresh browser either way
    status rolled_back "Version $(short "$target") didn't work, so the sign went back to $(short HEAD)."
  fi
fi

# No new version: still re-apply the service definitions, so changes to them stick.
if [ "$updated" = no ]; then
  bash "$APP_DIR/pi/services.sh" "$APP_DIR" "$OWNER" || echo "services.sh failed; keeping the current services"
fi

if [ "$updated" = yes ]; then
  systemctl restart transit-sign.service
elif [ "$requested" = no ] && [ "$uptime_s" -gt 3600 ]; then
  # Nightly run: a fresh browser once a day keeps a 1 GB Pi from slowing down.
  systemctl restart transit-sign.service
fi
