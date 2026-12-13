# InkProof · 改稿笺

在手机上逐条读 AI 的论文评审，告诉它哪些地方可以试改，再决定哪些字真正进入论文。

**同意一条建议，只代表允许试改。** 例如你要求“只删掉‘显著’，保留两个数值”，改稿笺会把这句要求放在实际增删旁边。如果 AI 还给摘要加了“大幅”，那条计划外提议会被单独隔离。最终只把你点过「接受试改」的文字写进副本。

<p>
  <img src="docs/phone-review.png" width="310" alt="手机逐条评审。查看原文和上下文，选择同意、附条件、不同意或稍后看">
  <img src="docs/phone-diff.png" width="310" alt="手机验收。对照要求查看实际增删，计划外改动另列">
</p>

支持 Word / WPS 的 `.docx`、LaTeX 和 Markdown。界面、评审记录和文档处理都在你的电脑上。开启 **Codex 直连** 后，在手机上点确认即可发起评审或试改，完成后自动进入核对。也可继续使用手动 JSON 交换，接入其他助手。

## 评审由谁完成

学术判断和改文由你选用的评审者或模型给出。改稿笺负责核对引文位置、收集作者要求、逐条展示差异、隔离计划外改动并导出已接受的修订。内置 Codex 直连提供默认评审提示和分批规则。也可以让外部评审工具按[交换协议](docs/workflow.md)提交意见，无需开启 Codex。

## 在手机和电脑上回看

- **找意见**　打开「全部意见」，按标题、原文或批注搜索，也可筛选章节和状态。底栏的「待决定」「待核对」「已接受」可以直接切换。尚未试改时，点「编辑要求」修改已提交的文字。
- **查记录**　点顶部「记录」查看本轮操作，或在一条意见里点「本条记录」。点记录中的标题可回到原位置。已提交的决定和历次试改保存在该工作区的 `inkproof.sqlite3`。未提交的输入只在当前页面暂存。请同时保管原稿与工作区，保留原稿路径和内容。
- **看任务**　在电脑上打开同一工作区的网页，选择「记录 → Codex 任务」即可查看手机发起的任务进度。另一个浏览器需要单独配对。直连运行临时任务，电脑端可查看最近 20 次结束的任务摘要，不生成可续聊的 Codex 会话。也可在电脑终端运行 `inkproof tasks`。详见[任务与记录](docs/codex.md)。

<p>
  <img src="docs/phone-history.png" width="300" alt="手机上的变更记录，按版本查看试改、接受和退回理由">
  <img src="docs/desktop-tasks.png" width="560" alt="电脑端查看评审和试改任务摘要">
</p>

## 两分钟体验

需要 Python 3.10 或更高版本。在仓库根目录的虚拟环境中运行。

```sh
python -m pip install .
inkproof demo
```

打开终端输出的完整链接。示例只有四条意见，使用虚构论文和预设试改。试试先在第一条选「附条件试改」，输入“只删显著，保留数值”。处理余下几条后，点「模拟生成试改」，对照要求核对文字，再下载副本。

电脑和手机处于同一个可信网络时，可改用以下命令。首次使用先完成[证书核验和配对](docs/pairing.md)，再收藏固定首页。

```sh
inkproof demo --lan --pair --qr
```

演示保存在 `.inkproof-demo`，重启可以继续。要从头试用可另建一个工作区，例如 `inkproof -w .demo2 demo`。用 Ctrl+C 停止服务。若找不到命令，可将 `inkproof` 换成 `python -m inkproof`。

## 在手机上直接使用电脑的 Codex

电脑上需要安装并登录 [Codex CLI](https://developers.openai.com/codex/noninteractive/)。用 `codex login status` 确认登录，在**论文所在目录**启动。建议先拿一份章节副本试用，保持原文件路径和内容不变。已有工作区只需运行第二行。

```sh
inkproof init "第四章.docx"
inkproof serve --codex --lan --pair --qr
```

1. **发起评审。** 首次完成[证书核验](docs/pairing.md)后，用常用浏览器扫码，点「配对并打开」。再点「请 Codex 评审」和「确认评审」。电脑会把本轮原稿可提取的文本交给 Codex。若已导入评审意见，直接进入下一步。
2. **逐条给意见。** 可按章节和状态筛选。展开上下文，再决定同意、附条件、不同意或稍后看。可用手机输入法语音输入。不必复制原文、重述页码。每次提交保存到本机。
3. **集中试改。** 点「请 Codex 试改」，核对范围后点「确认试改」。提交范围是本轮全部待试改意见，包含筛选范围外的条目。电脑会把相关原文、上下文、同段决定和退回理由交给独立的 Codex 任务。你可以切到别的应用，回到页面时会继续查进度。完成后自动显示差异，退回后可以再次发起试改。
4. **核对并导出。** 切换「显示增删」「原文」「改后」，可接受、退回重改或保留原文。计划外提议不会进入副本。右上角可下载修订稿和带历史的评审记录。若想直接存到电脑，也可以在另一个终端运行下面的命令。

```sh
inkproof export "第四章-已核对.docx"
inkproof report "第四章-评审记录.md"
```

<p>
  <img src="docs/codex-confirm.png" width="310" alt="确认本次发给 Codex 的范围">
  <img src="docs/codex-result.png" width="310" alt="本机 Codex 生成试改后自动进入手机验收">
</p>

不开启 `--codex` 时，网页保留复制指令和手动刷新流程。预设演示永远不会调用真实模型。

[直连设置与试用](docs/codex.md) · [桌面界面](docs/desktop-review.png) · [手动交换协议](docs/workflow.md) · [支持范围](docs/formats.md) · [评测](docs/evaluation.md)

### 手机连接与隐私

- 手机上推荐 `--lan --pair --qr`。配对码 60 分钟内只能用一次。配对后用同一个浏览器打开固定首页，有效期 90 天。重启时保留同一工作区、地址和端口。用 `inkproof devices` 查看设备，用 `inkproof revoke 设备ID` 撤销。详见[手机配对指南](docs/pairing.md)。
- 本机运行 `inkproof serve` 默认仅监听回环地址。省略 `--pair` 和自备证书时仍使用原有 HTTP 临时访问码，传输未加密。不要把服务暴露到公网，不要分享配对码或访问码。获授权的浏览器可以查看评审、更改决定、下载副本，开启直连后还可使用本机 Codex 账号额度。
- 真实工作区默认是 `.inkproof`。它含论文位置、文本片段、决定和历史，请放在私有目录，避免上传到代码仓库。使用外部 AI 时，助手读取的数据会受其自身服务和隐私设置约束。
- 一轮锁定一份原稿。原稿发生变化时暂停操作。要审新版本，用 `inkproof -w .round2 init "第四章-已核对.docx"` 和 `inkproof -w .round2 serve`。新一轮与旧轮互不覆盖。

### 适用边界

按段落或源文件行内的连续文字试改。DOCX 保留原文件结构，在网页核对差异，不生成 Word 修订标记。复杂对象、公式和不同样式边界可能被拒绝。LaTeX 按源文件处理，不自动展开子文件或编译。请在写作软件中复核排版与学术结论。程序能约束位置和作者授权，无法判断一句新表述是否科学，或自动审计助手绕开协议改写的其他文件。

## 开发与验证

```sh
python -m pip install -e ".[test,browser]"
python -m pytest -q
python scripts/evaluate.py --json reports/evaluation.json
python -m playwright install chromium
python scripts/browser_check.py
```

测试和评测全部使用合成论文。浏览器检查也可使用已安装的 Edge，运行 `python scripts/browser_check.py --channel msedge`。贡献时请为行为变更附上可复现用例，使用匿名合成数据。

[MIT 许可证](LICENSE)
