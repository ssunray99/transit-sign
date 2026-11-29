#!/usr/bin/env bash
# Installs Raspberry Pi OS updates (security fixes included), then restarts the Pi so
# they take effect. Run as root by transit-sign-os-update.timer every other month.
#
# Uses "apt-get upgrade", which never removes packages, and keeps your own copies of
# any changed system config files. Does nothing (and doesn't restart) if there are no updates.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive

# Wait for other package jobs instead of failing; keep existing config files untouched.
APT=(apt-get -q -o DPkg::Lock::Timeout=600
     -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

if ! "${APT[@]}" update; then
  echo "Couldn't check for updates (offline?); will try again next time."
  exit 0
fi

count="$("${APT[@]}" -s upgrade | grep -c '^Inst ')"
if [ "$count" -eq 0 ]; then
  echo "Raspberry Pi OS is up to date."
  exit 0
fi

echo "Installing $count updates…"
if ! "${APT[@]}" -y upgrade; then
  echo "Some updates failed to install; the sign keeps running. They'll be retried next time."
  exit 1
fi
"${APT[@]}" -y autoremove --purge || true
"${APT[@]}" clean || true   # free space on the SD card

echo "Updates installed. Restarting to finish."
systemctl reboot
