# Transit sign

A home countdown board for New York City subway arrivals, in the style of the amber LED clocks on MTA platforms. Put it on a Raspberry Pi with a screen by the door, or on a spare tablet or monitor.

![Example board for Union Square](docs/screenshot.png)

- Live arrivals for the stations you choose, from the MTA's public real-time feeds. No API key needed.
- Shows each train's route bullet, destination and minutes away.
- Trains that will leave before you could walk to the station are dimmed, and a ticker tells you when to leave for the next one you can catch.
- A big "next train" line at the top: when to leave for the next train you can still catch on your main line, in each direction, and from which station.
- Citi Bike: live bikes, e-bikes and free docks at the two docks nearest you.
- Buses: pick nearby bus stops on the setup page and their next buses show on the board, in a "Buses" panel. Buses need a free [MTA Bus Time key](https://register.developer.obanyc.com/).
- Service alerts for your lines: delays and suspensions get a red label on the station and lead the ticker; planned work follows.
- Current weather next to the clock, with a heads-up when rain or snow is likely in the next 12 hours.
- Clock mode: San Francisco and New York City side by side, drawn like travel posters whose skies follow the real sun and weather in each city. Show it instead of the board, or have the two take turns every 15 seconds.
- Set up from your phone: type your address and tick the stations you use. No files to edit.
- Wi-Fi from your phone: add a network before you move the sign, or, if it can't connect, it starts a setup hotspot with QR codes on screen.
- Full screen, keeps the display awake, and hides the cursor. Fits phones, tablets and TVs.

## Raspberry Pi: three steps
1. **Prepare the SD card** with Raspberry Pi Imager: Raspberry Pi OS Lite (64-bit), with Wi-Fi and SSH turned on. [Details](pi/README.md#1-prepare-the-sd-card).
2. **Install.** SSH into the Pi and paste:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/ssunray99/transit-sign/main/pi/install.sh | bash
   ```
   It takes about 15 minutes on a Pi 3, then the Pi restarts.
3. **Pick your stations.** The screen shows a QR code. Scan it with your phone, type your address, check the stations and press **Save**. The board appears within 20 seconds.

The sign updates itself every night and after every restart, or tap **Update now** on the setup page. To change stations later, open `http://transit-sign.local:8000/setup` on your phone. More in [pi/README.md](pi/README.md).

<img src="docs/setup-phone.png" alt="The setup page on a phone, listing nearby stations with walk times" width="300">

## On any computer
```bash
pip install -r requirements.txt
uvicorn transit_sign.app:app --host 0.0.0.0
```
Open `http://localhost:8000` and follow the setup screen, or go straight to `http://localhost:8000/setup`. Double-click the board to go full screen, and add `?lite` to the address on slow devices.

## Settings file
The setup page saves your choices to `config.json`. Git ignores this file, so your address never ends up in a commit. You can also write it by hand:

```json
{
  "home": { "label": "Union Square", "lat": 40.7359, "lon": -73.9911 },
  "stations": [
    { "stop_id": "L03" },
    { "stop_id": "635" },
    { "stop_id": "R20", "walk_min": 2 }
  ]
}
```

Each station needs only its `stop_id`, the MTA's 3-character station ID. Its name, lines, location and direction names come from the MTA's station list bundled in `transit_sign/data/stations.json`. Anything you add to a station entry overrides the list:

| Field | Meaning |
|---|---|
| `walk_min` | Your real walking time in minutes, instead of the estimate. |
| `directions` | Your own names for the two directions, e.g. `{"N": "Manhattan", "S": "Coney Island"}`. |
| `routes` | Only show these lines, e.g. `["Q"]`. |
| `direction_by_next_stops` | Sort trains by where they go next instead of the MTA's N/S codes. For example `{"S": ["M18", "M19", "M20", "M21", "M22", "M23"]}` puts every train that still has those stops ahead under `S`. This is already built in for the Jamaica line in Brooklyn. |

Top-level options, all optional: `"headline": "L"` picks the line for the big "next train" line, `"headline_dir": "N"` or `"S"` limits it to one direction (`""` for the headline turns it off; without it, the line serving the most of your stations is used), `"citibike": false`, `"alerts": false` and `"weather": false` turn those off, `"style": "clear"` uses a solid typeface instead of LED dots (or add `?clear` to the address), `"look": "classic"` brings back the original board design instead of the platform-style station signs (or add `?classic`), `"screen": "clock"` shows the New York / San Francisco clock instead of the board and `"screen": "alternate"` switches between them every 15 seconds (or add `?screen=clock`), `"terminals": {"stop_id": "Name"}` renames destinations, and `"buses": {"key": "…", "stops": [{"id": "302287"}]}` holds your Bus Time key and bus stops (the setup page never shows the key again once saved; the settings backup does include it). The setup page sets the headline and Citi Bike for you. Set `SIGN_CONFIG` to keep the file somewhere else.

## How it works
- `transit_sign/feed.py` downloads the MTA's GTFS-realtime feeds (every 15 seconds at most) and decodes the few protocol-buffer fields it needs, without extra packages.
- `transit_sign/board.py` matches trains to your stations, works out each train's direction and destination, and flags the ones you can reach on foot. Where the MTA's direction name is vague ("Outbound"), it shows where the trains are actually going.
- `transit_sign/extras.py` reads the MTA's service alerts (every 2 minutes) and keeps those in effect now for your lines; notices about particular stations are shown only for yours. Weather comes from [Open-Meteo](https://open-meteo.com), free and without a key, every 10 minutes. Citi Bike counts come from Citi Bike's public GBFS feed every 3 minutes (the file is about 1 MB, so this keeps data use near 15 GB a month). Next buses for your stops come from MTA Bus Time every 30 seconds, all stops at once.
- `transit_sign/app.py` serves the board, the setup page, and address search through NYC's free GeoSearch service.
- `transit_sign/static/` holds the board (`sign.html`) and the setup page (`setup.html`).

Walking times are estimated from straight-line distance, so change them on the setup page if yours differ.

## Safe updates
Signs update themselves, so a mistake must never reach them:
1. Every change to `main` runs the tests on GitHub (`.github/workflows/tests.yml`), on the Python versions Raspberry Pi OS ships, and checks the Pi scripts.
2. Only when everything passes is the `stable` branch moved forward. Signs install `stable`, never `main` directly.
3. After installing, a sign checks that its pages still answer. If not, it goes back to the version it had, remembers the broken one so it isn't tried again, and carries on.

The setup page's **Sign software** section shows the result of the last check.

Every package is pinned to an exact version in `requirements.txt`, so a sign installs exactly what the tests ran against. `requirements.in` lists what the sign needs; regenerate the pins with `uv pip compile requirements.in --universal --python-version 3.11 -o requirements.txt`. Each month Dependabot proposes newer versions as a pull request, which runs the tests and changes nothing until it's merged. A copy of this project without the workflow has no `stable` branch, and its signs simply follow `main`.

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -m "not browser"                       # server, board logic and Pi scripts
python -m playwright install chromium && pytest -m browser   # the pages in a real browser
```

Subway data: MTA real-time feeds, service alerts and the MTA Subway Stations dataset (data.ny.gov). Weather: Open-Meteo.com (CC BY 4.0). Fonts: Doto, Barlow Condensed and Jost (SIL Open Font License, in `transit_sign/static/fonts`). Bike share: Citi Bike / Lyft GBFS. Buses: MTA Bus Time. Clock skyline: NYC Open Data building footprints. This project is not affiliated with or endorsed by the MTA.

## License
MIT. See [LICENSE](LICENSE).
