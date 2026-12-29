"""Shared test helpers. No database needed: FakeSession answers queries from a list of rules."""
import pytest

from app import db


class FakeSession:
    """Returns canned rows for any query containing a rule's text. Records every query it was given."""

    def __init__(self, rules=None):
        self.rules = rules or []  # [(substring, rows)]
        self.calls = []

    def run(self, cypher, **params):
        self.calls.append((cypher, params))
        for needle, rows in self.rules:
            if needle in cypher:
                return FakeResult(rows)
        return FakeResult([])


class FakeResult(list):
    def consume(self):
        return None


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    """Keep tests off the real .env and the real database."""
    monkeypatch.setattr(db, "_env", {"NEO4J_COMPOSITE_DB": "testcomposite", "DEMO_AS_OF_DATE": "2026-12-07"})
    from app import resolve
    resolve.clear_cache()
    yield
    resolve.clear_cache()


@pytest.fixture
def fake():
    return FakeSession
