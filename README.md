# Car Ownership Hub

Save your vehicles and find out when a safety recall or a spike in owner complaints
affects them. Built on public data from NHTSA (United States) and Transport Canada.

It's for people who buy used cars or own a car second-hand. Manufacturers send recall
notices to the original registered owner, so later owners often never hear about them.

Work in progress.

## Stack

- **API:** Python 3.12, FastAPI, Pydantic
- **Database:** PostgreSQL 16, SQLAlchemy 2, Alembic migrations
- **Local services:** Docker Compose (Postgres, Redis, Mailpit, API)
- **CI:** GitHub Actions: ruff, mypy (strict), and pytest against a real Postgres

## Running locally

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```powershell
# From the repository root
Copy-Item .env.example .env   # then set POSTGRES_PASSWORD (and the matching URLs)
docker compose up -d --build
```

- API: http://localhost:8000 (interactive docs at http://localhost:8000/docs)
- Mailpit (captured email): http://localhost:8025

### Tests

Tests run against the `carhub_test` database, which Compose creates on first start.

```powershell
cd backend
uv sync
uv run pytest
uv run ruff check .
uv run mypy
```

## Project layout

```
backend/
  src/carhub/
    api/          FastAPI app and routers
    models/       SQLAlchemy models
  alembic/        database migrations
  tests/
docker/           container init scripts
docker-compose.yml
```

## License

MIT. See [LICENSE](LICENSE).
