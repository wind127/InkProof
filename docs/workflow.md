# 用示例走完一轮

这条路径使用和正式论文相同的 CLI、数据库、网页和导出功能。它把两次 AI 输出换成可检查的 JSON，便于开发者调试。所有示例均为虚构内容。

| 主稿 | 首轮评审 | 试改结果 |
| --- | --- | --- |
| [sample.md](../examples/sample.md) | [text-review.json](../examples/text-review.json) | [text-draft.json](../examples/text-draft.json) |
| [sample.tex](../examples/sample.tex) | [text-review.json](../examples/text-review.json) | [text-draft.json](../examples/text-draft.json) |
| [sample.docx](../examples/sample.docx) | [word-review.json](../examples/word-review.json) | [word-draft.json](../examples/word-draft.json) |

## 在两个终端试用

安装后，在仓库根目录运行。示例工作区与默认工作区分开。

```sh
inkproof -w .inkproof-example init examples/sample.docx --reviews examples/word-review.json
inkproof -w .inkproof-example serve
```

打开完整链接，在唯一一条意见上点一次「同意试改」。然后在另一个终端运行。

```sh
inkproof -w .inkproof-example context
inkproof -w .inkproof-example propose examples/word-draft.json
```

网页点刷新，切换原文和改后，确认只删除了“显著”，再点「接受试改」。可从网页下载，也可在第二个终端将副本和记录存入示例工作区。两份文件均未加密，真实论文的导出文件请存入私有目录，勿提交到 Git 或共享同步盘。

```sh
inkproof -w .inkproof-example export .inkproof-example/checked.docx
inkproof -w .inkproof-example report .inkproof-example/review-log.md
```

初始工作区为 v1，做出一次决定后为 v2。样例文件按这个节奏准备。如果撤销过或另作了决定，用 `context` 获取当前版本并重新核对任务。不要只改版本号重放旧的提议。CLI 不会覆盖已有的导出文件。

## 接入 Codex 或其他助手

以下是手动模式。要免复制、自动接收结果，请参阅[直连设置](codex.md)。

打开网页的「交给 Codex」即可复制本轮指令。也可以在命令行使用 `inkproof prompt`。生成的命令用 `-w` 指定目录，用 `--round` 校验本轮标识，以防在另一份论文中运行。AI 与程序的约定如下。

### 第一次读取和评审

1. 作者用 `inkproof init FILE` 关联原稿。
2. 助手用 `inkproof context --full` 读取 UTF-8 JSON。字段包括 `version`、`name`、`blocks` 和 `tasks`。每个块有 `id`、`location` 和 `text`。没有初始意见时，普通 `context` 也会给出全文。
3. 助手把意见作为 JSON 传给 `inkproof reviews -` 的标准输入，也可传入私有目录的文件路径。一个意见一个编号，原文必须连续。已有长评审也可以交给助手对照 `blocks` 提取，不要把多处不同的改动塞进同一条。全文层面的意见可以选取承载该论断的关键句，在理由中说明其他位置。找不到位置时先向作者说明，不要猜测。
4. 网页刷新。作者对每条作出决定。

```json
{
  "version": 1,
  "reviews": [
    {
      "id": "R1", "block": "P2", "before": "显著提升至",
      "severity": "major", "title": "显著性有证据吗？",
      "reason": "本段只给出了点估计。", "suggestion": "删去显著，保留数值。"
    }
  ]
}
```

编号可包含英文字母、数字、下划线和连字符，最多 40 字符，`X` 后接纯数字留给计划外提议。严重程度选 `critical`、`major` 或 `minor`。可选 `section` 标记章节。如果 `before` 在同一块内多次出现，必须提供从零开始的 `start` 字符位置。每轮最多 500 条，原文与改后文字各不超过 4000 个字符。优先选一小段可改的普通文字。

### 试改和验收

助手再运行 `inkproof context`。此时 `tasks` 只列出同意试改、附条件同意及退回重改的条目。除位置、原文和建议外，还包含以下信息。

- `note` 是作者附加要求。`left`、`right` 是有限的邻近上下文。
- `related` 记录同段的其他决定。避免通过一次改写引入作者拒绝过的内容。遇到相互矛盾的决定，先说明冲突并暂缓这项。
- `previous` 和 `feedback` 是上一次试改与退回理由。每次都相对原稿给出完整替换文字。

将结果交给 `inkproof propose -`，或使用 `inkproof propose 私有路径.json`。原样复制 `id`、`block`、`before`，建议同时返回 `start`。必须提供 `after`，空字符串表示删除。下面的 v2 对应另一个用 `init --reviews` 同时导入评审的例子，实际以刚读到的版本为准。

```json
{
  "version": 2,
  "changes": [
    {
      "id": "R1", "block": "P2", "before": "显著提升至",
      "after": "提升至", "comment": "删除没有检验依据的修饰词。"
    }
  ]
}
```

程序以原稿及作者选择决定候选是否进入待验收区。无法匹配、未获同意、重复提交、没有实质变化或不符合格式保护的提议会单列，不能导出。版本冲突、请求缺字段等错误会拒绝整批。作者在网页查看每处差异，只有「接受试改」能让文字进入导出结果。若重新决定，该条的原有试改和验收失效，操作历史仍保留在记录里。位置重叠的两项不能同时接受。

**信任边界。** 程序只处理通过上述协议提交的候选，不监控目录里任意文件。原稿哈希不一致时会停止导出。此时应恢复这一轮对应的原稿或为新版本另建工作区。不要让助手自行改写原稿、数据库或代表作者验收。
