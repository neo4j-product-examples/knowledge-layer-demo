"""Smoke test for the agent tools against the live composite database.

Run from the repo root (the DBMS hosting nordtrellcomposite must be running):
    uv run --with neo4j python -m tests.smoke_tools

It walks the hero question's tool sequence and checks the numbers the demo depends on. It does
NOT call the model. record_decision writes to `decisions`; the test removes that record afterward.
"""
import sys

from app import db, resolve, tools


def check(label, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + label + (f"  [{detail}]" if detail else ""))
    return bool(cond)


def main():
    ok = True
    with db.get_session() as s:
        r = tools.get_change_proposal(s)
        ok &= check("change proposal loads", r.get("proposal", {}).get("ecpId") == "ECP-2291", str(r.get("error")))
        ok &= check("proposal says +$2,300 and 32 days saved",
                    r["proposal"]["costImpactUsd"] == 2300 and r["proposal"]["deliveryImprovementDays"] == 32)
        ok &= check("proposal graph is small: proposal, two parts, two suppliers, assembly", len(r["graph"]["nodes"]) == 6, str(len(r["graph"]["nodes"])))

        resolve.clear_shadow(s)
        n0 = db.q(s, "shadow", "MATCH (n) RETURN count(n) AS n")[0]["n"]
        ok &= check("shadow graph starts empty (nothing pre-matched)", n0 == 0, str(n0))
        c = {"id": "x", "key": "Ridgeway Flow Controls", "name": "Ridgeway Flow Controls"}
        bm = resolve.best_match("Ridgeway Flow Control", [c], True)
        ok &= check("fuzzy supplier match scores below 1.0", bm and bm[1] == "fuzzy" and 0.85 <= bm[2] < 1.0, str(bm))
        bm = resolve.best_match("Ridgeway Flow Controls Inc.", [c], True)
        ok &= check("legal suffix ignored: exact", bm and bm[1] == "exact" and bm[2] == 1.0, str(bm))
        ok &= check("unrelated name does not match", resolve.best_match("Halvorsen Valve Works", [c], True) is None)

        m_cur = tools.match_part_to_bom(s, "4410-A")
        m_sub = tools.match_part_to_bom(s, "4410-B")
        ok &= check("4410-A matched, on Module 4 of Hull 14",
                    m_cur.get("onBillOfMaterials") and m_cur["bomLines"][0]["moduleId"] == "H14-M04",
                    str(m_cur.get("error") or m_cur.get("bomLines")))
        ok &= check("4410-B matched, not on BOM, equivalent declared",
                    m_sub.get("matched") and not m_sub["onBillOfMaterials"] and m_sub["declaredEquivalents"],
                    str(m_sub.get("declaredEquivalents")))
        ok &= check("matching was live: part and assembly matches carry type and confidence",
                    isinstance(m_sub["matchedBy"], list) and m_sub["matchedBy"] and all("confidence" in x for x in m_sub["matchedBy"]),
                    str(m_sub["matchedBy"]))
        edges = db.q(s, "shadow", "MATCH (:Shadow)-[r:SIMILAR_TO]->(:Shadow) RETURN count(r) AS n")[0]["n"]
        ok &= check("matches were written to the shadow graph on demand", edges >= 3, str(edges))

        rp = tools.review_production_data(s, "4410-A", "4410-B")
        ok &= check("one production call returns schedule, requirements, chain and related parts",
                    "error" not in rp and len(rp["requirements"]) == 4 and rp["schedule"]["scheduleScenarios"]
                    and sorted(x["partNumber"] for x in rp["otherPartsFromFlaggedFoundries"][0]["partsOnHull"]) == ["3320-A", "3325-A", "5107-C"],
                    str(rp.get("error")))
        ok &= check("production data streams four hops: delay, current chain, replacement chain, rule result", len(rp["graphSteps"]) == 4, str([len(h["graph"]["nodes"]) for h in rp["graphSteps"]]))

        prop = tools.get_change_proposal(s)
        prop_ids = {n["id"] for n in prop["graph"]["nodes"]}
        h1 = tools.check_supplier_history(s, ["Halvorsen Valve Works", "Ridgeway Flow Controls"])
        by = {x["supplier"]: x for x in h1["suppliers"]}
        rw, hv = by["Ridgeway Flow Controls"], by["Halvorsen Valve Works"]
        n1 = [n["name"] for n in h1["graph"]["nodes"]]
        ok &= check("question 1: Ridgeway has no completed orders, only the quote for 4410-B",
                    rw["completedOrders"] == [] and rw["openOrders"] == [] and len(rw["quotes"]) == 1
                    and rw["quotes"][0]["partNumber"] == "4410-B" and "No completed orders" in rw["summary"], str(rw["summary"]))
        ok &= check("question 1: Halvorsen has the late open order for 4410-A and its delay reason",
                    len(hv["openOrders"]) >= 1 and hv["openOrders"][0]["partNumber"] == "4410-A" and hv["openOrders"][0]["delayReason"], str(hv["openOrders"]))
        ok &= check("question 1: Halvorsen has 4 completed orders, average lead time 25 days, and at most five order nodes",
                    len(hv["completedOrders"]) == 4 and hv["averageLeadTimeDaysOnCompleted"] == 25
                    and len([n for n in h1["graph"]["nodes"] if n["label"] == "PurchaseOrder"]) <= 5
                    and any(n["name"] == "No orders delivered yet" for n in h1["graph"]["nodes"]), str(hv["summary"]))
        lead = {e["from"].split(":")[-1]: [n["name"] for n in h1["graph"]["nodes"] if n["id"] == e["to"]][0]
                for e in h1["graph"]["edges"] if e["label"] == "LEAD_TIME"}
        ok &= check("question 1: no quote nodes on the graph; only lead times over 100 days are red",
                    not any(n["label"] == "SupplierQuote" for n in h1["graph"]["nodes"])
                    and sorted(n["name"] for n in h1["graph"]["nodes"] if n["label"] == "LeadTime" and n.get("status") == "failed") == ["Lead time: 151 days"],
                    str([(n["name"], n.get("status")) for n in h1["graph"]["nodes"] if n["label"] == "LeadTime"]))
        ok &= check("question 1: every Halvorsen order has its own lead-time node (late order stands out)",
                    len(lead) == 5 and lead.get("PO-8801") == "Lead time: 22 days" and lead.get("PO-9001") == "Lead time: 151 days", str(lead))
        ok &= check("question 1: both suppliers are orange (proposal) nodes matched to dark blue (production)",
                    all(any(n["graph"] == "partdoc" and w in n["name"] and n["id"] in prop_ids for n in h1["graph"]["nodes"])
                        and any(n["graph"] == "databricks" and w in n["name"] for n in h1["graph"]["nodes"])
                        for w in ("Ridgeway", "Halvorsen")), str(n1))
        h2 = tools.get_supplier_requirements(s, "Ridgeway Flow Controls")
        hub = [e for e in h2["graph"]["edges"] if e["label"] == "SUBJECT_TO"]
        inc = [e for e in h2["graph"]["edges"] if e["label"] == "INCLUDES"]
        ok &= check("question 2: Ridgeway (orange) is SUBJECT_TO one Quality requirements node that includes the four rules",
                    len(h2["requirements"]) == 4 and len(hub) == 1 and hub[0]["from"] in prop_ids and len(inc) == 4
                    and all(e["from"] == hub[0]["to"] for e in inc), str(h2["graph"]["edges"]))
        ok &= check("question 2: requirements are their own colour",
                    all(n["color"] == "#6FA05F" for n in h2["graph"]["nodes"] if n["label"] in ("Requirement", "QualityRequirements")))
        h3 = tools.check_replacement_supplier(s, "4410-A", "4410-B")
        n3 = [n["name"] for n in h3["graph"]["nodes"]]
        red3 = sorted(n["name"] for n in h3["graph"]["nodes"] if n.get("status") == "failed")
        ok &= check("question 3: replacement chain, alert and the QA-04 result from the documents; no production-data nodes or quote",
                    "Tidewater Foundry" in n3 and "requirements" not in h3 and len(h3["otherPartsFromFlaggedFoundries"][0]["partsOnHull"]) == 3
                    and red3 == ["Certificate: in-house lab", "Open alert 2026-0417", "QA-04 failed"]
                    and not any(n["graph"] == "databricks" for n in h3["graph"]["nodes"])
                    and not any((n.startswith("QA") and n != "QA-04 failed") or n.startswith("Substitute") for n in n3), str(n3))
        ok &= check("question 3: QA-04 is already failed, hanging off Tidewater, as soon as the documents are in",
                    [c["ruleId"] for c in h3["ruleChecks"]] == ["QA-04"]
                    and any(e["label"] == "FAILED_RULE" and e["from"] == "docs:Supplier:Tidewater Foundry" and e["to"] == "docs:Requirement:QA-04"
                            for e in h3["graph"]["edges"]), str(h3["ruleChecks"]))
        h5 = tools.check_schedule(s, "4410-A", "4410-B")
        ok &= check("final step: schedule numbers returned, nothing from production data drawn",
                    h5["schedule"]["milestone"]["daysAway"] == 19 and not h5["graph"]["nodes"], str(h5["graph"]["nodes"]))

        sch = tools.get_supply_and_schedule(s, "4410-A", "4410-B")
        ok &= check("schedule tool ok", "error" not in sch, str(sch.get("error")))
        if "error" not in sch:
            sc = sch["scheduleScenarios"]
            ok &= check("milestone is 19 days away", sch["milestone"]["daysAway"] == 19, str(sch["milestone"]))
            ok &= check("original supplier misses milestone by 22 days", sc["originalSupplier"]["marginToMilestoneDays"] == -22, str(sc["originalSupplier"]))
            ok &= check("substitute as filed arrives in 9 days", sc["substituteAsFiled"]["arrivalInDays"] == 9)
            ok &= check("substitute with verification arrives in 14 days, 5 days margin",
                        sc["substituteWithIndependentVerification"]["arrivalInDays"] == 14
                        and sc["substituteWithIndependentVerification"]["marginToMilestoneDays"] == 5,
                        str(sc["substituteWithIndependentVerification"]))
            ok &= check("cost change is +$2,300, within the Chief Engineer's $50,000 limit",
                        sch["cost"]["totalChange"] == 2300.0
                        and any(a["roleName"] == "Chief Engineer" and a["maxChangeCost"] >= 2300 for a in sch["cost"]["approvalAuthority"]),
                        str(sch["cost"]["smallestRoleWithAuthority"]))

        req = tools.get_requirements(s, ["QA-04"])
        ok &= check("QA-04 requirement returned with its procedure",
                    len(req["requirements"]) == 1 and req["requirements"][0]["referencesProcedure"], str(req["requirements"][0]["ruleId"]))
        ok &= check("all 4 requirements", len(tools.get_requirements(s)["requirements"]) == 4)

        tr = tools.trace_subtier_suppliers(s, "4410-B")
        ok &= check("trace ok", "error" not in tr, str(tr.get("error")))
        if "error" not in tr:
            c = tr["castings"][0]
            ok &= check("Ridgeway -> Tidewater", tr["supplier"] == "Ridgeway Flow Controls" and "Tidewater Foundry" in tr["subTierSuppliers"])
            ok &= check("heat lot HL-TW-0412 named by an open alert", c["heatLot"] == "HL-TW-0412" and c["heatLotNamedByOpenAlert"], str(c["openAlerts"]))
            ok &= check("certificate is in-house, not independent",
                        c["certificate"] and c["certificate"]["laboratoryIsIndependent"] is False, str(c["certificate"]))
        tr_a = tools.trace_subtier_suppliers(s, "4410-A")
        ok &= check("original valve's foundry has no open alert",
                    tr_a["castings"] and not tr_a["castings"][0]["openAlerts"] and tr_a["castings"][0]["certificate"]["laboratoryIsIndependent"] is True)

        rel = tools.find_related_parts(s, "Tidewater Foundry", "H14")
        parts = {p["partNumber"]: p for p in rel["partsOnHull"]}
        ok &= check("three other Tidewater parts on Hull 14", set(parts) == {"3320-A", "3325-A", "5107-C"}, str(sorted(parts)))
        if parts:
            ok &= check("5107-C installed in Module 6", parts["5107-C"]["status"] == "Installed" and "Auxiliary" in parts["5107-C"]["module"])
            ok &= check("3320-A and 3325-A in stores for Module 4",
                        all(parts[p]["status"] == "In stores" and parts[p]["module"] == "Seawater Cooling" for p in ("3320-A", "3325-A")))

        h = tools.get_decision_history(s, ["QA-04"])
        ids = sorted(p["ecpId"] for p in h["precedent"])
        ok &= check("precedent for QA-04 is ECP-1874 and ECP-2033", ids == ["ECP-1874", "ECP-2033"], str(ids))
        ok &= check("precedent table written", h["precedentTable"].count("|") > 10)
        hs = tools.get_decision_history(s, ["QA-04"], "Tidewater Foundry")
        fails = [e for e in hs["graph"]["edges"] if e["label"] == "FAILED_RULE" and "QA-0" in e["to"] and "partdoc" not in e["from"]]
        ok &= check("QA-04 failure hangs off the sub-tier supplier, not the proposal",
                    any("Supplier" in e["from"] for e in fails) and not any("ChangeProposal:ECP-2291" in e["from"] for e in hs["graph"]["edges"] if e["label"] == "FAILED_RULE"),
                    str([e["from"] for e in fails]))
        ok &= check("no precedent when nothing failed", tools.get_decision_history(s, [])["precedent"] == [])

        rec = tools.record_decision(s, "Approve conditionally", "QA-04 fails; verification cures it.",
                                    ["QA-01", "QA-02", "QA-03", "QA-04"], ["QA-04"], "Independent material verification (NQP-IMV-01).")
        ok &= check("decision recorded", rec.get("recorded") and rec["precedentTable"])
        ok &= check("record_decision adds just the recommendation to the graph", len(rec["graphSteps"]) == 1, str(len(rec["graphSteps"])))
        pf = db.q(s, "decisions", "MATCH (a:Decision)-[r:PRECEDENT_FOR]->(:Decision {decisionId: 'ECP-2291-D'}) "
                  "RETURN a.decisionId AS d, r.sharedRules AS rules ORDER BY d")
        ok &= check("PRECEDENT_FOR edges persisted for the two precedents", len(pf) == 2 and all(sorted(r["rules"]) == ["QA-04"] for r in pf), str(pf))
        red = [n for n in h["graph"]["nodes"] if n.get("status") == "failed"]
        ok &= check("history step flags failed rule QA-04 red", sorted(n["id"].split(":")[-1] for n in red) == ["QA-04"], str([n["name"] for n in red]))
        # clean up: remove only the current proposal's record
        s.run(f"USE {db.composite()}.decisions MATCH (p:ChangeProposal {{ecpId: 'ECP-2291'}}) "
              "OPTIONAL MATCH (p)-[:HAS_DECISION]->(d) DETACH DELETE p, d").consume()
        left = db.q(s, "decisions", "MATCH (p:ChangeProposal {ecpId: 'ECP-2291'}) RETURN count(p) AS n")[0]["n"]
        ok &= check("test record cleaned up", left == 0)
    print("\nALL PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
