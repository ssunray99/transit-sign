#!/usr/bin/env bash
# Installs Raspberry Pi OS updates (security fixes included), then restarts the Pi so
# they take effect. Run as root by transit-sign-os-update.timer every other month.
#
# Uses "apt-get upgrade", which never removes packages, and keeps your own copies of
# any changed system config files. Does nothing (and doesn't restart) if there are no
# updates. The outcome goes to .os-update-status, which the setup page's status shows.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATUS="$APP_DIR/.os-update-status"
status() {   # result: up_to_date | installed | failed | offline
  printf 'result=%s\nat=%s\nmessage=%s\n' "$1" "$(date -Iseconds)" "$2" > "$STATUS"
  chmod 644 "$STATUS" 2>/dev/null || true
  echo "$2"
}

# Wait for other package jobs instead of failing; keep existing config files untouched.
APT=(apt-get -q -o DPkg::Lock::Timeout=600
     -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

if ! "${APT[@]}" update; then
  status offline "Couldn't check for system updates (offline?); will try again next time."
  exit 0
fi

count="$("${APT[@]}" -s upgrade | grep -c '^Inst ')"
if [ "$count" -eq 0 ]; then
  status up_to_date "Raspberry Pi OS was already up to date."
  exit 0
fi

echo "Installing $count updates…"
if ! "${APT[@]}" -y upgrade; then
  status failed "Some of $count system updates failed to install; they'll be retried next time."
  exit 1
fi
"${APT[@]}" -y autoremove --purge || true
"${APT[@]}" clean || true   # free space on the SD card

status installed "Installed $count system updates and restarted."
systemctl reboot
