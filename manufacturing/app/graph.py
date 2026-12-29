"""Graph deltas: the nodes and edges each tool call reveals in the graph pane.

A delta is {"nodes": [...], "edges": [...]}. Node ids are stable ("<graph>:<Label>:<key>") so the
same entity touched by two tools is one circle. The UI merges deltas as they arrive.
"""

COLORS = {
    "partdoc": "#D98847",    # orange: the parsed change proposal
    "databricks": "#2B5876", # dark blue: production virtual graph
    "docs": "#4FA9B8",       # teal: contract / quality requirements and documents
    "decisions": "#7A5C99",  # purple: decision history
    "shadow": "#8A8F98",     # gray: cross-graph matches
}
FAILED_COLOR = "#D6483F"
REQUIREMENT_COLOR = "#6FA05F"  # green: the quality requirements (still a documents node, so it opens its source text)
_REQUIREMENT_LABELS = {"Requirement", "QualityRequirements"}


def node(graph, label, key, name, properties=None, status=None):
    return {
        "id": f"{graph}:{label}:{key}",
        "graph": graph,
        "label": label,
        "name": name,
        "color": FAILED_COLOR if status == "failed" else (REQUIREMENT_COLOR if label in _REQUIREMENT_LABELS else COLORS[graph]),
        "status": status,
        "properties": properties or {},
    }


def edge(src, dst, label):
    return {"id": f"{src['id']}-[{label}]->{dst['id']}", "from": src["id"], "to": dst["id"], "label": label}


class Delta:
    def __init__(self):
        self.nodes = {}
        self.edges = {}

    def add(self, n):
        self.nodes.setdefault(n["id"], n)
        return n

    def link(self, a, b, label):
        self.add(a)
        self.add(b)
        e = edge(a, b, label)
        self.edges.setdefault(e["id"], e)

    def as_dict(self):
        return {"nodes": list(self.nodes.values()), "edges": list(self.edges.values())}


def merge(deltas):
    out = Delta()
    for d in deltas:
        for n in d.get("nodes", []):
            existing = out.nodes.get(n["id"])
            # a later "failed" status wins so a failed rule stays red
            if existing is None or n.get("status") == "failed":
                out.nodes[n["id"]] = n
        for e in d.get("edges", []):
            out.edges.setdefault(e["id"], e)
    return out.as_dict()
