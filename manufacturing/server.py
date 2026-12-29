"""Nordtrell Shipbuilding: change intelligence demo server.

Run from the repo root (the Neo4j DBMS hosting nordtrellcomposite must be running):
    uv run --with flask --with neo4j --with anthropic python server.py
Then open http://127.0.0.1:5055

Without a real ANTHROPIC_API_KEY the chat still runs the real tool calls in the usual order and
shows the graph and trace, but skips the model's written answer (dev mode).
"""
import datetime
import json
import logging
import time

from flask import Blueprint, Flask, Response, jsonify, render_template, request, stream_with_context

from app import db, resolve, tools
from app.graph import COLORS, merge
from app.prompt import SYSTEM_PROMPT

# No url_prefix baked in here: the top-level app (main.py) registers this
# blueprint under "/manufacturing" in the merged deployment, while running this
# file directly (see the bottom of this module) registers it unprefixed, at
# "/", for standalone local dev -- url_for() in the template reflects
# whichever prefix was actually used at registration time, so neither mode
# needs its own template or route changes.
bp = Blueprint("manufacturing", __name__, template_folder="templates")
logger = logging.getLogger(__name__)

MAX_TOOL_ITERATIONS = 12
_chat_history = []
_anthropic_client = None

# Dev mode (no API key): the tools each question would trigger, so the UI, graph and trace can be exercised.
DEV_STEPS = [
    ("production history", [("get_change_proposal", {}), ("check_supplier_history", {"supplier_names": ["Halvorsen Valve Works", "Ridgeway Flow Controls"]})]),
    ("hold up", [
        ("get_change_proposal", {}),
        ("get_supplier_requirements", {"supplier_name": "Ridgeway Flow Controls"}),
        ("check_replacement_supplier", {"current_part_number": "4410-A", "substitute_part_number": "4410-B"})]),
    ("before", [("get_decision_history", {"failed_rule_ids": ["QA-04"], "flagged_supplier": "Tidewater Foundry"})]),
    ("approve", [
        ("check_schedule", {"current_part_number": "4410-A", "substitute_part_number": "4410-B"}),
        ("record_decision", {
            "recommendation": "Approve conditionally",
            "reasoning": "Dev mode placeholder recommendation (no model configured).",
            "conditions": "Independent material verification per NQP-IMV-01.",
            "applied_rule_ids": ["QA-01", "QA-02", "QA-03", "QA-04"], "failed_rule_ids": ["QA-04"]})]),
]


def dev_sequence(message):
    text = message.lower()
    for key, seq in DEV_STEPS:
        if key in text:
            return seq
    return DEV_STEPS[0][1]


def api_key_configured():
    key = db.env().get("ANTHROPIC_API_KEY", "").strip()
    return bool(key) and key.upper() != "CHANGEME"


def get_client():
    global _anthropic_client
    if _anthropic_client is None:
        import anthropic
        _anthropic_client = anthropic.Anthropic(api_key=db.env()["ANTHROPIC_API_KEY"], timeout=90.0)
    return _anthropic_client


def sse(payload):
    return f"data: {json.dumps(payload, default=str)}\n\n"


def now():
    return datetime.datetime.now().strftime("%H:%M:%S")


def step_events(name, tool_input, result):
    """SSE frames for one tool result. A tool that reveals its graph hop by hop (record_decision)
    streams each hop with a short pause; others send one step."""
    hops = result.pop("graphSteps", None)
    graph = result.pop("graph", None) or {"nodes": [], "edges": []}
    if hops:
        for i, hop in enumerate(hops):
            yield sse({"type": "step", "tool": name, "label": hop["label"], "timestamp": now(), "graph": hop["graph"]})
            time.sleep(0.4)
    else:
        yield sse({"type": "step", "tool": name, "label": tools.describe_tool_call(name, tool_input),
                   "timestamp": now(), "graph": graph, "error": result.get("error")})
    return graph


def reset_state():
    """Every page load starts clean: forget the chat and remove this run's recorded decision."""
    _chat_history.clear()
    with db.get_session() as s:
        resolve.clear_shadow(s)  # matches are made live in each run
        s.run(f"USE {db.composite()}.decisions MATCH (p:ChangeProposal {{ecpId: 'ECP-2291'}}) "
              "OPTIONAL MATCH (p)-[:HAS_DECISION]->(d) DETACH DELETE p, d").consume()


@bp.route("/")
def index():
    error = None
    try:
        reset_state()
    except Exception:
        logger.exception("could not reach the composite database")
        error = "Could not reach the composite database. Check that the Neo4j instance hosting nordtrellcomposite is running."
    bloom = db.env().get("BLOOM_URL", "").strip()
    bloom = bloom if bloom.startswith("http") else ""
    return render_template("manufacturing/index.html", error=error, llm=api_key_configured(), bloom=bloom)


@bp.route("/api/load-ecp", methods=["POST"])
def load_ecp():
    """The 'Upload ECP' button. The proposal was parsed ahead of time; this reveals it."""
    with db.get_session() as s:
        result = tools.get_change_proposal(s)
    if "error" in result:
        return jsonify({"error": result["error"]}), 404
    return jsonify({
        "graph": result["graph"],
        "label": "Loaded ECP-2291_Valve_Substitution.pdf",
        "timestamp": now(),
        "ecpId": result["proposal"]["ecpId"],
    })


@bp.route("/api/ontology")
def ontology():
    with db.get_session() as s:
        products = db.q(s, "ontology", "MATCH (p:DataProduct) RETURN p ORDER BY p.productId")
        entities = db.q(s, "ontology", "MATCH (e:SchemaEntity) RETURN e ORDER BY e.entityId")
        hub = db.q(s, "ontology", "MATCH (a:DataProduct)-[r]->(b:DataProduct) "
                   "RETURN a.productId AS src, b.productId AS dst, type(r) AS label, r.description AS description")
        member = db.q(s, "ontology", "MATCH (p:DataProduct)-[:HAS_ENTITY]->(e:SchemaEntity) "
                      "RETURN p.productId AS src, e.entityId AS dst")
        rel = db.q(s, "ontology", "MATCH (a:SchemaEntity)-[r:RELATES]->(b:SchemaEntity) "
                   "RETURN a.entityId AS src, b.entityId AS dst, r.label AS label")
    colors = {}
    nodes = []
    for r in products:
        p = db.props(r["p"])
        colors[p["productId"]] = COLORS.get(p["productId"], p["color"])
        nodes.append({"id": p["productId"], "kind": "hub", "label": p["name"], "shortCode": p.get("shortCode") or p["productId"],
                      "color": COLORS.get(p["productId"], p["color"]), "backend": p.get("backend"), "description": p.get("description")})
    for r in entities:
        e = db.props(r["e"])
        nodes.append({"id": e["entityId"], "kind": "entity", "label": e["name"],
                      "color": colors.get(e["productId"], "#999999"), "description": e.get("description"),
                      "productId": e["productId"]})
    edges = ([{"from": r["src"], "to": r["dst"], "label": r["label"], "kind": "hub", "description": r["description"]} for r in hub]
             + [{"from": r["src"], "to": r["dst"], "label": "", "kind": "membership"} for r in member]
             + [{"from": r["src"], "to": r["dst"], "label": r["label"], "kind": "entity"} for r in rel])
    return jsonify({"nodes": nodes, "edges": edges})


SOURCE_KEYS = {"Supplier": "name", "HeatLot": "heatLotId", "MaterialCertificate": "certificateNumber",
               "MaterialAlert": "alertId", "Procedure": "procedureId", "Requirement": "ruleId",
               "Part": "partNumber", "ReceivingRecord": "recordNumber"}


@bp.route("/api/source")
def source():
    """The document passages a documents-graph node was extracted from."""
    label, key = request.args.get("label", ""), request.args.get("key", "")
    prop = SOURCE_KEYS.get(label)
    if (not prop and label != "QualityRequirements") or not key:
        return jsonify({"error": "Unknown node."}), 400
    try:
        with db.get_session() as s:
            if label == "QualityRequirements":  # the hub opens the whole quality provisions document
                rows = db.q(s, "docs",
                            "MATCH (c:__Chunk__)-[:__CHUNK_TO_DOCUMENT__]->(d:__Document__) WHERE d.path ENDS WITH $k "
                            "RETURN d.path AS path, c.page AS page, c.index AS idx, c.text AS text",
                            k="NSB-QAP-14-001_Hull14_Quality_Assurance_Provisions.pdf")
            else:
                rows = db.q(s, "docs",
                            f"MATCH (n:{label} {{{prop}: $k}})-[:__NODE_TO_CHUNK__]->(c:__Chunk__)"
                            "-[:__CHUNK_TO_DOCUMENT__]->(d:__Document__) "
                            "RETURN d.path AS path, c.page AS page, c.index AS idx, c.text AS text", k=key)
    except Exception:
        logger.exception("source lookup failed")
        return jsonify({"error": "Could not read the source documents."}), 500
    seen, passages = set(), []
    for r in sorted(rows, key=lambda r: (r["path"] or "", r["idx"] or 0)):
        doc = (r["path"] or "").rsplit("/", 1)[-1]
        if doc.lower().endswith(".md") or (doc, r["idx"]) in seen:  # the extraction prompt is not a source document
            continue
        seen.add((doc, r["idx"]))
        passages.append({"document": doc, "page": r["page"], "text": r["text"] or ""})
    return jsonify({"label": label, "key": key, "passages": passages})


@bp.route("/api/chat", methods=["POST"])
def chat():
    body = request.get_json(silent=True) or {}
    message = (body.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message is required."}), 400
    if not api_key_configured():
        return Response(stream_with_context(dev_stream(message)), mimetype="text/event-stream")
    _chat_history.append({"role": "user", "content": message})
    return Response(stream_with_context(model_stream()), mimetype="text/event-stream")


def dev_stream(message):
    """No model: run the real tools in order so the UI, graph and trace can be exercised."""
    deltas = []
    try:
        with db.get_session() as s:
            for name, tool_input in dev_sequence(message):
                result = tools.run_tool(name, tool_input, s)
                deltas.append((yield from step_events(name, tool_input, result)))
                time.sleep(0.6)
        yield sse({"type": "done", "graph": merge(deltas), "reply": (
            "**Dev mode: no model configured.** The real lookups above ran against your data and the graph shows what "
            "they found, but there is no written recommendation. Add `ANTHROPIC_API_KEY` to `.env` and restart the "
            "server for the full answer.")})
    except Exception:
        logger.exception("dev stream failed")
        yield sse({"type": "error", "error": "A lookup failed. Check the server log."})


def model_stream():
    deltas = []
    steps = 0
    try:
        import anthropic
        client = get_client()
        model = db.env().get("ANTHROPIC_CHAT_MODEL", "claude-sonnet-5-5")
        with db.get_session() as s:
            for _ in range(MAX_TOOL_ITERATIONS):
                with client.messages.stream(model=model, max_tokens=8192, system=SYSTEM_PROMPT,
                                            tools=tools.TOOLS, messages=_chat_history) as stream:
                    for text in stream.text_stream:
                        yield sse({"type": "text_delta", "text": text})
                    response = stream.get_final_message()
                _chat_history.append({"role": "assistant", "content": response.content})
                if response.stop_reason != "tool_use":
                    final = "".join(b.text for b in response.content if b.type == "text").strip()
                    if not final:
                        final = "The assistant finished its analysis but returned no written summary. The trace above shows every step. Try asking again."
                    yield sse({"type": "done", "reply": final, "graph": merge(deltas)})
                    return
                results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue
                    result = tools.run_tool(block.name, block.input, s)
                    deltas.append((yield from step_events(block.name, block.input, result)))
                    steps += 1
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": json.dumps(result, default=str)})
                _chat_history.append({"role": "user", "content": results})
        yield sse({"type": "error", "error": "The assistant took too many steps to answer."})
    except Exception as exc:
        logger.exception("chat failed")
        name = type(exc).__name__
        yield sse({"type": "error", "error": f"The assistant is unavailable right now ({name})."})


# A real Flask app wrapping the blueprint unprefixed, so `python server.py` and
# this module's own tests (which call app.test_client()) both keep working
# standalone exactly as before -- the merged deployment (main.py) imports
# `bp` directly instead and never touches this object.
app = Flask(__name__)
app.register_blueprint(bp)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5055, debug=False, threaded=True)
