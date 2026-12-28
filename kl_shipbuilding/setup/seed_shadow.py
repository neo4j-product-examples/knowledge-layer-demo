"""Resolve entities across graphs and record the matches in the `shadow` constituent.

Composite databases cannot hold a relationship that spans two constituents, and the
Databricks virtual graph is read-only. So cross-graph links live here: a small `Shadow`
node for each matched entity (just enough to identify it: sourceGraph + sourceId + name)
joined by a `SIMILAR_TO` edge. Everything else about an entity stays in its own graph and is
read live from there. An entity that matches nothing is never shadowed.

Matching is deterministic and key-based (exact match after trimming and lower-casing):
    partdoc.Part.partNumber        <-> databricks.Part.partNumber
    docs.Part.partNumber           <-> databricks.Part.partNumber
    partdoc/docs.Supplier.name     <-> databricks.Supplier.supplierName
    docs.HeatLot.heatLotId         <-> databricks.PartCasting.heatLot
    docs.MaterialAlert.alertId     <-> databricks.SupplierAlert.alertId
    partdoc.Assembly.moduleId      <-> databricks.Module.moduleId
Databricks is the system of record, so every match has a Databricks endpoint.

Run from the repo root (the DBMS hosting nordtrellcomposite must be running):
    uv run --with neo4j python setup/seed_shadow.py            # (re)build all matches
    uv run --with neo4j python setup/seed_shadow.py --reset    # delete everything in shadow
"""
import sys
from pathlib import Path

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent


def load_env():
    env = {}
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


# Each side: (constituent, node label, Cypher returning id/key/name). `id` becomes sourceId.
DBX = "databricks"
SIDES = {
    "dbx.Part": (DBX, "Part", "MATCH (n:Part) RETURN n.partId AS id, n.partNumber AS key, n.partNumber AS name"),
    "dbx.Supplier": (DBX, "Supplier", "MATCH (n:Supplier) RETURN n.supplierId AS id, n.supplierName AS key, n.supplierName AS name"),
    "dbx.PartCasting": (DBX, "PartCasting", "MATCH (n:PartCasting) RETURN n.castingId AS id, n.heatLot AS key, n.heatLot AS name"),
    "dbx.SupplierAlert": (DBX, "SupplierAlert", "MATCH (n:SupplierAlert) RETURN n.alertId AS id, n.alertId AS key, n.alertId AS name"),
    "dbx.Module": (DBX, "Module", "MATCH (n:Module) RETURN n.moduleId AS id, n.moduleId AS key, n.moduleName AS name"),
    "docs.Part": ("docs", "Part", "MATCH (n:Part) RETURN n.partNumber AS id, n.partNumber AS key, n.partNumber AS name"),
    "docs.Supplier": ("docs", "Supplier", "MATCH (n:Supplier) RETURN n.name AS id, n.name AS key, n.name AS name"),
    "docs.HeatLot": ("docs", "HeatLot", "MATCH (n:HeatLot) RETURN n.heatLotId AS id, n.heatLotId AS key, n.heatLotId AS name"),
    "docs.MaterialAlert": ("docs", "MaterialAlert", "MATCH (n:MaterialAlert) RETURN n.alertId AS id, n.alertId AS key, n.alertId AS name"),
    "partdoc.Part": ("partdoc", "Part", "MATCH (n:Part) RETURN n.partNumber AS id, n.partNumber AS key, n.partNumber AS name"),
    "partdoc.Supplier": ("partdoc", "Supplier", "MATCH (n:Supplier) RETURN n.name AS id, n.name AS key, n.name AS name"),
    "partdoc.Assembly": ("partdoc", "Assembly", "MATCH (n:Assembly) RETURN n.moduleId AS id, n.moduleId AS key, n.name AS name"),
}

# (source side, databricks side, property matched on)
MATCHES = [
    ("partdoc.Part", "dbx.Part", "partNumber"),
    ("docs.Part", "dbx.Part", "partNumber"),
    ("partdoc.Supplier", "dbx.Supplier", "name"),
    ("docs.Supplier", "dbx.Supplier", "name"),
    ("docs.HeatLot", "dbx.PartCasting", "heatLot"),
    ("docs.MaterialAlert", "dbx.SupplierAlert", "alertId"),
    ("partdoc.Assembly", "dbx.Module", "moduleId"),
]

MERGE_NODES = """
USE {c}.shadow
UNWIND $rows AS row
MERGE (n:Shadow:{label} {{sourceGraph: $sourceGraph, sourceId: row.id}})
SET n.name = row.name
"""

MERGE_EDGES = """
USE {c}.shadow
UNWIND $rows AS row
MATCH (a:Shadow {{sourceGraph: $srcGraph, sourceId: row.srcId}})
MATCH (b:Shadow {{sourceGraph: 'databricks', sourceId: row.dbxId}})
MERGE (a)-[r:SIMILAR_TO]->(b)
SET r.matchType = 'exact', r.confidence = 1.0, r.matchedOn = $matchedOn
"""

RESET = "USE {c}.shadow MATCH (n) DETACH DELETE n"
COUNT_NODES = "USE {c}.shadow MATCH (n:Shadow) RETURN n.sourceGraph AS graph, [l IN labels(n) WHERE l <> 'Shadow'][0] AS label, count(*) AS n ORDER BY graph, label"
COUNT_EDGES = "USE {c}.shadow MATCH (a:Shadow)-[r:SIMILAR_TO]->(b:Shadow) RETURN a.sourceGraph AS fromGraph, count(*) AS edges ORDER BY fromGraph"


def norm(v):
    return v.strip().lower() if isinstance(v, str) else v


def fetch(session, comp, side):
    graph, _label, cypher = SIDES[side]
    return [dict(r) for r in session.run(f"USE {comp}.{graph} {cypher}")]


def main():
    env = load_env()
    comp = env["NEO4J_COMPOSITE_DB"]
    fmt = {"c": comp}
    driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USERNAME"], env["NEO4J_PASSWORD"]))
    with driver, driver.session(database=comp) as s:
        if "--reset" in sys.argv:
            s.run(RESET.format(**fmt)).consume()
            print("shadow cleared")
            return
        s.run(RESET.format(**fmt)).consume()  # rebuild from scratch so stale matches never linger
        total = 0
        for src, dbx, matched_on in MATCHES:
            src_rows = fetch(s, comp, src)
            dbx_rows = fetch(s, comp, dbx)
            by_key = {}
            for r in dbx_rows:
                if r["key"]:
                    by_key.setdefault(norm(r["key"]), []).append(r)
            pairs = []
            for r in src_rows:
                if not r["key"]:
                    continue
                for d in by_key.get(norm(r["key"]), []):
                    pairs.append((r, d))
            src_graph, src_label, _ = SIDES[src]
            dbx_graph, dbx_label, _ = SIDES[dbx]
            if pairs:
                src_nodes = {p[0]["id"]: p[0] for p in pairs}.values()
                dbx_nodes = {p[1]["id"]: p[1] for p in pairs}.values()
                s.run(MERGE_NODES.format(c=comp, label=src_label), sourceGraph=src_graph, rows=list(src_nodes)).consume()
                s.run(MERGE_NODES.format(c=comp, label=dbx_label), sourceGraph="databricks", rows=list(dbx_nodes)).consume()
                s.run(MERGE_EDGES.format(c=comp), srcGraph=src_graph, matchedOn=matched_on,
                      rows=[{"srcId": a["id"], "dbxId": b["id"]} for a, b in pairs]).consume()
            unmatched = [r["name"] for r in src_rows if r["key"] and norm(r["key"]) not in by_key]
            total += len(pairs)
            print(f"{src:20s} -> {dbx:18s} on {matched_on:10s}: {len(pairs)} matches" + (f"  (unmatched: {unmatched})" if unmatched else ""))
        print(f"total matches: {total}")
        print("shadow nodes:")
        for r in s.run(COUNT_NODES.format(**fmt)):
            print(f"  {r['graph']}.{r['label']}: {r['n']}")
        print("SIMILAR_TO edges by source graph:")
        for r in s.run(COUNT_EDGES.format(**fmt)):
            print(f"  {r['fromGraph']}: {r['edges']}")


if __name__ == "__main__":
    main()
