#!/usr/bin/env bash
# Turns a Raspberry Pi (written for a Pi 3 on Raspberry Pi OS Lite 64-bit) into a
# dedicated subway countdown sign. It runs the app locally and shows the board
# full screen on the attached display at every boot.
#
# Run from inside the cloned repo:   bash pi/setup.sh
# Re-running it is safe; it updates everything in place.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
PORT="${PORT:-8000}"
# Pi 3 has 1 GB of RAM: "lite" turns off the glow and dot overlay so Chromium keeps up.
SIGN_URL="${SIGN_URL:-http://127.0.0.1:${PORT}/?lite}"

if [ "$RUN_USER" = "root" ]; then
  echo "Run this as your normal user (it uses sudo where needed), not as root." >&2
  exit 1
fi
if [ ! -f "${APP_DIR}/config.json" ]; then
  echo "Note: no config.json yet, so the sign will show the example stations."
  echo "      Copy config.example.json to config.json and edit it, then restart the sign."
fi

echo "==> Installing system packages (a few minutes on a Pi 3)"
sudo apt-get update
sudo apt-get install -y --no-install-recommends python3-venv python3-pip curl cage fonts-dejavu-core
if apt-cache show chromium >/dev/null 2>&1; then
  sudo apt-get install -y --no-install-recommends chromium
else
  sudo apt-get install -y --no-install-recommends chromium-browser
fi
CHROMIUM="$(command -v chromium || command -v chromium-browser)"

echo "==> Installing the app into ${APP_DIR}/.venv"
python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/pip" install --upgrade pip
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

# The kiosk user needs the display, GPU and input devices.
sudo usermod -aG video,render,input,tty "$RUN_USER"

# An older install from the Searcher repo used port 8000 too.
if systemctl list-unit-files searcher.service >/dev/null 2>&1 && [ -f /etc/systemd/system/searcher.service ]; then
  echo "==> Turning off the old Searcher service (it used the same port)"
  sudo systemctl disable --now searcher.service || true
fi

echo "==> Writing the app service"
sudo tee /etc/systemd/system/transit-sign-app.service >/dev/null <<EOF
[Unit]
Description=Transit sign app (serves the board)
After=network-online.target
Wants=network-online.target

[Service]
User=${RUN_USER}
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/uvicorn transit_sign.app:app --host 127.0.0.1 --port ${PORT}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

echo "==> Writing the kiosk service (Chromium full screen on the display)"
sudo tee /etc/systemd/system/transit-sign.service >/dev/null <<EOF
[Unit]
Description=Transit sign kiosk on the attached display
After=transit-sign-app.service systemd-user-sessions.service network-online.target
Wants=transit-sign-app.service network-online.target
Conflicts=getty@tty1.service

[Service]
User=${RUN_USER}
PAMName=login
TTYPath=/dev/tty1
StandardInput=tty
StandardOutput=journal
StandardError=journal
UtmpIdentifier=tty1
UtmpMode=user
# Wait (up to 2 min) for the app before opening the page.
ExecStartPre=/bin/sh -c 'for i in \$\$(seq 60); do curl -sf http://127.0.0.1:${PORT}/ >/dev/null && exit 0; sleep 2; done; exit 0'
ExecStart=/usr/bin/cage -d -- ${CHROMIUM} --kiosk --incognito --noerrdialogs --disable-infobars \\
  --no-first-run --disable-session-crashed-bubble --disable-features=Translate \\
  --check-for-update-interval=31536000 --password-store=basic --ozone-platform=wayland \\
  "${SIGN_URL}"
Restart=always
RestartSec=5

[Install]
WantedBy=graphical.target
EOF

echo "==> Keeping the screen on"
CMDLINE=/boot/firmware/cmdline.txt
[ -f "$CMDLINE" ] || CMDLINE=/boot/cmdline.txt
if [ -f "$CMDLINE" ] && ! grep -q "consoleblank=0" "$CMDLINE"; then
  sudo sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi

echo "==> Restarting Chromium every night at 4am (keeps a 1 GB Pi from slowing down over weeks)"
sudo tee /etc/systemd/system/transit-sign-refresh.service >/dev/null <<'EOF'
[Unit]
Description=Restart the transit sign kiosk

[Service]
Type=oneshot
ExecStart=/bin/systemctl restart transit-sign.service
EOF
sudo tee /etc/systemd/system/transit-sign-refresh.timer >/dev/null <<'EOF'
[Unit]
Description=Nightly restart of the transit sign kiosk

[Timer]
OnCalendar=*-*-* 04:00:00

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl set-default graphical.target
sudo systemctl enable transit-sign-app.service transit-sign.service transit-sign-refresh.timer
sudo systemctl restart transit-sign-app.service

echo
echo "Done. Reboot to start the sign:   sudo reboot"
echo "Check the app:    curl -s http://127.0.0.1:${PORT}/api/arrivals | head -c 300"
echo "Logs:             journalctl -u transit-sign-app -u transit-sign -f"
