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
- **Weather:** from Open-Meteo, no key needed. Set the place in `desktop/hearth.widget/lib/hud.jsx`.
- **Clock:** a centre clock under the sun's arc.
- **Timeline:** the next 48 hours, with nights shaded.
- **System, Network and Power:** this Mac's own stats, including Tailscale.
- **Now playing:** Music or Spotify. macOS asks once whether Übersicht may control them.

Press **Control-Option-Command-H** to hide or show every panel, or run `hud`, `hud on` or `hud off` in a terminal. The wallpaper stays, hidden panels stop polling, and the choice survives a restart. Sparklines record nothing while hidden. macOS may ask once whether `hud-hotkey` can control Übersicht.

If the mini's `.local` name doesn't resolve, use its IP address. To change the address later, edit `~/.config/hearth/url`. Hearth and weather data are cached in `~/.cache/hearth`, so the panels share one copy. After editing a widget, restart Übersicht to see the change.

Run `./desktop/check-setup.sh` to see what a Mac has and what's missing. It changes nothing. Remove the theme with `./scripts/install-desktop.sh --uninstall`.

For an iPhone wallpaper, build `desktop/wallpaper.swift` and pass your phone's screen size, such as `./wallpaper hearth-iphone.png 1170 2532` for an iPhone 14. In portrait the brand sits higher, clear of the lock screen buttons and the dock.

## Moving data

`scripts/import_export.py <file.json>` loads chores and supply items from a JSON export. `data/claude-export.json` holds the data from the first claude.ai version.

## Layout

| Path | What |
|---|---|
| `hearth/app.py` | API routes and live update stream (`/api/stream`) |
| `hearth/db.py` | SQLite tables: members, rhythms, items |
| `hearth/calendar.py` | iCal fetch, recurrence expansion, 5-minute cache |
| `hearth/static/` | The page (HTML/CSS/JS, no build step) and app icons |
| `scripts/install-macos.sh` | Background service install |
| `deploy/com.hearth.server.plist` | Service definition template |
| `desktop/` | Wallpaper renderer, iTerm2 profile, shell colours and Übersicht widget |
| `scripts/install-desktop.sh` | Desktop theme install |
