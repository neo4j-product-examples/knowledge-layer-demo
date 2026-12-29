# Document Intelligence extraction prompt: Nordtrell technical documents

Purpose: ingest the 9 PDFs in `data/documents/` (not the one in `upload/`) into the `nordtrell-docs` Aura instance as a knowledge graph. The model below is designed so entities in this graph match entities in the Databricks virtual graph on **part number, heat lot, supplier name and alert id**.

Use the schema if the console lets you define or edit a model. Paste the free-text instructions wherever it accepts guidance. Then review the proposed model against this file before running the import, and fix anything that differs.

## Schema

**Node `Requirement`**
- `ruleId` (string), exactly as written, e.g. `QA-04`
- `title` (string)
- `text` (string): the requirement wording, as written
- `sourceDocument` (string): the document number, e.g. `NSB-QAP-14-001`

**Node `Part`**
- `partNumber` (string): the **Nordtrell part number**, e.g. `4410-A`, `4410-B`, `3320-A`, `3325-A`, `5107-C`
- `modelNumber` (string): the manufacturer's model, e.g. `HV-4410-A`, `RV-4410-B`
- `description` (string)
- `bodyMaterial` (string)
- `pressureClass` (string)
- `maxWorkingPressurePsig` (integer)
- `weightLb` (integer)
- `standardLeadTimeDays` (integer): only if stated
- `isPressureBoundary` (boolean): only if stated

**Node `Supplier`** (used for both tier-1 suppliers and foundries)
- `name` (string): the company name only, with no city or state, e.g. `Calder Bronze & Alloy`
- `tier` (integer): only if stated
- `location` (string): city and state, if stated
- `qualificationStatus` (string): e.g. `Approved`, `Approved; under Material Alert 2026-0417`
- `lastAuditDate` (string, `YYYY-MM-DD`)

**Node `HeatLot`**
- `heatLotId` (string), exactly as written, e.g. `HL-TW-0412`
- `pourDate` (string, `YYYY-MM-DD`): only if stated
- `materialSpec` (string): only if stated

**Node `MaterialCertificate`**
- `certificateNumber` (string)
- `issueDate` (string, `YYYY-MM-DD`): the certification date
- `testingLaboratory` (string): the laboratory that performed the analysis, as written
- `laboratoryIsIndependent` (boolean): true only if the text says the laboratory is independent of the foundry. False only if the text says the analysis was done in-house. Otherwise leave unset.
- `reportedConforming` (boolean): true if the certificate states that the material conforms to the specification

**Node `MaterialAlert`**
- `alertId` (string), e.g. `2026-0417`
- `status` (string), e.g. `Open`
- `issueDate` (string, `YYYY-MM-DD`)
- `issuedBy` (string)
- `alertType` (string)
- `subject` (string)

**Node `ReceivingRecord`**
- `recordNumber` (string), e.g. `RIR-2026-1125`
- `independentVerificationPerformed` (boolean): false only if the text says none was performed

**Node `Procedure`**
- `procedureId` (string), e.g. `NQP-IMV-01`
- `name` (string)
- `typicalDurationDays` (integer)
- `typicalCostUsd` (integer)

**Relationships**
- `(Part)-[:SUPPLIED_BY]->(Supplier)`: the manufacturer named on a datasheet
- `(Part)-[:EQUIVALENT_TO]->(Part)`: only where a document states a form, fit and function alternate
- `(Part)-[:CAST_FROM]->(HeatLot)`: only where a document states the heat lot for that part
- `(HeatLot)-[:POURED_BY]->(Supplier)`: the foundry named on a certificate, datasheet or alert
- `(MaterialCertificate)-[:CERTIFIES]->(HeatLot)`
- `(MaterialCertificate)-[:ISSUED_BY]->(Supplier)`: the foundry that issued it
- `(MaterialAlert)-[:NAMES]->(Supplier)`: the supplier the alert is about
- `(MaterialAlert)-[:AFFECTS]->(HeatLot)`: each heat lot the alert lists
- `(Supplier)-[:SOURCES_FROM {commodity}]->(Supplier)`: a tier-1 supplier and its approved sub-tier supplier, with the commodity as written (e.g. `bronze castings`). Direction is buyer to sub-tier.
- `(ReceivingRecord)-[:RECEIVED {purchaseOrder, receivedDate, destination}]->(Part)`
- `(Requirement)-[:REFERENCES]->(Procedure)`: where a requirement names a procedure

## Extraction instructions (paste as the free-text prompt)

```
These documents describe parts, suppliers, castings and quality requirements
for a shipbuilding program. Extract only what is explicitly stated.

IDENTIFIERS: Copy every identifier exactly as written. Do not normalize,
reformat, abbreviate or correct it. This applies to part numbers (4410-A),
model numbers (RV-4410-B), heat lot ids (HL-TW-0412), certificate numbers,
alert ids (2026-0417), purchase orders (PO-9002) and rule ids (QA-04).

PARTS: Use the "Nordtrell part number" as partNumber. Use the manufacturer's
model as modelNumber. A part in a datasheet, a certificate and a receiving
record that shares the same Nordtrell part number is ONE Part node.

SUPPLIERS: Capture the company name only. Put the city and state in location.
Treat a company the same wherever it appears. "Tidewater Foundry" is one
Supplier node across every document. Use the same Supplier node for tier-1
suppliers and for foundries.

HEAT LOTS: Create one HeatLot node per heat lot id. Link a certificate to the
heat lot it certifies and to the foundry that issued it. A certificate that
lists a product such as "valve body castings for model RV-4410-B (Nordtrell
part 4410-B)" means that Part CAST_FROM that heat lot.

ALERTS: For a material alert, create a MaterialAlert node. Link it with NAMES
to the supplier it is about and with AFFECTS to each heat lot it lists.

REQUIREMENTS: Create one Requirement node per rule in the quality provisions
(QA-01 through QA-04), keeping the title and the requirement text as written.

DO NOT INFER. Do not add a relationship, a property or a value that is not
stated in the text. In particular:
- If a datasheet says only that castings come from "an approved foundry",
  do NOT infer which foundry. Create a CAST_FROM or POURED_BY relationship
  only where a document names the foundry or heat lot.
- Do not create relationships that say a part "fails", "violates", "is at
  risk", or "is affected" unless the document states that for that exact part.
- Do not link a part to an alert because both mention the same supplier.
- Leave a property unset rather than estimating it.
```

## After the import: checks to run in the Aura Query tool

The model is non-deterministic, so check the graph before relying on it. Expected results:

```cypher
// 1. Four requirements, QA-01 to QA-04
MATCH (r:Requirement) RETURN count(r) AS requirements, collect(r.ruleId) AS ids;

// 2. Five heat lots: HL-CB-7781, HL-TW-0398, HL-TW-0409, HL-TW-0411, HL-TW-0412
MATCH (h:HeatLot) RETURN h.heatLotId ORDER BY h.heatLotId;

// 3. Exactly one alert, naming Tidewater and affecting four lots
MATCH (a:MaterialAlert)-[:NAMES]->(s:Supplier)
OPTIONAL MATCH (a)-[:AFFECTS]->(h:HeatLot)
RETURN a.alertId, s.name, collect(h.heatLotId) AS lots;

// 4. Tidewater must be ONE node (no duplicates like "Tidewater Foundry, Chesapeake")
MATCH (s:Supplier) WHERE s.name CONTAINS 'Tidewater' RETURN s.name, count(*) AS n;

// 5. The Tidewater certificate is in-house, the Calder one is independent
MATCH (c:MaterialCertificate)-[:CERTIFIES]->(h:HeatLot)
RETURN h.heatLotId, c.testingLaboratory, c.laboratoryIsIndependent ORDER BY h.heatLotId;

// 6. Part 4410-B should connect to HL-TW-0412 and Ridgeway should source from Tidewater
MATCH (p:Part {partNumber:'4410-B'})-[:CAST_FROM]->(h:HeatLot) RETURN p.partNumber, h.heatLotId;
MATCH (:Supplier {name:'Ridgeway Flow Controls'})-[:SOURCES_FROM]->(f:Supplier) RETURN f.name;
```

If a check fails (duplicate suppliers, a missing heat lot, an invented relationship), tell me what you see. We'll fix the node in Aura or adjust the instructions and re-run.
