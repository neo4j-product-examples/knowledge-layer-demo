# Nordtrell demo walkthrough

Hold off on the word "graph" until the room trusts the answer. Let the answer do the talking, then show where it came from.

## Setup (before the room)
1. Start the Neo4j instance that hosts `nordtrellcomposite` (Aura virtual graph and DocIntel graph must be reachable).
2. `uv run --with flask --with neo4j --with anthropic python server.py`, open http://127.0.0.1:5055.
3. Reloading the page resets the run: the shadow matches and the ECP-2291 decision are cleared.
4. Databricks dates are relative to the day the SQL was loaded. If you re-ran `setup/load_databricks.sql`, set `DEMO_AS_OF_DATE` in `.env` to that day.

## Beats
1. **The problem.** The Hull 14 Module 4 seawater valve is 41 days late; the milestone is 19 days away. Purchasing filed ECP-2291 to swap valve 4410-A (Halvorsen) for 4410-B (Ridgeway, 9 days, +$2,300).
2. **Upload the ECP.** Click *Upload ECP*. The proposal appears (orange). Say only: "this is what the PDF claims."
3. **Question 1: *What does our production history look like for Halvorsen Valve Works and Ridgeway Flow Controls?*** Click the suggested question. Each supplier's orange node matches its dark-blue production node. Halvorsen has a late open order (PO-9001, foundry capacity at a sub-tier supplier). Ridgeway has nothing: no orders, only a quote for 4410-B. That contrast is why the review matters.
4. **Question 2: *Does Ridgeway's supply chain hold up against our quality requirements?*** The four rules (QA-01 to QA-04) fan out of a green *Quality requirements* node attached to the orange Ridgeway node. Then the chain appears: Ridgeway, then Tidewater Foundry, which the proposal never names. The in-house certificate and open Alert 2026-0417 turn red, and QA-04 turns red under Tidewater. The three other Tidewater parts (3320-A, 3325-A in stores; 5107-C installed in Module 6) are in the answer. Nobody asked about those.
5. **Question 3: *Have we seen a change like this before, and how did it turn out?*** The two precedents attach to the failed rule, with the fix (NQP-IMV-01): ECP-1874 (verified, closed clean) and ECP-2033 (approved on the supplier's certificate, failed pressure test, 11 days and $27,800 lost).
6. **Question 4: *Given all that, should we approve the replacement part?*** Approve conditionally. 9 days as filed; 9 + 5 days independent verification = 14, against the milestone 19 days away, so a 5-day margin. The current order is 41 days out, so 22 days late. Every number comes from a lookup, never from the model. A person makes the call; the recommendation is recorded as awaiting the Chief Engineer.
7. **Now say "graph".** Click a teal node to read the document text behind it, then *View Ontology* to show the sources and how they link.

## If something goes wrong
- No model key: the page still runs the real lookups and says so ("dev mode").
- "Could not reach the composite database": the local Neo4j instance is not running.
- Cross-source matches missing: reload the page; matches are rebuilt on each run.
