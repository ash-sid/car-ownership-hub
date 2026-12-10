# Car Ownership Hub

Save your vehicles and find out when a safety recall or a spike in owner complaints
affects them. Built on public data from NHTSA (United States) and Transport Canada.

It's for people who buy used cars or own a car second-hand. Manufacturers send recall
notices to the original registered owner, so later owners often never hear about them.

Status: the back end (data pipelines, accounts, garage and recall matching) works;
email alerts, maintenance reminders and a web front end are next.

## Stack

- **API:** Python 3.12, FastAPI, Pydantic
- **Auth:** argon2id password hashing (pwdlib), JWT bearer tokens (PyJWT)
- **Database:** PostgreSQL 16, SQLAlchemy 2, Alembic migrations
- **Local services:** Docker Compose (Postgres, Redis, Mailpit, API)
- **CI:** GitHub Actions: ruff, mypy (strict), and pytest against a real Postgres

## Running locally

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```powershell
# From the repository root
Copy-Item .env.example .env   # then set POSTGRES_PASSWORD (also in the URLs) and AUTH_SECRET
docker compose up -d --build
```

- API: http://localhost:8000 (interactive docs at http://localhost:8000/docs)
- Mailpit (captured email): http://localhost:8025

### Loading data

Each pipeline downloads the latest public file, loads it, and records the run in the
`ingestion_runs` table. Reruns are safe: unchanged rows are left alone.

```powershell
docker compose exec api python -m carhub.pipeline model-aliases
docker compose exec api python -m carhub.pipeline tc-recalls
docker compose exec api python -m carhub.pipeline nhtsa-recalls
docker compose exec api python -m carhub.pipeline nhtsa-complaints
```

The full complaints file is large (2.3 million complaints since 1995, about 1.6 GB in
Postgres, roughly 2.5 minutes to load). To load a smaller window, download one of
NHTSA's five-year `COMPLAINTS_RECEIVED_YYYY-YYYY.zip` files and pass it with `--file`.

To load a file you already downloaded, run it from the host instead:

```powershell
cd backend
uv run python -m carhub.pipeline tc-recalls --file C:\path\to\vrdb_full_monthly.csv
```

### Tests

Tests run against the `carhub_test` database, which Compose creates on first start.

```powershell
cd backend
uv sync
uv run pytest
uv run ruff check .
uv run mypy
```

## Using the API

Everything is also browsable at http://localhost:8000/docs.

### Accounts

```powershell
curl -X POST http://localhost:8000/auth/register -H "Content-Type: application/json" `
  -d '{"email": "you@example.com", "password": "a long passphrase"}'
curl -X POST http://localhost:8000/auth/token -d "username=you@example.com&password=a long passphrase"
```

`/auth/token` follows the OAuth2 password flow, so the **Authorize** button in `/docs`
works. Passwords are hashed with argon2id (`pwdlib`), and tokens are short-lived HS256
JWTs (`PyJWT`) signed with `AUTH_SECRET`. The API refuses to start without that secret.
A failed login takes the same time and returns the same error whether or not the
email exists.

### Your garage

All `/garage` routes need a bearer token. Add a vehicle by VIN (decoded with vPIC) or by
make, model and year, then record odometer readings:

```powershell
$h = @{ Authorization = "Bearer <token>" }
Invoke-RestMethod -Method Post http://localhost:8000/garage/vehicles -Headers $h `
  -ContentType "application/json" -Body '{"vin": "1HGCM82633A004352", "nickname": "Daily"}'
Invoke-RestMethod -Method Post http://localhost:8000/garage/vehicles/1/odometer -Headers $h `
  -ContentType "application/json" -Body '{"km": 182000}'
```

Readings can't go backwards: a reading lower than an earlier one, or higher than a later
one, is rejected. Other users' vehicles return 404, so IDs don't reveal what exists.

`GET /garage/vehicles/{id}/recalls` lists the recalls that apply to a vehicle, and every
vehicle in the garage carries a `recall_count`.

### Looking up a vehicle

```powershell
curl "http://localhost:8000/vehicles/lookup?make=Honda&model=CR-V&year=2017"
```

This returns every NHTSA and Transport Canada recall covering that model year, plus a
complaint summary: totals (crashes, fires, injuries, deaths) and the five
most-complained-about systems. NHTSA files one complaint that names several components
as several lines, so totals count complaints once while the ranking counts each
component mention.

### Decoding a VIN

```powershell
curl "http://localhost:8000/vehicles/vin/1HGCM82633A004352"
```

The VIN is checked locally first (17 characters, no I/O/Q), then decoded by NHTSA's
[vPIC](https://vpic.nhtsa.dot.gov/api/) service. The response includes the canonical
make/model keys used by the lookup, and `check_digit_valid`, which catches most typos
in North American VINs. If vPIC is down the API returns 503.

## How it works

### Ingest

1. Download the full file. Sources publish complete dumps, not change feeds.
2. Parse and validate each line. Lines that can't be matched to a vehicle (unknown
   model year, tires, child seats, loose equipment) are skipped and counted.
3. `COPY` the rows into a temporary staging table.
4. Upsert into `recalls` in one statement, keyed on
   `(source, campaign_number, make, model, year_from)`. Lines that repeat a key (NHTSA
   lists each recalled component separately) are merged first. Rows only update when a field
   actually changed (`IS DISTINCT FROM`), so a rerun of the same file writes nothing.
5. Record the outcome (rows read, inserted, updated, skipped, or the error) in
   `ingestion_runs`. The load runs in a single transaction, so a failed run leaves the
   table as it was.

### Matching names across sources

Makes and models are stored as published (tidied) for display. Each name is also
reduced to a key with only letters and digits, so `F-150` and `F150` compare equal.

Some differences need more than that. NHTSA lists Mercedes-Benz recalls by trim
(`C 300`, `AMG C43`) while Transport Canada uses the class (`C CLASS`). Mitsubishi
sells the Outlander Sport as the RVR in Canada. A curated alias list
([`model_aliases.csv`](backend/src/carhub/pipeline/data/model_aliases.csv)) maps these to
one canonical name. Make-only aliases (`CHEVY` → `CHEVROLET`) apply first, then model
aliases. The resolution lives in one SQL function, `canonical_vehicle_key()`, used by
every ingest and for user-entered vehicles. Rows keep their raw key next to the
canonical one, so reloading the alias list re-keys existing data in place.

### Recall matching

A recall applies to a vehicle when their canonical make and model keys are equal and the
vehicle's model year is within the recall's range. Matches live in
`vehicle_recall_matches`, which has a unique key on `(vehicle_id, recall_id)`.
Matching is one `INSERT ... SELECT ... ON CONFLICT DO NOTHING`, so it can run any number
of times and only ever adds missing rows. It runs:

- when a vehicle is added (against every known recall),
- at the end of every recall ingest, in the same transaction as the load, so a new
  recall is never visible without its matches,
- after the alias list is reloaded, since re-keyed rows can line up with new vehicles.

Public data says which vehicles a recall covers, not whether a particular car has been
repaired, so owners should confirm with a dealer using their VIN.

## Data sources

| Source | What | Licence |
|---|---|---|
| [NHTSA recalls flat files](https://static.nhtsa.gov/odi/ffdd/rcl/RCL.txt) | US recalls since 1967 | Public domain (US government work) |
| [NHTSA vPIC](https://vpic.nhtsa.dot.gov/api/) | VIN decoding (live API, no key) | Public domain (US government work) |
| [NHTSA complaints flat file](https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt) | US owner complaints since 1995 | Public domain (US government work) |
| [Transport Canada Vehicle Recalls Database](https://open.canada.ca/data/en/dataset/1ec92326-47ef-4110-b7ca-959fab03f96d) | Canadian recalls (full monthly CSV) | Open Government Licence - Canada |

Transport Canada publishes recalls only, not owner complaints, so complaint data
covers US vehicles only. Mileage is converted from miles to kilometres on ingest.

### Schema drift in the complaints file

The complaints layout has changed over the years, and the parser handles each version:

- Fields were added in 2007, 2014, 2015 and April 2026. Only the first 20 fields are
  required; later ones are read when present.
- In May 2021 NHTSA started publishing blank Y/N fields as `N` and blank numbers as `0`.
  A mileage of `0` is treated as unknown, and so are implausible values like 9,999,999.
- Personal details in the file (city, partial VIN, dealer, vehicle operator) are not
  loaded.

## Project layout

```
backend/
  src/carhub/
    api/          FastAPI app and routers
    schemas/      Pydantic response models
    services/     queries and business logic
    models/       SQLAlchemy models
    pipeline/     ingest pipelines (python -m carhub.pipeline)
  alembic/        database migrations
  tests/
docker/           container init scripts
docker-compose.yml
```

## License

MIT. See [LICENSE](LICENSE).
