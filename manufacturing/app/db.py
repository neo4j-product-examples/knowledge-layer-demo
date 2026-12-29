"""Database access for the Nordtrell agent.

Every query goes through the local composite database (nordtrellcomposite) and names the
constituent it targets with `USE <composite>.<alias>`:

    databricks  production virtual graph (read-only; no OPTIONAL MATCH, no variable-length paths)
    docs        technical documents graph (Document Intelligence)
    partdoc     the parsed ECP-2291
    decisions   decision history
    shadow      cross-graph entity matches
    ontology    the map of the knowledge layer
"""
import os
import datetime
import decimal
from pathlib import Path

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent

# This app shares one Neo4j instance and one set of credentials with
# financial_services (NEO4J_URI/USERNAME/PASSWORD, ANTHROPIC_API_KEY), read
# below as plain environment variables -- whatever is already configured on
# the Cloud Run service keeps working, unchanged. The one value that
# actually differs per demo, the composite database name, is hardcoded here
# instead of read from config, so it can never be shadowed by the other
# demo's setting.
COMPOSITE_DB = "shipbuilding"

_driver = None
_env = None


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
        # real environment variables win, so a container can be configured without a .env file
        for k in ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "ANTHROPIC_API_KEY",
                  "ANTHROPIC_CHAT_MODEL", "DEMO_AS_OF_DATE", "BLOOM_URL"):
            if os.environ.get(k):
                _env[k] = os.environ[k]
        _env.setdefault("NEO4J_COMPOSITE_DB", COMPOSITE_DB)
    return _env


def composite():
    return env()["NEO4J_COMPOSITE_DB"]


def get_driver():
    global _driver
    if _driver is None:
        e = env()
        _driver = GraphDatabase.driver(e["NEO4J_URI"], auth=(e["NEO4J_USERNAME"], e["NEO4J_PASSWORD"]))
    return _driver


def get_session():
    return get_driver().session(database=composite())


def q(session, alias, cypher, **params):
    """Run a read or write query against one constituent and return rows as plain dicts."""
    result = session.run(f"USE {composite()}.{alias}\n{cypher}", **params)
    return [dict(r) for r in result]


def props(node):
    """A graph node as a plain dict with JSON-friendly values."""
    return {k: plain(v) for k, v in dict(node).items()} if node is not None else None


def plain(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()[:10]
    if hasattr(v, "iso_format"):  # neo4j.time.Date / DateTime
        return v.iso_format()[:10]
    return v


def to_date(v):
    """Dates arrive as strings, python dates or neo4j dates depending on the constituent."""
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    if hasattr(v, "to_native"):
        n = v.to_native()
        return n.date() if isinstance(n, datetime.datetime) else n
    return datetime.date.fromisoformat(str(v)[:10])


def as_of():
    """The demo's 'today'. Databricks dates are relative to the day the SQL was loaded."""
    v = env().get("DEMO_AS_OF_DATE", "").strip()
    return datetime.date.fromisoformat(v) if v else datetime.date.today()
