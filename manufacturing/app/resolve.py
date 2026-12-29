"""Live entity resolution across graphs.

Nothing is pre-matched. When a tool touches an entity that came from the proposal or the documents,
it asks `resolve` which production (Databricks) entity it is. A match is exact on the key
(normalized), or for supplier names, fuzzy above a threshold. Only a match creates anything: a
`Shadow` stub on each side and a `SIMILAR_TO` edge carrying matchType, confidence and matchedOn in
the `shadow` constituent. An entity that matches nothing is never shadowed. Every page load clears
the shadow graph, so each run resolves from scratch.

The Databricks virtual graph only supports simple queries, so candidates are fetched with a plain
MATCH and scored here in Python.
"""
import difflib
import re

from app import db
from app.graph import node

FUZZY_THRESHOLD = 0.85
_LEGAL = {"inc", "incorporated", "llc", "corp", "corporation", "co", "company", "ltd", "limited", "lp", "llp"}

# Production-side candidates: label -> (constituent query returning id, key, name; graph node label, node key prop)
TARGETS = {
    "Part": ("MATCH (n:Part) RETURN n.partId AS id, n.partNumber AS key, n.partNumber AS name", "partId"),
    "Supplier": ("MATCH (n:Supplier) RETURN n.supplierId AS id, n.supplierName AS key, n.supplierName AS name", "supplierId"),
    "PartCasting": ("MATCH (n:PartCasting) RETURN n.castingId AS id, n.heatLot AS key, n.heatLot AS name", "castingId"),
    "SupplierAlert": ("MATCH (n:SupplierAlert) RETURN n.alertId AS id, n.alertId AS key, n.alertId AS name", "alertId"),
    "Module": ("MATCH (n:Module) RETURN n.moduleId AS id, n.moduleId AS key, n.moduleName AS name", "moduleId"),
}

# (source graph, source label) -> (source lookup by key, production label, matched-on property, fuzzy?)
SOURCES = {
    ("partdoc", "Part"): ("MATCH (n:Part {partNumber: $k}) RETURN n.partNumber AS id, n.partNumber AS name", "Part", "partNumber", False),
    ("docs", "Part"): ("MATCH (n:Part {partNumber: $k}) RETURN n.partNumber AS id, n.partNumber AS name", "Part", "partNumber", False),
    ("partdoc", "Supplier"): ("MATCH (n:Supplier) RETURN n.name AS id, n.name AS name", "Supplier", "name", True),
    ("docs", "Supplier"): ("MATCH (n:Supplier) RETURN n.name AS id, n.name AS name", "Supplier", "name", True),
    ("docs", "HeatLot"): ("MATCH (n:HeatLot {heatLotId: $k}) RETURN n.heatLotId AS id, n.heatLotId AS name", "PartCasting", "heatLot", False),
    ("docs", "MaterialAlert"): ("MATCH (n:MaterialAlert {alertId: $k}) RETURN n.alertId AS id, n.alertId AS name", "SupplierAlert", "alertId", False),
    ("partdoc", "Assembly"): ("MATCH (n:Assembly {moduleId: $k}) RETURN n.moduleId AS id, n.name AS name", "Module", "moduleId", False),
}

_candidates = {}


def clear_cache():
    _candidates.clear()


def normalize(value):
    words = re.sub(r"[^\w\s]", " ", str(value or "")).lower().split()
    return " ".join(w for w in words if w not in _LEGAL)


def score(a, b):
    """1.0 for an exact match after normalizing, otherwise a 0-1 similarity ratio."""
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, " ".join(sorted(na.split())), " ".join(sorted(nb.split()))).ratio()


def best_match(key, candidates, fuzzy):
    """Pick the production candidate for a key. Returns (candidate, matchType, confidence) or None."""
    best = None
    for c in candidates:
        if not c["key"]:
            continue
        s = score(key, c["key"])
        if s == 1.0:
            return c, "exact", 1.0
        if fuzzy and s >= FUZZY_THRESHOLD and (best is None or s > best[2]):
            best = (c, "fuzzy", round(s, 2))
    return best


def _candidates_for(session, label):
    if label not in _candidates:
        _candidates[label] = db.q(session, "databricks", TARGETS[label][0])
    return _candidates[label]


WRITE = """
USE {c}.shadow
MERGE (a:Shadow:{sl} {{sourceGraph: $sg, sourceId: $sid}}) SET a.name = $sname
MERGE (b:Shadow:{dl} {{sourceGraph: 'databricks', sourceId: $did}}) SET b.name = $dname
MERGE (a)-[r:SIMILAR_TO]->(b) SET r.matchType = $mt, r.confidence = $conf, r.matchedOn = $on
"""


def resolve(session, source_graph, label, key):
    """Resolve one entity from `source_graph` to production data and record the match.
    Returns a match dict (with graph nodes for the pane) or None if the entity does not match."""
    spec = SOURCES[(source_graph, label)]
    lookup, dbx_label, matched_on, fuzzy = spec
    src = db.q(session, source_graph, lookup, k=key)
    if fuzzy:  # the lookup returned every source entity; keep the closest one to the key
        src = [r for r in src if score(key, r["name"]) >= FUZZY_THRESHOLD]
        src.sort(key=lambda r: -score(key, r["name"]))
    if not src:
        return None
    src = src[0]
    found = best_match(src["name"] if matched_on == "name" else key, _candidates_for(session, dbx_label), fuzzy)
    if not found:
        return None
    cand, match_type, conf = found
    session.run(WRITE.format(c=db.composite(), sl=label, dl=dbx_label), sg=source_graph, sid=src["id"], sname=src["name"],
                did=cand["id"], dname=cand["name"], mt=match_type, conf=conf, on=matched_on).consume()
    return {"sourceGraph": source_graph, "sourceLabel": label, "sourceId": src["id"], "sourceName": src["name"],
            "dbxLabel": dbx_label, "dbxId": cand["id"], "dbxName": cand["name"],
            "matchType": match_type, "confidence": conf, "matchedOn": matched_on}


def match_summary(m):
    return {"fromGraph": m["sourceGraph"], "matchType": m["matchType"], "confidence": m["confidence"], "matchedOn": m["matchedOn"]}


def link_match(delta, m, dbx_node=None):
    """Add the source node, the production node and the SIMILAR_TO edge to a graph delta."""
    s = node(m["sourceGraph"], m["sourceLabel"], m["sourceId"], m["sourceName"])
    t = dbx_node or node("databricks", m["dbxLabel"], m["dbxId"], m["dbxName"])
    delta.link(s, t, "SIMILAR_TO" if m["confidence"] == 1.0 else f"SIMILAR_TO {m['confidence']:.2f}")


def clear_shadow(session):
    session.run(f"USE {db.composite()}.shadow MATCH (n) DETACH DELETE n").consume()
    clear_cache()
