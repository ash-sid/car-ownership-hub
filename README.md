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
affects them. Built on public data from NHTSA (United States) and Transport Canada. It also
lists manufacturer programs that may pay for a repair even though they are not recalls,
such as warranty extensions.

This project is not affiliated with NHTSA, Transport Canada or any vehicle manufacturer. It is
informational only and is not mechanical advice. A dealer or a mechanic can say what applies
to your car.

It's for people who buy used cars or own a car second-hand. Manufacturers send recall
notices to the original registered owner, so later owners often never hear about them.

Status: working end to end. A web front end lets anyone look up a car without an account,
and an account adds a garage with recall tracking, service reminders and email settings.
Behind it are the data pipelines, background jobs, recall emails, complaint-spike warnings,
a Redis cache, rate limits and data checks. It can be shared from one machine through a
Cloudflare Tunnel.

A tour with screenshots is at https://ash-sid.github.io/car-ownership-hub/.

![The home page](docs/images/home.png)

## Architecture

```mermaid
flowchart LR
    NHTSA[NHTSA files] --> P
    TC[Transport Canada CSV] --> P
    VPIC[vPIC VIN decoder] --> API
    subgraph Worker process
        S[Scheduler] --> Q[(jobs table)]
        Q --> W[Worker]
        W --> P[Ingest pipelines]
    end
    P -->|COPY, upsert, match| DB[(PostgreSQL)]
    W -->|alerts and reminders| M[Email via SMTP]
    API[FastAPI] <--> DB
    API <--> R[(Redis: cache and rate limits)]
    API -->|queues jobs| Q
    FE[Next.js front end] -->|same-origin /api proxy| API
    B[Browser] --> FE
```

The API and the worker are separate processes that share one Postgres database. The
database also holds the job queue, so a match and the job that emails it are created in
the same transaction. Redis is optional: without it the API only gets slower.

## Running locally

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```powershell
# From the repository root
Copy-Item .env.example .env   # then set POSTGRES_PASSWORD (also in the URLs) and AUTH_SECRET
docker compose up -d --build
```

- Web app: http://localhost:3000
- API: http://localhost:8000 (interactive docs at http://localhost:8000/docs)
- Mailpit (captured email, including recall alerts): http://localhost:8025

### The web app

The site in `web/` is a Next.js app (App Router, TypeScript, Tailwind CSS). Without an
account you can look a car up by VIN or by make, model and year and read its recalls,
complaint totals and recent complaint spikes. With an account you can save cars to a
garage, mark each recall as needing attention, fixed or not applicable, track services and
odometer readings, and choose which emails you get.

![Recall and complaint results for a car](docs/images/results.png)

The browser only talks to the Next.js server, which forwards `/api/*` to the API. The
login token lives in an httpOnly cookie that page scripts can't read, so the API needs no
CORS settings and the tunnel needs one address. The server also passes on the visitor's
address header, so rate limits stay per visitor. Signed-out visits to `/garage` and
`/settings` go to the login page and return afterwards.

![Tracked services and their status](docs/images/maintenance.png)

To work on it with hot reload, run the rest of the stack in Docker and the app on the
host:

```powershell
docker compose up -d postgres redis mailpit api worker
cd web
npm install
$env:API_URL = "http://localhost:8000"
npm run dev
```

### Loading data

The worker loads the data itself. On first start it queues the Transport Canada and
NHTSA recall ingests, the NHTSA complaints ingest and the manufacturer communications
ingest, then reruns the recall ingests daily and the other two weekly. Set `SCHEDULED_INGEST=false` in `.env` to turn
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
docker compose exec api python -m carhub.pipeline nhtsa-communications
```

The full complaints file is large (2.3 million complaints since 1995, about 1.6 GB in
Postgres, roughly 2.5 minutes to load). To load a smaller window, download one of
NHTSA's five-year `COMPLAINTS_RECEIVED_YYYY-YYYY.zip` files and pass it with `--file`.

Complaint spikes are checked after each complaints ingest and once a week. Only spikes
in the last finished month send emails. To fill in earlier months for the lookups
without emailing anyone:

```powershell
docker compose exec worker python -m carhub.worker backfill-spikes --months 12
```

To load a file you already downloaded, run it from the host instead:

```powershell
cd backend
uv run python -m carhub.pipeline tc-recalls --file C:\path\to\vrdb_full_monthly.csv
```

### Sharing it from your own machine

To let other people try the API, run the stack with the production override and a
Cloudflare Tunnel. The override binds every published port to localhost and passes the
visitor's address to the rate limiter, so the tunnel is the only way in from outside.
Mailpit stays private.

```powershell
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile quick-tunnel up -d --build
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs quick-tunnel   # the public address is in here
```

The tunnel points at the web app, which passes `/api/*` on to the API. A quick tunnel needs no account. Its `trycloudflare.com` address is random and changes
whenever the tunnel restarts. For a fixed address, create a tunnel in your Cloudflare
account, put its token in `.env` as `TUNNEL_TOKEN`, and use `--profile named-tunnel`
instead. The address only works while your machine and Docker are running.

### Tests

Tests run against the `carhub_test` database, which Compose creates on first start,
and a Redis database that each test flushes. CI runs the same suite against real
Postgres, Redis and Mailpit containers.

```powershell
cd backend
uv sync
uv run pytest
uv run ruff check .
uv run mypy
```

The front end has unit and component tests (Vitest) and browser tests (Playwright). The
browser tests run against the Compose stack with an override that swaps in a small stand-in
for NHTSA's VIN decoder, turns rate limits off because the tests register many accounts, and
needs two seeded Accord recalls. CI runs the same steps on every pull request:

```powershell
docker compose -f docker-compose.yml -f web/e2e/compose.e2e.yml up -d --build --wait postgres redis api web vpic
sh web/e2e/stack/seed.sh
cd web
npm test
npx playwright install chromium   # once
npm run e2e
```

Most tests cover one layer: parsers, pipelines, the queue, services or one API route.
`tests/integration` runs the whole path with only vPIC and the SMTP server faked. It
ingests both publishers' files, saves cars through the API, lets a worker send the
mail, then replays the ingests and the jobs and checks that each owner still received
each email once. Setting `MAILPIT_URL` adds a test that sends through a real SMTP
server.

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

### Email preferences

Every account gets recall alerts, service reminders and complaint-spike warnings. Four
switches control them, all on by default: `emails_enabled` (everything), `email_recalls`,
`email_reminders` and `email_spikes`. The master switch wins over the other three.

```powershell
Invoke-RestMethod http://localhost:8000/auth/me/email-preferences -Headers $h
Invoke-RestMethod -Method Patch http://localhost:8000/auth/me/email-preferences -Headers $h `
  -ContentType "application/json" -Body '{"email_spikes": false}'
```

A recall that arrives while recall emails are off isn't lost. It stays unsent, and the
next recall email after you switch them back on lists everything still open. Reminders
and spike warnings that come due while their switch is off are skipped.

### Maintenance

Log services and set how often each is due, by km, by months, or both (whichever comes
first). Service types are a fixed list (`GET /garage/service-types`), plus `other` with
a label of your own:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/garage/vehicles/1/intervals -Headers $h `
  -ContentType "application/json" `
  -Body '{"service_type": "oil_change", "every_km": 8000, "every_months": 6, "last_done_on": "2026-06-01", "last_done_km": 170000}'
Invoke-RestMethod -Method Post http://localhost:8000/garage/vehicles/1/services -Headers $h `
  -ContentType "application/json" -Body '{"service_type": "oil_change", "km": 182000}'
Invoke-RestMethod http://localhost:8000/garage/vehicles/1/maintenance -Headers $h
```

A service logged with km also counts as an odometer reading, so it has to fit between
the readings around it. `/maintenance` estimates today's odometer from your readings and
gives each interval its next due date and km, with a status: `ok`, `due_soon` (within 14
days or 1,000 km), `overdue`, `no_history` until the service has been logged once, or
`needs_km` when an interval has only a km limit and the last service has no odometer
reading to count from. A service is `due_soon` on its due date and `overdue` the day after.
A reading typed wrong can be removed with `DELETE /garage/vehicles/{id}/odometer/{reading_id}`.

### Looking up a vehicle

```powershell
curl "http://localhost:8000/vehicles/lookup?make=Honda&model=CR-V&year=2017"
```

This returns every NHTSA and Transport Canada recall covering that model year, plus a
complaint summary: totals (crashes, fires, injuries, deaths) and the five
most-complained-about systems. NHTSA files one complaint that names several components
as several lines, so totals count complaints once while the ranking counts each
component mention.

`complaint_spikes` lists the months in the last year when complaints about one system
jumped (see [Complaint spikes](#complaint-spikes)). A saved vehicle has the same list at
`GET /garage/vehicles/{id}/complaint-spikes`.

`free_repairs` and `other_communications` come from manufacturer communications (see
[Manufacturer communications](#manufacturer-communications)). A saved vehicle has them at
`GET /garage/vehicles/{id}/communications`.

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
recurring job has one key, so only one run is ever pending, however many workers
check the schedule. Besides the ingests, the schedule runs the service reminder check
daily and the spike check weekly. Those two run even with `SCHEDULED_INGEST=false`.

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

### Service reminders

Between readings, the odometer is estimated as the latest reading plus the average km
per day over the last year of readings. If the readings span less than two weeks, the
rate is too noisy to project from and only the month limit applies.

The daily check records a reminder for every service that is due soon or overdue and
queues its email. A reminder belongs to one due cycle (from one logged service to the
next), and `(interval_id, last_log_id)` is unique, so a cycle gets one reminder however
often the check runs. Sending works like recall emails: one email per car covering every
service that's due. A reminder whose service gets logged before the email goes out is
dropped. If an owner moves an interval out so the service is no longer due, the reminder
is dropped too, and they're reminded again at the new due date.

### Complaint spikes

A spike is a month in which complaints about one system of one model year rose well
above the year before. For every make, model, model year and system, the number of
complaints received last month is compared with the 12 months before it. The month is
flagged when the count is at least 5 and more than the mean plus three standard
deviations (a month with no complaints counts as 0). The minimum is there because a
model year with almost no complaints has a deviation near zero, so two or three would
otherwise count as a spike. Only finished months are checked: the complaints file is
refreshed weekly, so the current month always looks low.

One SQL statement does the whole check and reads only the 13 months involved. It takes
about half a second over 2.2 million complaints. A model year whose first complaint came
in less than six months earlier has little history to compare against, so its spikes are
kept but flagged, with a note that the rise may partly reflect more cars on the road.

New spikes are matched to saved vehicles in the same transaction, with a unique key per
vehicle and spike, and each owner gets one email per car. A spike that carries on into
the next month doesn't send another email. The email says plainly that owners filed more
complaints with NHTSA, which doesn't verify them, and that this isn't a confirmed
defect.

### Caching

Lookups are cached in Redis for ten minutes under the canonical make and model keys, so
`Chevy` and `Chevrolet` share one entry. VIN decodes are cached for a day. A version
number is part of every lookup's key. Each finished ingest and each spike check raises
it, so a new recall shows up straight away. The API works without Redis and only gets
slower.

### Rate limits

Counters in Redis limit each client. Public lookups get 60 requests a minute and VIN
routes 20, because they call vPIC. Login allows 10 a minute and registration 5 an hour
per IP address, and the garage and maintenance routes allow 120 a minute per user.
Going over returns 429 with a `Retry-After` header.

A client is the logged-in user if the request carries a valid token, and its IP address
otherwise. The address comes from the header named in `TRUSTED_PROXY_HEADER`, which the
public override sets for Cloudflare. Without that setting every client behind a proxy
looks like the proxy, so don't expose the API that way. If Redis is down the limits are
skipped, except on login and registration, which count in memory.
`RATE_LIMIT_ENABLED=false` turns them off.

### Data checks

A full ingest refuses to load if it has fewer rows than the largest of the last five good
runs: under 90% for recalls, under 80% for complaints. The run is recorded as failed and the tables
stay as they were. Rows that disappear from a full download are marked retired. They
drop out of lookups, spike counts and emails, and a row that comes back is restored.
Matches already made are kept. A load from `--file` never retires anything.

A daily job emails `ALERT_EMAIL` when an ingest hasn't succeeded within two of its
intervals or a job has run out of retries. It reports each problem once, and again only
if the problem clears and returns. Without `ALERT_EMAIL` it writes to the log.

## What broke and how I fixed it

- A published field size was wrong. One Transport Canada manufacturer recall number
  was longer than 64 characters and failed a load. Source strings are now `text`, not
  `varchar(n)`.
- A download URL vanished. NHTSA's single recalls zip returned 404. The pipeline now
  reads the pre-2010 and post-2010 files.
- Duplicate lines broke the upsert. Both sources repeat a recall once per vehicle
  category or recalled component, and Postgres refuses an upsert that touches a row
  twice. Lines are grouped by the natural key before the insert.
- The complaints layout kept changing. See the schema drift notes below.
- The same model had different names. `F-150` against `F150`, Mercedes classes
  against trims, the Outlander Sport against the RVR. Names are reduced to keys and
  mapped through an alias list.
- The same recall appeared twice. Honda filed one steering recall as `HN49` in
  Canada and as `C2N, P2O` in the US, so the manufacturer's code can't be the only
  link. Records are paired by code or by date and system, and each is shown with its
  twin.
- Rows that sources deleted lived on. NHTSA's file dropped about 5,500 complaints
  between loads, and upserts never remove anything. Rows missing from a full load are
  now marked retired and ignored by every read.
- A cache must not take the API down. Redis errors are swallowed and treated as a
  cache miss. For login, the first idea was to refuse requests when Redis is down, which
  would lock everyone out whenever Redis blipped. It now counts attempts in memory
  instead.

## Manufacturer communications

Recalls are not the only way a manufacturer pays for a repair. Warranty extensions,
customer satisfaction programs and service campaigns often reach only the first owner, by
letter. NHTSA publishes an index of what manufacturers send their dealers (service
bulletins, campaigns and extensions) in the `TSBS_RECEIVED_*` files. The `nhtsa-communications`
pipeline loads 2005 onward: about 181,000 communications and 1.1 million vehicle rows, 270 MB
in Postgres, around three and a half minutes. It runs weekly and never queues an email.

A lookup returns two things from it:

- `free_repairs`: programs that look like they pay for a repair, newest first, with an
  excerpt, a link to NHTSA's copy of the document when it has one (records from before about
  2021 mostly have no PDF) and a link to an NHTSA search for the document number.
- `other_communications`: a count of ordinary repair bulletins, grouped by system. A
  typical model year has dozens and some have over a thousand, and most describe one dealer
  repair, so they are counted, with the five busiest systems shown, and not listed.

The list is not complete. It only holds what manufacturers filed with NHTSA, and the
summaries are short. NHTSA types many real extensions as plain service bulletins (the
Infiniti Q50 turbocharger extension is one), so the pipeline reads the wording too. Paperwork such as newsletters, claim forms and reimbursement forms is set aside first and never
shown. A record NHTSA types as a service campaign is a campaign, and one it types as a warranty
program is a free repair. For everything else the wording is checked for phrases like "warranty
extension", "extends the warranty", "special coverage" or "customer satisfaction program". A match by
wording alone is shown as "May be a free-repair program", and every program says to ask a dealer to
check the VIN, since a program often covers only part of a model year.

If NHTSA has not yet published the new year's file name in January, the loader uses the
previous one and logs a warning. It also warns when nothing newer than 60 days has been added.

## Data sources

| Source | What | Licence |
|---|---|---|
| [NHTSA recalls flat files](https://static.nhtsa.gov/odi/ffdd/rcl/RCL.txt) | US recalls since 1967 | Public domain (US government work) |
| [NHTSA vPIC](https://vpic.nhtsa.dot.gov/api/) | VIN decoding (live API, no key) | Public domain (US government work) |
| [NHTSA complaints flat file](https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt) | US owner complaints since 1995 | Public domain (US government work) |
| [NHTSA manufacturer communications files](https://static.nhtsa.gov/odi/ffdd/tsbs/) | US service bulletins, campaigns and warranty extensions, 2005 onward | NHTSA's index is a US government work. The documents it lists are written by manufacturers and may carry their copyright, so only NHTSA's short summary is stored, a brief excerpt is shown and the link goes to NHTSA |
| [Transport Canada Vehicle Recalls Database](https://open.canada.ca/data/en/dataset/1ec92326-47ef-4110-b7ca-959fab03f96d) | Canadian recalls (full monthly CSV) | Open Government Licence - Canada |

The recall, complaint and vPIC rows are NHTSA's own data and are public domain.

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
web/               Next.js front end
    app/          pages and the /api proxy
    components/   UI pieces
    lib/          API client, proxy and helpers
    e2e/          Playwright tests
docker/           container init scripts
docker-compose.yml
docker-compose.prod.yml   localhost-only ports and the Cloudflare Tunnel
```

## License

MIT. See [LICENSE](LICENSE).
