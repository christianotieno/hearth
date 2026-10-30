# Hearth

The household control room: this week's calendar, standing orders (chores that repeat every N days) and the supply run. It runs on the Mac mini and anyone on the home network can use it: phones, laptops, and later the TV.

```
phone / laptop / TV ──▶ http://<mac-mini>.local:8787 ──▶ Hearth (FastAPI + SQLite)
                                                           └─▶ Google Calendar private iCal feeds
```

## Run it

```sh
uv sync                     # first time
cp .env.example .env        # then edit it
uv run python -m hearth     # http://localhost:8787
uv run pytest               # tests
```

## Install on the Mac mini

1. Copy this folder to the Mac mini, for example with `git clone` or AirDrop, and install uv: `brew install uv`.
2. Run `./scripts/install-macos.sh`. This runs Hearth in the background, starts it at login, and restarts it if it crashes.
3. Open `http://<mac-mini-name>.local:8787` from any device on the Wi-Fi. The install script prints the exact address.

Remove it with `./scripts/install-macos.sh --uninstall`. Your data stays in `data/hearth.db`.

The service runs while someone is logged in on the Mac mini. On a headless mini, turn on automatic login (System Settings → Users & Groups).

The first time it starts, macOS may ask whether Python can accept incoming network connections. Choose **Allow**.

## Calendars

Hearth reads each calendar's private iCal address, so it needs no Google sign-in:

Google Calendar → Settings → pick the calendar → **Integrate calendar** → copy **Secret address in iCal format**.

Add one or more to `.env`:

```
HEARTH_CALENDARS=Christian=https://calendar.google.com/calendar/ical/.../basic.ics;Family=https://...
```

Treat these addresses like passwords: anyone who has one can read that calendar. `.env` is git-ignored.

## Map

The **Ops / Map** panel shows where this week's events happen, with a numbered pin per place and a pin for home. Click a pin, a row under the map, or an event's location in the schedule to fly to it.

The map is drawn from files on the Mac mini, not a map service. Download them once, and again every few months to pick up changes:

```sh
brew install pmtiles
./scripts/fetch-map.sh      # street detail around HEARTH_HOME, plus the country at low detail (about 55 MB)
```

The files go to `data/map/`, which is git-ignored. Event locations are turned into coordinates with OpenStreetMap's Nominatim. Only the location text is sent, never titles or times. Each address is looked up once and remembered in the database, and lookups are spaced one second apart as Nominatim asks.

### Leave by and directions

Each upcoming event with a place shows **Leave HH:MM · N min drive** (or walk). Click it, a pin's **Directions**, or a row under the map to see the route on the map and turn-by-turn steps, with links to open the same trip in Apple Maps or Google Maps on a phone. Hearth walks trips under 2 km and drives longer ones; pick **Drive**, **Walk** or **Auto** in the directions to change that for the event. Leave-by times include 10 minutes to park, or 5 when walking.

Routes come from Valhalla, an OpenStreetMap route planner running in the media server's Docker stack (`~/server`, service `valhalla`, `127.0.0.1:8002`). Point Hearth elsewhere with `HEARTH_VALHALLA`. Its first start downloads Portugal's roads and builds route data, which took about two minutes on the Mac mini; until then events show no leave-by times.

### Venues

An event with no location in Google Calendar shows **+ Add venue**. Search for the place, pick it, and Hearth remembers it for that event and every repeat of it. **Change venue** in the directions corrects a location that Google Calendar has wrong. Venues live in Hearth's database; Google Calendar isn't changed. Searching sends only the typed text to OpenStreetMap, and only when you press Search.

### Event weather

Each upcoming event shows the forecast under its time: conditions, temperature, and the chance of rain when it's 20% or more. The rain chance is the wettest hour of the event's first six hours; at 50% or more the event gets an **Umbrella** tag. The forecast is for the event's place when Hearth knows it, otherwise for home. It comes from Open-Meteo (free, no key), with coordinates rounded to about 1 km.

### Checklists

Every event has **+ Checklist** for things to bring or do: the referral letter, the laptop charger. A repeating event keeps one list for every repeat, and ticks start fresh each time. Ticks show who did them, and the "Next up" card counts what's left.

## Household

Each device picks who's using it the first time it opens Hearth. You can change this later with **Switch** in the sidebar. Chores can be assigned to one person or left for anyone, and each chore shows who last did it. Changes appear on every open screen within a second.

There are no passwords. Anyone on the home network can use Hearth, so keep it off the public internet. For access from outside the house, use Tailscale instead of port-forwarding.

## Add to Home Screen

- **iPhone / iPad:** open it in Safari → Share → **Add to Home Screen**.
- **Mac:** Safari → File → **Add to Dock**.

## Moving data

`scripts/import_export.py <file.json>` loads chores and supply items from a JSON export. `data/claude-export.json` holds the data from the first claude.ai version.

## Layout

| Path | What |
|---|---|
| `hearth/app.py` | API routes and live update stream (`/api/stream`) |
| `hearth/db.py` | SQLite tables: members, rhythms, items, checklists, places, venues, travel modes |
| `hearth/calendar.py` | iCal fetch, recurrence expansion, 5-minute cache |
| `hearth/places.py` | Event location lookups and venue search (Nominatim), cached in SQLite |
| `hearth/routes.py` | Travel times and directions from Valhalla |
| `hearth/weather.py` | Forecast per event from Open-Meteo |
| `hearth/static/` | The page (HTML/CSS/JS, no build step) and app icons |
| `hearth/static/vendor/` | MapLibre GL 4.7.1, PMTiles 3.2.1 and label glyphs, kept local |
| `scripts/fetch-map.sh` | Downloads the map files to `data/map/` |
| `scripts/install-macos.sh` | Background service install |
| `deploy/com.hearth.server.plist` | Service definition template |
