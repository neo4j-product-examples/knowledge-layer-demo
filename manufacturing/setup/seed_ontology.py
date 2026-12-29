"""Seed the `ontology` constituent: the map of how the knowledge layer fits together.

This is a small meta-graph, not a copy of any data (it is what the "View Ontology" panel draws):
    (:DataProduct)            one hub per constituent: what it holds, how it is backed, its colour
    (:SchemaEntity)           one leaf per real node label in that constituent
    (DataProduct)-[:HAS_ENTITY]->(SchemaEntity)
    (SchemaEntity)-[:RELATES {label, description}]->(SchemaEntity)   the real relationship types
    (DataProduct)-[:<TYPE> {description}]->(DataProduct)             how constituents relate

Labels and relationship types below were read from the live graphs, so the panel shows
what is really there. All writes are MERGE-based, so it is safe to re-run.

Run from the repo root (the DBMS hosting nordtrellcomposite must be running):
    uv run --with neo4j python setup/seed_ontology.py            # load
    uv run --with neo4j python setup/seed_ontology.py --reset    # delete everything in ontology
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


PRODUCTS = [
    dict(productId="databricks", name="Production Virtual Graph", shortCode="PROD", color="#2B5876",
         backend="Aura Virtual Graph over Databricks. Read-only, nothing copied.",
         description="Nordtrell's production data: hulls, modules, bill of materials, parts, suppliers and sub-tier "
                     "suppliers, casting heat lots, purchase orders, quotes, inventory, work orders and supplier "
                     "alerts. Queried live in Databricks, so a receipt that posts mid-demo shows up in the next query."),
    dict(productId="partdoc", name="Parsed Change Proposal", shortCode="ECP", color="#E8833A",
         backend="Native graph database",
         description="The engineering change proposal ECP-2291 as submitted: the valve being replaced, the "
                     "substitute, their suppliers, and the assembly affected. It knows only what the PDF says."),
    dict(productId="docs", name="Technical Documents", shortCode="DOCS", color="#6FB1D9",
         backend="Aura Document Intelligence graph built from PDFs",
         description="Contract quality requirements by rule id (QA-01 to QA-04), part datasheets, material test "
                     "certificates by heat lot, receiving records, the open Material Alert, the approved supplier "
                     "list and the verification procedure."),
    dict(productId="decisions", name="Decision History", shortCode="HIST", color="#7B5EA7",
         backend="Native graph database",
         description="Past change proposals, what was decided, which rules they failed, and what happened "
                     "afterward. New decisions are written back, so each one becomes precedent."),
    dict(productId="shadow", name="Entity Matches", shortCode="LINK", color="#8A8F98",
         backend="Native graph database",
         description="Composite databases cannot hold a relationship across constituents, so matches live here: a "
                     "small Shadow node per matched entity, joined by SIMILAR_TO. It is how part 4410-B in the PDF "
                     "is recognised as part 4410-B in the bill of materials."),
]

HUB_EDGES = [
    ("shadow", "RESOLVES", "databricks", "Links parts, suppliers, castings, alerts and modules to the system of record."),
    ("shadow", "RESOLVES", "partdoc", "Links the proposal's parts, suppliers and assembly to production data."),
    ("shadow", "RESOLVES", "docs", "Links heat lots, parts, suppliers and the alert in documents to production data."),
    ("docs", "GOVERNS", "partdoc", "Quality requirements say what a change proposal must satisfy."),
    ("docs", "SUPPLEMENTS", "databricks", "Certificates, datasheets and alerts add facts about the same parts and castings."),
    ("partdoc", "REFERENCES", "databricks", "The proposal names parts and suppliers that exist in production data."),
    ("decisions", "PRECEDENT_FOR", "partdoc", "Past decisions on similar proposals and how they turned out."),
    ("decisions", "CITES", "docs", "Past proposals are tied to the rule ids they failed."),
]

# productId -> list of (label, description)
ENTITIES = {
    "databricks": [
        ("Hull", "A ship under construction or delivered (Hulls 12, 13, 14)."),
        ("Module", "A major section of a hull with an integration milestone date."),
        ("BomItem", "A line in the bill of materials: a part needed in a module, with status."),
        ("Part", "A catalogued part with Nordtrell part number, cost and pressure-boundary flag."),
        ("Supplier", "A tier-1 supplier or a sub-tier supplier such as a foundry."),
        ("PartCasting", "The foundry and heat lot a pressure-boundary casting came from."),
        ("PurchaseOrder", "An order for a part, with expected delivery and delay reason."),
        ("SupplierQuote", "A quoted price and lead time for a part."),
        ("Inventory", "Parts on hand in stores, reserved for a hull."),
        ("WorkOrder", "A task in a module, possibly blocked by a missing part."),
        ("SupplierAlert", "A material alert issued against a supplier or foundry."),
        ("AlertAffectedLot", "A heat lot named by an alert."),
        ("InspectionService", "A verification service, such as independent material verification, with duration and cost."),
        ("ApprovalAuthority", "A role and the maximum change cost it can approve."),
    ],
    "partdoc": [
        ("ChangeProposal", "ECP-2291, the proposal to substitute a valve."),
        ("Part", "The current valve (4410-A) and the proposed substitute (4410-B)."),
        ("Supplier", "Halvorsen Valve Works and Ridgeway Flow Controls."),
        ("Assembly", "The module the change affects (Module 4, Seawater Cooling)."),
        ("Document", "The source PDF the proposal was extracted from."),
    ],
    "docs": [
        ("Requirement", "A quality rule by id, such as QA-04, a foundry named in an open Material Alert."),
        ("Part", "A part described in a datasheet or record."),
        ("Supplier", "A supplier or foundry named in the documents."),
        ("HeatLot", "A batch of molten metal a casting came from."),
        ("MaterialCertificate", "A test certificate for a heat lot, and whether the lab was independent."),
        ("MaterialAlert", "An open alert naming a foundry and its affected heat lots."),
        ("ReceivingRecord", "What was received and inspected, and whether verification was done."),
        ("Procedure", "A verification procedure with typical duration and cost."),
    ],
    "decisions": [
        ("ChangeProposal", "A past change proposal."),
        ("Decision", "What was decided, by which role, and on what conditions."),
        ("Outcome", "What happened afterward, including days lost and cost."),
        ("RuleRef", "A quality rule id a proposal failed or an outcome violated."),
    ],
    "shadow": [
        ("Shadow", "A stub for a matched entity: source graph, source id and name. Carries the entity's own label too."),
    ],
}

# productId -> list of (fromLabel, relType, toLabel). Read from the live graphs.
RELATIONS = {
    "databricks": [
        ("Module", "PART_OF_HULL", "Hull"), ("BomItem", "FOR_MODULE", "Module"), ("BomItem", "REQUIRES_PART", "Part"),
        ("Part", "SUPPLIED_BY", "Supplier"), ("Part", "EQUIVALENT_TO", "Part"),
        ("Supplier", "SUB_SUPPLIER_TO", "Supplier"),
        ("PartCasting", "CASTING_OF_PART", "Part"), ("PartCasting", "FOUNDRY_SUPPLIER", "Supplier"),
        ("PurchaseOrder", "ORDERS_PART", "Part"), ("PurchaseOrder", "PURCHASED_FROM_SUPPLIER", "Supplier"),
        ("PurchaseOrder", "FOR_BOM", "BomItem"),
        ("SupplierQuote", "QUOTES_PART", "Part"), ("SupplierQuote", "FROM_SUPPLIER", "Supplier"),
        ("Inventory", "FOR_PART", "Part"), ("Inventory", "FOR_HULL", "Hull"),
        ("WorkOrder", "WORK_FOR_MODULE", "Module"), ("WorkOrder", "BLOCKED_BY_BOM", "BomItem"),
        ("SupplierAlert", "FOR_SUPPLIER", "Supplier"), ("SupplierAlert", "AFFECTS_LOT", "AlertAffectedLot"),
    ],
    "partdoc": [
        ("ChangeProposal", "REPLACES", "Part"), ("ChangeProposal", "PROPOSES", "Part"),
        ("ChangeProposal", "AFFECTS_ASSEMBLY", "Assembly"), ("ChangeProposal", "EXTRACTED_FROM", "Document"),
        ("Part", "SUPPLIED_BY", "Supplier"), ("Part", "EQUIVALENT_TO", "Part"), ("Part", "INSTALLED_IN", "Assembly"),
    ],
    "docs": [
        ("Part", "SUPPLIED_BY", "Supplier"), ("Part", "CAST_FROM", "HeatLot"),
        ("HeatLot", "POURED_BY", "Supplier"),
        ("MaterialCertificate", "CERTIFIES", "HeatLot"), ("MaterialCertificate", "ISSUED_BY", "Supplier"),
        ("MaterialAlert", "NAMES", "Supplier"), ("MaterialAlert", "AFFECTS", "HeatLot"),
        ("Supplier", "SOURCES_FROM", "Supplier"), ("ReceivingRecord", "RECEIVED", "Part"),
        ("Requirement", "REFERENCES", "Procedure"),
    ],
    "decisions": [
        ("ChangeProposal", "HAS_DECISION", "Decision"), ("Decision", "HAD_OUTCOME", "Outcome"),
        ("ChangeProposal", "FAILED_RULE", "RuleRef"), ("Outcome", "VIOLATED_RULE", "RuleRef"),
    ],
    "shadow": [("Shadow", "SIMILAR_TO", "Shadow")],
}

Q_PRODUCTS = """
USE {c}.ontology
UNWIND $rows AS row
MERGE (p:DataProduct {{productId: row.productId}})
SET p.name = row.name, p.shortCode = row.shortCode, p.backend = row.backend,
    p.description = row.description, p.color = row.color
"""
Q_ENTITIES = """
USE {c}.ontology
UNWIND $rows AS row
MATCH (p:DataProduct {{productId: row.productId}})
MERGE (e:SchemaEntity {{entityId: row.entityId}})
SET e.productId = row.productId, e.name = row.name, e.description = row.description
MERGE (p)-[:HAS_ENTITY]->(e)
"""
Q_RELATES = """
USE {c}.ontology
UNWIND $rows AS row
MATCH (a:SchemaEntity {{entityId: row.fromId}}), (b:SchemaEntity {{entityId: row.toId}})
MERGE (a)-[r:RELATES {{label: row.label}}]->(b)
SET r.description = row.label
"""
RESET = "USE {c}.ontology MATCH (n) DETACH DELETE n"
COUNT = "USE {c}.ontology MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"
COUNT_REL = "USE {c}.ontology MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type"


def main():
    env = load_env()
    comp = env["NEO4J_COMPOSITE_DB"]
    driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USERNAME"], env["NEO4J_PASSWORD"]))
    with driver, driver.session(database=comp) as s:
        if "--reset" in sys.argv:
            s.run(RESET.format(c=comp)).consume()
            print("ontology cleared")
            return
        s.run(Q_PRODUCTS.format(c=comp), rows=PRODUCTS).consume()
        by_type = {}
        for src, typ, dst, desc in HUB_EDGES:
            by_type.setdefault(typ, []).append(dict(src=src, dst=dst, description=desc))
        for typ, rows in by_type.items():
            # relationship type cannot be a parameter, so one statement per type
            s.run(f"USE {comp}.ontology UNWIND $rows AS row "
                  f"MATCH (a:DataProduct {{productId: row.src}}), (b:DataProduct {{productId: row.dst}}) "
                  f"MERGE (a)-[r:{typ}]->(b) SET r.description = row.description", rows=rows).consume()
        ent_rows = [dict(productId=p, entityId=f"{p}.{lbl}", name=lbl, description=d)
                    for p, items in ENTITIES.items() for lbl, d in items]
        s.run(Q_ENTITIES.format(c=comp), rows=ent_rows).consume()
        rel_rows = [dict(fromId=f"{p}.{a}", toId=f"{p}.{b}", label=t)
                    for p, items in RELATIONS.items() for a, t, b in items]
        s.run(Q_RELATES.format(c=comp), rows=rel_rows).consume()
        print("ontology seeded")
        for r in s.run(COUNT.format(c=comp)):
            print(f"  {r['label']}: {r['n']}")
        for r in s.run(COUNT_REL.format(c=comp)):
            print(f"  [{r['type']}]: {r['n']}")


if __name__ == "__main__":
    main()
