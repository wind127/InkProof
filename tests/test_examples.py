"""Check that the examples shipped to readers really work."""

import json
from pathlib import Path

import pytest

from inkproof import engine
from inkproof.documents import parse_document
from inkproof.store import Workspace

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.mark.parametrize("suffix", ["md", "tex", "docx"])
def test_example(suffix):
    source = EXAMPLES / f"sample.{suffix}"
    name = "word" if suffix == "docx" else "text"
    raw = source.read_bytes()
    rows = json.loads((EXAMPLES / f"{name}-review.json").read_bytes())["reviews"]
    proposals = json.loads((EXAMPLES / f"{name}-draft.json").read_bytes())
    s = engine.create(source.name, raw, rows)
    s = engine.act(s, raw, {"version": 1, "id": "R1", "action": "decide", "decision": "agree"})
    s = engine.propose(s, raw, proposals)
    s = engine.act(s, raw, {"version": 3, "id": "R1", "action": "verify", "verdict": "accept"})
    new = parse_document(source.name, engine.export(s, raw))
    old = parse_document(source.name, raw)
    assert new[1]["text"] == old[1]["text"].replace("显著", "")
    assert new[0] == old[0] and new[2:] == old[2:]


def test_check_combined_syntax_before_accept(tmp_path):
    raw = b"AB"
    rows = [
        {"id": k, "block": "L1", "before": k, "title": k, "reason": "fix", "suggestion": "edit"}
        for k in "AB"
    ]
    s = engine.create("synthetic.md", raw, rows)
    for k in "AB":
        s = engine.act(
            s, raw, {"version": s["version"], "action": "decide", "id": k, "decision": "agree"}
        )
    s = engine.propose(
        s, raw, {"version": 3, "changes": [rows[0] | {"after": "-"}, rows[1] | {"after": " "}]}
    )
    desk = Workspace(tmp_path)
    desk.init(s, raw)
    verify = {"version": 4, "action": "verify", "id": "A", "verdict": "accept"}
    desk.update(engine.act, verify)
    with pytest.raises(ValueError, match="排版"):
        desk.update(engine.act, verify | {"version": 5, "id": "B"})
    state, data = desk.read()
    assert state["version"] == 5
    assert engine.export(state, data) == b"-B"
