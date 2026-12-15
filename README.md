# Car Ownership Hub

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Pydantic-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2%20%2B%20Alembic-D71F00?logo=sqlalchemy&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)
![Tested with pytest](https://img.shields.io/badge/Tested%20with-pytest-0A9EDC?logo=pytest&logoColor=white)
![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)

Save your vehicles and find out when a safety recall or a spike in owner complaints
affects them. Built on public data from NHTSA (United States) and Transport Canada.

It's for people who buy used cars or own a car second-hand. Manufacturers send recall
notices to the original registered owner, so later owners often never hear about them.

Status: the back end works. It covers the data pipelines, accounts, the garage, recall
matching, background jobs and recall emails. Maintenance reminders, complaint-spike
warnings and a web front end are next.

## Stack

- **API:** Python 3.12, FastAPI, Pydantic
- **Auth:** argon2id password hashing (pwdlib), JWT bearer tokens (PyJWT)
- **Database:** PostgreSQL 16, SQLAlchemy 2, Alembic migrations
- **Background jobs:** a job queue in a Postgres table, worked with `SELECT ... FOR UPDATE SKIP LOCKED`
- **Email:** SMTP; Mailpit catches everything locally
- **Local services:** Docker Compose (Postgres, Redis, Mailpit, API, worker)
- **CI:** GitHub Actions: ruff, mypy (strict), and pytest against real Postgres and Mailpit services

## Running locally

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```powershell
# From the repository root
Copy-Item .env.example .env   # then set POSTGRES_PASSWORD (also in the URLs) and AUTH_SECRET
docker compose up -d --build
```

- API: http://localhost:8000 (interactive docs at http://localhost:8000/docs)
- Mailpit (captured email, including recall alerts): http://localhost:8025

### Loading data

The worker loads the data itself. On first start it queues the Transport Canada and
NHTSA recall ingests and the NHTSA complaints ingest, then reruns the recall ingests
daily and the complaints ingest weekly. Set `SCHEDULED_INGEST=false` in `.env` to turn
that off.

Each pipeline downloads the latest public file, loads it, and records the run in the
`ingestion_runs` table. Reruns are safe because unchanged rows are left alone. To queue
a run now, or to run one directly:

```powershell
docker compose exec worker python -m carhub.worker ingest tc-recalls   # queued for the worker
docker compose exec api python -m carhub.pipeline model-aliases         # runs here and now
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

`GET /garage/vehicles/{id}/recalls` lists the recalls that apply to a vehicle. Each
vehicle in the garage has a `recall_count` and a `recalls_needing_attention` count.

Public data can't say whether a particular car was repaired, so the owner records it.
Every matched recall starts as `needs_attention`. Mark it `fixed` or `not_applicable`,
with an optional note:

```powershell
Invoke-RestMethod -Method Patch http://localhost:8000/garage/vehicles/1/recalls/42 -Headers $h `
  -ContentType "application/json" -Body '{"status": "fixed", "note": "Done at the dealer"}'
```

The recall list can be filtered with `?status=needs_attention`. It also returns a
`notice` explaining what the data can't show, with links to official VIN checks. Each
recall has an `official_url` pointing at its NHTSA or Transport Canada page.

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

### Checking a VIN for recalls

```powershell
curl "http://localhost:8000/vehicles/vin/1HGCM82633A004352/recalls"
```

No account is needed. The VIN is decoded, then recalls are looked up by make, model
and year as in `/vehicles/lookup`. The list means "may apply": the response's `notice`
says so and links to NHTSA's VIN lookup. NHTSA has no public API for a single VIN's
open recalls. Its VIN check exists only as a web page.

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

Public data lists the vehicles a recall covers by make, model and year. It can't show
whether a particular car has been repaired, which is why owners set each match's status
themselves.

### Background jobs

Jobs live in a `jobs` table. A worker claims the next due job with
`SELECT ... FOR UPDATE SKIP LOCKED`, so concurrent workers never pick the same row. The
claim commits straight away and gives the job a lease (`locked_until`). That way a
long job, such as the complaints load, never holds a transaction open, and if a worker
dies its job is handed out again when the lease runs out.

A failed attempt goes back in the queue with exponential backoff (30 s, doubling, capped
at an hour, with some random jitter). Once a job has used its attempts it is marked
`failed` with the last error. A job that can't succeed, such as one with a malformed
payload, fails at once without retrying. A partial unique index on `dedupe_key` allows
at most one queued or running copy of the same work. The schedule relies on it: each
recurring ingest has one key, so only one run is ever pending, however many workers
check the schedule.

Because a job can run again after a crash, every handler is idempotent. Ingests upsert
full dumps, and recall emails check before sending (below).

```powershell
docker compose exec worker python -m carhub.worker enqueue ingest --payload '{"pipeline": "nhtsa-recalls"}'
```

### Recall emails

Each new match from an ingest or an alias reload queues a `notify_recall` job in the
same transaction that creates the match, so a match never exists without its job. The
job:

1. locks the vehicle row (`SELECT ... FOR UPDATE`), so jobs for the same car wait for
   each other;
2. collects every match of that car that hasn't been emailed and still needs
   attention;
3. sends one email covering all of them and sets `notified_at` on each, in the same
   transaction.

An ingest that adds three recalls to one car therefore sends one email. The first job
sends it and the other two find nothing left. Rerunning jobs, queueing them twice or
racing workers on them still ends with each match in exactly one email, and the test
suite checks each case. One gap remains: if the worker crashes after the SMTP server
accepted the message but before the commit, the retry sends a second copy. A database
transaction can't include the mail server's acceptance, so this can't be closed
completely.

Adding a vehicle matches it immediately. If any recalls apply, the owner gets one
summary email listing them ("2 recalls listed for your 2017 HONDA CR-V"), and after that
an email whenever a new recall applies. A recall marked fixed or not applicable before
the summary goes out is left out of it.

### One recall, two publishers

Many recalls appear in both datasets under different numbers. The manufacturer's own
campaign code doesn't always help either: Honda filed one steering recall as `HN49`
with Transport Canada and as `C2N, P2O` with NHTSA. Two records for the same car are
treated as one recall when they come from different sources and either share a
manufacturer code (issued within a year of each other) or were issued within a week of
each other for the same system. Each source's component names are mapped to about a
dozen shared categories for that comparison.

Measured on the full datasets, the rule finds every pair that a shared manufacturer
code within 90 days identifies, and about 9 in 10 of its pairings are such a pair. Most
of the others are cases where NHTSA split one Canadian recall into several campaigns.
Both records are kept. The garage list shows each one's twin in `also_published_as`,
and emails describe the recall once, linking both publishers' pages. A recall isn't
emailed if its twin was already emailed or marked fixed or not applicable.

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
    worker/       job queue, scheduler and worker (python -m carhub.worker)
  alembic/        database migrations
  tests/
docker/           container init scripts
docker-compose.yml
```

## License

MIT. See [LICENSE](LICENSE).
