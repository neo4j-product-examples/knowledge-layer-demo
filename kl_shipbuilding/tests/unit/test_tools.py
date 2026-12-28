import pytest

from app import tools
from app.graph import merge, node
from tests.unit.conftest import FakeSession

AUTH = [{"roleName": "Engineering Manager", "maxChangeCost": 15000}, {"roleName": "Chief Engineer", "maxChangeCost": 50000},
        {"roleName": "Program Manager", "maxChangeCost": 5000}]


def test_schedule_with_verification_meets_milestone():
    s = tools.schedule_scenarios(19, 41, 9, 5)
    assert s["originalSupplier"]["marginToMilestoneDays"] == -22
    assert s["substituteAsFiled"]["marginToMilestoneDays"] == 10
    assert s["substituteWithIndependentVerification"] == {"arrivalInDays": 14, "marginToMilestoneDays": 5}


def test_schedule_without_verification_service():
    s = tools.schedule_scenarios(19, 41, 9, None)
    assert s["substituteWithIndependentVerification"] == {"arrivalInDays": None, "marginToMilestoneDays": None}


def test_cost_change_and_smallest_role():
    unit, total, role = tools.cost_change(38400, 36100, 1, AUTH)
    assert (unit, total, role) == (2300.0, 2300.0, "Program Manager")


def test_cost_change_role_scales_with_amount():
    assert tools.cost_change(38400, 36100, 6, AUTH)[2] == "Engineering Manager"   # $13,800
    assert tools.cost_change(38400, 36100, 10, AUTH)[2] == "Chief Engineer"       # $23,000
    assert tools.cost_change(38400, 36100, 100, AUTH)[2] is None                  # $230,000


@pytest.mark.parametrize("q", [
    "MATCH (n) DETACH DELETE n", "MATCH (n) SET n.x = 1 RETURN n", "CREATE (n) RETURN n",
    "MATCH (n) RETURN n; MATCH (m) DELETE m", "MATCH (n) CALL apoc.x() RETURN n", "MATCH (n) MERGE (m) RETURN n",
    "RETURN 1", "USE other MATCH (n) RETURN n",
])
def test_unsafe_queries_are_rejected(q):
    assert tools.check_read_only(q)


def test_read_query_is_allowed_and_graph_is_checked():
    assert tools.check_read_only("MATCH (n:Part) RETURN n.partNumber") is None
    assert "must be one of" in tools.ontology_guided_query(FakeSession(), "shadow", "MATCH (n) RETURN n")["error"]
    s = FakeSession()
    assert "error" in tools.ontology_guided_query(s, "docs", "MATCH (n) DETACH DELETE n")
    assert s.calls == []  # a rejected query never reaches the database


def test_query_is_prefixed_and_row_capped():
    s = FakeSession([("MATCH (n:Part)", [{"pn": "1"}] * 50)])
    r = tools.ontology_guided_query(s, "databricks", "MATCH (n:Part) RETURN n.partNumber AS pn LIMIT 9999")
    assert "USE testcomposite.databricks" in s.calls[0][0] and s.calls[0][0].endswith("LIMIT 50")
    assert r["capped"] and r["rowCount"] == 50


def test_precedent_table_includes_impact_only_when_present():
    p = {"ecpId": "ECP-1", "hullName": "Hull 12", "title": "Pump"}
    d = {"outcome": "Approved", "conditions": None}
    t = tools._precedent_table([(p, d, {"result": "Failed", "impactDays": 11, "impactCostUsd": 27800}, ["QA-07"]),
                                (p, d, {"result": "Closed, no issues", "impactDays": 0, "impactCostUsd": 0}, ["QA-07"])])
    assert "11 days lost, $27,800 rework" in t and t.count("days lost") == 1
    assert tools._precedent_table([]) == ""


def test_no_precedent_when_nothing_failed():
    assert tools.get_decision_history(FakeSession(), [])["precedent"] == []


def test_unknown_tool_and_tool_errors_are_reported_not_raised():
    assert "Unknown tool" in tools.run_tool("nope", {}, FakeSession())["error"]

    class Boom:
        def run(self, *a, **k):
            raise RuntimeError("down")
    assert "RuntimeError" in tools.run_tool("get_change_proposal", {}, Boom())["error"]


def test_every_tool_schema_has_a_runner_and_trace_line():
    for t in tools.TOOLS:
        assert t["input_schema"]["type"] == "object"
        assert tools.describe_tool_call(t["name"], {}) != t["name"]


def test_merge_keeps_failed_rule_red():
    ok = {"nodes": [node("docs", "Requirement", "QA-07", "QA-07")], "edges": []}
    bad = {"nodes": [node("docs", "Requirement", "QA-07", "QA-07", status="failed")], "edges": []}
    for order in ([ok, bad], [bad, ok]):
        out = merge(order)
        assert len(out["nodes"]) == 1
    assert merge([ok, bad])["nodes"][0]["status"] == "failed"
