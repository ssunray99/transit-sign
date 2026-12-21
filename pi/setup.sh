#!/usr/bin/env bash
# Turns a Raspberry Pi (written for a Pi 3 on Raspberry Pi OS Lite 64-bit) into a
# dedicated subway countdown sign. It runs the app and shows the board full screen
# on the attached display at every boot. Usually run for you by pi/install.sh.
#
# Run from inside the cloned repo:   bash pi/setup.sh
# Re-running it is safe; it updates everything in place.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
PORT="${PORT:-8000}"
SIGN_URL="${SIGN_URL:-http://127.0.0.1:${PORT}/?lite}"  # "lite": lighter effects for a Pi 3

if [ "$RUN_USER" = "root" ]; then
  echo "Run this as your normal user (it uses sudo where needed), not as root." >&2
  exit 1
fi

echo "==> Installing system packages (a few minutes on a Pi 3)"
sudo apt-get update
sudo apt-get install -y --no-install-recommends python3-venv python3-pip curl git cage fonts-dejavu-core avahi-daemon dnsmasq-base iw
if apt-cache show chromium >/dev/null 2>&1; then
  sudo apt-get install -y --no-install-recommends chromium
else
  sudo apt-get install -y --no-install-recommends chromium-browser
fi

echo "==> Installing the app into ${APP_DIR}/.venv"
python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/pip" install --upgrade pip
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"
chmod +x "${APP_DIR}/pi/update.sh" "${APP_DIR}/pi/services.sh"

# The kiosk user needs the display, GPU and input devices.
sudo usermod -aG video,render,input,tty "$RUN_USER"

# Older installs: the Searcher app used the same port, and an earlier version of this
# script had a plain nightly restart that the update timer replaces.
for old in searcher.service transit-sign-refresh.timer; do
  if [ -f "/etc/systemd/system/$old" ]; then
    echo "==> Turning off $old from an earlier install"
    sudo systemctl disable --now "$old" || true
    sudo rm -f "/etc/systemd/system/$old" "/etc/systemd/system/${old%.timer}.service"
  fi
done

# Raspberry Pi OS with desktop: its login screen would take over the display, so the
# sign replaces it. Undo with: sudo systemctl enable <name> && sudo systemctl disable transit-sign
if [ -L /etc/systemd/system/display-manager.service ]; then
  DM="$(basename "$(readlink -f /etc/systemd/system/display-manager.service)")"
  echo "==> Turning off the desktop (${DM}) so the sign gets the screen"
  echo "    To get the desktop back later: sudo systemctl enable ${DM} && sudo systemctl disable transit-sign && sudo reboot"
  sudo systemctl disable "$DM" || true
fi

echo "==> Writing the services (app, screen, updates)"
sudo env PORT="$PORT" SIGN_URL="$SIGN_URL" bash "${APP_DIR}/pi/services.sh" "$APP_DIR" "$RUN_USER"

echo "==> Keeping the screen on"
CMDLINE=/boot/firmware/cmdline.txt
[ -f "$CMDLINE" ] || CMDLINE=/boot/cmdline.txt
if [ -f "$CMDLINE" ] && ! grep -q "consoleblank=0" "$CMDLINE"; then
  sudo sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi

sudo systemctl set-default graphical.target
sudo systemctl restart transit-sign-app.service

echo
echo "Done. After a reboot the sign starts by itself."
if [ ! -f "${APP_DIR}/config.json" ]; then
  echo "It will show a QR code: scan it with your phone to pick your stations,"
  echo "or open http://$(hostname).local:${PORT}/setup on a phone or computer on the same Wi-Fi."
fi
echo "Logs:   journalctl -u transit-sign-app -u transit-sign -f"
