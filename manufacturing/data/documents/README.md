# Demo documents (fictional)

Regenerate with `uv run --with reportlab python setup/generate_documents.py` from the repo root.

## Ingested into the Aura documents graph (Document Intelligence)

| File | What it carries | Links to Databricks by |
|---|---|---|
| `NSB-QAP-14-001_Hull14_Quality_Assurance_Provisions.pdf` | Rules QA-01 to QA-04. QA-04 is the one the substitute fails. | Rule IDs (cited by the agent) |
| `HV-4410-A_Datasheet_Halvorsen.pdf` | Original valve specs, casting from Calder, heat lot HL-CB-7781 | Part 4410-A, supplier Halvorsen |
| `RV-4410-B_Datasheet_Ridgeway.pdf` | Substitute valve specs, form/fit/function alternate | Part 4410-B, supplier Ridgeway |
| `MTR_HL-CB-7781_Calder.pdf` | Cert with independent lab (Great Lakes) | Heat lot HL-CB-7781 |
| `MTR_HL-TW-0412_Tidewater.pdf` | Cert that looks fine but is in-house only | Heat lot HL-TW-0412, foundry Tidewater |
| `RIR-2026-1125_Corvane_Receiving_Inspection.pdf` | The three other Tidewater parts; no independent verification on receipt | Parts 3320-A, 3325-A, 5107-C; lots HL-TW-0409/0411/0398 |
| `Alert_2026-0417_Tidewater_Foundry.pdf` | The open alert and its four affected lots | Alert 2026-0417 |
| `ASL-2026-12_Approved_Supplier_List_Extract.pdf` | Qualification status and approved sub-tier suppliers | Supplier names |
| `NQP-IMV-01_Independent_Material_Verification.pdf` | Verification method, about 5 days, $4,200 | Inspection service ISV-01 |

## Uploaded live during the demo

`upload/ECP-2291_Valve_Substitution.pdf` is the engineering change proposal. It deliberately never mentions Tidewater.

## Identifiers that must stay in sync with `setup/load_databricks.sql`

Part numbers 4410-A, 4410-B, 3320-A, 3325-A, 5107-C. Heat lots HL-CB-7781, HL-TW-0398, 0409, 0411, 0412. Alert 2026-0417. Supplier names.
Dates in the PDFs are fixed. The SQL uses dates relative to the day it is loaded, so small differences (for example the alert issue date) are expected.
