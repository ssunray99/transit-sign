"""pi/wifi.sh against a fake NetworkManager (nmcli), and the app's Wi-Fi endpoints."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent

# A tiny pretend NetworkManager. Its state lives in files in $FAKE_NM:
#   state     -> what "nmcli -t -f STATE general" prints
#   active    -> active connections, one "name:type" per line
#   log       -> every nmcli call, one per line
FAKE_NMCLI = r'''#!/usr/bin/env python3
import os, sys
d = os.environ["FAKE_NM"]
args = [a for a in sys.argv[1:]]
open(os.path.join(d, "log"), "a").write(" ".join(args) + "\n")
def read(name, default=""):
    try: return open(os.path.join(d, name)).read()
    except OSError: return default
def write(name, text): open(os.path.join(d, name), "w").write(text)
active = [l for l in read("active").splitlines() if l]
if args[:4] == ["-t", "-f", "STATE", "general"]:
    print(read("state", "disconnected").strip())
elif args[:3] == ["-t", "-f", "NAME"] and "--active" in args:
    print("\n".join(a.split(":")[0] for a in active))
elif args[:3] == ["-t", "-f", "NAME,TYPE"] and "--active" in args:
    print("\n".join(active))
elif args[:3] == ["-t", "-f", "NAME,TYPE"]:                 # saved profiles
    print(read("saved").strip())
elif args[:2] == ["-g", "802-11-wireless.ssid"]:
    for line in read("ssids").splitlines():
        name, ssid = line.split("=", 1)
        if name == args[-1]: print(ssid)
elif args[-3:-1] == ["connection", "up"] or args[:2] == ["connection", "up"]:
    pass                                                    # the reconnect attempt is only logged
elif args[:3] == ["-t", "-f", "SSID,SIGNAL,SECURITY"]:
    print("HomeNet:72:WPA2\nCafe\\:Free:40:--\nHomeNet:30:WPA2")
elif args[:3] == ["device", "wifi", "hotspot"]:
    if os.environ.get("FAKE_HOTSPOT_FAIL"):
        print("Error: Connection activation failed: dnsmasq not found", file=sys.stderr); sys.exit(4)
    name = args[args.index("con-name") + 1]
    write("active", "\n".join(active + [name + ":802-11-wireless"]))
    write("state", "connected (local only)")
elif args[:2] == ["connection", "down"]:
    write("active", "\n".join(a for a in active if not a.startswith(args[2] + ":")))
    write("state", "disconnected")
elif "connect" in args and "wifi" in args:
    ssid = args[args.index("connect") + 1]
    pw = args[args.index("password") + 1] if "password" in args else ""
    if pw != read("good_password").strip():
        sys.exit(4)
    write("active", ssid + ":802-11-wireless")
    write("state", "connected (global)")
'''


@pytest.fixture
def nm(tmp_path):
    if not (shutil.which("bash") and shutil.which("python3")):
        pytest.skip("needs bash and python3")
    sign = tmp_path / "sign"
    (sign / "pi").mkdir(parents=True)
    shutil.copy(ROOT / "pi" / "wifi.sh", sign / "pi" / "wifi.sh")
    fake = tmp_path / "nm"
    fake.mkdir()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "nmcli").write_text(FAKE_NMCLI)
    (bin_ / "iw").write_text('#!/bin/sh\ni=0; while [ $i -lt "${FAKE_CLIENTS:-0}" ]; do echo "Station aa:bb"; i=$((i+1)); done\n')
    (bin_ / "sleep").write_text("#!/bin/sh\nexit 0\n")
    # The internet check: HTTPS answers with FAKE_HTTPS (default 403 = reachable); plain HTTP
    # with FAKE_HTTP ("000" none, "200 " a sign-in page, "301 https://..." a normal redirect).
    (bin_ / "curl").write_text('#!/bin/sh\ncase "$*" in\n'
                               '  *https://*) printf "%s" "${FAKE_HTTPS:-403}" ;;\n'
                               '  *1.1.1.1*) printf "%s" "${FAKE_IP:-000}" ;;\n'
                               '  *) printf "%s" "${FAKE_HTTP:-000 }" ;;\nesac\n')
    # "ip route show default": a route unless FAKE_NO_ROUTE is set
    (bin_ / "ip").write_text('#!/bin/sh\n[ -n "$FAKE_NO_ROUTE" ] || echo "default via 192.168.1.1 dev wlan0"\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    (fake / "good_password").write_text("correct-horse")

    class NM:
        dir, app = fake, sign

        def run(self, cmd, **env):
            e = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_NM": str(fake), **env}
            out = subprocess.run(["bash", str(sign / "pi" / "wifi.sh"), cmd], env=e, capture_output=True, text=True)
            assert out.returncode == 0, out.stderr
            return out.stdout

        def set(self, state, active=""):
            (fake / "state").write_text(state)
            (fake / "active").write_text(active)

        def state(self):
            return json.loads((sign / ".wifi-state").read_text())

        def log(self):
            return (fake / "log").read_text() if (fake / "log").exists() else ""

        def request(self, **req):
            (sign / ".wifi-request").write_text(json.dumps(req))

        def result(self):
            return json.loads((sign / ".wifi-status").read_text())
    return NM()


def test_online_reports_the_network(nm):
    nm.set("connected (global)", "HomeNet:802-11-wireless")
    nm.run("step")
    st = nm.state()
    assert st["mode"] == "online" and st["network"] == "HomeNet"
    assert "hotspot" not in nm.log()


def test_ethernet_counts_as_online(nm):
    nm.set("connected (global)", "Wired connection 1:802-3-ethernet")
    nm.run("step")
    assert nm.state() == {**nm.state(), "mode": "online", "network": "Wired connection 1"}


def test_offline_waits_then_starts_the_hotspot_with_a_scan(nm):
    nm.set("disconnected")
    nm.run("step", WIFI_GRACE="999")
    assert nm.state()["mode"] == "connecting" and "hotspot" not in nm.log()

    nm.run("step", WIFI_GRACE="0")
    st = nm.state()
    assert st["mode"] == "hotspot" and st["hotspot_ssid"] == "Transit-Sign-Setup"
    assert len(st["hotspot_password"]) == 8
    nets = json.loads((nm.app / ".wifi-networks").read_text())
    assert [n["ssid"] for n in nets] == ["HomeNet", "Cafe:Free"]       # best signal first, deduped, ":" unescaped
    assert nets[0] == {"ssid": "HomeNet", "signal": 72, "secure": True} and nets[1]["secure"] is False
    nm.run("step")                                                      # stays on, same password
    assert nm.state()["mode"] == "hotspot" and nm.state()["hotspot_password"] == st["hotspot_password"]


def test_unused_hotspot_steps_down_to_retry_known_networks(nm):
    nm.set("disconnected")
    nm.run("step", WIFI_GRACE="0")
    assert nm.state()["mode"] == "hotspot"
    nm.run("step", WIFI_RETRY="0", FAKE_CLIENTS="1")                    # a phone is on it: stay
    assert nm.state()["mode"] == "hotspot"
    nm.run("step", WIFI_RETRY="0", FAKE_CLIENTS="0")                    # nobody: step down
    assert "connection down TransitSignSetup" in nm.log()
    nm.run("step", WIFI_GRACE="0")                                      # within the retry window: wait
    assert nm.state()["mode"] == "connecting"


def test_save_a_network_for_later(nm):
    nm.set("connected (global)", "Wired connection 1:802-3-ethernet")
    nm.request(action="save", ssid="New Place", password="correct-horse")
    nm.run("apply")
    assert not (nm.app / ".wifi-request").exists()                      # the password isn't left lying around
    assert "connection add type wifi ifname wlan0 con-name New Place ssid New Place" in nm.log()
    assert "wifi-sec.psk correct-horse" in nm.log()
    assert nm.result()["result"] == "saved"


def test_join_from_the_hotspot_and_recover_from_a_wrong_password(nm):
    nm.set("disconnected")
    nm.run("step", WIFI_GRACE="0")
    nm.request(action="connect", ssid="HomeNet", password="wrong-password")
    nm.run("apply")
    assert nm.result()["result"] == "failed" and "password" in nm.result()["message"]
    assert nm.state()["mode"] == "hotspot"                              # back on the hotspot to try again
    assert "connection delete HomeNet" in nm.log()                      # the wrong password isn't kept

    nm.request(action="connect", ssid="HomeNet", password="correct-horse")
    nm.run("apply")
    assert nm.result()["result"] == "connected"
    nm.run("step")
    assert nm.state()["mode"] == "online" and nm.state()["network"] == "HomeNet"


def test_a_known_network_in_range_is_retried_before_the_hotspot(nm):
    nm.set("disconnected")
    (nm.dir / "saved").write_text("preconfigured:802-11-wireless\nTransitSignSetup:802-11-wireless")
    (nm.dir / "ssids").write_text("preconfigured=HomeNet")       # HomeNet is in the fake scan
    nm.run("step", WIFI_GRACE="0")
    st = nm.state()
    assert st["mode"] == "connecting" and "'HomeNet' is in range; reconnecting (try 1)" in st["detail"]
    assert "--wait 30 connection up preconfigured" in nm.log() and "wifi hotspot" not in nm.log()
    nm.run("step", WIFI_GRACE="0")                                  # within the minute: no second try yet
    assert nm.log().count("connection up preconfigured") == 1
    watch = nm.app / ".wifi-watch"                                 # fast-forward past the minute
    watch.write_text(__import__("re").sub(r"retry_until=\d+", "retry_until=0", watch.read_text()))
    nm.run("step", WIFI_GRACE="0", WIFI_PATIENCE="0")              # out of patience: hotspot after all
    assert nm.state()["mode"] == "hotspot"


def test_the_screen_says_why_the_hotspot_did_not_start(nm):
    nm.set("disconnected")
    nm.run("step", WIFI_GRACE="0", FAKE_HOTSPOT_FAIL="1")
    st = nm.state()
    assert st["mode"] == "connecting" and "Couldn't start the setup Wi-Fi" in st["detail"]
    assert "dnsmasq not found" in st["detail"]


def test_networks_the_sign_adds_have_power_saving_off(nm):
    nm.set("connected (global)", "Wired connection 1:802-3-ethernet")
    nm.request(action="save", ssid="New Place", password="correct-horse")
    nm.run("apply")
    assert "802-11-wireless.powersave 2" in nm.log()


def test_on_a_network_with_a_sign_in_page(nm):
    nm.set("connected (global)", "Building WiFi:802-11-wireless")
    nm.run("step", FAKE_HTTPS="000", FAKE_HTTP="200 ")
    st = nm.state()
    assert st["mode"] == "online" and st["internet"] == "portal"
    assert "sign-in web page" in st["detail"] and "Building WiFi" in st["detail"]


def test_on_a_network_without_internet_then_the_hotspot(nm):
    nm.set("connected (global)", "HomeNet:802-11-wireless")
    nm.run("step", FAKE_HTTPS="000", FAKE_HTTP="000 ")
    st = nm.state()
    assert st["internet"] == "none" and "isn't reaching the internet" in st["detail"]
    assert "wifi hotspot" not in nm.log()
    nm.run("step", FAKE_HTTPS="000", WIFI_NO_INTERNET_LIMIT="0")       # after the limit: offer the hotspot
    assert "wifi hotspot" in nm.log() and nm.state()["mode"] == "hotspot"


def test_internet_ok_and_a_normal_redirect_is_not_a_sign_in_page(nm):
    nm.set("connected (global)", "HomeNet:802-11-wireless")
    nm.run("step")                                                      # HTTPS answers
    assert nm.state()["internet"] == "ok" and nm.state()["detail"] == ""
    (nm.app / ".wifi-watch").unlink()
    nm.run("step", FAKE_HTTPS="000", FAKE_HTTP="301 https://api-endpoint.mta.info/")
    assert nm.state()["internet"] == "none"                             # redirected to itself: not a portal


def test_qr_codes_come_quickly_with_a_countdown(nm):
    import re
    nm.set("disconnected")
    nm.run("step")                                                      # default timings
    assert "Setup Wi-Fi starts in 30 s" in nm.state()["detail"]
    watch = nm.app / ".wifi-watch"                                      # 30 seconds later...
    watch.write_text(re.sub(r"offline_since=\d+", f"offline_since={int(time.time()) - 31}", watch.read_text()))
    nm.run("step")
    assert nm.state()["mode"] == "hotspot"                              # ...the QR codes are up


def test_says_whether_it_is_the_address_or_dns(nm):
    nm.set("connected (global)", "HomeNet:802-11-wireless")
    nm.run("step", FAKE_HTTPS="000", FAKE_NO_ROUTE="1")
    assert nm.state()["internet"] == "noaddress" and "didn't give the sign an address" in nm.state()["detail"]
    (nm.app / ".wifi-watch").unlink()
    nm.run("step", FAKE_HTTPS="000", FAKE_IP="301")                    # reachable by number, not by name
    assert nm.state()["internet"] == "dns" and "(DNS)" in nm.state()["detail"]


# ---- the app's side ----------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    from transit_sign import app as app_mod
    for name in ("WIFI_STATE", "WIFI_NETWORKS", "WIFI_STATUS", "WIFI_REQUEST"):
        monkeypatch.setattr(app_mod, name, tmp_path / name.lower())
    monkeypatch.setenv("SIGN_CONFIG", str(tmp_path / "config.json"))
    c = TestClient(app_mod.app)
    c.mod, c.dir = app_mod, tmp_path
    return c


def test_wifi_is_unsupported_off_a_pi(client):
    assert client.get("/api/wifi").json() == {"mode": "unsupported"}
    assert client.post("/api/wifi", json={"ssid": "X", "password": "12345678"}).status_code == 409


def test_wifi_request_and_hotspot_details(client):
    st = {"mode": "hotspot", "network": "", "hotspot_ssid": "Transit-Sign-Setup", "hotspot_password": "abcd2345",
          "at": int(time.time())}
    client.mod.WIFI_STATE.write_text(json.dumps(st))
    info = client.get("/api/wifi").json()
    assert info["mode"] == "hotspot" and info["hotspot"]["password"] == "abcd2345"
    assert info["hotspot"]["page"].endswith("10.42.0.1:8000/wifi")
    for kind in ("join", "page"):
        r = client.get(f"/api/wifi-qr.svg?kind={kind}")
        assert r.status_code == 200 and "<svg" in r.text

    assert client.post("/api/wifi", json={"action": "connect", "ssid": "Home", "password": "short"}).status_code == 400
    assert client.post("/api/wifi", json={"action": "connect", "ssid": "Home", "password": "correct-horse"}).status_code == 202
    req = client.mod.WIFI_REQUEST
    assert json.loads(req.read_text()) == {"action": "connect", "ssid": "Home", "password": "correct-horse"}
    if sys.platform != "win32":
        assert oct(req.stat().st_mode & 0o777) == "0o600"              # only the sign can read the password


def test_online_without_internet_offers_the_same_network_page(client, monkeypatch):
    monkeypatch.setattr(client.mod, "_lan_ip", lambda: "192.168.1.23")
    client.mod.WIFI_STATE.write_text(json.dumps({"mode": "online", "network": "Building WiFi", "internet": "portal",
                                                 "detail": "wants a sign-in web page", "at": int(time.time())}))
    info = client.get("/api/wifi").json()
    assert info["internet"] == "portal" and info["page"] == "http://192.168.1.23:8000/wifi"
    r = client.get("/api/wifi-qr.svg?kind=lan")
    assert r.status_code == 200 and "<svg" in r.text


def test_online_hides_the_hotspot_password_and_stale_state_is_unknown(client):
    client.mod.WIFI_STATE.write_text(json.dumps({"mode": "online", "network": "Home", "hotspot_password": "x",
                                                 "at": int(time.time())}))
    info = client.get("/api/wifi").json()
    assert info["mode"] == "online" and "hotspot" not in info
    assert client.get("/api/wifi-qr.svg").status_code == 404
    client.mod.WIFI_STATE.write_text(json.dumps({"mode": "online", "at": int(time.time()) - 600}))
    assert client.get("/api/wifi").json()["mode"] == "unknown"
