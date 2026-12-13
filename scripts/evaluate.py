"""Deterministic, offline acceptance benchmark for InkProof. No real manuscripts."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inkproof.engine import act, add_reviews, context, create, export, propose, public, report

# The oracle uses line/paragraph ordinals known at construction. Never ask the
# application to parse its own export to establish that the export is correct.
ROWS = [
    "实验与分析",
    "基线采用模型 A，基线的设置见附录。",
    "模型 A 的准确率由 81.2% 显著提升至 85.6%。",
    "模型 B 的准确率由 79.1% 显著提升至 81.3%。",
    "扩大样本规模导致准确率提高。",
    "这一结论适用于所有场景。",
    "试验采用统一的随机种子。",
    "本文报告平均值与标准差。",
    "对照组与文献［3］相同。",
]
EDITS = {
    "R1": (3, "显著提升至", "提高至"),
    "R2": (5, "导致", "伴随着"),
    "R3": (6, "所有场景", "本研究的场景"),
    "R4": (7, "试验", "实验"),
    "R5": (8, "报告", "给出"),
    "R6": (3, "提升至", "提高到"),  # intersects R1
    "R7": (3, "模型 A", "改进模型 A"),  # same paragraph, disjoint
    "R8": (2, "基线", "对照组"),  # repeated in a single paragraph
}
NOTE = "只调整显著性措辞，保留原始数值。"
FEEDBACK = "不用推断统计显著性，请重新表述。"


def check(ok, why):
    # Do not let running the benchmark with python -O disable its checks.
    if not ok:
        raise AssertionError(why)


def must_refuse(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"{fn.__name__} 没有拒绝本次操作")


def fixture(fmt, changed=False):
    rows = ROWS.copy()
    if changed:
        rows[0] += "（另一个版本）"
    if fmt == "docx":
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "评测稿 · 页眉"
        for n, text in enumerate(rows):
            run = doc.add_paragraph().add_run(text)
            run.bold = n in (0, 2)
            run.italic = n == 1
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "表内 81.2%"
        buf = BytesIO()
        doc.save(buf)
        return buf.getvalue()
    if fmt == "md":
        rows[0] = "## " + rows[0]
        rows[-1] += " [参考](./results.md) 与 $x_i$"
    else:
        rows[0] = r"\section{" + rows[0] + "}"
        rows = [line.replace("%", r"\%") for line in rows]
        rows[-1] += r" $x_i$ \cite{study}"
    return ("\r\n".join(rows) + "\r\n").encode("utf-8-sig")


def compare_docx(source, result, expected):
    """Check the actual package, including styles, header, table and run markup."""
    main = "word/document.xml"
    with ZipFile(BytesIO(source)) as first, ZipFile(BytesIO(result)) as last:
        check(sorted(first.namelist()) == sorted(last.namelist()), "DOCX 部件集合变化")
        for name in first.namelist():
            if name != main:
                check(first.read(name) == last.read(name), f"DOCX 部件变化 {name}")
        a, b = (etree.fromstring(z.read(main)) for z in (first, last))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for n, line in enumerate(a.findall("w:body/w:p", ns)):
        # Each paragraph in this synthetic control has one styled run.
        line.find("w:r/w:t", ns).text = expected[n]
    for tree in (a, b):
        for node in tree.iterfind(".//w:t", ns):
            if node.text and node.text.strip() == node.text:
                node.attrib.pop("{http://www.w3.org/XML/1998/namespace}space", None)
    check(
        etree.tostring(a, method="c14n") == etree.tostring(b, method="c14n"),
        "DOCX 正文、格式或表格与预期不符",
    )
    check(
        [p.text for p in Document(BytesIO(result)).paragraphs] == expected,
        "重新打开 Word 文档后的段落内容不匹配",
    )


@dataclass
class Paper:
    fmt: str
    data: bytes
    changed: bytes

    @property
    def name(self):
        return f"合成样稿.{self.fmt}"

    def block(self, row):
        return ("P" if self.fmt == "docx" else "L") + str(row)

    def review(self, ident):
        row, before, _ = EDITS[ident]
        return {
            "id": ident,
            "block": self.block(row),
            "before": before,
            "title": f"审阅 {ident}",
            "reason": "表述需要核实",
            "suggestion": "用更准确的措辞描述观察结果",
            "severity": "major",
        }

    def change(self, ident, **overrides):
        row, before, after = EDITS[ident]
        item = {
            "id": ident,
            "block": self.block(row),
            "before": before,
            "after": after,
            "comment": "按本轮意见修改",
        }
        return {**item, **overrides}

    def new(self, *ids):
        return create(self.name, self.data, [self.review(i) for i in ids])

    def decide(self, state, ident="R1", decision="agree", note=""):
        return act(
            state,
            self.data,
            {
                "version": state["version"],
                "action": "decide",
                "id": ident,
                "decision": decision,
                "note": note,
            },
        )

    def offer(self, state, *ids):
        changes = [self.change(i) if isinstance(i, str) else i for i in ids]
        return propose(state, self.data, {"version": state["version"], "changes": changes})

    def verify(self, state, ident="R1", verdict="accept"):
        return act(
            state,
            self.data,
            {
                "version": state["version"],
                "action": "verify",
                "id": ident,
                "verdict": verdict,
                "feedback": FEEDBACK if verdict == "return" else "",
            },
        )

    def candidate(self, *ids):
        s = self.new(*ids)
        for i in ids:
            s = self.decide(s, i)
        return self.offer(s, *ids)

    def expect(self, state, *ids):
        result = export(state, self.data)
        is_word = self.fmt == "docx"
        expected = ROWS.copy() if is_word else self.data.decode("utf-8-sig").split("\r\n")
        for ident in ids:
            row, before, after = EDITS[ident]
            text = expected[row - 1]
            start = text.rindex(before)
            expected[row - 1] = text[:start] + after + text[start + len(before) :]
        if is_word:
            compare_docx(self.data, result, expected)
        else:
            check(
                result == "\r\n".join(expected).encode("utf-8-sig"),
                "导出与独立预期字节不同，检查改动范围、BOM、换行与标记",
            )


def ambiguity(p):
    r = p.review("R8")
    must_refuse(create, p.name, p.data, [r])
    must_refuse(create, p.name, p.data, [{**r, "start": 1}])
    r["start"] = ROWS[1].rindex("基线")
    s = create(p.name, p.data, [r])
    begin = r["start"]
    check(f"{p.block(2)} [{begin},{begin + len(r['before'])})" in report(s), "报告遗漏段内字符范围")
    p.expect(p.verify(p.offer(p.decide(s, "R8"), "R8"), "R8"), "R8")


def missing(p):
    r = p.review("R1")
    for alteration in ({"before": "不存在的原文"}, {"block": p.block(98)}):
        must_refuse(create, p.name, p.data, [{**r, **alteration}])
    must_refuse(create, p.name, p.data, [r, r])


def author(p):
    s = p.new("R1")
    must_refuse(p.decide, s, "R1", "custom", "   ")
    s = p.decide(s, "R1", "custom", NOTE)
    must_refuse(p.verify, s)
    s = p.offer(s, "R1")
    check(public(s)["items"][0]["note"] == NOTE, "附加要求没有传到验收阶段")
    must_refuse(export, s, p.data)


def quarantine(p):
    s = p.decide(p.new("R1", "R2", "R3", "R4"))
    s = p.decide(p.decide(s, "R2", "reject"), "R3", "later")
    s = p.offer(s, "R1", "R2", "R3", "R4", p.change("R5", id="unknown"))
    view = public(s)
    check(len(view["extras"]) == 4, "未完整隔离拒绝、稍后、待决定和无编号对应的改动")
    check([r["id"] for r in view["items"] if r["draft"]] == ["R1"], "越权试改")
    p.expect(p.verify(s), "R1")


def mismatch(p):
    for tampered in (p.change("R1", block=p.block(4)), p.change("R1", before="提升至")):
        s = public(p.offer(p.decide(p.new("R1")), tampered))
        check(
            len(s["extras"]) == 1 and not s["items"][0]["draft"],
            "仅凭评审编号接纳了位置或引文不匹配的改动",
        )


def diff(p):
    x = public(p.candidate("R1"))["items"][0]
    chunks = x["draft"]["diff"]
    check(all(op in {"equal", "delete", "insert"} for op, text in chunks), "未知的增删操作")
    for side, excluded in zip(EDITS["R1"][1:], ("insert", "delete"), strict=True):
        check(
            "".join(text for op, text in chunks if op != excluded) == side,
            "按增删记录无法重建原文或改文",
        )


def permissions(p):
    s = p.candidate("R1", "R2", "R3", "R4")
    s = p.verify(p.verify(s, "R2", "keep"), "R3", "return")
    must_refuse(export, s, p.data)
    p.expect(p.verify(s), "R1")


def handoff(p):
    s = p.new()
    packet = context(s, p.data, full=True)
    check(packet["blocks"][2]["id"] == p.block(3), "上下文中的段落编号不一致")
    reviews = [p.review(i) for i in ("R1", "R2", "R6", "R7")]
    s = add_reviews(s, p.data, {"version": packet["version"], "reviews": reviews})
    s = p.decide(s, "R1", "custom", NOTE)
    s = p.decide(p.decide(s, "R6", "reject"), "R7", "reject", "保留原模型名称")
    todo = context(s, p.data)
    check("blocks" not in todo, "试改时默认传入了全文")
    check([r["id"] for r in todo["tasks"]] == ["R1"], "任务中混入未授权意见")
    task = todo["tasks"][0]
    check(task["note"] == NOTE, "任务遗漏作者要求")
    refused = {r["id"]: r["note"] for r in task["related"] if r["decision"] == "reject"}
    check(refused == {"R6": "", "R7": "保留原模型名称"}, "试改任务遗漏同段已拒绝的意见")


def freeze(p):
    s = p.candidate("R1")
    for count in (1, 2):
        s = p.offer(s, p.change("R1", after="大幅提高至"))
        view = public(s)
        check(len(view["extras"]) == count, "已有试改被静默覆盖")
        check(view["items"][0]["draft"]["after"] == EDITS["R1"][2], "待确认或已接受的文字被替换")
        if count == 1:
            s = p.verify(s)
    p.expect(s, "R1")


def overlap(p):
    s = p.verify(p.candidate("R1", "R6"))
    must_refuse(p.verify, s, "R6")
    p.expect(s, "R1")


def fidelity(p):
    s = p.candidate("R7", "R1", "R5")
    for ident in ("R7", "R5", "R1"):
        s = p.verify(s, ident)
    p.expect(s, "R7", "R5", "R1")


def revision(p):
    s = p.verify(p.candidate("R1"), "R1", "return")
    check(FEEDBACK in report(s), "退回原因缺失")
    task = context(s, p.data)["tasks"][0]
    check(task["previous"] == EDITS["R1"][2] and task["feedback"] == FEEDBACK, "重改任务遗漏前文")
    s = p.offer(s, p.change("R1", after="提升至"))
    r = public(s)["items"][0]
    check(r["verdict"] == "pending" and r["draft"]["after"] == "提升至", "重改之后未重新进入验收")
    must_refuse(export, s, p.data)
    check(FEEDBACK in report(s), "新试改覆盖了退回原因")


def audit(p):
    s = p.decide(p.new("R1"), "R1", "custom", NOTE)
    s = p.verify(p.offer(s, "R1"))
    for token in ("R1", NOTE, *EDITS["R1"][1:]):
        check(token in report(s), f"报告缺失 {token}")


def stale(p):
    s = p.decide(p.new("R1", "R2"))
    old = s["version"]
    s = p.decide(s, "R2", "later")
    check(s["version"] > old, "操作未推进版本")
    must_refuse(
        act, s, p.data, {"version": old, "action": "decide", "id": "R2", "decision": "agree", "note": ""}
    )
    must_refuse(propose, s, p.data, {"version": old, "changes": [p.change("R1")]})
    p.expect(p.verify(p.offer(s, "R1")), "R1")


def source(p):
    s = p.decide(p.new("R1", "R2"))
    must_refuse(
        act,
        s,
        p.changed,
        {"version": s["version"], "action": "decide", "id": "R2", "decision": "agree", "note": ""},
    )
    must_refuse(propose, s, p.changed, {"version": s["version"], "changes": [p.change("R1")]})
    must_refuse(export, p.verify(p.offer(s, "R1")), p.changed)


def revoke(p):
    s = p.verify(p.candidate("R1"))
    p.expect(s, "R1")
    must_refuse(export, p.decide(s, "R1", "reject"), p.data)


CASES = {
    "重复词定位": ambiguity,
    "错误锚点与重复编号": missing,
    "附条件试改": author,
    "越权隔离": quarantine,
    "位置与引文一致": mismatch,
    "差异可逆": diff,
    "仅导出接受项": permissions,
    "试改任务传递": handoff,
    "禁止覆盖现稿": freeze,
    "重叠互斥": overlap,
    "多处修改保真": fidelity,
    "退回再审": revision,
    "意见可追溯": audit,
    "拒绝旧版本": stale,
    "原稿失效": source,
    "决定撤回": revoke,
}


def run():
    results = []
    for fmt in ("md", "tex", "docx"):
        paper = Paper(fmt, fixture(fmt), fixture(fmt, changed=True))
        for name, fn in CASES.items():
            row = {"format": fmt, "case": name, "passed": True}
            try:
                fn(paper)
            except (
                AssertionError,
                ValueError,
                TypeError,
                LookupError,
                RuntimeError,
                OSError,
                BadZipFile,
            ) as exc:
                row.update(passed=False, error=f"{type(exc).__name__}: {exc}")
            results.append(row)
    return {
        "suite": "inkproof-synthetic-v1",
        "total": len(results),
        "passed": sum(r["passed"] for r in results),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, metavar="PATH", help="write a JSON report")
    args = parser.parse_args()
    data = run()
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", "utf-8")
    for row in data["results"]:
        if not row["passed"]:
            print(f"FAIL {row['format']} / {row['case']} / {row['error']}")
    for fmt in ("md", "tex", "docx"):
        rows = [r for r in data["results"] if r["format"] == fmt]
        print(f"{fmt:5} {sum(r['passed'] for r in rows)}/{len(rows)}")
    print(f"Total {data['passed']}/{data['total']}")
    return int(data["passed"] != data["total"])


if __name__ == "__main__":
    raise SystemExit(main())
