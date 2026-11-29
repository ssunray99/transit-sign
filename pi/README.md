# Transit sign on a Raspberry Pi 3

The Pi runs the app and shows the board full screen on the attached display. It starts by itself whenever it gets power. Newer Pis work too.

## What you need
- Raspberry Pi 3 (Model B or B+) with its 5 V / 2.5 A micro-USB power supply. A phone charger often isn't enough and causes random freezes.
- microSD card, 16 GB or larger
- A display: any HDMI monitor or TV, a small HDMI screen, or the official Raspberry Pi touch display
- HDMI cable (the Pi 3 has a full-size HDMI port)
- Wi-Fi (or an Ethernet cable)

## 1. Prepare the card (on your computer)
1. Install **Raspberry Pi Imager** from raspberrypi.com/software.
2. Choose **Raspberry Pi 3** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)**, then your SD card.
3. When it asks about OS customisation, choose **Edit settings** and set:
   - hostname: `transit-sign`
   - a username and password
   - your Wi-Fi name, password and country
   - time zone `America/New_York`
   - on the **Services** tab, **Enable SSH** with password login
4. Write the card, put it in the Pi, connect the display, and plug in the power. The first boot takes a few minutes.

## 2. Install the sign (over SSH from your computer)
```bash
ssh YOUR_USERNAME@transit-sign.local
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/ssunray99/transit-sign.git
cd transit-sign
bash pi/setup.sh
```
The setup takes about 10–15 minutes on a Pi 3.

## 3. Add your stations
Either copy a `config.json` you've already made from your computer:
```bash
scp config.json YOUR_USERNAME@transit-sign.local:~/transit-sign/config.json
```
or make one on the Pi:
```bash
cp config.example.json config.json
nano config.json
```
See the main [README](../README.md#set-your-stations) for the fields. Then `sudo reboot`, and the board appears on its own in about a minute.

## Day to day
| To… | Run (over SSH) |
|---|---|
| Update to the latest code | `cd ~/transit-sign && git pull && sudo systemctl restart transit-sign-app transit-sign` |
| Apply a changed `config.json` | Nothing to do; it's read on every refresh |
| See what's wrong | `journalctl -u transit-sign-app -u transit-sign -b` |
| Check the train data | `curl -s http://127.0.0.1:8000/api/arrivals \| head -c 300` |
| Turn the sign off / on | `sudo systemctl stop transit-sign` / `start` |
| Restart just the screen | `sudo systemctl restart transit-sign` |

To open `http://transit-sign.local:8000` from another device on your network, first change `--host 127.0.0.1` to `--host 0.0.0.0` in `/etc/systemd/system/transit-sign-app.service`, then run `sudo systemctl daemon-reload && sudo systemctl restart transit-sign-app`. By default the app is reachable only from the Pi itself.

## What the setup script does
- Installs Python, Chromium, and **cage**, a minimal full-screen window system. No desktop is installed, which saves the Pi 3's 1 GB of memory for the browser.
- Adds two services: `transit-sign-app` (the app) and `transit-sign` (Chromium in kiosk mode on the display). Both restart themselves if they crash.
- Opens the board with `?lite`, which turns off the glow and dot-grid effects so the Pi 3 can redraw smoothly.
- Stops the screen from blanking, and restarts the browser every night at 4am so it doesn't slow down over weeks.

## Troubleshooting
- **Black screen or rainbow square:** the power supply is too weak, or the display was plugged in after boot. Use the official supply and reboot with the display connected.
- **"Loading arrivals…" never goes away:** the Pi has no internet. Check with `ping -c 3 api-endpoint.mta.info`.
- **Shows Union Square instead of your stations:** `config.json` is missing from `~/transit-sign`.
- **Wrong resolution:** add `video=HDMI-A-1:1280x720@60` to the end of the line in `/boot/firmware/cmdline.txt` and reboot.
- **Upside-down touch display:** add `video=DSI-1:800x480@60,rotate=180` to that same line.
