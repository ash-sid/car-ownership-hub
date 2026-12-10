"""Shared FastAPI dependencies."""

from fastapi import Request

from carhub.services.vin import VinDecoder


def get_vin_decoder(request: Request) -> VinDecoder:
    """The app-wide vPIC client, created at startup (see ``create_app``)."""
    decoder: VinDecoder = request.app.state.vin_decoder
    return decoder
