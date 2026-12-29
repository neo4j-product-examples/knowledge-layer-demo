from app import resolve
from app.graph import Delta
from tests.unit.conftest import FakeSession


def cand(key, id_="1"):
    return {"id": id_, "key": key, "name": key}


def test_normalize_drops_punctuation_case_and_legal_suffixes():
    assert resolve.normalize("Ridgeway Flow Controls, Inc.") == "ridgeway flow controls"
    assert resolve.normalize(None) == ""


def test_exact_after_normalizing_is_confidence_one():
    c, kind, conf = resolve.best_match("tidewater foundry llc", [cand("Tidewater Foundry")], True)
    assert (kind, conf) == ("exact", 1.0)


def test_fuzzy_match_scores_below_one_and_above_threshold():
    _, kind, conf = resolve.best_match("Ridgeway Flow Control", [cand("Ridgeway Flow Controls")], True)
    assert kind == "fuzzy" and resolve.FUZZY_THRESHOLD <= conf < 1.0


def test_fuzzy_is_off_for_keys():
    assert resolve.best_match("4410-A", [cand("4410-B")], False) is None
    assert resolve.best_match("HL-TW-0412", [cand("HL-TW-0411")], False) is None


def test_unrelated_names_do_not_match():
    assert resolve.best_match("Halvorsen Valve Works", [cand("Ridgeway Flow Controls")], True) is None


def test_resolve_writes_shadow_only_on_a_match(monkeypatch):
    s = FakeSession([
        ("MATCH (n:Part {partNumber: $k})", [{"id": "4410-B", "name": "4410-B"}]),
        ("MATCH (n:Part) RETURN", [{"id": "P2", "key": "4410-B", "name": "4410-B"}]),
    ])
    m = resolve.resolve(s, "docs", "Part", "4410-B")
    assert m["dbxId"] == "P2" and m["matchType"] == "exact"
    writes = [c for c in s.calls if "MERGE" in c[0]]
    assert len(writes) == 1 and "testcomposite.shadow" in writes[0][0]
    assert writes[0][1]["did"] == "P2" and writes[0][1]["on"] == "partNumber"


def test_resolve_no_match_writes_nothing():
    s = FakeSession([
        ("MATCH (n:Part {partNumber: $k})", [{"id": "9999-Z", "name": "9999-Z"}]),
        ("MATCH (n:Part) RETURN", [{"id": "P1", "key": "4410-A", "name": "4410-A"}]),
    ])
    assert resolve.resolve(s, "docs", "Part", "9999-Z") is None
    assert not [c for c in s.calls if "MERGE" in c[0]]


def test_resolve_unknown_source_entity_returns_none():
    assert resolve.resolve(FakeSession(), "docs", "Part", "nope") is None


def test_link_match_adds_edge_with_confidence_in_label():
    d = Delta()
    resolve.link_match(d, {"sourceGraph": "docs", "sourceLabel": "Supplier", "sourceId": "x", "sourceName": "x",
                           "dbxLabel": "Supplier", "dbxId": "S1", "dbxName": "x", "confidence": 0.92})
    out = d.as_dict()
    assert len(out["nodes"]) == 2 and out["edges"][0]["label"] == "SIMILAR_TO 0.92"


def test_clear_shadow_targets_the_shadow_constituent():
    s = FakeSession()
    resolve.clear_shadow(s)
    assert "testcomposite.shadow" in s.calls[0][0] and "DETACH DELETE" in s.calls[0][0]
