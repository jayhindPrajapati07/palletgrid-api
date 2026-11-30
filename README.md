# PalletGrid API

Django REST Framework API for PalletGrid, a small warehouse management system
(5×5 floor, one shuttle, three user roles).

- UI repository and the main project documentation (`README.md`, `DESIGN.md`,
  `AI_USAGE.md`): https://github.com/jayhindPrajapati07/palletgrid-ui
- Hosted API: see the UI repository README.

## Requirements

- Python **3.12** (developed and tested on 3.12.7; 3.10–3.13 are supported by the pinned dependencies)
- No other services: SQLite is used locally.

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Choose the database file and the demo passwords (your own disposable values)
export SQLITE_PATH="$PWD/palletgrid.sqlite3"
export EVAL_ADMIN_USERNAME=demo_admin       EVAL_ADMIN_PASSWORD='<password-1>'
export EVAL_AUDITOR_USERNAME=demo_auditor   EVAL_AUDITOR_PASSWORD='<password-2>'
export EVAL_TECHNICIAN_USERNAME=demo_technician EVAL_TECHNICIAN_PASSWORD='<password-3>'

python manage.py migrate --noinput     # creates tables and the 25 floor locations
python manage.py seed_demo             # demo accounts, shuttle, sample pallets + history
python manage.py runserver 127.0.0.1:8000 --noreload
```

Check it: `curl http://127.0.0.1:8000/health/` → `{"status": "ok"}` (no login needed).

`evaluation.json` tells the evaluator to run `seed_demo` and to use `/health/` as the readiness path.

## Commands

| Command | What it does |
| --- | --- |
| `python manage.py migrate --noinput` | Creates the schema and the fixed 5×5 floor (A1 + 24 storage locations). |
| `python manage.py seed_demo` | Creates or updates the three demo accounts from `EVAL_*`, creates the shuttle, and adds 14 sample pallets with 7 days of history (the 10 left in stock are placed so every free location is reachable from A1). **Idempotent**: accounts are never duplicated, and sample pallets are only added when the warehouse has no pallet records at all, so existing data is never changed or removed. |
| `python manage.py reset_demo --sqlite-path <file>` | **Destructive, separate command.** Deletes all pallet records and re-seeds. Runs only on SQLite and only if `<file>` is exactly the database the app is configured to use, so it cannot touch the hosted database. |
| `python manage.py test` | 39 API tests (permissions, load/unload rules and input limits, history, auth, user administration, shuttle route, battery and log). |

If an `EVAL_*_PASSWORD` is missing, `seed_demo` creates that account without a
usable password and says so; there is no built-in default password.

## Environment variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `SQLITE_PATH` | SQLite file to use. Takes priority over `DATABASE_URL`. | `./db.sqlite3` |
| `DATABASE_URL` | PostgreSQL URL (hosted deployment). | – |
| `DJANGO_SECRET_KEY` | Django secret key. | insecure development key |
| `DJANGO_DEBUG` | `1` enables debug pages. | `0` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names. | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated UI origins. Any `http://localhost:*` / `http://127.0.0.1:*` origin is always allowed. | – |
| `WAREHOUSE_TIME_ZONE` | Time zone that defines a "day" on the dashboard. | `Asia/Kolkata` |
| `AUTH_TOKEN_LIFETIME_HOURS` | How long a login lasts. | `12` |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | Demo accounts created by `seed_demo`. | usernames `demo_admin`, `demo_auditor`, `demo_technician`; no password default |

`.env.example` lists the same variables with placeholders. The app reads the
process environment only; it does not load `.env` files itself.

## API overview

All endpoints except `/`, `/health/` and login need `Authorization: Token <token>`.

| Method and path | Who | Purpose |
| --- | --- | --- |
| `GET /health/` | anyone | Readiness check |
| `POST /api/auth/login/` | anyone | `{username, password}` → `{token, user}` |
| `POST /api/auth/logout/` | any role | Ends this session |
| `GET /api/auth/me/` | any role | Current user |
| `GET /api/locations/` | any role | The 25 locations, each with its current pallet or `null` |
| `GET /api/shuttle/` | any role | Shuttle identifier, status, battery, `low_battery` (under 10%), `battery_empty` (0%: load and unload return 409 until charged) |
| `GET /api/shuttle/activity/` | any role | Shuttle log, newest 30: load/unload trips with route, steps and battery before/after, and charges |
| `POST /api/shuttle/charge/` | technician, admin | Sets the battery to 100% and logs it |
| `POST /api/pallets/load/` | technician, admin | `{pallet_number, barcode, product_name, quantity, location}` (pallet number and barcode up to 32 characters, name up to 120, quantity 1–1,000,000) → the pallet plus `trip` (the shuttle trip: route, steps, battery) |
| `POST /api/locations/<code>/unload/` | technician, admin | Unload the pallet at that location → the pallet plus `trip` |
| `GET /api/dashboard/` | auditor, admin | Current counts, 7-day history, pallets in stock, recent activity |
| `GET, POST /api/users/` | admin | List / create users |
| `PATCH /api/users/<id>/` | admin | Change role, remove or restore access |
| `POST /api/users/<id>/set-password/` | admin | Set a new password |

Error statuses: `400` invalid input (per-field messages), `401` not signed in,
`403` wrong role, `404` unknown location, `409` valid request that conflicts with
the current warehouse state (location occupied or empty, pallet already in stock).

## Code map

```
config/      settings (all from environment variables), root URLs, health check
accounts/    User + role, AuthToken (login sessions), permission classes, user administration
warehouse/   Location, Pallet, Shuttle, ShuttleActivity models; services.py holds the
             load/unload/history/battery rules; routing.py finds the shuttle's shortest route;
             management/commands/ holds seed_demo and reset_demo
```

## Local vs hosted

| | Local evaluation | Hosted demo |
| --- | --- | --- |
| Database | SQLite file (`SQLITE_PATH`) | PostgreSQL (`DATABASE_URL`) |
| Server | `manage.py runserver` | `gunicorn config.wsgi:application` |
| Setup | `migrate` + `seed_demo` run by hand / by the evaluator | `build.sh` runs the same two commands on every deploy |
| Row locking | SQLite ignores `select_for_update`; it allows one writer at a time | PostgreSQL locks the location row during load/unload |

The same unique constraints protect the warehouse rules on both databases.
The hosted free tier sleeps when idle, so the first request after a pause can take up to about a minute.
