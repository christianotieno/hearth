"""Advent of Code for the personal control room: stars per day for the latest event, a private
leaderboard, stars in every past year, and the countdown to the next December.

Needs the adventofcode.com session cookie. The site asks tools to fetch the leaderboard at most every
15 minutes and to say who they are, so requests carry this project's address and are cached.
"""

import re
from datetime import datetime, timezone

import httpx

SITE = "https://adventofcode.com"
USER_AGENT = "github.com/christianotieno/hearth (personal dashboard; leaderboard at most every 15 min)"


def event_year(now: datetime) -> int:
    """The event to show: this December's once it has started, otherwise last year's."""
    return now.year if now.month == 12 else now.year - 1


def puzzles(year: int) -> int:
    return 12 if year >= 2025 else 25  # from 2025 the event has 12 puzzles


def next_start(now: datetime) -> datetime:
    """Puzzles unlock at midnight US Eastern (05:00 UTC); the event starts on 1 December."""
    start = datetime(now.year, 12, 1, 5, tzinfo=timezone.utc)
    return start if now < start else datetime(now.year + 1, 12, 1, 5, tzinfo=timezone.utc)


def stars_by_year(html: str) -> dict[int, dict]:
    """From the /events page, one line per event:
    <div class="eventlist-event"><a href="/2024">[2024]</a> <span class="star-count">29*</span> <span class="quiet">/ 50*</span></div>
    A year never played has no counts. Only each line is read: the page ends with a "Total stars" count too."""
    out = {}
    for year, line in re.findall(r"\[(\d{4})\]</a>(.*?)</div>", html, re.S):
        got = re.search(r"star-count\">\s*(\d+)\*", line)
        most = re.search(r"/\s*(\d+)\*", line)
        out[int(year)] = {"stars": int(got.group(1)) if got else 0, "max": int(most.group(1)) if most else puzzles(int(year)) * 2}
    return out


def board_number(value: str) -> str:
    """A leaderboard's number, also from a join code like '123456-ab12cd34' (the number is the part before the dash)."""
    m = re.match(r"\s*(\d+)", value or "")
    return m.group(1) if m else ""


async def fetch(session: str, board: str, me: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    now = datetime.now(timezone.utc)
    year, start = event_year(now), next_start(now)
    base = {"year": year, "puzzles": puzzles(year), "next_start": start.isoformat(), "live": now.month == 12 and now >= datetime(now.year, 12, 1, 5, tzinfo=timezone.utc)}
    if not session:
        return {**base, "status": "setup", "setup": "Sign in at adventofcode.com, open the browser's developer tools → Application (Storage) → Cookies, "
                                                     "and copy the value of `session`. Add it as HEARTH_AOC_SESSION in .env. For a leaderboard, add its number "
                                                     "(from the leaderboard's address) as HEARTH_AOC_LEADERBOARD; your own private leaderboard's number is your user ID."}
    headers = {"Cookie": f"session={session}", "User-Agent": USER_AGENT}
    async with httpx.AsyncClient(base_url=SITE, headers=headers, transport=transport, timeout=20, follow_redirects=False) as aoc:
        events = await aoc.get("/events")
        if events.status_code != 200 or "[Log Out]" not in events.text:
            return {**base, "status": "error", "error": "Advent of Code didn't accept the session cookie. It lasts about a month; copy a fresh one."}
        years = stars_by_year(events.text)
        board = board_number(board)
        board_data = None
        if board:
            res = await aoc.get(f"/{year}/leaderboard/private/view/{board}.json")
            if res.status_code == 200 and res.headers.get("content-type", "").startswith("application/json"):
                board_data = res.json()

    out = {**base, "status": "ok", "years": [{"year": y, **v} for y, v in sorted(years.items())],
           "total": sum(v["stars"] for v in years.values()), "this_year": years.get(year, {}).get("stars", 0)}
    if board_data:
        members = sorted(board_data["members"].values(), key=lambda m: (-m["local_score"], -m["stars"]))
        mine = board_data["members"].get(str(me or board))
        out["board"] = {"id": board, "url": f"{SITE}/{year}/leaderboard/private/view/{board}", "size": len(members),
                        "top": [{"name": m.get("name") or f"anonymous #{m['id']}", "stars": m["stars"], "score": m["local_score"],
                                 "me": str(m["id"]) == str(me or board)} for m in members[:6]]}
        if mine:
            days = mine.get("completion_day_level", {})
            out["me"] = {"stars": mine["stars"], "score": mine["local_score"],
                         "rank": next((i + 1 for i, m in enumerate(members) if m["id"] == mine["id"]), None),
                         "days": [len(days.get(str(d), {})) for d in range(1, puzzles(year) + 1)]}
    return out
