"""Connection helper for the meridianComposite composite database.

Kept deliberately thin: everything else in this package takes a `session`
object (anything with a `.run(query, **params)` method, matching the
neo4j driver's Session interface) so it can be unit tested with a fake/mock
session instead of a live database.

Config loading deliberately avoids python-dotenv's load_dotenv(), which
writes straight into the process-wide os.environ -- fine when this was its
own process, but this package is now also imported as a Blueprint inside a
single app alongside manufacturing's. The two demos share one Neo4j instance
and one set of credentials (NEO4J_URI/USERNAME/PASSWORD, ANTHROPIC_API_KEY),
so those are read as plain environment variables -- whatever is already
configured on the Cloud Run service keeps working, unchanged. The one value
that actually differs per demo, the composite database name, is hardcoded
below instead of read from config, so it can never be shadowed by the other
demo's setting.
"""
import os
from pathlib import Path

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent
COMPOSITE_DB = "meridiancomposite"
_KEYS = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD",
         "ANTHROPIC_API_KEY", "ANTHROPIC_CHAT_MODEL", "BLOOM_URL")

_env = None
_driver = None


def env():
    global _env
    if _env is None:
        _env = {}
        path = ROOT / ".env"
        if path.exists():
            for line in path.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    _env[k] = v
        for k in _KEYS:
            if os.environ.get(k):
                _env[k] = os.environ[k]
        _env.setdefault("NEO4J_COMPOSITE_DB", COMPOSITE_DB)
    return _env


def get_driver():
    global _driver
    if _driver is None:
        e = env()
        _driver = GraphDatabase.driver(e["NEO4J_URI"], auth=(e["NEO4J_USERNAME"], e["NEO4J_PASSWORD"]))
    return _driver


def get_session(driver):
    return driver.session(database=env().get("NEO4J_COMPOSITE_DB", COMPOSITE_DB))
