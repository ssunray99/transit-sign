# Transit sign

A home countdown board for New York City subway arrivals, in the style of the amber LED clocks on MTA platforms. Put it on a spare tablet, an old monitor or a Raspberry Pi by the door.

- Live arrivals for the stations you choose, from the MTA's public real-time feeds. No API key needed.
- Shows each train's route bullet, destination and minutes away.
- Trains that will leave before you could walk to the station are dimmed, and a ticker tells you when to leave for the next one you can catch.
- Full screen, keeps the display awake, and hides the cursor. Fits phones, tablets and TVs.
- A `?lite` mode for slow hardware such as a Raspberry Pi 3.

![Example board for Union Square](docs/screenshot.png)

## Run it
```bash
pip install -r requirements.txt
cp config.example.json config.json   # then edit it, see below
uvicorn transit_sign.app:app
# open http://localhost:8000
```
Double-click the board to go full screen. Add `?lite` to the address on slow devices.

## Set your stations
`config.json` holds your home location and the stations to show. It is listed in `.gitignore`, so your address never ends up in Git. Start from `config.example.json`:

```json
{
  "home": { "label": "Union Square", "lat": 40.7359, "lon": -73.9911 },
  "stations": [
    {
      "name": "14 St-Union Sq",
      "stop_id": "L03",
      "routes": ["L"],
      "lat": 40.7348, "lon": -73.9905,
      "directions": { "N": "8 Av", "S": "Brooklyn" }
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `home.label` | Shown at the top of the board. |
| `home.lat`, `home.lon` | Your location, used to estimate walking time to each station. |
| `stop_id` | The MTA's 3-character station ID, e.g. `L03`. Look it up in `stops.txt` of the [MTA's subway GTFS data](https://new.mta.info/developers). |
| `routes` | Lines to show at that station. |
| `lat`, `lon` | Station entrance, for the walking time. |
| `directions` | Names for the two directions. `N` and `S` are the MTA's own direction codes; for most lines `N` means uptown or toward the Bronx/Queens. |
| `walk_min` *(optional)* | Your real walking time in minutes, instead of the estimate. |
| `direction_by_next_stops` *(optional)* | Sorts trains by where they go next rather than by `N`/`S`. For example `{"S": ["M18", "M19", "M20", "M21", "M22", "M23"]}` puts any train that still has those Manhattan stops ahead of it under `S`, and everything else under the other direction. Useful where the MTA's codes don't match how you think of the platforms. |
| `terminals` *(optional)* | Extra `{"stop_id": "Name"}` pairs for destinations the sign doesn't name yet. |

Walking times are estimated from straight-line distance, so set `walk_min` if yours differs.

## Raspberry Pi
To run it as a stand-alone sign that starts at boot, see [pi/README.md](pi/README.md).

## How it works
- `transit_sign/feed.py` downloads the MTA's GTFS-realtime feeds (every 15 seconds at most) and decodes the few protocol-buffer fields it needs, without extra packages.
- `transit_sign/board.py` matches trains to your stations, works out which direction each is going and where it ends, and flags the ones you can reach on foot.
- `transit_sign/static/sign.html` is the board. It checks for new data every 20 seconds and counts down in between.

## Tests
```bash
pip install -r requirements-dev.txt
pytest
```

Subway data: MTA real-time feeds. This project is not affiliated with or endorsed by the MTA.

## License
MIT. See [LICENSE](LICENSE).
