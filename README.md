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

An iCloud calendar works too: in the Calendar app, Control-click the calendar → **Share Calendar…** → tick **Public Calendar** → copy the `webcal://` link and add it the same way (`Home=webcal://...`).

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

## Waiting on

Replies and papers the house is waiting for from other people: the bank's answer, a document from an embassy. Each one says who it's with, how long it has been, and when to chase. When that day comes it turns red and the overview counts it. **Nudged** means you chased them and moves the date a week on; **Heard back** takes it off the list (with Undo). From the terminal: `hearth.cli waiting`, `wait`, `nudged` and `heard`.

## Children

Each child gets a section at the bottom of the overview, open to everyone at home:

- **Growth.** Weight, length and head size, each with its percentile on the [WHO Child Growth Standards](https://www.who.int/tools/child-growth-standards) (birth to 5 years, by sex and age in days), and a chart of the measurements on the percentile curves. A gentle note appears if a measurement is outside the 3rd–97th percentiles, or has dropped about two percentile lines over a month or more (not counted in the first two weeks, when babies lose weight and regain it). `scripts/make_who_growth.py` rebuilds `hearth/who_growth.json` from the WHO's own tables.
- **Care.** Check-ups from Portugal's child health programme (PNSIJ) and vaccines from the national vaccination plan (PNV), with what's due now, what's late and what's next. Things due before the child was added to Hearth are asked about once instead of shown as late. Anything outside the schedule (the RSV antibody, a flu vaccine) can be added. The health booklet has the final word if the plan changes.
- **Milestones.** The CDC's milestone checklists from 2 months to 2 years, by age and by area (social, talking, thinking, moving). Ticking one logs the day it was first seen (tap the date to change it). A timeline puts each milestone seen at the age it happened next to the age most children do it by, and each age comes with everyday play ideas towards it.
- **Check-up prep.** Under the next check-up: the latest growth, what's new since the last visit, milestones whose age has come but aren't ticked yet (worth mentioning), and a list of questions to ask. Tick a question when it's been asked.
- **Firsts.** The household's own moments that are on no checklist: first bath, first visit to grandparents.

From the terminal: `hearth.cli kids`, `kid`, `measure`, `had`, `seen`, `ask`, `prep` and `first`. The morning `brief` lists check-ups and vaccines that are due.

## Personal control room

`http://localhost:8787/control`, opened on the Mac mini itself, shows GitHub, messages and social accounts. Hearth refuses the page and its data from every other device, phones and Tailscale included, with a plain 404. On the Mac mini, the sidebar of the main page links to it.

| Card | Source | Setup |
|---|---|---|
| Launch | Personal goals, each with a number and a deadline, measured against a steady pace (a goal under 90% of that pace shows as behind), plus go/no-go gates. Log with **+1** or **Log…** here, or `hearth.cli log` | None |
| Money | Each month's money in and out, every category against its monthly limit, measured against how much of the month has gone, plus bills and subscriptions it spots repeating. Lines you sort teach it rules, so the next import sorts itself | Export a CSV from Millennium online banking (Contas → Movimentos → Exportar), then **Import bank CSV…** here or `hearth.cli import ~/Downloads/file.csv`. Re-importing overlapping dates is safe: lines already in are skipped |
| Command Centre | A link to the household plan, a Claude doc: priorities, money, jobs, papers | None |
| GitHub | GitHub API: contribution calendar, streak, open PRs, reviews waiting, top repos and their views | Uses the `gh` login on this Mac, or `HEARTH_GITHUB_TOKEN` |
| Advent of Code | Stars by day for the latest event, a private leaderboard, stars in every year, countdown to December. Fetched at most every 15 minutes | `HEARTH_AOC_SESSION` (the site's `session` cookie) and `HEARTH_AOC_LEADERBOARD` |
| Strava | This week, 12 weeks of distance, year and all-time totals, recent activities with route shapes. Garmin activities that sync to Strava show up too | Your own Strava app: `HEARTH_STRAVA_CLIENT_ID`, `HEARTH_STRAVA_CLIENT_SECRET`, callback domain `localhost`; then **Connect Strava** on the page |
| Health | Apple Health (Garmin syncs into it): sleep and stages, resting heart rate, heart rate variability, steps, energy, VO₂ max, weight and more, against your 30-day usual | Health Auto Export on the iPhone posts to `/api/health/ingest` with header `X-Hearth-Key: $HEARTH_HEALTH_KEY`. This one address accepts other devices, because the phone sends it; the key is required |
| Network | The router over UPnP (traffic, uptime, connection), latency to the router and to 1.1.1.1, the public IP, daily use. Sampled every minute in the background | UPnP on in the router (it is on the Archer AX55); no password |
| Gmail | IMAP, read-only: unread primary mail, latest senders, LinkedIn email counts | `HEARTH_GMAIL_USER` and an app password in `HEARTH_GMAIL_APP_PASSWORD` |
| iMessage / SMS | This Mac's Messages database, read-only | Full Disk Access for Hearth's Python (the card shows the exact path) |
| WhatsApp | WhatsApp Desktop's chat list, read-only (no API exists for personal accounts) | Install WhatsApp Desktop; Full Disk Access as above |
| X | X API v2 | Paid Basic tier: `HEARTH_X_BEARER`, `HEARTH_X_USERNAME` |
| Instagram | Instagram Graph API | Business or Creator account and a Meta app: `HEARTH_INSTAGRAM_TOKEN`, `HEARTH_INSTAGRAM_ID` |
| LinkedIn | No API for personal stats | Type followers and connections in on the page; Hearth keeps the history |

Nothing is marked as read. Follower counts are recorded once a day for the trend lines. Each card shows its own setup steps until it's connected.

## Household

Each device picks who's using it the first time it opens Hearth. You can change this later with **Switch** in the sidebar. Chores can be assigned to one person or left for anyone, and each chore shows who last did it. Changes appear on every open screen within a second.

There are no passwords. Anyone on the home network can use Hearth, so keep it off the public internet. For access from outside the house, use Tailscale instead of port-forwarding.

## Add to Home Screen

- **iPhone / iPad:** open it in Safari → Share → **Add to Home Screen**.
- **Mac:** Safari → File → **Add to Dock**.

## Desktop theme

`./scripts/install-desktop.sh` gives a Mac the Hearth look:

- **macOS:** dark mode, an orange accent with a copper highlight, the Michroma and Barlow fonts, a wallpaper drawn to the screen's resolution, and a screen saver made from it that drifts slowly under an ember glow.
- **iTerm2:** a "Hearth" profile, set as the default. It inherits your Default profile's font and changes only the colours.
- **Ghostty:** installs Ghostty and its fonts, then links the Hearth theme and config from `desktop/ghostty` into `~/.config/ghostty`. A config that's already there is kept as `config.hearth-backup`.
- **Shell:** sources `desktop/hearth.zsh` from `~/.zshrc`, which recolours p10k, bat and fzf to the terminal palette.

Add `--panels http://<mac-mini-address>:8787` to also install Übersicht and a desktop HUD that reads your Hearth server. Leave it off on a Mac that has its own panels, such as the mini. The HUD has these panels:

- **Home:** this week, standing orders and the supply run, from Hearth.
- **Weather:** from Open-Meteo, no key needed. It follows Hearth's home location, rounded to about 1 km.
- **Clock:** a centre clock under the sun's arc.
- **Timeline:** the next 48 hours, with nights shaded.
- **System, Network and Power:** this Mac's own stats, including Tailscale.
- **Now playing:** Music or Spotify. macOS asks once whether Übersicht may control them.

Press **Control-Option-Command-H** to hide or show every panel, or run `hud`, `hud on` or `hud off` in a terminal. The wallpaper stays, hidden panels stop polling, and the choice survives a restart. Sparklines record nothing while hidden. macOS may ask once whether `hud-hotkey` can control Übersicht.

Colours live in `theme.json`. To change one, edit it and run `scripts/make_theme.py`, which writes the value into every file that uses it. `uv run pytest` fails if a file has drifted from `theme.json`.

If the mini's `.local` name doesn't resolve, use its IP address. To change the address later, edit `~/.config/hearth/url`. Hearth and weather data are cached in `~/.cache/hearth`, so the panels share one copy. After editing a widget, restart Übersicht to see the change.

Run `./desktop/check-setup.sh` to see what a Mac has and what's missing. It changes nothing. Remove the theme with `./scripts/install-desktop.sh --uninstall`.

For an iPhone wallpaper, build `desktop/wallpaper.swift` and pass your phone's screen size, such as `./wallpaper hearth-iphone.png 1170 2532` for an iPhone 14. In portrait the brand sits higher, clear of the lock screen buttons and the dock.

## Moving data

`scripts/import_export.py <file.json>` loads chores and supply items from a JSON export. `data/claude-export.json` holds the data from the first claude.ai version.

## Layout

| Path | What |
|---|---|
| `hearth/app.py` | API routes and live update stream (`/api/stream`) |
| `hearth/db.py` | SQLite tables: members, rhythms, items, children's growth, care and firsts, checklists, places, venues, travel modes |
| `hearth/kids.py` | WHO growth percentiles, the check-up and vaccine schedule, milestones and check-up prep |
| `hearth/milestones.py` | The milestone checklists (adapted from the CDC's) and play ideas |
| `hearth/calendar.py` | iCal fetch, recurrence expansion, 5-minute cache |
| `hearth/places.py` | Event location lookups and venue search (Nominatim), cached in SQLite |
| `hearth/routes.py` | Travel times and directions from Valhalla |
| `hearth/weather.py` | Forecast per event from Open-Meteo |
| `hearth/control/` | Personal control room sources: GitHub, messages, social |
| `hearth/static/` | The page (HTML/CSS/JS, no build step) and app icons |
| `hearth/static/vendor/` | MapLibre GL 4.7.1, PMTiles 3.2.1 and label glyphs, kept local |
| `scripts/fetch-map.sh` | Downloads the map files to `data/map/` |
| `scripts/install-macos.sh` | Background service install |
| `deploy/com.hearth.server.plist` | Service definition template |
| `theme.json` | Every Hearth colour; `scripts/make_theme.py` writes them into the files below |
| `desktop/` | Wallpaper renderer, iTerm2 profile, shell colours and Übersicht widget |
| `scripts/install-desktop.sh` | Desktop theme install |
