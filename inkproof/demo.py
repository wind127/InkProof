"""Fictional data and deterministic proposed text for the on-device demo."""

from .engine import _waiting, create

EXAMPLES = [
    (
        "4.2 实验结果",
        "在测试集上，模型准确率由 81.2% 显著提升至 85.6%。",
        "“显著提升”有统计依据吗？",
        "表 4-2 只列出了两组准确率，没有给出显著性检验结果。",
        "去掉“显著”，保留具体数值。",
        "在测试集上，模型准确率由 81.2% 提升至 85.6%。",
        "major",
    ),
    (
        "4.3 结果讨论",
        "训练样本的增加导致了识别准确率的提高。",
        "这句话能说明因果关系吗？",
        "本组实验同时改变了样本量和学习率，无法单独判断样本量的作用。",
        "只描述观察到的现象。",
        "训练样本的增加伴随着识别准确率的提高。",
        "critical",
    ),
    (
        "5.1 研究结论",
        "本方法在各类实际场景中均优于基线模型。",
        "结论能推广到其他场景吗？",
        "实验只覆盖了两个公开数据集，尚未开展现场测试。",
        "把结论限定在已验证的范围内。",
        "本方法在本文测试的两个数据集中均优于基线模型。",
        "major",
    ),
    (
        "4.1 实验设置",
        "实验采用默认配置的基线模型。",
        "基线模型使用了哪种配置？",
        "“默认配置”取决于模型和软件版本，读者很难据此复现实验。",
        "指向本文已列出对应配置的表格。",
        "实验采用的基线模型配置见表 4-1。",
        "minor",
    ),
]

TEXT = """# 图像分类模型实验研究

## 摘要
实验结果表明，该方法提高了识别准确率。

## 4.1 实验设置
实验采用默认配置的基线模型。
表 4-1 给出了学习率、批大小和训练轮次。

## 4.2 实验结果
两种模型使用相同的训练集和测试集。
在测试集上，模型准确率由 81.2% 显著提升至 85.6%。
各类别的结果见表 4-2。

## 4.3 结果讨论
本组实验同时调整了样本量和学习率。
训练样本的增加导致了识别准确率的提高。
相关结果见图 4-3。

## 5.1 研究结论
本文使用两个公开数据集进行了验证。
本方法在各类实际场景中均优于基线模型。
后续将开展现场测试。
"""


def demo():
    rows = []
    for i, (_, before, title, reason, suggestion, _, severity) in enumerate(EXAMPLES, 1):
        rows.append(
            dict(
                id=f"R{i}",
                block=f"L{TEXT.splitlines().index(before) + 1}",
                before=before,
                title=title,
                reason=reason,
                suggestion=suggestion,
                severity=severity,
            )
        )
    data = TEXT.encode()
    state = create("图像分类模型实验研究.md", data, rows, demo=True)
    return state, data


def sample_changes(state):
    changes = []
    for i, row in enumerate(state["items"]):
        if _waiting(row) and i < len(EXAMPLES):
            changes.append(
                dict(
                    id=row["id"],
                    block=row["block"],
                    before=row["before"],
                    after=EXAMPLES[i][5],
                    comment="固定示例，请对照自己的要求核验。",
                )
            )
    if not changes:
        raise ValueError("请先同意至少一条试改，或退回已有试改")
    if not state["extras"]:
        changes.append(
            dict(
                id="摘要",
                block="L4",
                before=TEXT.splitlines()[3],
                after="实验结果表明，该方法大幅提高了识别准确率。",
            )
        )
    return {"version": state["version"], "changes": changes}
