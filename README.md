# InkProof · 改稿笺

在手机上逐条读 AI 的论文评审，告诉它哪些地方可以试改，再决定哪些字真正进入论文。

**同意一条建议，只代表允许试改。** 例如你要求“只删掉‘显著’，保留两个数值”，改稿笺会把这句要求放在实际增删旁边。如果 AI 还给摘要加了“大幅”，那条计划外提议会被单独隔离。最终只把你点过「接受试改」的文字写进副本。

<p>
  <img src="docs/phone-review.png" width="310" alt="手机逐条评审。查看原文和上下文，选择同意、附条件、不同意或稍后看">
  <img src="docs/phone-diff.png" width="310" alt="手机验收。对照要求查看实际增删，计划外改动另列">
</p>

支持 Word / WPS 的 `.docx`、LaTeX 和 Markdown。界面、评审记录和文件操作都在你的电脑上。你可以沿用 Codex 或任何能读写 JSON 的助手。InkProof 本身不调用模型，无需填写 API 密钥。

## 两分钟体验

需要 Python 3.10 或更高版本。在仓库根目录的虚拟环境中运行。

```sh
python -m pip install .
inkproof demo
```

打开终端输出的完整链接。示例只有四条意见，使用虚构论文和预设试改。试试先在第一条选「附条件试改」，输入“只删显著，保留数值”。处理余下几条后，点「模拟生成试改」，对照要求核对文字，再下载副本。

电脑和手机处于同一个可信网络时，可改用以下命令，扫码打开。

```sh
inkproof demo --lan --qr
```

演示保存在 `.inkproof-demo`，重启可以继续。要从头试用可另建一个工作区，例如 `inkproof -w .demo2 demo`。用 Ctrl+C 停止服务。若找不到命令，可将 `inkproof` 换成 `python -m inkproof`。

## 用自己的论文

在**论文所在目录**启动。建议先拿一份章节副本试用，保持原文件路径和内容不变。

```sh
inkproof init "第四章.docx"
inkproof serve --lan --qr
```

1. **让 Codex 评审。** 手机点右上角的 Codex 按钮，复制指令给电脑上同一目录的 Codex。它通过 CLI 读取原稿并导入评审。完成后刷新网页。
2. **逐条给意见。** 可按章节和状态筛选。展开上下文，再决定同意、附条件、不同意或稍后看。可用手机输入法语音输入。不必复制原文、重述页码。每次提交保存到本机。
3. **集中试改。** 再复制一次 Codex 指令。它只会拿到待试改条目、有关上下文和同段其他决定。改动必须带回原文和位置。附加说明由 AI 撰写，增删由程序直接比较文本得到。
4. **核对并导出。** 切换「显示增删」「原文」「改后」，可接受、退回重改或保留原文。计划外提议不会进入副本。右上角可下载修订稿和带历史的评审记录。若想直接存到电脑，也可以在另一个终端运行下面的命令。

```sh
inkproof export "第四章-已核对.docx"
inkproof report "第四章-评审记录.md"
```

[查看桌面界面](docs/desktop-review.png) · [示例文件与交换协议](docs/workflow.md) · [支持范围](docs/formats.md) · [评测与已修复的问题](docs/evaluation.md)

### 手机连接与隐私

- 只在电脑使用时运行 `inkproof serve`，默认监听本机。手机在同一可信 Wi-Fi 时用 `--lan --qr`。多网卡选错地址时可用 `--host 电脑的局域网IP --qr` 指定网卡。远程控制 Codex 不会自动打通手机浏览器与电脑的网络。异地使用建议通过已有的私有 VPN 绑定电脑在该网络内的地址。
- 局域网模式采用明文 HTTP。不要直接暴露到公网，不要分享完整链接或二维码。持有者能看评审、改变决定并下载完整修订稿。重启服务会更换访问码。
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
