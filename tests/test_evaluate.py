"""Negative controls for the acceptance benchmark itself."""

import json
import sys
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document


@pytest.fixture()
def suite(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import evaluate

    return evaluate


def test_style_only_change_is_not_invisible(suite):
    data = suite.fixture("docx")
    doc = Document(BytesIO(data))
    doc.paragraphs[1].runs[0].bold = True
    changed = BytesIO()
    doc.save(changed)
    with pytest.raises(AssertionError, match="格式"):
        suite.compare_docx(data, changed.getvalue(), suite.ROWS)


@pytest.mark.parametrize("fmt", ["md", "tex"])
def test_right_quote_in_wrong_paragraph_fails(suite, fmt, monkeypatch):
    data = suite.fixture(fmt)
    paper = suite.Paper(fmt, data, b"")
    _, old, new = suite.EDITS["R1"]
    first, last = data.rsplit(old.encode(), 1)
    monkeypatch.setattr(suite, "export", lambda *_: first + new.encode() + last)
    with pytest.raises(AssertionError, match="导出"):
        paper.expect({}, "R1")


def test_one_regression_fails_cli_but_keeps_full_report(suite, tmp_path, monkeypatch):
    def regression(paper):
        suite.check(paper.fmt != "tex", "模拟单项失败")

    target = tmp_path / "reports" / "benchmark.json"
    monkeypatch.setattr(suite, "CASES", {"故障注入": regression})
    monkeypatch.setattr(sys, "argv", ["evaluate.py", "--json", str(target)])
    assert suite.main() == 1
    data = json.loads(target.read_text("utf-8"))
    assert (data["passed"], data["total"]) == (2, 3)
    failures = [row for row in data["results"] if not row["passed"]]
    assert len(failures) == 1 and "模拟单项失败" in failures[0]["error"]
