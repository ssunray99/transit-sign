#!/usr/bin/env bash
# Wi-Fi for the sign, through NetworkManager (nmcli). Run as root by systemd:
#
#   wifi.sh watch   transit-sign-wifi.service: every 10 s, check the Pi is on a network.
#                   After GRACE seconds without one, scan for networks (saved for the
#                   setup page) and start a setup hotspot. Every RETRY seconds while
#                   nobody is using the hotspot, step it down briefly so the Pi can rejoin
#                   a known network that has come back.
#   wifi.sh apply   transit-sign-wifi-apply.service, started when the app writes a request
#                   from the Wi-Fi page: "save" keeps a network for later; "connect" joins
#                   it now (from the hotspot), going back to the hotspot if that fails.
#   wifi.sh step    one round of "watch" (used by the tests).
#
# Files in the app folder, readable by the app: .wifi-state (JSON: mode, hotspot name and
# password, network, time), .wifi-networks (JSON scan), .wifi-status (last apply result).
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OWNER="$(stat -c %U "$APP_DIR")"
IFACE="${WIFI_IFACE:-wlan0}"
HOTSPOT="TransitSignSetup"            # NetworkManager connection name
HOTSPOT_SSID="${HOTSPOT_SSID:-Transit-Sign-Setup}"
GRACE="${WIFI_GRACE:-30}"             # seconds offline before the hotspot starts
RETRY="${WIFI_RETRY:-180}"            # seconds of an unused hotspot before retrying networks
RETRY_WINDOW="${WIFI_RETRY_WINDOW:-60}"
PATIENCE="${WIFI_PATIENCE:-90}"       # seconds to keep retrying a known network that's in range
NO_INTERNET_LIMIT="${WIFI_NO_INTERNET_LIMIT:-120}"   # on a network without internet this long: hotspot
CHECK_EVERY="${WIFI_CHECK_EVERY:-30}"  # seconds between internet checks while on a network
CHECK_HOST="${WIFI_CHECK_HOST:-api-endpoint.mta.info}"   # the host the sign needs anyway
STATE="$APP_DIR/.wifi-state"
WATCH="$APP_DIR/.wifi-watch"          # the watcher's own memory between rounds
NETWORKS="$APP_DIR/.wifi-networks"
REQUEST="$APP_DIR/.wifi-request"
RESULT="$APP_DIR/.wifi-status"
BUSY="$APP_DIR/.wifi-busy"            # an apply is in progress: the watcher waits
PASSFILE="$APP_DIR/.wifi-hotspot-password"

now() { date +%s; }

owned() {   # write stdin to a file the app (running as OWNER) can read
  cat > "$1.tmp" && chown "$OWNER" "$1.tmp" 2>/dev/null; chmod 644 "$1.tmp"; mv -f "$1.tmp" "$1"
}

json() {    # json KEY VALUE ... -> one JSON object (values are strings, or numbers if bare digits)
  python3 -c '
import json, sys
a = sys.argv[1:]
print(json.dumps({a[i]: (int(a[i+1]) if a[i+1].isdigit() else a[i+1]) for i in range(0, len(a), 2)}))' "$@"
}

hotspot_password() {
  if [ ! -s "$PASSFILE" ]; then
    # 8 easy-to-read characters, made once per sign; it's shown on the sign's own screen.
    tr -dc 'abcdefghjkmnpqrstuvwxyz23456789' </dev/urandom 2>/dev/null | head -c 8 | owned "$PASSFILE"
  fi
  cat "$PASSFILE"
}

hotspot_active() { nmcli -t -f NAME connection show --active 2>/dev/null | grep -qx "$HOTSPOT"; }

connected() {   # on some network (Wi-Fi or Ethernet), other than our own hotspot
  case "$(nmcli -t -f STATE general 2>/dev/null)" in
    connected*) ! hotspot_active ;;
    *) return 1 ;;
  esac
}

current_network() {
  nmcli -t -f NAME,TYPE connection show --active 2>/dev/null \
    | grep -v "^$HOTSPOT:" | grep -E ':(802-11-wireless|802-3-ethernet)$' | head -n1 | cut -d: -f1
}

clients() {     # phones joined to the hotspot; unknown counts as "someone is there"
  command -v iw >/dev/null 2>&1 || { echo 1; return; }
  iw dev "$IFACE" station dump 2>/dev/null | grep -c '^Station' || true
}

save_scan() {
  nmcli -t -f SSID,SIGNAL,SECURITY device wifi list --rescan yes 2>/dev/null | python3 -c '
import json, sys
seen = {}
for line in sys.stdin:
    # nmcli -t separates with ":" and escapes ":" inside values as "\:"
    parts, cur, esc = [], "", False
    for ch in line.rstrip("\n"):
        if esc: cur += ch; esc = False
        elif ch == "\\": esc = True
        elif ch == ":": parts.append(cur); cur = ""
        else: cur += ch
    parts.append(cur)
    if len(parts) < 3 or not parts[0]: continue
    ssid, signal, sec = parts[0], int(parts[1] or 0), parts[2]
    if ssid not in seen or signal > seen[ssid]["signal"]:
        seen[ssid] = {"ssid": ssid, "signal": signal, "secure": bool(sec and sec != "--")}
print(json.dumps(sorted(seen.values(), key=lambda n: -n["signal"])[:20]))' | owned "$NETWORKS"
}

HOTSPOT_ERROR=""
start_hotspot() {
  local pass out; pass="$(hotspot_password)"
  nmcli connection delete "$HOTSPOT" >/dev/null 2>&1 || true
  if out="$(nmcli device wifi hotspot ifname "$IFACE" con-name "$HOTSPOT" ssid "$HOTSPOT_SSID" password "$pass" 2>&1)"; then
    nmcli connection modify "$HOTSPOT" connection.autoconnect no >/dev/null 2>&1
    HOTSPOT_ERROR=""
    return 0
  fi
  HOTSPOT_ERROR="$(printf '%s' "$out" | tr '\n' ' ' | cut -c1-160)"
  echo "Couldn't start the setup hotspot: $HOTSPOT_ERROR"
  return 1
}

stop_hotspot() { nmcli connection down "$HOTSPOT" >/dev/null 2>&1 || true; }

# ---- the watcher's memory: offline_since, hotspot_since, retry_until -------------------
offline_since=0 hotspot_since=0 retry_until=0 attempts=0 detail="" internet=unknown checked_at=0 noint_since=0
# shellcheck disable=SC1090  # our own state file, written by remember()
load() { [ -f "$WATCH" ] && . "$WATCH"; }
remember() {
  printf 'offline_since=%s\nhotspot_since=%s\nretry_until=%s\nattempts=%s\ndetail=%q\ninternet=%s\nchecked_at=%s\nnoint_since=%s\n' \
    "$offline_since" "$hotspot_since" "$retry_until" "$attempts" "$detail" "$internet" "$checked_at" "$noint_since" > "$WATCH"
}

write_state() {   # mode: online | connecting | hotspot | unsupported; then network, then what's happening
  json mode "$1" network "${2:-}" detail "${3:-}" internet "${internet:-unknown}" hotspot_ssid "$HOTSPOT_SSID" \
       hotspot_password "$(hotspot_password)" at "$(now)" | owned "$STATE"
}

# Can the sign reach the internet? ok: HTTPS to the MTA answers (any status). portal: plain
# HTTP is answered with a page or a redirect elsewhere, as Wi-Fi with a sign-in page does.
# none: neither answers.
internet_state() {
  command -v curl >/dev/null 2>&1 || { echo unknown; return; }
  local code redirect
  code="$(curl -s -m 8 -o /dev/null -w '%{http_code}' "https://$CHECK_HOST/" 2>/dev/null)"
  [ -n "$code" ] && [ "$code" != "000" ] && { echo ok; return; }
  read -r code redirect < <(curl -s -m 8 -o /dev/null -w '%{http_code} %{redirect_url}' "http://$CHECK_HOST/" 2>/dev/null)
  case "${code:-000}" in
    000) no_internet_reason ;;
    30[1278]) case "$redirect" in "https://$CHECK_HOST"*) no_internet_reason ;; *) echo portal ;; esac ;;
    *) echo portal ;;
  esac
}

# Why there's no internet, to tell the person what to look at:
#   noaddress  the router didn't give the Pi an address (no default route)
#   dns        the internet answers by number, but names can't be looked up
#   none       the router isn't reaching the internet at all
no_internet_reason() {
  if ! ip route show default 2>/dev/null | grep -q .; then echo noaddress; return; fi
  local code
  code="$(curl -s -m 6 -o /dev/null -w '%{http_code}' http://1.1.1.1/ 2>/dev/null)"
  if [ -n "$code" ] && [ "$code" != "000" ]; then echo dns; else echo none; fi
}

known_in_range() {   # "profile<TAB>ssid" of a saved Wi-Fi network the last scan saw, best signal first
  local name ssid
  nmcli -t -f NAME,TYPE connection show 2>/dev/null | grep ':802-11-wireless$' | cut -d: -f1 | grep -vx "$HOTSPOT" |
  while IFS= read -r name; do
    ssid="$(nmcli -g 802-11-wireless.ssid connection show "$name" 2>/dev/null)"
    [ -n "$ssid" ] && printf '%s\t%s\n' "$name" "$ssid"
  done | python3 -c '
import json, sys
try: seen = [n["ssid"] for n in json.load(open(sys.argv[1]))]
except Exception: seen = []
saved = [l.rstrip("\n").split("\t", 1) for l in sys.stdin if "\t" in l]
for ssid in seen:
    for name, s in saved:
        if s == ssid: print(name + "\t" + s); sys.exit()' "$NETWORKS"
}

step() {
  load
  local t; t="$(now)"
  if [ -f "$BUSY" ] && [ $((t - $(stat -c %Y "$BUSY"))) -lt 180 ]; then
    return 0   # an apply is switching networks: leave it alone
  fi
  if hotspot_active; then
    [ "$hotspot_since" -eq 0 ] && hotspot_since=$t
    write_state hotspot
    if [ $((t - hotspot_since)) -ge "$RETRY" ] && [ "$(clients)" -eq 0 ]; then
      echo "Nobody is using the setup hotspot; trying known networks again"
      stop_hotspot; hotspot_since=0; retry_until=$((t + RETRY_WINDOW)); offline_since=$t
      detail="Checking whether a Wi-Fi it knows is back."
      write_state connecting "" "$detail"
    fi
  elif connected; then
    offline_since=0 hotspot_since=0 attempts=0
    local net; net="$(current_network)"
    if [ $((t - checked_at)) -ge "$CHECK_EVERY" ]; then
      internet="$(internet_state)" checked_at=$t
    fi
    case "$internet" in
      ok|unknown) noint_since=0 detail="" ;;
      portal) [ "$noint_since" -eq 0 ] && noint_since=$t
              detail="'$net' wants a sign-in web page before it allows internet. The sign can't do that: pick another Wi-Fi." ;;
      none)   [ "$noint_since" -eq 0 ] && noint_since=$t
              detail="On '$net', but it isn't reaching the internet. Is the router online? You can pick another Wi-Fi." ;;
      noaddress) [ "$noint_since" -eq 0 ] && noint_since=$t
              detail="Joined '$net', but the router didn't give the sign an address. Restarting the router usually fixes this." ;;
      dns)    [ "$noint_since" -eq 0 ] && noint_since=$t
              detail="On '$net' and online, but it can't look up web addresses (DNS). Restarting the router usually fixes this." ;;
    esac
    if [ "$noint_since" -gt 0 ] && [ $((NO_INTERNET_LIMIT - (t - noint_since))) -gt 0 ]; then
      detail="$detail Setup Wi-Fi starts in $((NO_INTERNET_LIMIT - (t - noint_since))) s."
    fi
    write_state online "$net" "$detail"
    if [ "$noint_since" -gt 0 ] && [ $((t - noint_since)) -ge "$NO_INTERNET_LIMIT" ]; then
      # On a network that never gets the sign online: open the setup hotspot so a phone
      # can choose another one. If nobody does, it steps down later and tries again.
      echo "No internet on '$net' for $((t - noint_since)) s; starting the setup hotspot"
      save_scan
      if start_hotspot; then
        hotspot_since=$t noint_since=0 internet=unknown checked_at=0 detail=""
        write_state hotspot
      fi
    fi
  else
    [ "$offline_since" -eq 0 ] && offline_since=$t
    local away=$((t - offline_since)) known name ssid
    # Between tries, keep showing what the last try was; otherwise say how long it's been.
    local left=$((GRACE - away))
    if [ "$left" -gt 0 ]; then
      detail="Not connected; trying to reconnect. Setup Wi-Fi starts in ${left} s if it can't."
    elif ! { [ "$t" -lt "$retry_until" ] && [ -n "$detail" ]; }; then
      detail="Not connected for ${away} s; trying to reconnect."
    fi
    write_state connecting "" "$detail"
    if [ "$away" -ge "$GRACE" ] && [ "$t" -ge "$retry_until" ]; then
      save_scan
      known="$(known_in_range)"
      if [ -n "$known" ] && [ "$away" -lt "$PATIENCE" ]; then
        # A network the sign knows is right there: the problem isn't a missing password,
        # so keep at it rather than take the Wi-Fi chip away for the hotspot.
        name="${known%%$'\t'*}" ssid="${known#*$'\t'}"
        attempts=$((attempts + 1)) retry_until=$((t + 30))
        detail="'$ssid' is in range; reconnecting (try $attempts). Setup Wi-Fi starts in $((PATIENCE - away)) s if it can't."
        write_state connecting "" "$detail"
        echo "Known network '$ssid' is in range; reconnecting (try $attempts)"
        nmcli --wait 30 connection up "$name" >/dev/null 2>&1 || true
      else
        echo "No network for ${away} s and none it knows in range; starting the setup hotspot"
        if start_hotspot; then
          hotspot_since=$t attempts=0 detail=""
          write_state hotspot
        else
          retry_until=$((t + 60))
          detail="Couldn't start the setup Wi-Fi: $HOTSPOT_ERROR"
          write_state connecting "" "$detail"
        fi
      fi
    fi
  fi
  remember
}

result() { json result "$1" network "$2" message "$3" at "$(now)" | owned "$RESULT"; echo "$3"; }

apply() {
  [ -f "$REQUEST" ] || return 0
  touch "$BUSY"
  local action="" ssid="" password="" parts=()
  # The request is JSON {"action", "ssid", "password"}; read it, then delete it (it holds a password).
  mapfile -d '' -t parts < <(python3 -c '
import json, sys
r = json.load(open(sys.argv[1]))
sys.stdout.write("\0".join([r.get("action", "save"), r["ssid"], r.get("password", "")]) + "\0")' "$REQUEST" 2>/dev/null)
  action="${parts[0]:-}" ssid="${parts[1]:-}" password="${parts[2]:-}"
  rm -f "$REQUEST"
  if [ -z "${ssid:-}" ]; then rm -f "$BUSY"; result failed "" "That request couldn't be read."; return 0; fi

  if [ "$action" = "save" ]; then
    # Keep it for later: the Pi joins it by itself when it's in range.
    nmcli connection delete "$ssid" >/dev/null 2>&1 || true
    if [ -n "$password" ]; then
      nmcli connection add type wifi ifname "$IFACE" con-name "$ssid" ssid "$ssid" \
        wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$password" connection.autoconnect yes \
        802-11-wireless.powersave 2 >/dev/null 2>&1
    else
      nmcli connection add type wifi ifname "$IFACE" con-name "$ssid" ssid "$ssid" connection.autoconnect yes \
        802-11-wireless.powersave 2 >/dev/null 2>&1
    fi
    local ok=$?
    rm -f "$BUSY"
    if [ $ok -eq 0 ]; then result saved "$ssid" "Saved '$ssid'. The sign will join it when it's in range."
    else result failed "$ssid" "Couldn't save '$ssid'."; fi
    return 0
  fi

  # connect now: leave the hotspot and join the network
  stop_hotspot
  sleep 3
  nmcli device wifi rescan ifname "$IFACE" >/dev/null 2>&1 || true
  sleep 5
  local args=(device wifi connect "$ssid" ifname "$IFACE")
  [ -n "$password" ] && args+=(password "$password")
  if nmcli --wait 40 "${args[@]}" >/dev/null 2>&1; then
    nmcli connection modify "$ssid" connection.autoconnect yes 802-11-wireless.powersave 2 >/dev/null 2>&1 || true
    rm -f "$BUSY" "$WATCH"
    write_state online "$ssid"
    result connected "$ssid" "Connected to '$ssid'."
  else
    nmcli connection delete "$ssid" >/dev/null 2>&1 || true   # don't keep a wrong password
    start_hotspot
    rm -f "$BUSY"
    write_state hotspot
    result failed "$ssid" "Couldn't join '$ssid'. Check the password and try again."
  fi
}

case "${1:-}" in
  watch)
    if ! command -v nmcli >/dev/null 2>&1; then
      write_state unsupported; echo "NetworkManager isn't installed; Wi-Fi setup is off."; exec sleep infinity
    fi
    rm -f "$WATCH"
    while true; do step; sleep 10; done ;;
  step) step ;;
  apply) apply ;;
  *) echo "usage: $0 watch|step|apply" >&2; exit 2 ;;
esac
