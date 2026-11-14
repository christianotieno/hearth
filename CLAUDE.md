# Hearth

The household's control room, running on the Mac mini at home in Porto. It shows the calendar, standing orders (chores that repeat every N days), the supply run, what the house is waiting on from other people, and the children's growth, check-ups and firsts. Stack: FastAPI and SQLite (`data/hearth.db`), plain JS in `hearth/static/`. See README.md for setup.

## Working with the household's data

Use the CLI, not SQL. It goes through the running server, so the pages people have open update live:

```sh
uv run python -m hearth.cli              # brief: today and tomorrow, orders due, supply run
uv run python -m hearth.cli events --days 14
uv run python -m hearth.cli orders
uv run python -m hearth.cli done bins --by Christian
uv run python -m hearth.cli order "Water the plants" --every 3
uv run python -m hearth.cli buy Milk "Olive oil"
uv run python -m hearth.cli got milk
uv run python -m hearth.cli waiting
uv run python -m hearth.cli wait "Reply about the mortgage" --on "Cláudia" --chase 5
uv run python -m hearth.cli nudged mortgage
uv run python -m hearth.cli heard mortgage
uv run python -m hearth.cli kids                        # growth percentiles, check-ups and vaccines, firsts
uv run python -m hearth.cli measure --weight 5.8 --length 58.5 --head 39.6 --day 2026-11-06
uv run python -m hearth.cli had "2-month vaccines" --day 2026-11-05
uv run python -m hearth.cli seen "head up" --day 2026-10-20   # tick a milestone on the checklist
uv run python -m hearth.cli ask "How much tummy time is enough?"
uv run python -m hearth.cli prep                        # what to bring to the next check-up
uv run python -m hearth.cli first "First bath"          # a first that's on no checklist
uv run python -m hearth.cli launch                      # personal goals and gates (on the mini only)
uv run python -m hearth.cli log ddia 2 --note "ch 3-4"
uv run python -m hearth.cli passed "PR application"
uv run python -m hearth.cli review                      # the Sunday review (on the mini only)
uv run python -m hearth.cli jobs                        # job processes, ones needing action first (on the mini only)
uv run python -m hearth.cli apply Ebury --role "Backend" --next "Recruiter call" --on 2026-11-25
uv run python -m hearth.cli job condukt --stage "Final round" --next "Onsite" --on 2026-12-02
uv run python -m hearth.cli closed velv --note "Role filled"
uv run python -m hearth.cli offer condukt
```

Add `--json` to read commands when you need the full rows. If the CLI can't do something, add a command to `hearth/cli.py` (with a test in `tests/test_cli.py`) rather than writing to the database by hand. Never edit `data/hearth.db` while the service is running.

## House rules

- Home is Porto. The time zone says Lisbon, but don't use Lisbon for weather, holidays or place names.
- Hearth is shared: anyone on the home Wi-Fi sees it. Personal things (health, messages, social, GitHub) belong in `/control`, which only this Mac can open. Keep private things off shared pages.
- Ask before anything that reaches people outside the house: sending email, accepting or creating calendar invites, or sharing files.
- Add, tick off and mark done freely when asked. Ask before deleting standing orders or people.

## Code

- `uv run pytest` before committing. Tests use a temporary database and never touch `data/`.
- Changes to the running service: `launchctl kickstart -k gui/$(id -u)/com.hearth.server` after editing Python. Static files are served live.
- Write UI copy in plain, warm English. No jargon on the shared pages.
