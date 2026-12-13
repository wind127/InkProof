# InkProof · 改稿笺

让手机接上你正在使用的 AI 工作区。Agent 发来值得讨论的片段，你可以在手机上逐条提问、给出修改要求，再核对它发回的改动和验证结果。

<p>
  <img src="docs/relay-feedback.png" width="300" alt="在手机上对照上下文补充要求，发出前暂存草稿">
  <img src="docs/relay-result.png" width="300" alt="手机收到原工作区发回的修改前后对照与验证说明">
</p>

## 在现有会话里用起来

在电脑上安装 Python 3.10 或以上版本，在仓库根目录运行 `python -m pip install .`。在已经了解项目的 Agent 会话里说一句话即可开始。

> 先运行 `inkproof guide`。请结合当前工作区评审，把需要我决定的每个问题发到 InkProof，在本会话等我从手机反馈。先回答疑问，按我的要求修改，验证后把差异和结果发回来给我验收。

Agent 需要能在项目目录执行命令。它可以用 `inkproof relay` 新建通道、用 `inkproof send` 提交消息，再用 `inkproof inbox --wait 300` 等待回复。已有工作区可使用不同的 `-w` 目录隔离各轮讨论。

电脑用 `inkproof serve` 打开本机页面。手机与电脑在同一可信网络时，用 `inkproof serve --lan --pair --qr` 启动服务。按[配对指南](docs/pairing.md)核验证书，用手机常用浏览器配对一次，之后收藏固定首页。电脑和服务需要保持在线。

**在外面用手机流量**，可以在电脑上安装可选的[远程组件](docs/remote.md)，用 `inkproof serve --remote --remote-page` 单独开启当前中转通道。首次在电脑上授权 Tailscale Funnel，手机用系统相机扫码后收藏 HTTPS 首页。手机无需安装应用、VPN 或证书。默认关闭远程访问。

**会话何时能收到消息？** 原 Agent 正在等待时，新反馈可以直接返回当前会话。会话停止期间，已发送的反馈留在电脑的 SQLite 收件箱里。恢复原会话后读取 `inkproof inbox` 就能继续。InkProof 不会自行唤醒已关闭的会话，也不会启动另一个模型代为处理。

## 用两条虚构意见试用

在仓库根目录运行以下命令。第一次建好通道后，重启只需运行第二行。

```sh
inkproof -w .inkproof-example relay "第四章 · 讨论" --items examples/relay.json
inkproof -w .inkproof-example serve
```

打开终端给出的完整链接，在一条意见下提问或留言。让原 Agent 在同一目录运行 `inkproof -w .inkproof-example inbox`，按[收发约定](docs/relay.md)发回答复。示例无需论文文件、API 密钥或模型服务。命令找不到时可用 `python -m inkproof` 替代 `inkproof`。

## 分工与记录

| 谁 | 负责什么 |
| --- | --- |
| 原 AI 工作区 | 使用已有对话、项目规则、Skills 和资料，理解问题，按授权改文件并验证结果 |
| InkProof | 保存消息，按问题组织上下文，展示差异和收件状态，将反馈原文传回 |
| 作者 | 提问、表达观点、限定范围、决定是否接受或退回 |

- **发出前**，草稿按条目暂存在当前浏览器标签页。清理浏览器数据或关闭标签页可能丢失草稿。
- **切换网络时**，保留原标签页。点过发送的消息会在恢复连接后先核对再补发。编辑待发消息或点「停止重试」会取消后续补发。若同一条意见有新进展，请核对后重新发送。
- **发出后**，消息写入电脑的 `inkproof.sqlite3`。「工作区已收」表示 Agent 已确认接收。实际处理进度以它后续发来的答复、计划和结果为准。
- **换设备或中断后**，重新打开同一通道可回看记录。用 `inkproof status` 读全部消息，`inkproof report 讨论.md` 另存记录。请妥善保管目录、证书和配对凭据，避免将私密内容提交到 Git。

中转模式只接触工作区选择发送的内容。既可以讨论 Word、LaTeX、Markdown 和 PDF 的片段，也可以讨论代码、设计或实验记录。页面中的差异、编译结果和验证说明由原工作区提供，InkProof 不会自行核验文件和实验。

## 已有版本

原有文档工作区、配对和记录继续可用。`inkproof init`、`inkproof demo`、`serve --codex` 以及导出修订副本的操作见[兼容文档模式](docs/document-mode.md)。中转模式请使用独立目录创建，保留原工作区即可。

[产品设计与收发协议](docs/relay.md) · [手机配对](docs/pairing.md) · [跨网络访问](docs/remote.md) · [文档模式评测](docs/evaluation.md)

## 开发与验证

```sh
python -m pip install -e ".[test,browser]"
python -m pytest -q
python scripts/evaluate.py --json reports/evaluation.json
python -m playwright install chromium
python scripts/browser_check.py
python scripts/relay_browser_check.py
```

测试和评测全部使用合成数据。浏览器检查也可使用已安装的 Edge，运行 `python scripts/browser_check.py --channel msedge`。贡献时请为行为变更附上可复现用例，使用匿名合成数据。

[MIT 许可证](LICENSE)
