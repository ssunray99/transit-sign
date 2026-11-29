#!/usr/bin/env bash
# One-line install for a Raspberry Pi:
#   curl -fsSL https://raw.githubusercontent.com/ssunray99/transit-sign/main/pi/install.sh | bash
#
# Downloads the sign, sets it up, and reboots. After the reboot the screen shows a
# QR code: scan it with your phone to choose your stations.
#
# Everything is inside main() so bash reads the whole script before running any of
# it, which keeps "curl | bash" safe from half-downloaded scripts.
set -euo pipefail

main() {
  local repo="https://github.com/ssunray99/transit-sign.git"
  local dir="${TRANSIT_SIGN_DIR:-$HOME/transit-sign}"

  if [ "$(id -u)" = "0" ]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
  fi

  echo "==> Getting the transit sign"
  if ! command -v git >/dev/null 2>&1; then
    sudo apt-get update </dev/null
    sudo apt-get install -y git </dev/null
  fi
  if [ -d "$dir/.git" ]; then
    git -C "$dir" pull --ff-only origin stable </dev/null 2>/dev/null || git -C "$dir" pull --ff-only </dev/null
  else
    # Start from the latest tested version; fall back to main if there isn't one yet.
    git clone --branch stable "$repo" "$dir" </dev/null 2>/dev/null || git clone "$repo" "$dir" </dev/null
  fi

  bash "$dir/pi/setup.sh" </dev/null

  echo
  echo "All set. Restarting in 10 seconds…"
  echo "After the restart the screen shows a QR code. Scan it with your phone to pick your stations."
  sleep 10
  sudo reboot
}

main "$@"
