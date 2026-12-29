import json

import pytest

flask = pytest.importorskip("flask")
import server  # noqa: E402


def test_empty_message_is_rejected():
    r = server.app.test_client().post("/api/chat", json={"message": "  "})
    assert r.status_code == 400


def test_step_events_stream_hops_one_by_one(monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    hops = [{"label": "one", "graph": {"nodes": [{"id": "a"}], "edges": []}},
            {"label": "two", "graph": {"nodes": [{"id": "b"}], "edges": []}}]
    result = {"graphSteps": hops, "graph": {"nodes": [{"id": "a"}, {"id": "b"}], "edges": []}, "recorded": True}
    gen = server.step_events("record_decision", {}, result)
    frames = []
    try:
        while True:
            frames.append(json.loads(next(gen)[6:]))
    except StopIteration as stop:
        merged = stop.value
    assert [f["label"] for f in frames] == ["one", "two"]
    assert len(merged["nodes"]) == 2
    assert "graphSteps" not in result and "graph" not in result  # nothing graph-shaped goes back to the model


def test_single_step_uses_the_tool_trace_label():
    gen = server.step_events("get_requirements", {}, {"graph": {"nodes": [], "edges": []}})
    frame = json.loads(next(gen)[6:])
    assert frame["label"] == "Checking contract and quality requirements..."
