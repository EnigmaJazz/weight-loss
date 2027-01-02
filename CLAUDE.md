# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Read `AGENTS.md` first.** It holds the hard coding rules (async request path, `run_db`, type hints, dataclasses in `models.py`, no globals outside `app.state`, no `print`, no bare `except`) and is also the review prompt for the `gga` pre-commit hook, so violations block commits. This file does not repeat those rules.

## Commands

```bash
.venv/bin/python -m pytest -q                                   # full backend suite (asyncio_mode=strict, pythonpath=.)
.venv/bin/python -m pytest tests/test_api.py::test_name -q      # single test
.venv/bin/python -m pytest tests/test_activity_api.py -k streak # by keyword
node --test tests/frontend/*.test.mjs                           # frontend unit tests (use the glob; a bare dir fails on Node 26)
tests/smoke-ui.sh http://127.0.0.1:8129                         # browser smoke via playwright-cli; registers a user + writes entries
```

Run a scratch server for smoke/manual checks, never against the real DB on port 8000:

```bash
setsid -f env WEIGHT_LOSS_INVITE_CODE=smoke-invite WEIGHT_LOSS_DB=/tmp/wl-scratch.db WEIGHT_LOSS_VAPID_KEYS=/tmp/wl-scratch-vapid.json .venv/bin/python -m uvicorn main:app --port 8129
```

Stop it with `pkill -f "uvicorn main:app --port 8129"`. Restart it **after committing**: the asset cache-bust stamp is the git short SHA read once at startup.

Type checking: `pyright` (config in `pyrightconfig.json`, pinned to `.venv`, Python 3.14). CI (`.github/workflows/ci.yml`) runs pytest, node tests, and the browser smoke.

## Architecture

FastAPI backend + vanilla-JS PWA, single process, SQLite.

- **App wiring** — `main.py:create_app()` builds the app; the lifespan calls `init_app_state()` which opens the `Database`, runs schema creation and reconciliation (`reconcile_active_rewards`, `reconcile_all_weekly_awards`), loads/generates VAPID keys, and precomputes `index.html` with `?v=<stamp>` injected into script/style URLs. All shared state lives on `app.state` (`db`, `vapid`, `vapid_public_key`, `index_html`). `/sw.js` is served from the web root so the service worker's scope covers `/`.
- **Request path** — `routes.py` holds every `/api/*` endpoint plus request validation (`_valid_*` helpers) and serialization (`_*_dict` / `_*_view` helpers). Auth is cookie sessions: `require_user` dependency resolves the user; every data table is scoped by `user_id` (legacy single-user rows use `user_id=0`). `tests/test_user_isolation.py` guards cross-user leakage.
- **Storage** — `database.py` is one `Database` class over a single `sqlite3` connection guarded by a lock; schema + migrations live there. Its methods are synchronous; async callers go through `await run_db(db.method, ...)` (`asyncio.to_thread`).
- **Pure domain modules** — gamification and calculations are kept I/O-free so they unit-test without a DB: `rewards.py` (checkpoint rewards), `quest_catalogue.py` (the fixed list of quests; one row adds a quest) + `quests.py` + `recommend.py` + `xp.py` (daily quests, quest scoring, XP), `achievements.py`, `streaks.py`, `momentum.py`, `rest.py` (planned rest days, recovery rule), `day_limit.py` (light day after a short night, hard exercise or a gap), `weekly.py`, `valley.py` (finished quests → the levels of five places, and the animals that visit them; never minutes, food or weight), `shop.py` (finished quests → acorns, and what they buy; one row adds a thing, and it needs a drawing), `weekly_summary.py` (one week → a few sentences; the model never writes a number; check a change with `tests/summary_eval.py`), `collectibles.py`, `units.py` (raw kg/lb/st/BMI; rounding is the SPA's job), `auth.py` (scrypt hashing, session/reset tokens), `nl_log.py` (sentence → proposed entries; check a model change with `tests/nl_log_eval.py`), `coach.py` (how the day is → one offer; the word list and the fixed texts for worrying messages; check a change with `tests/coach_eval.py`), `recipe.py` (recipe photo → calories per portion), `recipe_lines.py` (two readings of a recipe photo → questions; check a change with `tests/recipe_eval.py`), `packets.py` (a row of Open Food Facts → a checked food), `nutrients.py` (what an edit does to the nutrients of a meal; `keptNutrients` in `format.js` is the same rule), `saved_meals.py` (the user's words → a saved meal, by code), `friends.py` (the only place that decides what a friend sees; never add weight, food, mood, sleep, quest titles or bad days). Routes fetch data via the DB, then call these.
- **Side effects** — `notifications.py` (Web Push via pywebpush), `mailer.py` (SMTP password reset), `ai_client.py` (language model call), `dictation.py` (speech to text with the voxtype program), `recipe_jobs.py` (recipe photos read in the background; results only in memory), `weather.py` (the weather of the sky from Open-Meteo; a place has one decimal and is never in a log, so a town search is a POST), `packet_list.py` (the list of packet foods, a separate SQLite file from `scripts/update_packet_list.py`), `recipe_reader.py` (runs `recipe_ocr.py`, a separate program with its own Python, and the model calls), `scheduler.py` (background asyncio loop started in lifespan, dedupes via `notifications_sent`; `choose_message` picks the words from `messages.py` to fit the user's day, or sends none).
- **Config** — `constants.py` loads `.env`, and holds tunables, allowlists (e.g. `ACCENT_COLORS`), and env vars: `WEIGHT_LOSS_DB`, `WEIGHT_LOSS_VAPID_KEYS`, `WEIGHT_LOSS_COOKIE_SECURE`, `WEIGHT_LOSS_INVITE_CODE` (registration is closed without it), `WEIGHT_LOSS_AI_URL` (natural-language logging is off without it), `WEIGHT_LOSS_DICTATION_PROGRAM` (dictation is off without it), `WEIGHT_LOSS_PACKET_LIST` (the scan of packets is off without the file), `WEIGHT_LOSS_SHOP` (the shop is closed unless it is `1`), `WEIGHT_LOSS_CONTENT_BATCH` (new animals and shop things are released up to this number, 1 without it), `WEIGHT_LOSS_RECIPE_OCR_PYTHON` (recipe photos are read one time without it), `WEIGHT_LOSS_SMTP_*`, public URL.
- **Frontend** — `static/index.html` (also contains inline SVG symbols such as the island fox), `app.js` (the SPA, a bottom bar with Today/Journey/Island/Me and a "+" sheet), `auth.js` (login gate), the sky of the day in `app.js` (`drawSky`: each `.scene` takes two stages of `sky.js`, mixed by the time from sunrise to sunset, and `--dark` moves the land from the `--day-*` to the `--night-*` colours; `loadSky` gets the weather of the town or the phone, and `weatherArt` in `sky.js` draws it; `.night-only` has the moon, the stars and the lamps) and the sleep of the fox (`drawNight`; `foxAsleep` in `format.js` decides when, from `localStorage`), `gardener.js` (the fox walks to a plant and does a garden task; one entry in `TENDING` adds a task, and `PLAY` has one thing to do for each level of each place in the valley), `moments.js` (what the fox does because of the weather, the time, the wind, and the plants, things and animals in the scene; one row in `MOMENTS` adds one, and each new plant, thing or animal needs one), `sounds.js` (notes and noise made in code, and recordings in `static/sounds`, whose sources and licences are in `SOURCES.md` there; one row adds one, and each animal in `valley.py` needs a call; `playSound` in `app.js` plays the effects, and `mixIsland` the background of the island from `layersNow`; both are off until the user turns them on), `places.js` (the large picture of each place in the valley, `#place`), `format.js` (pure formatting helpers tested by `tests/frontend/*.test.mjs`), `sw.js`, `style.css`.

## Testing harness

`tests/conftest.py` builds a per-test app on a `tmp_path` DB with the scheduler disabled and `send_to_all` stubbed. Use the provided fixtures: `client` (no session), `auth_client` (registered + logged in), `onboarded_client` (settings + first weight done). It forces `WEIGHT_LOSS_COOKIE_SECURE` off because httpx talks plain `http://test`.

## Cross-file invariants (tests enforce them)

- **Brand accent lockstep** — `tests/test_palette_lockstep.py` requires the accent to match across `style.css` `--accent`, `index.html` theme-color meta, `manifest.webmanifest`, and `static/icons/make_icons.py`, and forbids stray hex literals for accents. New accents go in `constants.ACCENT_COLORS`.
- **Icons** — `static/icons/make_icons.py` rasterizes the fox `<symbol>` from `index.html`; regenerate the PNGs with it whenever that symbol changes, together with `tests/test_icons.py`.

## Workflow context

- Planning/history: `docs/strategy.md` (product spec), `docs/backlog.md`, `docs/plans/`, `docs/solutions/` (documented past fixes), `openspec/changes/archive/` (prior SDD cycles, with verify/apply notes).
- PRs target `main`. Conventional commits; per-slice diffs aim for ~400 lines.
