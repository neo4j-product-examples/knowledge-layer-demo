"""The agent's tools: small, deterministic lookups across the knowledge layer.

Each tool returns plain data for the model to read (numbers are computed here, never by the
model) plus a graph delta for the graph pane. Tools never decide; they report facts and the
model states the conclusion. Constituent limits to remember: the Databricks virtual graph is
read-only and does not support OPTIONAL MATCH, so queries there are kept simple and combined
in Python.
"""
import datetime
import re

from app import db, resolve
from app.graph import Delta, merge, node

ECP_ID = "ECP-2291"
LONG_LEAD_TIME_DAYS = 100  # any order lead time above this is flagged red on the graph


# ---------------------------------------------------------------------------
# Tool schemas (what the model sees)
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "name": "get_change_proposal",
        "description": (
            "Reads the parsed engineering change proposal: the part being replaced, the proposed substitute, "
            "their suppliers, the affected assembly, and what the proposal itself claims about cost, delivery "
            "and equivalence. This is the proposal as submitted. It knows only what the PDF says. Call this first."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_schema_help",
        "description": (
            "Describes what each data source holds (entities, relationships, how sources link), optionally filtered by "
            "a topic keyword. Call this before ontology_guided_query so you use real labels."
        ),
        "input_schema": {"type": "object", "properties": {"topic": {"type": "string", "description": "Keyword, e.g. 'inspection' or 'supplier'."}}},
    },
    {
        "name": "ontology_guided_query",
        "description": (
            "Runs one read-only Cypher query (must start with MATCH; rows capped at 50) against one graph, for a question "
            "the other tools do not cover. Graph is one of databricks, docs, partdoc, decisions. Use only after get_schema_help."
        ),
        "input_schema": {"type": "object", "properties": {
            "graph": {"type": "string", "enum": ["databricks", "docs", "partdoc", "decisions"]},
            "cypher": {"type": "string"}}, "required": ["graph", "cypher"]},
    },
    {
        "name": "check_supplier_history",
        "description": (
            "Answers 'what has each supplier delivered for us?' from production data: for each supplier, completed (received) "
            "purchase orders, open and delayed orders with the delay reason, parts it supplies and any quotes. A supplier with no "
            "completed orders is new to us; say so plainly. Pass the supplier names exactly as they appear on the change proposal "
            "(the supplier being replaced and the proposed one)."
        ),
        "input_schema": {"type": "object", "properties": {"supplier_names": {"type": "array", "items": {"type": "string"}}},
                         "required": ["supplier_names"]},
    },
    {
        "name": "get_supplier_requirements",
        "description": (
            "Answers 'which quality rules does this supplier have to pass?'. Returns every contract and quality requirement "
            "(rule id, title, exact text, and any procedure it refers to), attached to the supplier on the graph. "
            "It lists the rules; it does not judge them."
        ),
        "input_schema": {"type": "object", "properties": {"supplier_name": {"type": "string"}}, "required": ["supplier_name"]},
    },
    {
        "name": "check_replacement_supplier",
        "description": (
            "Looks in the quality documents for problems on the replacement part's supplier chain: the foundry below the "
            "supplier, the heat lot, who certified it, any open alert naming it, and every other part on the hull from a "
            "flagged foundry (including parts already installed), and the result of applying rule QA-04 to that evidence "
            "(ruleChecks). It does not include past decisions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "current_part_number": {"type": "string"},
                "substitute_part_number": {"type": "string"},
            },
            "required": ["current_part_number", "substitute_part_number"],
        },
    },
    {
        "name": "check_schedule",
        "description": (
            "The schedule and cost math for the change: days to the milestone, how late the current order is, the substitute's "
            "arrival with and without independent material verification, the cost change and who may approve it. Use the numbers "
            "it returns; do not do your own date arithmetic."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "current_part_number": {"type": "string"},
                "substitute_part_number": {"type": "string"},
            },
            "required": ["current_part_number", "substitute_part_number"],
        },
    },
    {
        "name": "get_decision_history",
        "description": (
            "Finds past change proposals that failed the same quality rules, with what was decided, the "
            "conditions, and what happened afterward (days lost, cost). Call it with the rule ids the current "
            "proposal failed, after you know which rules failed. Skip it if nothing failed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "failed_rule_ids": {"type": "array", "items": {"type": "string"}},
                "flagged_supplier": {"type": "string", "description": "The sub-tier supplier or foundry the failure traces to, e.g. the foundry named in an open alert."},
            },
            "required": ["failed_rule_ids"],
        },
    },
    {
        "name": "record_decision",
        "description": (
            "Records your recommendation on the current proposal as a pending decision for the Chief Engineer, "
            "who makes the final call. Call this as your very last tool call, before your written answer. It "
            "also returns the precedent table to paste into your answer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "recommendation": {"type": "string", "enum": ["Approve", "Approve conditionally", "Do not approve"]},
                "reasoning": {"type": "string", "description": "Concise reasoning that cites rule ids."},
                "conditions": {"type": "string", "description": "Conditions attached, if conditional."},
                "applied_rule_ids": {"type": "array", "items": {"type": "string"}},
                "failed_rule_ids": {"type": "array", "items": {"type": "string"}},
                "flagged_sub_tier_supplier": {"type": "string", "description": "The sub-tier supplier named in an open alert, if any."},
                "alert_id": {"type": "string", "description": "The open alert id, if any."},
            },
            "required": ["recommendation", "reasoning", "applied_rule_ids", "failed_rule_ids"],
        },
    },
]


def describe_tool_call(name, tool_input):
    """The line shown in the tool-call trace."""
    pn = tool_input.get("part_number") or tool_input.get("substitute_part_number") or ""
    return {
        "get_change_proposal": "Reading the change proposal...",
        "review_production_data": "Pulling production data, requirements and supplier chain...",
        "check_current_part": "Checking the current part...",
        "check_supplier_history": "Looking up what the supplier has delivered...",
        "get_supplier_requirements": "Pulling the quality rules the supplier must pass...",
        "check_replacement_supplier": "Checking the quality documents for alerts...",
        "check_schedule": "Checking the schedule against the milestone...",
        "match_part_to_bom": f"Matching part {pn} to the bill of materials...",
        "get_supply_and_schedule": "Pulling supplier, inventory and schedule data...",
        "get_requirements": "Checking contract and quality requirements...",
        "trace_subtier_suppliers": f"Tracing sub-tier suppliers for part {pn}...",
        "find_related_parts": f"Finding other parts from {tool_input.get('foundry_name', 'that foundry')}...",
        "get_decision_history": "Checking decision history for precedent...",
        "get_schema_help": "Looking up what data is available...",
        "ontology_guided_query": "Running a targeted lookup...",
        "record_decision": "Recording the recommendation for the Chief Engineer...",
    }.get(name, name)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
def get_change_proposal(session):
    e = db.q(session, "partdoc", "MATCH (e:ChangeProposal {ecpId: $id}) RETURN e", id=ECP_ID)
    if not e:
        return {"error": f"{ECP_ID} is not loaded in the change proposal graph."}
    ecp = db.props(e[0]["e"])
    parts = db.q(session, "partdoc",
                 "MATCH (e:ChangeProposal {ecpId: $id})-[r:REPLACES|PROPOSES]->(p:Part) RETURN type(r) AS rel, p",
                 id=ECP_ID)
    suppliers = db.q(session, "partdoc", "MATCH (p:Part)-[:SUPPLIED_BY]->(s:Supplier) RETURN p.partNumber AS part, s")
    asm = db.q(session, "partdoc",
               "MATCH (e:ChangeProposal {ecpId: $id})-[:AFFECTS_ASSEMBLY]->(a:Assembly) RETURN a", id=ECP_ID)
    doc = db.q(session, "partdoc",
               "MATCH (e:ChangeProposal {ecpId: $id})-[:EXTRACTED_FROM]->(d:Document) RETURN d", id=ECP_ID)

    d = Delta()
    e_n = d.add(node("partdoc", "ChangeProposal", ecp["ecpId"], ecp["ecpId"], ecp))
    sup_by_part = {r["part"]: db.props(r["s"]) for r in suppliers}
    out_parts = {}
    for r in parts:
        p = db.props(r["p"])
        out_parts[r["rel"]] = {**p, "supplier": sup_by_part.get(p["partNumber"], {}).get("name")}
        role = "current" if r["rel"] == "REPLACES" else "substitute"
        p_n = node("partdoc", "Part", p["partNumber"], f"Valve {p['partNumber']} ({role})", p)
        d.link(e_n, p_n, r["rel"])
        sup = sup_by_part.get(p["partNumber"])
        if sup:  # who the proposal says supplies it: the entry point into the supplier's chain
            d.link(p_n, node("partdoc", "Supplier", sup["name"], sup["name"], sup), "SUPPLIED_BY")
    assembly = db.props(asm[0]["a"]) if asm else None
    if assembly:
        d.link(e_n, node("partdoc", "Assembly", assembly["moduleId"], f"{assembly['name']} (Module {assembly['moduleNumber']})", assembly), "AFFECTS_ASSEMBLY")

    return {
        "proposal": ecp,
        "replaces": out_parts.get("REPLACES"),
        "proposes": out_parts.get("PROPOSES"),
        "assembly": assembly,
        "note": "These are the proposal's own statements, not verified against production data.",
        "graph": d.as_dict(),
    }


def _dbx_part_id(session, part_number):
    """Resolve a proposal/document part number to the production Part by live matching.
    Returns (partId, matches); the matches are recorded as shadow links."""
    matches = [m for g in ("partdoc", "docs") if (m := resolve.resolve(session, g, "Part", part_number))]
    if matches:
        return matches[0]["dbxId"], matches
    direct = db.q(session, "databricks", "MATCH (p:Part {partNumber: $pn}) RETURN p.partId AS partId", pn=part_number)
    return (direct[0]["partId"], []) if direct else (None, [])


def match_part_to_bom(session, part_number):
    part_id, matches = _dbx_part_id(session, part_number)
    if not part_id:
        return {"matched": False, "partNumber": part_number,
                "note": "No part with this number exists in production data."}
    part = db.props(db.q(session, "databricks", "MATCH (p:Part {partId: $id}) RETURN p", id=part_id)[0]["p"])
    sup = db.q(session, "databricks",
               "MATCH (p:Part {partId: $id})-[:SUPPLIED_BY]->(s:Supplier) RETURN s", id=part_id)
    supplier = db.props(sup[0]["s"]) if sup else None
    boms = db.q(session, "databricks",
                "MATCH (b:BomItem)-[:REQUIRES_PART]->(p:Part {partId: $id}) MATCH (b)-[:FOR_MODULE]->(m:Module) "
                "MATCH (m)-[:PART_OF_HULL]->(h:Hull) RETURN b, m, h", id=part_id)
    eq = db.q(session, "databricks",
              "MATCH (p:Part {partId: $id})-[:EQUIVALENT_TO]-(q:Part) RETURN q", id=part_id)

    d = Delta()
    p_n = node("databricks", "Part", part["partId"], part["partNumber"], part)
    d.add(p_n)
    if supplier:
        d.link(p_n, node("databricks", "Supplier", supplier["supplierId"], supplier["supplierName"], supplier), "SUPPLIED_BY")
    lines = []
    for r in boms:
        b, m, h = db.props(r["b"]), db.props(r["m"]), db.props(r["h"])
        lines.append({"bomId": b["bomId"], "quantity": b["quantity"], "status": b["status"],
                      "requiredDate": b["requiredDate"], "module": m["moduleName"], "moduleId": m["moduleId"],
                      "hull": h["hullName"], "hullId": h["hullId"]})
    equivalents = [db.props(r["q"]) for r in eq]
    for m in matches:  # the match to the proposal's own part (the link that shows the resolution)
        if m["sourceGraph"] == "partdoc":
            resolve.link_match(d, m, p_n)
    seen_modules = set()
    for ln in lines:
        if ln["moduleId"] in seen_modules:
            continue
        seen_modules.add(ln["moduleId"])
        am = resolve.resolve(session, "partdoc", "Assembly", ln["moduleId"])
        if am:
            matches.append(am)
            resolve.link_match(d, am)

    return {
        "matched": True,
        "matchedBy": [resolve.match_summary(m) for m in matches] or {"matchType": "direct part number lookup"},
        "part": part,
        "supplier": supplier,
        "bomLines": lines,
        "onBillOfMaterials": bool(lines),
        "declaredEquivalents": [{"partNumber": q_["partNumber"], "description": q_["description"]} for q_ in equivalents],
        "graph": d.as_dict(),
    }


def schedule_scenarios(milestone_days, current_days, substitute_days, verification_days):
    """Days to arrival and margin to the milestone (negative = missed) for each option."""
    with_v = substitute_days + verification_days if verification_days is not None else None
    return {
        "originalSupplier": {"arrivalInDays": current_days, "marginToMilestoneDays": milestone_days - current_days},
        "substituteAsFiled": {"arrivalInDays": substitute_days, "marginToMilestoneDays": milestone_days - substitute_days},
        "substituteWithIndependentVerification": {
            "arrivalInDays": with_v,
            "marginToMilestoneDays": milestone_days - with_v if with_v is not None else None,
        },
    }


def cost_change(substitute_unit_price, current_unit_cost, quantity, authority):
    """Unit and total cost change, and the smallest approval role whose limit covers it."""
    unit_delta = round(float(substitute_unit_price) - float(current_unit_cost), 2)
    total = round(unit_delta * int(quantity), 2)
    role = next((a["roleName"] for a in sorted(authority, key=lambda a: a["maxChangeCost"]) if a["maxChangeCost"] >= total), None)
    return unit_delta, total, role


def get_supply_and_schedule(session, current_part_number, substitute_part_number):
    today = db.as_of()
    cur_id, _ = _dbx_part_id(session, current_part_number)
    sub_id, _ = _dbx_part_id(session, substitute_part_number)
    if not cur_id or not sub_id:
        return {"error": "One of the part numbers is not in production data."}

    def part_view(pid):
        part = db.props(db.q(session, "databricks", "MATCH (p:Part {partId: $id}) RETURN p", id=pid)[0]["p"])
        quotes = [{**db.props(r["q"]), "supplier": r["s"]} for r in db.q(
            session, "databricks",
            "MATCH (q:SupplierQuote)-[:QUOTES_PART]->(p:Part {partId: $id}) MATCH (q)-[:FROM_SUPPLIER]->(s:Supplier) "
            "RETURN q, s.supplierName AS s", id=pid)]
        pos = [db.props(r["po"]) for r in db.q(
            session, "databricks", "MATCH (po:PurchaseOrder)-[:ORDERS_PART]->(p:Part {partId: $id}) RETURN po", id=pid)]
        inv = [db.props(r["i"]) for r in db.q(
            session, "databricks", "MATCH (i:Inventory)-[:FOR_PART]->(p:Part {partId: $id}) RETURN i", id=pid)]
        boms = db.q(session, "databricks",
                    "MATCH (b:BomItem)-[:REQUIRES_PART]->(p:Part {partId: $id}) MATCH (b)-[:FOR_MODULE]->(m:Module) RETURN b, m",
                    id=pid)
        return part, quotes, pos, inv, boms

    cur, cur_quotes, cur_pos, cur_inv, cur_boms = part_view(cur_id)
    sub, sub_quotes, sub_pos, sub_inv, _ = part_view(sub_id)
    if not cur_boms:
        return {"error": f"Part {current_part_number} is not on the bill of materials."}
    bom, module = db.props(cur_boms[0]["b"]), db.props(cur_boms[0]["m"])
    milestone = db.to_date(module["integrationMilestoneDate"])
    milestone_days = (milestone - today).days

    open_po = next((p for p in cur_pos if str(p.get("status", "")).startswith("Open")), None)
    cur_quote = max(cur_quotes, key=lambda x: x["quoteDate"]) if cur_quotes else None
    sub_quote = max(sub_quotes, key=lambda x: x["quoteDate"]) if sub_quotes else None
    if not open_po or not sub_quote:
        return {"error": "Missing the current purchase order or the substitute's quote."}

    cur_delivery = db.to_date(open_po["expectedDelivery"])
    cur_days = (cur_delivery - today).days
    sub_days = int(sub_quote["leadTimeDays"])

    services = [db.props(r["s"]) for r in db.q(session, "databricks", "MATCH (s:InspectionService) RETURN s")]
    imv = next((s for s in services if "independent material verification" in s["serviceName"].lower()), None)
    imv_days = int(imv["durationDays"]) if imv else None
    authority = sorted((db.props(r["a"]) for r in db.q(session, "databricks", "MATCH (a:ApprovalAuthority) RETURN a")),
                       key=lambda a: a["maxChangeCost"])

    qty = int(bom["quantity"])
    unit_delta, change_cost, needs_role = cost_change(sub_quote["unitPrice"], open_po["unitCost"], qty, authority)

    d = Delta()  # the numbers are for the answer; they add nothing to the graph

    return {
        "asOfDate": today.isoformat(),
        "module": module["moduleName"],
        "milestone": {"date": milestone.isoformat(), "daysAway": milestone_days},
        "currentPart": {
            "partNumber": cur["partNumber"], "unitCostOnOrder": float(open_po["unitCost"]),
            "purchaseOrder": open_po["poId"], "orderStatus": open_po["status"], "delayReason": open_po["delayReason"],
            "expectedDelivery": cur_delivery.isoformat(), "daysUntilDelivery": cur_days,
            "daysLateAgainstMilestone": cur_days - milestone_days,
            "quote": cur_quote,
            "inventoryOnHand": sum(i["qtyOnHand"] for i in cur_inv),
        },
        "substitutePart": {
            "partNumber": sub["partNumber"], "unitPrice": float(sub_quote["unitPrice"]),
            "leadTimeDays": sub_days, "quote": sub_quote,
            "inventoryOnHand": sum(i["qtyOnHand"] for i in sub_inv),
        },
        "cost": {"quantity": qty, "unitPriceChange": unit_delta, "totalChange": change_cost,
                 "smallestRoleWithAuthority": needs_role, "approvalAuthority": authority},
        "scheduleScenarios": schedule_scenarios(milestone_days, cur_days, sub_days, imv_days),
        "independentVerification": ({"service": imv["serviceName"], "durationDays": imv_days, "cost": float(imv["cost"])}
                                    if imv else None),
        "note": "A negative margin means the milestone would be missed by that many days.",
        "graph": d.as_dict(),
    }


def get_requirements(session, rule_ids=None):
    rule_ids = rule_ids or []
    rows = db.q(session, "docs",
                "MATCH (r:Requirement) WHERE size($ids) = 0 OR r.ruleId IN $ids RETURN r ORDER BY r.ruleId", ids=rule_ids)
    refs = db.q(session, "docs", "MATCH (r:Requirement)-[:REFERENCES]->(p:Procedure) RETURN r.ruleId AS ruleId, p")
    proc_by_rule = {r["ruleId"]: db.props(r["p"]) for r in refs}
    d = Delta()
    reqs = []
    for r in rows:
        req = db.props(r["r"])
        proc = proc_by_rule.get(req["ruleId"])
        reqs.append({"ruleId": req["ruleId"], "title": req.get("title"), "text": req.get("text"),
                     "sourceDocument": req.get("sourceDocument"),
                     "referencesProcedure": ({"procedureId": proc["procedureId"], "name": proc.get("name"),
                                              "typicalDurationDays": proc.get("typicalDurationDays"),
                                              "typicalCostUsd": proc.get("typicalCostUsd")} if proc else None)})
    return {"requirements": reqs, "graph": d.as_dict()}


def trace_subtier_suppliers(session, part_number):
    part_id, _matches = _dbx_part_id(session, part_number)
    if not part_id:
        return {"error": f"Part {part_number} is not in production data."}
    part = db.props(db.q(session, "databricks", "MATCH (p:Part {partId: $id}) RETURN p", id=part_id)[0]["p"])
    sup_rows = db.q(session, "databricks", "MATCH (p:Part {partId: $id})-[:SUPPLIED_BY]->(s:Supplier) RETURN s", id=part_id)
    supplier = db.props(sup_rows[0]["s"]) if sup_rows else None
    sub_tier = [db.props(r["t"]) for r in db.q(
        session, "databricks",
        "MATCH (s:Supplier {supplierId: $sid})-[:SUB_SUPPLIER_TO]->(t:Supplier) RETURN t", sid=supplier["supplierId"])] if supplier else []
    castings = db.q(session, "databricks",
                    "MATCH (c:PartCasting)-[:CASTING_OF_PART]->(p:Part {partId: $id}) MATCH (c)-[:FOUNDRY_SUPPLIER]->(f:Supplier) RETURN c, f",
                    id=part_id)

    d = Delta()  # only a chain that ends at an open alert is drawn; a clean chain adds nothing
    p_n = node("databricks", "Part", part["partId"], part["partNumber"], part)
    s_n = None
    if supplier:
        s_n = node("databricks", "Supplier", supplier["supplierId"], supplier["supplierName"], supplier)

    chain = []
    for row in castings:
        c, f = db.props(row["c"]), db.props(row["f"])
        lot = c["heatLot"]
        f_n = node("databricks", "Supplier", f["supplierId"], f["supplierName"], f)
        c_n = node("databricks", "PartCasting", c["castingId"], f"Casting {lot}", c)

        alerts = db.q(session, "databricks",
                      "MATCH (a:SupplierAlert)-[:FOR_SUPPLIER]->(f:Supplier {supplierId: $fid}) RETURN a", fid=f["supplierId"])
        alert_info = []
        for ar in alerts:
            a = db.props(ar["a"])
            # the virtual graph can return a join row more than once, so de-duplicate
            lots = sorted({r["lot"] for r in db.q(
                session, "databricks",
                "MATCH (a:SupplierAlert {alertId: $aid})-[:AFFECTS_LOT]->(l:AlertAffectedLot) RETURN l.heatLot AS lot", aid=a["alertId"])})
            alert_info.append({"alertId": a["alertId"], "status": a["status"], "title": a["title"],
                               "issuedDate": a["issuedDate"], "affectedHeatLots": lots,
                               "namesThisHeatLot": lot in lots})

        certs = db.q(session, "docs",
                     "MATCH (c:MaterialCertificate)-[:CERTIFIES]->(h:HeatLot {heatLotId: $lot}) RETURN c", lot=lot)
        cert = db.props(certs[0]["c"]) if certs else None
        docs_alerts = [db.props(r["a"]) for r in db.q(
            session, "docs", "MATCH (a:MaterialAlert)-[:AFFECTS]->(h:HeatLot {heatLotId: $lot}) RETURN a", lot=lot)]
        for da in docs_alerts:
            resolve.resolve(session, "docs", "MaterialAlert", da["alertId"])  # matched live; not drawn
        fm = resolve.resolve(session, "docs", "Supplier", f["supplierName"])
        quals = db.q(session, "docs", "MATCH (s:Supplier {name: $n}) RETURN s", n=fm["sourceName"] if fm else f["supplierName"])

        qual = db.props(quals[0]["s"]) if quals else None
        resolve.resolve(session, "docs", "HeatLot", lot)  # live match: heat lot in the documents = casting in production
        named = any(a["namesThisHeatLot"] and str(a["status"]).lower() == "open" for a in alert_info)
        if named:
            d.link(p_n, s_n, "SUPPLIED_BY")
            for t in sub_tier:
                d.link(s_n, node("databricks", "Supplier", t["supplierId"], t["supplierName"], t), "SUB_SUPPLIER_TO")
            d.link(c_n, p_n, "CASTING_OF_PART")
            d.link(c_n, f_n, "FOUNDRY_SUPPLIER")
            for a in alert_info:
                if a["status"] and str(a["status"]).lower() == "open":
                    d.link(node("databricks", "SupplierAlert", a["alertId"], f"Alert {a['alertId']}"), f_n, "FOR_SUPPLIER")
            if cert:
                d.link(node("docs", "MaterialCertificate", cert["certificateNumber"], cert["certificateNumber"], cert), c_n, "CERTIFIES")
        chain.append({
            "heatLot": lot, "castingId": c["castingId"], "foundry": f["supplierName"],
            "foundryQualification": qual.get("qualificationStatus") if qual else None,
            "productionCertStatus": c.get("certStatus"),
            "openAlerts": [a for a in alert_info if str(a["status"]).lower() == "open"],
            "heatLotNamedByOpenAlert": any(a["namesThisHeatLot"] and str(a["status"]).lower() == "open" for a in alert_info),
            "documentsConfirmAlert": bool(docs_alerts),
            "certificate": ({
                "number": cert["certificateNumber"], "testingLaboratory": cert.get("testingLaboratory"),
                "laboratoryIsIndependent": cert.get("laboratoryIsIndependent"),
                "reportedConforming": cert.get("reportedConforming")} if cert else None),
        })

    return {
        "part": part["partNumber"],
        "supplier": supplier["supplierName"] if supplier else None,
        "subTierSuppliers": [t["supplierName"] for t in sub_tier],
        "castings": chain,
        "note": ("Facts only. A certificate issued by the foundry with an in-house lab is not independent evidence."),
        "graph": d.as_dict(),
    }


def find_related_parts(session, foundry_name, hull_id="H14"):
    rows = db.q(session, "databricks",
                "MATCH (c:PartCasting)-[:FOUNDRY_SUPPLIER]->(f:Supplier {supplierName: $n}) "
                "MATCH (c)-[:CASTING_OF_PART]->(p:Part) MATCH (b:BomItem)-[:REQUIRES_PART]->(p) "
                "MATCH (b)-[:FOR_MODULE]->(m:Module) MATCH (m)-[:PART_OF_HULL]->(h:Hull {hullId: $hull}) "
                "RETURN c, f, p, b, m, h", n=foundry_name, hull=hull_id)
    rec_rows = db.q(session, "docs",
                    "MATCH (r:ReceivingRecord)-[x:RECEIVED]->(p:Part) "
                    "RETURN r.recordNumber AS record, r.independentVerificationPerformed AS verified, "
                    "p.partNumber AS part, x.receivedDate AS received, x.purchaseOrder AS po")
    rec_by_part = {r["part"]: r for r in rec_rows}

    d = Delta()
    parts = []
    for r in rows:
        c, f, p, b, m, h = (db.props(r[k]) for k in ("c", "f", "p", "b", "m", "h"))
        rec = rec_by_part.get(p["partNumber"])
        parts.append({
            "partNumber": p["partNumber"], "description": p["description"], "module": m["moduleName"],
            "status": b["status"], "quantity": b["quantity"], "heatLot": c["heatLot"],
            "receivingRecord": rec["record"] if rec else None,
            "independentVerificationPerformedOnReceipt": (rec["verified"] if rec else None),
        })
        f_n = node("databricks", "Supplier", f["supplierId"], f["supplierName"], f)
        shown = {**p, "module": m["moduleName"], "status": b["status"], "heatLot": c["heatLot"]}
        d.link(node("databricks", "Part", p["partId"], p["partNumber"], shown), f_n, "CAST_BY")
    parts.sort(key=lambda x: (x["module"], x["partNumber"]))
    return {"foundry": foundry_name, "hull": hull_id, "partsOnHull": parts, "count": len(parts), "graph": d.as_dict()}


def _prepare(session, current_part_number, substitute_part_number):
    """Match both parts and compute the schedule and cost math. Returns (cur, sub, sched) or an error dict."""
    cur = match_part_to_bom(session, current_part_number)
    sub = match_part_to_bom(session, substitute_part_number)
    for r in (cur, sub):
        if not r.get("matched"):
            return {"error": r.get("note") or "A part number is not in production data."}
    sched = get_supply_and_schedule(session, current_part_number, substitute_part_number)
    if "error" in sched:
        return {"error": sched["error"]}
    return cur, sub, sched


def _related_from_flagged(session, trace):
    return [find_related_parts(session, f) for f in
            sorted({c["foundry"] for c in trace["castings"] if c["heatLotNamedByOpenAlert"]})]


def check_current_part(session, current_part_number, substitute_part_number):
    """Question 1: what is wrong with the part on order? How late it is, and its document chain."""
    prep = _prepare(session, current_part_number, substitute_part_number)
    if isinstance(prep, dict):
        return prep
    cur, _sub, sched = prep
    trace_cur = trace_subtier_suppliers(session, current_part_number)
    if "error" in trace_cur:
        return {"error": trace_cur["error"]}
    cur_p = node("partdoc", "Part", current_part_number, f"Valve {current_part_number} (current)")
    hops = [
        {"label": "Checking the delay against the milestone...", "graph": _delay_graph(session, cur, sched, cur_p).as_dict()},
        {"label": "Tracing the current part's supplier chain...", "graph": _chain_graph(session, current_part_number, cur_p).as_dict()},
    ]
    for r in (cur, sched, trace_cur):
        r.pop("graph", None)
    return {"currentPart": cur, "schedule": sched, "supplierChain": {"current": trace_cur},
            "graphSteps": hops, "graph": merge([h["graph"] for h in hops])}


def check_replacement_supplier(session, current_part_number, substitute_part_number):
    """Alerts and other issues on the replacement part's supplier chain, found in the quality documents."""
    prep = _prepare(session, current_part_number, substitute_part_number)
    if isinstance(prep, dict):
        return prep
    _cur, sub, _sched = prep
    trace_sub = trace_subtier_suppliers(session, substitute_part_number)
    if "error" in trace_sub:
        return {"error": trace_sub["error"]}
    related = _related_from_flagged(session, trace_sub)
    sub_p = node("partdoc", "Part", substitute_part_number, f"Valve {substitute_part_number} (substitute)")
    # only the quality documents show on the graph here; production data (including the other parts from the flagged
    # foundry) is reported in the answer, not drawn
    hops = [
        {"label": "Tracing the replacement's supplier chain and alerts...",
         "graph": _chain_graph(session, substitute_part_number, sub_p).as_dict()},
    ]
    # QA-04, applied to what the documents just showed: a heat lot named in an open alert with no independent certificate
    checks, rule_graph = [], Delta()
    req = {r["ruleId"]: r for r in get_requirements(session, ["QA-04"])["requirements"]}.get("QA-04")
    for c in trace_sub["castings"]:
        cert = c.get("certificate") or {}
        if c["heatLotNamedByOpenAlert"] and not cert.get("laboratoryIsIndependent"):
            checks.append({"ruleId": "QA-04", "result": "Fail", "foundry": c["foundry"], "heatLot": c["heatLot"],
                           "openAlerts": c.get("openAlerts"), "certificate": cert.get("certificateNumber"),
                           "reason": "The heat lot is named in an open Material Alert and its only certificate comes from the foundry's own "
                                     "laboratory, so there is no independent material verification."})
            rule_graph.link(node("docs", "Supplier", c["foundry"], c["foundry"]),
                            node("docs", "Requirement", "QA-04", "QA-04 failed", req, status="failed"), "FAILED_RULE")
    if rule_graph.nodes:
        hops.append({"label": "Checking the evidence against QA-04...", "graph": rule_graph.as_dict()})
    for r in (sub, trace_sub, *related):
        r.pop("graph", None)
    return {"substitutePart": sub, "supplierChain": {"substitute": trace_sub}, "ruleChecks": checks,
            "otherPartsFromFlaggedFoundries": related,
            "graphSteps": hops, "graph": merge([h["graph"] for h in hops])}


def check_schedule(session, current_part_number, substitute_part_number):
    """The delay against the milestone, and the substitute's arrival with and without verification."""
    prep = _prepare(session, current_part_number, substitute_part_number)
    if isinstance(prep, dict):
        return prep
    cur, _sub, sched = prep
    hop = {"label": "Checking the delay against the milestone...", "graph": Delta().as_dict()}  # numbers only; nothing drawn
    sched.pop("graph", None)
    return {"schedule": sched, "graphSteps": [hop], "graph": hop["graph"]}


def _proposal_part_nodes(session):
    """The proposal's own part nodes (orange), by part number, so production records can attach to them."""
    out = {}
    for rel, role in (("REPLACES", "current"), ("PROPOSES", "substitute")):
        for r in db.q(session, "partdoc", f"MATCH (:ChangeProposal {{ecpId: $e}})-[:{rel}]->(p:Part) RETURN p.partNumber AS pn", e=ECP_ID):
            out[r["pn"]] = node("partdoc", "Part", r["pn"], f"Valve {r['pn']} ({role})")
    return out


def _supplier_history(session, supplier_name, proposal_parts):
    m = resolve.resolve(session, "partdoc", "Supplier", supplier_name)
    if not m:
        return None, {"supplier": supplier_name, "error": f"{supplier_name} is not a supplier in production data."}
    sid = m["dbxId"]
    q = lambda cy: db.q(session, "databricks", cy, id=sid)
    parts = [db.props(r["p"]) for r in q("MATCH (p:Part)-[:SUPPLIED_BY]->(s:Supplier {supplierId: $id}) RETURN p")]
    orders = [(db.props(r["po"]), db.props(r["p"])) for r in q(
        "MATCH (po:PurchaseOrder)-[:PURCHASED_FROM_SUPPLIER]->(s:Supplier {supplierId: $id}) "
        "MATCH (po)-[:ORDERS_PART]->(p:Part) RETURN po, p")]
    quotes = [(db.props(r["q"]), db.props(r["p"])) for r in q(
        "MATCH (qt:SupplierQuote)-[:FROM_SUPPLIER]->(s:Supplier {supplierId: $id}) "
        "MATCH (qt)-[:QUOTES_PART]->(p:Part) RETURN qt AS q, p")]
    lead_of = lambda po: ((db.to_date(po["expectedDelivery"]) - db.to_date(po["orderDate"])).days
                          if po.get("orderDate") and po.get("expectedDelivery") else None)
    row = lambda po, p: {"purchaseOrder": po["poId"], "partNumber": p["partNumber"], "status": po["status"],
                         "delayReason": po.get("delayReason"), "unitCost": po.get("unitCost"), "leadTimeDays": lead_of(po),
                         "longLeadTime": (lead_of(po) or 0) > LONG_LEAD_TIME_DAYS}
    completed = [row(po, p) for po, p in orders if str(po.get("status", "")).lower() == "received"]
    open_orders = [row(po, p) for po, p in orders if str(po.get("status", "")).lower() != "received"]

    # lead time of each completed order (order date to the date it was due)
    lead_days = []
    for po, _p in orders:
        if str(po.get("status", "")).lower() == "received" and po.get("orderDate") and po.get("expectedDelivery"):
            lead_days.append((db.to_date(po["expectedDelivery"]) - db.to_date(po["orderDate"])).days)
    avg_lead = round(sum(lead_days) / len(lead_days)) if lead_days else None

    d = Delta()
    resolve.link_match(d, m)  # the proposal's supplier (orange) is this production supplier (dark blue)
    sup_n = node("databricks", "Supplier", sid, m["dbxName"])
    if not orders:  # nothing to hang a history on: say so, so the contrast with a supplier that has one is visible
        d.link(sup_n, node("databricks", "OrderHistory", sid, "No orders delivered yet"), "ORDER_HISTORY")
    # at most five order nodes, newest first, each with its own lead-time node
    newest = sorted(orders, key=lambda x: str(x[0].get("orderDate")), reverse=True)[:5]
    for po, p in newest:
        done = str(po["status"]).lower() == "received"
        po_n = node("databricks", "PurchaseOrder", po["poId"],
                    f"{po['poId']}: {p['partNumber']} delivered" if done else f"{po['poId']}: {p['partNumber']} delayed", po)
        d.link(po_n, sup_n, "PURCHASED_FROM_SUPPLIER")
        if po.get("orderDate") and po.get("expectedDelivery"):
            days = (db.to_date(po["expectedDelivery"]) - db.to_date(po["orderDate"])).days
            d.link(po_n, node("databricks", "LeadTime", po["poId"], f"Lead time: {days} days", {"days": days},
                              status="failed" if days > LONG_LEAD_TIME_DAYS else None), "LEAD_TIME")
        if not done and p["partNumber"] in proposal_parts:  # the late order is for the part being replaced
            d.link(po_n, proposal_parts[p["partNumber"]], "ORDERS_PART")
    note = (f"No completed orders: production data has no deliveries from this supplier"
            f"{', only the quote(s) listed' if quotes else ''}." if not completed
            else f"{len(completed)} completed order(s), average lead time {avg_lead} days.")
    return d, {"supplier": m["dbxName"], "completedOrders": completed, "openOrders": open_orders,
               "averageLeadTimeDaysOnCompleted": avg_lead, "completedLeadTimesDays": lead_days,
               "partsSupplied": [{"partNumber": p["partNumber"], "description": p.get("description")} for p in parts],
               "quotes": [{"quoteId": qt["quoteId"], "partNumber": p["partNumber"], "leadTimeDays": qt["leadTimeDays"],
                           "unitPrice": qt["unitPrice"], "note": qt.get("note")} for qt, p in quotes],
               "summary": note}


def check_supplier_history(session, supplier_names):
    """What production data shows each supplier has delivered: received orders, open orders, parts, quotes."""
    if isinstance(supplier_names, str):
        supplier_names = [supplier_names]
    proposal_parts = _proposal_part_nodes(session)
    deltas, suppliers = [], []
    for name in supplier_names:
        d, info = _supplier_history(session, name, proposal_parts)
        if d is not None:
            deltas.append(d.as_dict())
        suppliers.append(info)
    return {"suppliers": suppliers, "graph": merge(deltas)}


def get_supplier_requirements(session, supplier_name):
    """Every quality rule, under one 'Quality requirements' node that the proposal's supplier is subject to."""
    m = resolve.resolve(session, "partdoc", "Supplier", supplier_name)
    holder = node("partdoc", "Supplier", m["sourceId"], m["sourceName"]) if m else node("partdoc", "Supplier", supplier_name, supplier_name)
    reqs = get_requirements(session)
    d = Delta()
    hub = node("docs", "QualityRequirements", "NSB-QAP-14-001", "Quality requirements",
               {"document": "NSB-QAP-14-001, Hull 14 Quality Assurance Provisions"})
    d.link(holder, hub, "SUBJECT_TO")
    for r in reqs["requirements"]:
        d.link(hub, node("docs", "Requirement", r["ruleId"], f"{r['ruleId']}: {r['title']}", r), "INCLUDES")
    return {"supplier": holder["name"], "requirements": reqs["requirements"], "graph": d.as_dict()}


def review_production_data(session, current_part_number, substitute_part_number):
    """Everything in one call (kept for tests and ad-hoc use; the demo asks the questions one at a time)."""
    a = check_current_part(session, current_part_number, substitute_part_number)
    if "error" in a:
        return a
    b = check_replacement_supplier(session, current_part_number, substitute_part_number)
    if "error" in b:
        return b
    hops = a["graphSteps"] + b["graphSteps"]
    reqs = get_requirements(session)
    return {"currentPart": a["currentPart"], "substitutePart": b["substitutePart"], "schedule": a["schedule"],
            "requirements": reqs["requirements"],
            "supplierChain": {"substitute": b["supplierChain"]["substitute"], "current": a["supplierChain"]["current"]},
            "otherPartsFromFlaggedFoundries": b["otherPartsFromFlaggedFoundries"],
            "graphSteps": hops, "graph": merge([h["graph"] for h in hops])}


def _doc_chain(session, part_number):
    """What the technical documents say about one part: supplier, heat lot, foundry, certificate, alerts."""
    q = lambda cy, **k: db.q(session, "docs", cy, **k)
    sup = q("MATCH (p:Part {partNumber: $pn})-[:SUPPLIED_BY]->(s:Supplier) RETURN s.name AS name", pn=part_number)
    lot = q("MATCH (p:Part {partNumber: $pn})-[:CAST_FROM]->(h:HeatLot) RETURN h.heatLotId AS id", pn=part_number)
    if not lot:
        return None
    lot = lot[0]["id"]
    foundry = q("MATCH (h:HeatLot {heatLotId: $l})-[:POURED_BY]->(f:Supplier) RETURN f.name AS name", l=lot)
    cert = q("MATCH (c:MaterialCertificate)-[:CERTIFIES]->(h:HeatLot {heatLotId: $l}) RETURN c", l=lot)
    alerts = q("MATCH (a:MaterialAlert)-[:AFFECTS]->(h:HeatLot {heatLotId: $l}) RETURN a", l=lot)
    supplier = sup[0]["name"] if sup else None
    foundry = foundry[0]["name"] if foundry else None
    sources = bool(supplier and foundry and q(
        "MATCH (s:Supplier {name: $s})-[:SOURCES_FROM]->(f:Supplier {name: $f}) RETURN s.name AS n", s=supplier, f=foundry))
    return {"supplier": supplier, "foundry": foundry, "heatLot": lot, "sourcesFromFoundry": sources,
            "certificate": db.props(cert[0]["c"]) if cert else None,
            "alerts": [db.props(r["a"]) for r in alerts]}


def _delay_graph(session, cur, sched, cur_p):
    """The late order, and the milestone it is late against."""
    d = Delta()
    cp, ms = sched["currentPart"], sched["milestone"]
    po = node("databricks", "PurchaseOrder", cp["purchaseOrder"], f"Current order: arrives in {cp['daysUntilDelivery']} days")
    d.link(po, cur_p, "ORDERS_PART")
    line = cur["bomLines"][0] if cur.get("bomLines") else None
    if line:
        am = resolve.resolve(session, "partdoc", "Assembly", line["moduleId"])
        if am:
            mod = node("databricks", "Module", am["dbxId"], f"Milestone in {ms['daysAway']} days")
            d.link(node("partdoc", "Assembly", line["moduleId"], f"{line['module']} (Module {int(line['moduleId'][-2:])})"), mod, "SIMILAR_TO")
    return d


def _quote_graph(sched, sub_p):
    d = Delta()
    sp = sched["substitutePart"]
    qt = node("databricks", "SupplierQuote", sp["quote"]["quoteId"], f"Substitute: arrives in {sp['leadTimeDays']} days")
    d.link(qt, sub_p, "QUOTES_PART")
    return d


def _chain_graph(session, pn, p_n, dbx_part=None, dbx_label=None):
    """What the technical documents say about one part: supplier, foundry, heat lot, certificate, any open alert."""
    d = Delta()
    ch = _doc_chain(session, pn)
    if not ch:
        return d
    cert = ch["certificate"] or {}
    lot_n = node("docs", "HeatLot", ch["heatLot"], f"Heat lot {ch['heatLot']}")
    foundry_n = node("docs", "Supplier", ch["foundry"], ch["foundry"])
    d.link(lot_n, foundry_n, "POURED_BY")
    if ch["supplier"]:
        sup_n = node("docs", "Supplier", ch["supplier"], ch["supplier"])
        # the proposal's supplier (orange) is the same company as the documents' supplier (teal)
        d.link(node("partdoc", "Supplier", ch["supplier"], ch["supplier"]), sup_n, "SIMILAR_TO")
        resolve.resolve(session, "partdoc", "Supplier", ch["supplier"])  # matched to production live; not drawn
        if ch["sourcesFromFoundry"]:
            d.link(sup_n, foundry_n, "SOURCES_FROM")
    if cert:
        kind = "independent lab" if cert.get("laboratoryIsIndependent") else "in-house lab"
        in_house = not cert.get("laboratoryIsIndependent")  # a foundry's own certificate is what the rule rejects
        d.link(node("docs", "MaterialCertificate", cert["certificateNumber"], f"Certificate: {kind}", cert,
                    status="failed" if in_house else None), lot_n, "CERTIFIES")
    for al in ch["alerts"]:
        if str(al.get("status", "")).lower() == "open":
            d.link(node("docs", "MaterialAlert", al["alertId"], f"Open alert {al['alertId']}", al, status="failed"), lot_n, "AFFECTS")
    if dbx_part and ch["supplier"]:  # the same valve in production data, hanging off its supplier in the documents
        d.link(node("databricks", "Part", dbx_part["partId"], dbx_label, dbx_part),
               node("docs", "Supplier", ch["supplier"], ch["supplier"]), "SUPPLIED_BY")
    resolve.resolve(session, "docs", "HeatLot", ch["heatLot"])  # matched to production live; not drawn
    resolve.resolve(session, "docs", "Supplier", ch["foundry"])
    return d


def _related_graph(related):
    """Other parts on the hull cast by a flagged foundry, plus the substitute valve from production data."""
    d = Delta()
    for r in related:
        foundry_n = node("docs", "Supplier", r["foundry"], r["foundry"])
        for part in r["partsOnHull"]:
            st = str(part["status"]).lower()
            d.link(node("databricks", "Part", part["partNumber"], f"{part['partNumber']}: {st}, {part['module']}", part),
                   foundry_n, "CAST_BY")
    return d


def _precedent(session, failed_rule_ids):
    if not failed_rule_ids:
        return []
    rows = db.q(session, "decisions",
                "MATCH (p:ChangeProposal)-[:FAILED_RULE]->(r:RuleRef) WHERE r.ruleId IN $ids AND p.ecpId <> $cur "
                "MATCH (p)-[:HAS_DECISION]->(d:Decision)-[:HAD_OUTCOME]->(o:Outcome) "
                "RETURN p, d, o, collect(DISTINCT r.ruleId) AS shared ORDER BY p.ecpId", ids=failed_rule_ids, cur=ECP_ID)
    return [(db.props(r["p"]), db.props(r["d"]), db.props(r["o"]), r["shared"]) for r in rows]


def _precedent_table(precedents):
    if not precedents:
        return ""
    lines = ["| Case | Hull | What was filed | Decision | What happened |", "| --- | --- | --- | --- | --- |"]
    for p, d, o, _shared in precedents:
        decision = d["outcome"] + (f" ({d['conditions']})" if d.get("conditions") else "")
        happened = o["result"]
        if o.get("impactDays"):
            happened += f", {o['impactDays']} days lost, ${int(o['impactCostUsd']):,} rework"
        lines.append(f"| {p['ecpId']} | {p['hullName']} | {p['title']} | {decision} | {happened} |")
    return "\n".join(lines)


def get_decision_history(session, failed_rule_ids, flagged_supplier=None):
    prec = _precedent(session, failed_rule_ids)
    d = Delta()
    # the rule fails at the source of the problem: the sub-tier supplier. Without one, it falls on the proposal.
    holder = node("docs", "Supplier", flagged_supplier, flagged_supplier) if flagged_supplier else node("partdoc", "ChangeProposal", ECP_ID, ECP_ID)
    procs = {r["ruleId"]: db.props(r["p"]) for r in db.q(
        session, "docs", "MATCH (r:Requirement)-[:REFERENCES]->(p:Procedure) RETURN r.ruleId AS ruleId, p")}
    for rid in failed_rule_ids or []:
        r_n = node("docs", "Requirement", rid, f"{rid} failed", status="failed")
        d.link(holder, r_n, "FAILED_RULE")
        pr = procs.get(rid)  # the cure the rule itself points to
        if pr:
            d.link(r_n, node("docs", "Procedure", pr["procedureId"],
                             f"Fix: {pr['procedureId']}, {pr.get('typicalDurationDays')} days, ${int(pr.get('typicalCostUsd') or 0):,}", pr), "CURED_BY")
    out = []
    for p, dec, o, shared in prec:
        p_n = node("decisions", "ChangeProposal", p["ecpId"], f"{p['ecpId']}: {p['title']}", p)
        for rid in shared:  # the past case failed the same rule(s): that is what makes it precedent
            d.link(p_n, node("docs", "Requirement", rid, f"{rid} failed", status="failed"), "FAILED_RULE")
        o_n = node("decisions", "Outcome", o["outcomeId"], f"{dec['outcome']}: {o['result']}", {**o, "decision": dec["outcome"]})
        d.link(p_n, o_n, "HAD_OUTCOME")
        out.append({"ecpId": p["ecpId"], "hull": p["hullName"], "title": p["title"], "flaggedSubTier": p.get("subTierSupplier"),
                    "decision": dec["outcome"], "conditions": dec.get("conditions"), "rationale": dec["rationale"],
                    "result": o["result"], "daysLost": o["impactDays"], "reworkCostUsd": o["impactCostUsd"], "notes": o["notes"]})
    return {"matchedRules": failed_rule_ids, "precedent": out, "precedentTable": _precedent_table(prec), "graph": d.as_dict()}


def record_decision(session, recommendation, reasoning, applied_rule_ids, failed_rule_ids, conditions=None,
                    flagged_sub_tier_supplier=None, alert_id=None):
    now = datetime.date.today().isoformat()
    prop = get_change_proposal(session)
    if "error" in prop:
        return {"error": prop["error"]}
    ecp, sub, asm = prop["proposal"], prop["proposes"] or {}, prop["assembly"] or {}
    session.run(
        f"USE {db.composite()}.decisions\n"
        "MERGE (p:ChangeProposal {ecpId: $ecp}) SET p.title = $title, p.hullId = $hull_id, p.hullName = $hull_name, "
        "p.submittedDate = $submitted, p.partNumber = $part, p.supplier = $supplier, "
        "p.subTierSupplier = $sub_tier, p.alertId = $alert "
        "MERGE (d:Decision {decisionId: $ecp + '-D'}) SET d.outcome = $rec, d.decidedByRole = 'Agent recommendation', "
        "d.decidedDate = $now, d.conditions = $cond, d.rationale = $why, d.status = 'Awaiting Chief Engineer' "
        "MERGE (p)-[:HAS_DECISION]->(d) "
        "WITH p UNWIND $failed AS rid MERGE (q:RuleRef {ruleId: rid}) MERGE (p)-[:FAILED_RULE]->(q)",
        ecp=ECP_ID, title=ecp.get("title"), hull_id=asm.get("hullId"), hull_name=asm.get("hullName"),
        submitted=ecp.get("dateSubmitted"), part=sub.get("partNumber"), supplier=sub.get("supplier"),
        sub_tier=flagged_sub_tier_supplier, alert=alert_id, rec=recommendation, now=now,
        cond=conditions, why=reasoning, failed=failed_rule_ids or []).consume()

    prec = _precedent(session, failed_rule_ids)
    # persist the precedent: each prior decision that failed the same rule(s) is PRECEDENT_FOR this one
    for p, dec, o, shared in prec:
        session.run(
            f"USE {db.composite()}.decisions\n"
            "MATCH (prior:Decision {decisionId: $pd}) MATCH (cur:Decision {decisionId: $cd}) "
            "MERGE (prior)-[r:PRECEDENT_FOR]->(cur) SET r.sharedRules = $shared",
            pd=dec["decisionId"], cd=f"{ECP_ID}-D", shared=shared).consume()

    cur_p = node("partdoc", "ChangeProposal", ECP_ID, ECP_ID)
    cur_d = node("decisions", "Decision", f"{ECP_ID}-D", f"{recommendation}: awaiting Chief Engineer", {"status": "Awaiting Chief Engineer"})
    d1 = Delta()
    d1.link(cur_p, cur_d, "HAS_DECISION")
    steps = [("Recording the recommendation for the Chief Engineer...", d1.as_dict())]
    return {"recorded": True, "recommendation": recommendation, "status": "Awaiting Chief Engineer",
            "precedentTable": _precedent_table(prec),
            "graphSteps": [{"label": label, "graph": g} for label, g in steps],
            "graph": merge([g for _l, g in steps])}


# ---------------------------------------------------------------------------
# Schema help and governed ad-hoc queries (for questions the fixed tools do not cover)
# ---------------------------------------------------------------------------
QUERY_GRAPHS = ("databricks", "docs", "partdoc", "decisions")
_FORBIDDEN = re.compile(r"\b(create|merge|delete|detach|set|remove|drop|call|load|foreach|apoc|use|grant|revoke|alter|start|stop)\b|;", re.I)
MAX_ROWS = 50


def check_read_only(cypher):
    """Returns an error message if the query is not a single read-only MATCH query, else None."""
    text = (cypher or "").strip()
    if not text.upper().startswith("MATCH"):
        return "Only a single read query starting with MATCH is allowed."
    if _FORBIDDEN.search(text):
        return "That query contains a keyword or character that is not allowed in read-only queries."
    return None


def get_schema_help(session, topic=""):
    """What each data product holds and how they relate, from the ontology. Optional keyword filter."""
    words = [w for w in re.split(r"\W+", topic.lower()) if len(w) > 2]
    products = [db.props(r["p"]) for r in db.q(session, "ontology", "MATCH (p:DataProduct) RETURN p ORDER BY p.productId")]
    entities = [db.props(r["e"]) for r in db.q(session, "ontology", "MATCH (e:SchemaEntity) RETURN e ORDER BY e.entityId")]
    rels = db.q(session, "ontology", "MATCH (a:SchemaEntity)-[r:RELATES]->(b:SchemaEntity) "
                "RETURN a.entityId AS src, r.label AS label, b.entityId AS dst")
    hub = db.q(session, "ontology", "MATCH (a:DataProduct)-[r]->(b:DataProduct) "
               "RETURN a.productId AS src, type(r) AS label, b.productId AS dst, r.description AS description")

    def hit(*texts):
        blob = " ".join(str(t or "") for t in texts).lower()
        return not words or any(w in blob for w in words)

    ents = [e for e in entities if hit(e["name"], e.get("description"), e["productId"])]
    keep = {e["entityId"] for e in ents}
    return {
        "graphs": {p["productId"]: {"name": p["name"], "description": p.get("description")} for p in products},
        "entities": [{"graph": e["productId"], "label": e["name"], "description": e.get("description")} for e in ents],
        "relationships": [{"from": r["src"], "type": r["label"], "to": r["dst"]} for r in rels if r["src"] in keep or r["dst"] in keep],
        "crossGraphLinks": [{"from": h["src"], "type": h["label"], "to": h["dst"], "meaning": h["description"]} for h in hub],
        "queryableGraphs": list(QUERY_GRAPHS),
        "note": "Confirm labels with this before writing ontology_guided_query. The production graph supports only simple "
                "MATCH ... RETURN (no OPTIONAL MATCH, no variable-length paths).",
    }


def ontology_guided_query(session, graph, cypher):
    """Run one read-only Cypher query against one graph, after checking it is safe. Rows are capped."""
    if graph not in QUERY_GRAPHS:
        return {"error": f"Graph must be one of {', '.join(QUERY_GRAPHS)}."}
    problem = check_read_only(cypher)
    if problem:
        return {"error": problem}
    body = re.sub(r"\s+LIMIT\s+\d+\s*$", "", cypher.strip(), flags=re.I)
    rows = db.q(session, graph, f"{body} LIMIT {MAX_ROWS}")
    out = [{k: (db.props(v) if hasattr(v, "keys") else db.plain(v)) for k, v in r.items()} for r in rows]
    return {"queryGraph": graph, "rowCount": len(out), "rows": out, "capped": len(out) == MAX_ROWS,
            "graph": Delta().as_dict()}


def run_tool(name, tool_input, session):
    fn = {
        "get_change_proposal": lambda: get_change_proposal(session),
        "check_current_part": lambda: check_current_part(
            session, tool_input["current_part_number"], tool_input["substitute_part_number"]),
        "check_supplier_history": lambda: check_supplier_history(session, tool_input["supplier_names"]),
        "get_supplier_requirements": lambda: get_supplier_requirements(session, tool_input["supplier_name"]),
        "check_schedule": lambda: check_schedule(
            session, tool_input["current_part_number"], tool_input["substitute_part_number"]),
        "check_replacement_supplier": lambda: check_replacement_supplier(
            session, tool_input["current_part_number"], tool_input["substitute_part_number"]),
        "review_production_data": lambda: review_production_data(
            session, tool_input["current_part_number"], tool_input["substitute_part_number"]),
        "match_part_to_bom": lambda: match_part_to_bom(session, tool_input["part_number"]),
        "get_supply_and_schedule": lambda: get_supply_and_schedule(
            session, tool_input["current_part_number"], tool_input["substitute_part_number"]),
        "get_requirements": lambda: get_requirements(session, tool_input.get("rule_ids")),
        "trace_subtier_suppliers": lambda: trace_subtier_suppliers(session, tool_input["part_number"]),
        "find_related_parts": lambda: find_related_parts(session, tool_input["foundry_name"], tool_input.get("hull_id", "H14")),
        "get_decision_history": lambda: get_decision_history(
            session, tool_input.get("failed_rule_ids", []), tool_input.get("flagged_supplier")),
        "record_decision": lambda: record_decision(
            session, tool_input["recommendation"], tool_input["reasoning"], tool_input.get("applied_rule_ids", []),
            tool_input.get("failed_rule_ids", []), tool_input.get("conditions"),
            tool_input.get("flagged_sub_tier_supplier"), tool_input.get("alert_id")),
        "get_schema_help": lambda: get_schema_help(session, tool_input.get("topic", "")),
        "ontology_guided_query": lambda: ontology_guided_query(session, tool_input["graph"], tool_input["cypher"]),
    }.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}."}
    try:
        return fn()
    except Exception as exc:  # surface the failure to the model instead of crashing the loop
        return {"error": f"{type(exc).__name__}: {exc}"}
