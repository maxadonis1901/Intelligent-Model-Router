"""Shared by every test: nothing here may read the owner's real .env."""

import pytest


@pytest.fixture(autouse=True)
def no_real_env_file(monkeypatch):
    """The keys and spend caps in .env belong to real runs. A test sets what it needs itself."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: False)
