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
| `hearth/db.py` | SQLite tables: members, rhythms, items, places |
| `hearth/calendar.py` | iCal fetch, recurrence expansion, 5-minute cache |
| `hearth/places.py` | Event location lookups (Nominatim), cached in SQLite |
| `hearth/static/` | The page (HTML/CSS/JS, no build step) and app icons |
| `hearth/static/vendor/` | MapLibre GL 4.7.1, PMTiles 3.2.1 and label glyphs, kept local |
| `scripts/fetch-map.sh` | Downloads the map files to `data/map/` |
| `scripts/install-macos.sh` | Background service install |
| `deploy/com.hearth.server.plist` | Service definition template |
