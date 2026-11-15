"""Settings, read from the environment and an optional .env file in the project root."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PORTO = (41.1496, -8.6109)


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Calendar:
    label: str
    url: str


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    tz: ZoneInfo
    db_path: Path
    home: tuple[float, float] = PORTO
    map_dir: Path = ROOT / "data" / "map"
    valhalla: str = "http://127.0.0.1:8002"
    place: str = "Porto"  # shown on the page; the time zone alone would say Lisbon
    # Personal control room (/control, this Mac only). Empty = that card shows its setup steps.
    github_token: str = ""  # empty: use the `gh` login on this Mac
    gmail_user: str = ""
    gmail_password: str = ""  # a Gmail app password, not the account password
    x_bearer: str = ""
    x_username: str = ""
    instagram_token: str = ""
    instagram_id: str = ""
    aoc_session: str = ""  # adventofcode.com session cookie
    aoc_leaderboard: str = ""
    aoc_user: str = ""  # your Advent of Code user ID, if the leaderboard isn't your own
    strava_client_id: str = ""  # your own Strava app (strava.com/settings/api)
    strava_client_secret: str = ""
    health_key: str = ""  # the secret the iPhone's Health Auto Export sends with each export
    calendars: list[Calendar] = field(default_factory=list)


def parse_calendars(value: str) -> list[Calendar]:
    calendars = []
    for chunk in value.split(";"):
        if "=" not in chunk:
            continue
        label, url = chunk.split("=", 1)
        url = url.strip()
        if url.lower().startswith("webcal://"):  # iCloud's public calendar links: the same feed over https
            url = "https://" + url[len("webcal://"):]
        if label.strip() and url:
            calendars.append(Calendar(label.strip(), url))
    return calendars


def parse_home(value: str) -> tuple[float, float]:
    try:
        lat, lon = (float(x) for x in value.split(","))
    except ValueError:
        return PORTO
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else PORTO


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


def load_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    return Settings(
        host=os.environ.get("HEARTH_HOST", "0.0.0.0"),
        port=int(os.environ.get("HEARTH_PORT", "8787")),
        tz=ZoneInfo(os.environ.get("HEARTH_TZ", "Europe/Lisbon")),
        db_path=_path(os.environ.get("HEARTH_DB", "data/hearth.db")),
        home=parse_home(os.environ.get("HEARTH_HOME", "")),
        map_dir=_path(os.environ.get("HEARTH_MAP_DIR", "data/map")),
        valhalla=os.environ.get("HEARTH_VALHALLA", "http://127.0.0.1:8002"),
        place=os.environ.get("HEARTH_PLACE", "Porto").strip() or "Porto",
        github_token=os.environ.get("HEARTH_GITHUB_TOKEN", ""),
        gmail_user=os.environ.get("HEARTH_GMAIL_USER", ""),
        gmail_password=os.environ.get("HEARTH_GMAIL_APP_PASSWORD", "").replace(" ", ""),
        x_bearer=os.environ.get("HEARTH_X_BEARER", ""),
        x_username=os.environ.get("HEARTH_X_USERNAME", ""),
        instagram_token=os.environ.get("HEARTH_INSTAGRAM_TOKEN", ""),
        instagram_id=os.environ.get("HEARTH_INSTAGRAM_ID", ""),
        aoc_session=os.environ.get("HEARTH_AOC_SESSION", ""),
        aoc_leaderboard=os.environ.get("HEARTH_AOC_LEADERBOARD", ""),
        aoc_user=os.environ.get("HEARTH_AOC_USER", ""),
        strava_client_id=os.environ.get("HEARTH_STRAVA_CLIENT_ID", "").strip(),
        strava_client_secret=os.environ.get("HEARTH_STRAVA_CLIENT_SECRET", "").strip(),
        health_key=os.environ.get("HEARTH_HEALTH_KEY", "").strip(),
        calendars=parse_calendars(os.environ.get("HEARTH_CALENDARS", "")),
    )
