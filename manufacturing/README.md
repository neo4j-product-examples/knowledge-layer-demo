# Nordtrell Shipbuilding: knowledge layer demo

An engineering change review assistant. A reviewer asks whether to approve ECP-2291 (a substitute seawater cooling valve for Hull 14, Module 4). The agent checks it against production data, the contract and quality documents, and past decisions, and recommends. A person decides.

Modeled on `neo4j-product-examples/knowledge-layer-demo`.

## Layout
- `server.py`: Flask app. `/` page, `/api/load-ecp`, `/api/chat` (SSE), `/api/ontology`.
- `app/`: `db.py` (composite access), `resolve.py` (live entity matching, shadow nodes), `tools.py` (agent tools), `graph.py` (graph deltas), `prompt.py`.
- `templates/index.html`: UI (NVL graph, chat, tool trace, ontology panel).
- `setup/`: Databricks load script, document generator, seed scripts for `partdoc`, `decisions`, `ontology` (`seed_shadow.py` is no longer needed; matches are made live).
- `data/documents/`: the nine PDFs behind the DocIntel graph, plus `upload/ECP-2291_Valve_Substitution.pdf`.
- `tests/unit/`: no-database tests. `tests/smoke_tools.py`: runs the tools against the live composite.
- `docs/WALKTHROUGH.md`: demo script.

## Run
```bash
uv run --with flask --with neo4j --with anthropic python server.py
```
Copy `.env.example` to `.env` and fill it in. Real environment variables override `.env`.

## Test
```bash
uv run --with pytest --with flask --with neo4j --with anthropic python -m pytest tests/unit -q
uv run --with neo4j python -m tests.smoke_tools      # needs the live composite
```

## Deploy
`Dockerfile` runs gunicorn (one worker, because chat state is in memory). The composite database is local Neo4j, so the container must be able to reach it.
