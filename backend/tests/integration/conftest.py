"""Integration tests reuse the API fixtures (fake VIN decoder, logged-in users)."""

from tests.api.conftest import api, owner, stranger

__all__ = ["api", "owner", "stranger"]
