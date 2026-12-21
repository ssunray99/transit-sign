# Transit sign on a Raspberry Pi

The Pi runs the sign and shows it full screen on the attached display. It starts by itself whenever it gets power and updates itself every night. Written for a Pi 3; newer Pis work too.

## What you need
- Raspberry Pi 3 (Model B or B+) with its 5 V / 2.5 A micro-USB power supply. A phone charger often isn't enough and causes random freezes.
- microSD card, 16 GB or larger
- A display: any HDMI monitor or TV, a small HDMI screen, or the official Raspberry Pi touch display
- HDMI cable (the Pi 3 has a full-size HDMI port)
- Wi-Fi, and a phone on the same Wi-Fi for setup

## 1. Prepare the SD card
On your computer:
1. Install **Raspberry Pi Imager** from raspberrypi.com/software.
2. Choose **Raspberry Pi 3** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)**, then your SD card.
3. When it asks about OS customisation, choose **Edit settings** and set:
   - hostname: `transit-sign`
   - a username and password
   - your Wi-Fi name, password and country
   - time zone `America/New_York`
   - on the **Services** tab, **Enable SSH** with password login
4. Write the card, put it in the Pi, connect the display, and plug in the power. The first boot takes a few minutes.

## 2. Install
From your computer's terminal (on Windows, PowerShell), log in to the Pi and paste one line:
```bash
ssh YOUR_USERNAME@transit-sign.local
curl -fsSL https://raw.githubusercontent.com/ssunray99/transit-sign/main/pi/install.sh | bash
```
It takes about 15 minutes on a Pi 3. When it's done, the Pi restarts by itself.

## 3. Pick your stations
After the restart the screen shows **Set me up** with a QR code.
1. Scan the QR code with your phone's camera. Your phone must be on the same Wi-Fi.
2. Type your address and press **Find**.
3. The closest stations are already ticked. Change the ticks and walk times if you like, then press **Save**.

The board appears within 20 seconds. That's it.

To change stations later, open `http://transit-sign.local:8000/setup` on your phone. If that address doesn't open (some Android phones don't support `.local` names), use the number address that was under the QR code, e.g. `http://192.168.1.23:8000/setup`.

## Updates
Automatic, and only versions that passed the tests. If an update ever breaks the sign, it goes back to the previous version by itself. The sign checks for a new version every night at about 4am and a few minutes after every start-up, so unplugging the Pi and plugging it back in also updates it.

**Raspberry Pi OS** (including security fixes) updates itself every other month: on the 1st of January, March, May, July, September and November at about 4:45am. The Pi restarts afterwards, so the sign is dark for a couple of minutes. If the Pi was off then, it catches up shortly after it's next turned on. To run it now over SSH: `sudo systemctl start transit-sign-os-update`.

To update right away from your phone, open the setup page (`http://transit-sign.local:8000/setup`), scroll to **Sign software** and tap **Update now**.

## Wi-Fi
- **Moving the sign?** Before you move it, open the setup page on your phone → **More → Wi-Fi networks**, and add the new place's Wi-Fi name and password. The sign keeps it and joins by itself when it gets there.
- **If the sign can't find a Wi-Fi it knows** for about 30 seconds (or a known one won't connect for 90 seconds, or a network gives it no internet for 2 minutes), it starts its own temporary Wi-Fi called **Transit-Sign-Setup**, and the screen shows two QR codes:
  1. Scan the first with your phone's camera to join that Wi-Fi (the password is on the screen too).
  2. Scan the second to open the Wi-Fi page, pick your network and type its password.
  The sign then leaves its temporary Wi-Fi and joins yours. If the password was wrong, the temporary Wi-Fi comes back so you can try again.
- While the temporary Wi-Fi is on and nobody's using it, the sign checks every 3 minutes whether a Wi-Fi it knows is back (after a router restart, say).
- An Ethernet cable always works too.

This needs NetworkManager, which current Raspberry Pi OS uses. Anyone within Wi-Fi range while the sign is offline could join its temporary Wi-Fi, so it only runs when the sign has no network.

## Status and settings backup
At the bottom of the setup page, tap **More: status and settings backup**:
- **Status** says whether everything is fine, and otherwise what's wrong in plain words: when train times, alerts, weather and Citi Bike last updated, how the last sign and system updates went, and the Pi's temperature, free SD card space and memory.
- **Download settings** saves your address, stations and choices to a file on your phone. After replacing the SD card and reinstalling, **Restore settings** puts them all back.

## If you need to look at it over SSH
| To… | Run |
|---|---|
| See what's wrong | `journalctl -u transit-sign-app -u transit-sign -b` |
| Update right now | `sudo systemctl start transit-sign-update` |
| Turn the sign off / on | `sudo systemctl stop transit-sign` / `start` |
| Start setup again from scratch | `rm ~/transit-sign/config.json` (the QR code comes back within 20 seconds) |

## What the installer does
- Installs Python, Chromium, and **cage**, a minimal full-screen window system. No desktop is installed, which saves the Pi 3's 1 GB of memory for the browser.
- Adds the services `transit-sign-app` (the app, reachable on your home network so your phone can open the setup page) and `transit-sign` (Chromium in kiosk mode on the display). Both restart themselves if they crash.
- Opens the board with `?lite`, which turns off the glow and dot-grid effects so the Pi 3 can redraw smoothly.
- Stops the screen from blanking, and sets up updates: nightly, after every start-up, and from the **Update now** button. Each update also refreshes these services, so improvements to the installer reach your sign too.
- Schedules Raspberry Pi OS updates every other month (`apt-get upgrade`, which never removes your packages and keeps your own copies of changed config files), with a restart afterwards only when something was installed.
- If an older version from the Searcher repo is installed, turns it off.

The setup page has no password: anyone on your Wi-Fi could change which stations the sign shows. It can't do anything else.

## Troubleshooting
- **Black screen or rainbow square:** the power supply is too weak, or the display was plugged in after boot. Use the official supply and reboot with the display connected.
- **`transit-sign.local` not found when you SSH:** wait a few more minutes after the first boot, or find the Pi's address in your router's device list and use that instead.
- **The QR code opens a page that won't load:** your phone is on a different network (e.g. mobile data or a guest Wi-Fi). Switch it to the same Wi-Fi as the Pi.
- **"Loading arrivals…" never goes away:** the Pi has no internet. Check with `ping -c 3 api-endpoint.mta.info`.
- **Wrong resolution:** add `video=HDMI-A-1:1280x720@60` to the end of the line in `/boot/firmware/cmdline.txt` and reboot.
- **Upside-down touch display:** add `video=DSI-1:800x480@60,rotate=180` to that same line.
