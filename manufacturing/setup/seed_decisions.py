"""Seed the `decisions` constituent with past change proposals (the purple graph).

Model:
    (ChangeProposal)-[:HAS_DECISION]->(Decision)-[:HAD_OUTCOME]->(Outcome)
    (ChangeProposal)-[:FAILED_RULE]->(RuleRef)      rules the proposal did not satisfy when filed
    (Outcome)-[:VIOLATED_RULE]->(RuleRef)           rules broken afterward (e.g. a failed pressure test)

The agent's get_decision_history tool takes the rule ids a new proposal failed (for
ECP-2291 that is QA-04) and returns matching precedent with what happened next.

Fictional history. ECP-1874 (Hull 12) and ECP-2033 (Hull 13) are the two precedents from the
demo script; the rest are supporting cases so precedent has to be filtered by rule.

Run from the repo root (the DBMS hosting nordtrellcomposite must be running):
    uv run --with neo4j python setup/seed_decisions.py                 # load (idempotent)
    uv run --with neo4j python setup/seed_decisions.py --reset-current # remove the ECP-2291 record only
    uv run --with neo4j python setup/seed_decisions.py --reset-all     # delete everything in decisions
"""
import sys
from pathlib import Path

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent
ALIAS = "decisions"


def load_env():
    env = {}
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


RULE_IDS = [f"QA-{i:02d}" for i in range(1, 11)]

CASES = [
    dict(
        ecpId="ECP-1650", hullId="H12", hullName="Hull 12", submittedDate="2025-02-10",
        title="Fastener kit substitution, deck machinery",
        partNumber="2210-B", supplier="Anchor Point Fasteners", subTier=None, alertId=None,
        failedRules=[], outcomeRules=[],
        decision="Approved", decidedBy="Engineering Manager", decidedDate="2025-02-12", conditions=None,
        rationale="Equivalent marine-grade kit, within cost authority, no schedule impact.",
        result="Closed, no issues", impactDays=0, impactCostUsd=0, closedDate="2025-04-30",
        notes="Installed and accepted with no findings."),
    dict(
        ecpId="ECP-1722", hullId="H12", hullName="Hull 12", submittedDate="2025-03-24",
        title="Gasket supplier change, seawater piping",
        partNumber="4450-B", supplier="Marlow Gasket & Seal", subTier=None, alertId=None,
        failedRules=[], outcomeRules=[],
        decision="Approved", decidedBy="Engineering Manager", decidedDate="2025-03-26", conditions=None,
        rationale="Same material specification, lower unit cost, shorter lead time.",
        result="Closed, no issues", impactDays=0, impactCostUsd=0, closedDate="2025-05-15",
        notes="Passed hydrostatic test on first attempt."),
    dict(
        ecpId="ECP-1799", hullId="H13", hullName="Hull 13", submittedDate="2025-05-12",
        title="Alternate main switchboard, electrical distribution",
        partNumber="3100-B", supplier="Northgate Electric", subTier=None, alertId=None,
        failedRules=["QA-02"], outcomeRules=[],
        decision="Rejected", decidedBy="Chief Engineer", decidedDate="2025-05-16", conditions=None,
        rationale="Cost impact of $68,000 exceeds the Chief Engineer's $50,000 authority. Re-submit to the Program Director.",
        result="Rejected, no impact", impactDays=0, impactCostUsd=0, closedDate="2025-05-16",
        notes="Original switchboard kept."),
    dict(
        ecpId="ECP-1874", hullId="H12", hullName="Hull 12", submittedDate="2025-06-18",
        title="Substitute seawater circulation pump",
        partNumber="4420-B", supplier="Dunmore Pump Systems", subTier="Ironbridge Castings", alertId="2025-0291",
        failedRules=["QA-04"], outcomeRules=[],
        decision="Approved conditionally", decidedBy="Chief Engineer", decidedDate="2025-06-20",
        conditions="Independent material verification of the pump casing heat lot per NQP-IMV-01 before installation.",
        rationale="The pump casing came from a foundry named in an open Material Alert. Approved on condition of independent verification, which still met the module milestone.",
        result="Closed, no issues", impactDays=0, impactCostUsd=4200, closedDate="2025-08-22",
        notes="Verification took 6 days and the heat lot passed. Pump installed and passed hydrostatic test."),
    dict(
        ecpId="ECP-1932", hullId="H13", hullName="Hull 13", submittedDate="2025-08-05",
        title="Alternate reduction gear, propulsion",
        partNumber="2100-B", supplier="Brightwater Pump Co", subTier=None, alertId=None,
        failedRules=["QA-03"], outcomeRules=[],
        decision="Rejected", decidedBy="Chief Engineer", decidedDate="2025-08-08", conditions=None,
        rationale="Alternate delivery of 75 days would miss the propulsion integration milestone by 20 days.",
        result="Rejected, no impact", impactDays=0, impactCostUsd=0, closedDate="2025-08-08",
        notes="Original gear kept after supplier expedited."),
    dict(
        ecpId="ECP-2033", hullId="H13", hullName="Hull 13", submittedDate="2025-11-04",
        title="Substitute bronze pipe fitting, seawater",
        partNumber="5107-B", supplier="Marlin Fittings Co", subTier="Harbor Cast Bronze", alertId="2025-0612",
        failedRules=["QA-04"], outcomeRules=[],
        decision="Approved", decidedBy="Chief Engineer", decidedDate="2025-11-05", conditions=None,
        rationale="Approved as filed on the basis of the supplier's certificate and a short lead time. No independent verification was required or performed.",
        result="Failed pressure test", impactDays=11, impactCostUsd=27800, closedDate="2026-01-14",
        notes="The fitting leaked at hydrostatic test. Casting chemistry was out of specification. Fitting replaced and retested, costing 11 days of rework."),
    dict(
        ecpId="ECP-2105", hullId="H13", hullName="Hull 13", submittedDate="2026-01-20",
        title="Alternate valve actuator",
        partNumber="4460-B", supplier="Northgate Electric", subTier=None, alertId=None,
        failedRules=[], outcomeRules=[],
        decision="Approved", decidedBy="Engineering Manager", decidedDate="2026-01-22", conditions=None,
        rationale="Same interface and rating, within cost authority.",
        result="Closed, no issues", impactDays=0, impactCostUsd=0, closedDate="2026-03-10",
        notes="Installed and tested with no findings."),
]

RULES = "USE {c}.{a} UNWIND $ids AS id MERGE (:RuleRef {{ruleId: id}})"

SEED = """
USE {c}.{a}
UNWIND $cases AS x
MERGE (p:ChangeProposal {{ecpId: x.ecpId}})
  SET p.title = x.title, p.hullId = x.hullId, p.hullName = x.hullName,
      p.submittedDate = x.submittedDate, p.partNumber = x.partNumber,
      p.supplier = x.supplier, p.subTierSupplier = x.subTier, p.alertId = x.alertId
MERGE (d:Decision {{decisionId: x.ecpId + '-D'}})
  SET d.outcome = x.decision, d.decidedByRole = x.decidedBy, d.decidedDate = x.decidedDate,
      d.conditions = x.conditions, d.rationale = x.rationale
MERGE (o:Outcome {{outcomeId: x.ecpId + '-O'}})
  SET o.result = x.result, o.impactDays = x.impactDays, o.impactCostUsd = x.impactCostUsd,
      o.closedDate = x.closedDate, o.notes = x.notes
MERGE (p)-[:HAS_DECISION]->(d)
MERGE (d)-[:HAD_OUTCOME]->(o)
FOREACH (r IN x.failedRules | MERGE (q:RuleRef {{ruleId: r}}) MERGE (p)-[:FAILED_RULE]->(q))
FOREACH (r IN x.outcomeRules | MERGE (q:RuleRef {{ruleId: r}}) MERGE (o)-[:VIOLATED_RULE]->(q))
"""

RESET_ALL = "USE {c}.{a} MATCH (n) DETACH DELETE n"
RESET_CURRENT = """
USE {c}.{a}
MATCH (p:ChangeProposal {{ecpId: 'ECP-2291'}})
OPTIONAL MATCH (p)-[:HAS_DECISION]->(d)
OPTIONAL MATCH (d)-[:HAD_OUTCOME]->(o)
DETACH DELETE p, d, o
"""
COUNT = "USE {c}.{a} MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"


def main():
    env = load_env()
    comp = env["NEO4J_COMPOSITE_DB"]
    fmt = {"c": comp, "a": ALIAS}
    driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USERNAME"], env["NEO4J_PASSWORD"]))
    with driver, driver.session(database=comp) as s:
        if "--reset-all" in sys.argv:
            s.run(RESET_ALL.format(**fmt)).consume()
            print("decisions cleared")
        elif "--reset-current" in sys.argv:
            s.run(RESET_CURRENT.format(**fmt)).consume()
            print("ECP-2291 record removed")
        else:
            s.run(RULES.format(**fmt), ids=RULE_IDS).consume()
            s.run(SEED.format(**fmt), cases=CASES).consume()
            print("decisions seeded")
        for r in s.run(COUNT.format(**fmt)):
            print(f"  {r['label']}: {r['n']}")


if __name__ == "__main__":
    main()
