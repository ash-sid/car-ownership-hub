"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from carhub.api.routers import auth, garage, health, maintenance, stats, vehicles
from carhub.ratelimit import add_rate_limit_headers
from carhub.services import auth as auth_service
from carhub.services.vin import VinDecoder


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    auth_service.check_config()
    app.state.vin_decoder = VinDecoder()
    try:
        yield
    finally:
        app.state.vin_decoder.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Car Ownership Hub API",
        lifespan=lifespan,
        version="0.1.0",
        description=(
            "Vehicle recalls and complaint data from NHTSA and Transport Canada, "
            "matched to the vehicles you own."
        ),
    )
    app.middleware("http")(add_rate_limit_headers)
    app.include_router(health.router)
    app.include_router(stats.router)
    app.include_router(auth.router)
    app.include_router(garage.router)
    app.include_router(maintenance.router)
    app.include_router(vehicles.router)
    return app


app = create_app()
