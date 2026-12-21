#!/usr/bin/env bash
# Writes and enables the sign's systemd services. Run as root, by setup.sh at install
# time and by update.sh after every update, so changes here reach existing signs.
#
#   sudo bash pi/services.sh APP_DIR USER
set -euo pipefail

APP_DIR="$1"
RUN_USER="$2"
PORT="${PORT:-8000}"
# Pi 3 has 1 GB of RAM: "lite" turns off the glow and dot overlay so Chromium keeps up.
SIGN_URL="${SIGN_URL:-http://127.0.0.1:${PORT}/?lite}"
CHROMIUM="$(command -v chromium || command -v chromium-browser || echo /usr/bin/chromium)"
UNITS="${SYSTEMD_UNIT_DIR:-/etc/systemd/system}"  # overridable for testing

cat > "$UNITS/transit-sign-app.service" <<EOF
[Unit]
Description=Transit sign app (serves the board and the setup page)
After=network-online.target
Wants=network-online.target

[Service]
User=${RUN_USER}
WorkingDirectory=${APP_DIR}
Environment=PORT=${PORT}
# Listens on the home network so the setup page can be opened from your phone.
ExecStart=${APP_DIR}/.venv/bin/uvicorn transit_sign.app:app --host 0.0.0.0 --port ${PORT}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

cat > "$UNITS/transit-sign.service" <<EOF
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

cat > "$UNITS/transit-sign-update.service" <<EOF
[Unit]
Description=Update the transit sign
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=${APP_DIR}/pi/update.sh
EOF

# Nightly, and a few minutes after every start-up: unplugging and replugging the Pi
# is enough to get the latest version.
cat > "$UNITS/transit-sign-update.timer" <<'EOF'
[Unit]
Description=Update the transit sign nightly and after start-up

[Timer]
OnCalendar=*-*-* 04:00:00
RandomizedDelaySec=15min
OnBootSec=3min
Persistent=true

[Install]
WantedBy=timers.target
EOF

# The "Update now" button on the setup page creates this file; this starts the update.
cat > "$UNITS/transit-sign-update.path" <<EOF
[Unit]
Description=Start a transit sign update when asked from the setup page

[Path]
PathExists=${APP_DIR}/.update-request
Unit=transit-sign-update.service

[Install]
WantedBy=multi-user.target
EOF

# Wi-Fi: keep an eye on the connection and run a setup hotspot when there's none
# (pi/wifi.sh watch), and apply networks added from the phone's Wi-Fi page (wifi.sh apply).
cat > "$UNITS/transit-sign-wifi.service" <<EOF
[Unit]
Description=Transit sign Wi-Fi watcher and setup hotspot
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
ExecStart=/bin/bash ${APP_DIR}/pi/wifi.sh watch
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

cat > "$UNITS/transit-sign-wifi-apply.service" <<EOF
[Unit]
Description=Apply a Wi-Fi network added from the sign's Wi-Fi page

[Service]
Type=oneshot
ExecStart=/bin/bash ${APP_DIR}/pi/wifi.sh apply
EOF

cat > "$UNITS/transit-sign-wifi-apply.path" <<EOF
[Unit]
Description=Watch for Wi-Fi networks added from the sign's Wi-Fi page

[Path]
PathExists=${APP_DIR}/.wifi-request
Unit=transit-sign-wifi-apply.service

[Install]
WantedBy=multi-user.target
EOF

# Wi-Fi reliability. The Pi's Wi-Fi chip drops connections with power saving on, so turn
# it off for every Wi-Fi network, including ones added before this version.
if [ -z "${SYSTEMD_UNIT_DIR:-}" ] && command -v nmcli >/dev/null 2>&1; then   # not in tests
  mkdir -p /etc/NetworkManager/conf.d
  printf '[connection]\n# 2 = off: power saving makes the Pi'"'"'s Wi-Fi drop out\nwifi.powersave = 2\n' \
    > /etc/NetworkManager/conf.d/90-transit-sign-wifi.conf
  nmcli general reload conf >/dev/null 2>&1 || true
  nmcli -t -f NAME,TYPE connection show 2>/dev/null | grep ':802-11-wireless$' | cut -d: -f1 | grep -vx TransitSignSetup |
    while IFS= read -r c; do nmcli connection modify "$c" 802-11-wireless.powersave 2 >/dev/null 2>&1 || true; done
  # The setup hotspot needs dnsmasq to hand out addresses; some installs leave it out.
  if ! dpkg -s dnsmasq-base >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends dnsmasq-base >/dev/null 2>&1 \
      || echo "Couldn't install dnsmasq-base; the setup hotspot may not start"
  fi
fi

# Raspberry Pi OS updates, security fixes included: every other month (1st of Jan, Mar,
# May, Jul, Sep, Nov) at about 4:45am, after the sign's own 4am update. If the Pi was
# off at that time, it runs soon after the next start-up.
cat > "$UNITS/transit-sign-os-update.service" <<EOF
[Unit]
Description=Install Raspberry Pi OS updates, then restart
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash ${APP_DIR}/pi/os-update.sh
TimeoutStartSec=2h
EOF
cat > "$UNITS/transit-sign-os-update.timer" <<'EOF'
[Unit]
Description=Install Raspberry Pi OS updates every other month

[Timer]
OnCalendar=*-01,03,05,07,09,11-01 04:45:00
RandomizedDelaySec=20min
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --quiet transit-sign-app.service transit-sign.service \
  transit-sign-update.timer transit-sign-update.path transit-sign-os-update.timer \
  transit-sign-wifi.service transit-sign-wifi-apply.path
systemctl start --quiet transit-sign-update.timer transit-sign-update.path transit-sign-os-update.timer \
  transit-sign-wifi-apply.path || true
# Start or restart the Wi-Fi watcher so a new version of wifi.sh takes effect.
systemctl restart --quiet transit-sign-wifi.service || true
