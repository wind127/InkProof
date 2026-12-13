<p align="center">
  <img src="docs/inkproof.svg" width="100%" alt="InkProof 手机审阅台。手机逐条批注，原会话接着改。">
</p>

<p align="center">
  <a href="#本机试玩"><strong>免账号试玩</strong></a> · <a href="#接入原会话">接入 Codex</a> · <a href="docs/pairing.md">手机配对</a> · <a href="docs/remote.md">远程访问</a> · <a href="README.en.md">English</a>
</p>

**人已经在地铁上，电脑上的 Codex 刚发来 20 条评审意见。只想改第 7 条，怎么说得清？**

在手机浏览器里打开 **InkProof**，直接在那条意见下回复。原来的 Codex 会话读到你的要求后，可以沿用已有资料和项目规则继续修改。回到同一条讨论，核对改动和计算过程，再点「通过」或「退回」。

下图是虚构的成绩示例。平均分从 72 升到 78，你只要说「用分数差，保留 72 分和 78 分」，就能对照检查 **「6%」改成「6 分」** 的结果。

<p align="center">
  <img src="docs/mobile-review.png" width="304" alt="在手机上对照原文回复，要求保留 72 分和 78 分">
  <img src="docs/mobile-diff.png" width="304" alt="同一条讨论中对照 6% 和 6 分，检查计算过程后通过或退回">
</p>

**使用手机时，电脑和服务要保持在线。** 原会话暂停后，已送达的反馈会留在电脑的收件箱，等你恢复会话。也可以先用下面的本机示例体验全程。

## 本机试玩

有 Python 3.10 或更高版本就能试。无需安装依赖、登录 AI 账号或准备自己的文稿。

```sh
git clone https://github.com/wind127/InkProof.git
cd InkProof
python -m examples.preview
```

也可以[下载源码 ZIP](https://github.com/wind127/InkProof/archive/refs/heads/main.zip)，解压后在仓库根目录运行最后一行。系统使用 `python3` 时请替换命令中的 `python`。

在**电脑浏览器**打开终端打印的完整链接，保留 `#` 及其后面的内容。第 1 条可对照「6%」与「6 分」，试着通过或退回。切到第 2、3 条，试着提问或写下自己的要求。试玩使用预填记录，只在本机运行，不会自动回信。按 Ctrl+C 退出并清除临时记录。

## 离开电脑后，怎么接着改？

- **核对上下文。** 展开当前意见即可查看对应原文。InkProof 只收发工作区选出的内容。
- **下车前没写完，稍后接着写。** 草稿按条目暂存在当前标签页。切换网络后，页面先检查电脑是否已经收到，再补发点过发送的消息。同一条有新回复时，先请你核对。
- **一眼看清哪句话动了。** 工作区发回修改前后文本时，页面标出增删。你可以针对这一版退回重改，之前的要求和每一轮结果都留在原处。

同样的流程也适合核对[产品文案](docs/relay-feedback.png)、[查看文案改动](docs/relay-result.png)，或讨论代码和实验记录。Word、LaTeX、Markdown 或 PDF 的读取、修改和验证由原工作区负责。

## 接入原会话

**使用 Codex？** 按[一次性设置指南](docs/codex-skill.md)接入 [InkProof Skill](skills/inkproof/SKILL.md) 后，在已有项目的对话里说一句就行。

> $inkproof 评审第四章，逐条发到手机。我用流量访问，在本会话等我回复，只改我确认的部分，核验后发回让我验收。

初次使用远程入口需要在电脑上授权，再用手机浏览器配对。以后在同一通道打开收藏的首页即可。[指南](docs/codex-skill.md)也提供免安装 Skill 的用法。

<details>
<summary>手动接入 Codex 或其他 Agent</summary>

在电脑上进入 InkProof 源码目录，运行 `python -m pip install .`。接着在你的项目目录新建一条通道。请确保终端与 Agent 都能运行同一环境的 `inkproof`。

```sh
inkproof -w .inkproof-review relay "第四章审阅"
```

**选择一个入口，保持电脑和服务在线。** 新建通道只需一次，重启时沿用原目录，重新运行对应的服务命令。

| 在哪里审阅 | 在电脑上运行 |
| --- | --- |
| 本机浏览器 | `inkproof -w .inkproof-review serve --port 0`，打开终端给出的完整链接 |
| 同一可信 Wi-Fi | `inkproof -w .inkproof-review serve --lan --pair --qr`，先按[配对指南](docs/pairing.md)核验证书 |
| 4G、5G 或其他 Wi-Fi | 先在电脑上[安装可选的 Tailscale Funnel 组件](docs/remote.md)，再运行 `inkproof -w .inkproof-review serve --remote --remote-page` |

远程访问默认关闭。启用后，手机用系统相机扫码，在常用浏览器点「配对并打开」，收藏打开后的 HTTPS 首页。手机无需安装 App、VPN 或证书。配对码只能使用一次，浏览器授权最长 90 天，可在电脑端撤销。

**把下面这段话交给已经了解项目的 Codex 会话。** 其他能执行命令和读写 JSON 的 Agent 也可以使用[收发协议](docs/relay.md)。

```text
先运行 inkproof guide。使用当前项目里的 .inkproof-review 通道，
后续命令都在子命令前加 -w .inkproof-review。
请评审第四章，逐条发来原文、问题和建议，等我在手机上回复。
在本会话运行 inkproof -w .inkproof-review inbox --wait 300 收件。
收到疑问先答复，只按我明确同意的范围修改。
改完核验，用 result 发回修改前后原文和核验说明，等我验收。
```

</details>

**消息发出后，什么时候会改？** 原会话正在等消息时，可以直接接着处理。「工作区已收」代表收件确认，实际进度看后续答复和结果。若会话已停止，反馈会留在电脑的 SQLite 收件箱。恢复原会话后运行 `inkproof -w .inkproof-review inbox` 即可继续。InkProof 不会自行唤醒会话或另开模型任务。

## 记录和隐私

已送达的讨论保存在电脑上，可用 `inkproof -w .inkproof-review status` 回看。未发送的草稿可能随标签页关闭或浏览器数据清理而丢失。工作区和导出的记录包含明文，请勿公开或提交到 Git。

<details>
<summary>查看设备、撤销授权和导出本轮记录</summary>

在相同项目目录另开终端。撤销时将 `设备ID` 换成第一行列出的对应值。

```sh
inkproof -w .inkproof-review devices
inkproof -w .inkproof-review revoke 设备ID
inkproof -w .inkproof-review report .inkproof-review/讨论记录.md
```

远程入口使用公开域名，未配对的浏览器只能看到配对界面。请勿分享一次性链接、密钥或二维码。需要停用远程入口时，运行 `inkproof -w .inkproof-review stop-remote`。详见[远程访问和隐私边界](docs/remote.md)。

</details>

## 继续了解

- [接入协议与多轮示例](docs/relay.md) · [手机配对与设备管理](docs/pairing.md) · [跨网络访问](docs/remote.md)
- [兼容文档模式](docs/document-mode.md) · [支持格式与限制](docs/formats.md) · [文档模式评测](docs/evaluation.md)
- [参与开发和测试](CONTRIBUTING.md) · [反馈问题](https://github.com/wind127/InkProof/issues) · [MIT 许可证](LICENSE)

[![检查工作流](https://github.com/wind127/InkProof/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/wind127/InkProof/actions/workflows/checks.yml)
