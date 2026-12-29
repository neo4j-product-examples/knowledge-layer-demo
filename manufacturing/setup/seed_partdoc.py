"""Seed the `partdoc` constituent with the parsed ECP-2291 (the orange graph).

In the demo the PDF is not parsed live. A button represents that action and the
app simply reveals what this script loaded. The shape mirrors what a document
extraction of data/documents/upload/ECP-2291_Valve_Substitution.pdf would yield.

Run from the repo root (the Neo4j DBMS hosting nordtrellcomposite must be running):
    uv run --with neo4j python setup/seed_partdoc.py          # load (idempotent)
    uv run --with neo4j python setup/seed_partdoc.py --reset  # delete everything in partdoc

Identifiers (part numbers, supplier names, module id) match setup/load_databricks.sql
and the documents graph, so this graph can be linked to them.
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


ALIAS = "partdoc"

SEED = """
USE {composite}.{alias}
MERGE (d:Document {{fileName: 'ECP-2291_Valve_Substitution.pdf'}})
  SET d.documentType = 'Engineering Change Proposal', d.title = 'Engineering Change Proposal ECP-2291'
MERGE (e:ChangeProposal {{ecpId: 'ECP-2291'}})
  SET e.title = 'Valve substitution, seawater cooling isolation valve',
      e.dateSubmitted = '2026-12-07',
      e.priority = 'Urgent, schedule driven',
      e.originator = 'Purchasing, Nordtrell Shipbuilding',
      e.reasonForChange = 'Original valve delivery is 41 days away. The Module 4 integration milestone is 19 days away. A substitute is available in 9 days.',
      e.costImpactUsd = 2300,
      e.deliveryImprovementDays = 32,
      e.equivalenceStatement = 'Stated equivalent in form, fit and function: same ASTM B62 body specification, 6 in. Class 150 flanged connection, 225 psig working pressure, ISO 5211 F10 actuator interface.',
      e.approvalStatus = 'Pending Chief Engineer approval'
MERGE (cur:Part {{partNumber: '4410-A'}})
  SET cur.modelNumber = 'HV-4410-A', cur.unitPriceUsd = 36100, cur.deliveryDays = 41,
      cur.description = 'Seawater cooling isolation valve (current)'
MERGE (new:Part {{partNumber: '4410-B'}})
  SET new.modelNumber = 'RV-4410-B', new.unitPriceUsd = 38400, new.deliveryDays = 9,
      new.description = 'Seawater cooling isolation valve (proposed substitute)'
MERGE (hs:Supplier {{name: 'Halvorsen Valve Works'}})
  SET hs.location = 'Erie, PA'
MERGE (rs:Supplier {{name: 'Ridgeway Flow Controls'}})
  SET rs.location = 'Akron, OH'
MERGE (a:Assembly {{moduleId: 'H14-M04'}})
  SET a.name = 'Seawater Cooling', a.moduleNumber = 4, a.hullId = 'H14', a.hullName = 'Hull 14'
MERGE (e)-[:EXTRACTED_FROM]->(d)
MERGE (e)-[:REPLACES]->(cur)
MERGE (e)-[:PROPOSES]->(new)
MERGE (e)-[:AFFECTS_ASSEMBLY]->(a)
MERGE (cur)-[:SUPPLIED_BY]->(hs)
MERGE (new)-[:SUPPLIED_BY]->(rs)
MERGE (new)-[:EQUIVALENT_TO]->(cur)
MERGE (cur)-[:INSTALLED_IN]->(a)
RETURN count(*) AS rows
"""

RESET = "USE {composite}.{alias} MATCH (n) DETACH DELETE n"
COUNT = "USE {composite}.{alias} MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"


def main():
    env = load_env()
    comp = env["NEO4J_COMPOSITE_DB"]
    fmt = {"composite": comp, "alias": ALIAS}
    driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USERNAME"], env["NEO4J_PASSWORD"]))
    with driver, driver.session(database=comp) as s:
        if "--reset" in sys.argv:
            s.run(RESET.format(**fmt)).consume()
            print("partdoc cleared")
        else:
            s.run(SEED.format(**fmt)).consume()
            print("partdoc seeded")
        for r in s.run(COUNT.format(**fmt)):
            print(f"  {r['label']}: {r['n']}")


if __name__ == "__main__":
    main()
