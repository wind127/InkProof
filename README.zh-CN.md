# InkProof 手机审阅台

<p align="center">
  <a href="README.md">English</a> ·
  <strong>简体中文</strong> ·
  <a href="#一键部署"><strong>一键部署</strong></a> ·
  <a href="#本机试玩">免账号试玩</a> ·
  <a href="#接入原会话">接入 Codex</a> ·
  <a href="docs/pairing.md">手机配对</a> ·
  <a href="docs/remote.md">远程访问</a>
</p>

**论文里写着「提高了 6%」，原始分数却是 72 和 78。** 在手机上审阅文档时，对照原文回复 Codex 的批注，让原会话改用分差，确认写的是「提高了 6 分」再通过。

<p align="center">
  <img src="docs/mobile-review.png" width="304" alt="在手机上对照原文回复，要求保留 72 分和 78 分">
  <img src="docs/mobile-diff.png" width="304" alt="同一条讨论中对照 6% 和 6 分，检查计算过程后通过或退回">
</p>

图中使用虚构数据。同一套流程也适用于文案校对和代码评审。

<a id="一键部署"></a>

## 快速开始

用 Git 和 Python 3.10+ 即可试跑示例，也可直接[配对手机](#正式部署)。

```text
请运行 https://github.com/wind127/InkProof 的本机试玩，不连接手机或 Codex，核验三条预填讨论和增加 6 分的更正，只报告结果，不分享私密链接。
```

### 本机试玩

示例只用 Python 标准库，无需手机、账号或模型。系统使用 `python3` 时请替换最后一行的 `python`。

```sh
git clone https://github.com/wind127/InkProof.git
cd InkProof
python -m examples.preview
```

也可[下载 ZIP](https://github.com/wind127/InkProof/archive/refs/heads/main.zip)，解压后在仓库根目录运行最后一行。用**电脑浏览器**打开终端中的完整链接，保留 `#` 后面的内容，勿转发。按 Ctrl+C 停止试玩并清除临时记录。

### 从「6%」到「6 分」

**三条讨论均已预填，试玩不会自动回信。** 第 1 条里，平均分从 72 升到 78。对照手机上的要求和修改结果，确认 `78 − 72 = 6`，点「通过」再点「确认通过」，看到「已通过」即完成验收。需要修改时可选「退回」。切到第 2、3 条，还可以提问。

**要在自己的手机上操作，请先[接入原会话](#接入原会话)并配对。** 电脑和服务需要保持在线。原会话暂停后，已送达的反馈会留在电脑收件箱里。

## 正式部署

在**要审阅的项目**里发给正在工作的 Codex。电脑需要 Python 3.10+，手机用浏览器即可。沿用当前会话的模型，无需单独的 API Key。正式配对需要在可信 Wi-Fi 下核对证书并扫码。

```text
按 https://github.com/wind127/InkProof 将手机与当前 Codex 会话配对，并验证双向收发。
```

1. 按[一次性准备](docs/codex-skill.md#一次性准备)把源码放在固定目录。在源码根目录的独立虚拟环境运行 `python -m pip install .`，确认该环境下 `inkproof guide` 可运行。保留已有同名 Skill 和通道。可直接读取源码中的 [Skill](skills/inkproof/SKILL.md)，无需改全局配置。
2. 按 Skill 的 `session.py` 步骤绑定**用户项目目录**，建立或复用 `.inkproof-review`。默认同一可信 Wi-Fi，先检查服务状态，缺少可用地址时再问。按[配对指南](docs/pairing.md)提供本机二维码和证书指纹，由本人核对并扫码。仅在明确要求跨网时配置[远程组件](docs/remote.md)和必要授权。不要上传配对码、私钥或讨论记录。
3. 在原会话发一条无敏感内容的确认消息。手机回复后，原会话用 `inbox` 收到并回传答复，手机能看到答复才算接通。未完成扫码或回信时注明还差哪一步。不要自行读取稿件或改文件。
4. 给出可收藏的固定首页、项目通道位置和恢复办法。电脑与服务需保持在线。重启后在同一项目让 Codex 复用原通道，按[接入指南](docs/codex-skill.md)继续收件。通道目录含明文与设备凭据，请勿提交到 Git。

<p align="center">
  <a href="#记录和隐私"><img src="https://img.shields.io/badge/privacy-local--first-007f72?style=flat-square" alt="本地优先"></a>
  <a href="#本机试玩"><img src="https://img.shields.io/badge/python-3.10%2B-3265bc?style=flat-square" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-536579?style=flat-square" alt="MIT 许可证"></a>
  <a href="https://github.com/wind127/InkProof/actions/workflows/checks.yml"><img src="https://github.com/wind127/InkProof/actions/workflows/checks.yml/badge.svg?branch=main" alt="检查工作流"></a>
</p>

### 切换界面和评审语言

点顶部的地球图标打开「语言设置」。**界面语言**默认按浏览器的偏好顺序匹配中文或英文，均未匹配时显示英文。也可手动选「简体中文」或「English」，当前浏览器会为这个站点记住选择。消息可以用任意语言，命令行提示仍为简体中文。

**评审输出语言**可以跟随界面，也可以单独选中文或英文。例如，用中文界面审英文稿，可以让评审意见也用英文。中转模式默认沿用原会话，选定语言后，偏好随每条新回复发给原会话，由它按偏好答复。[文档模式](docs/document-mode.md)下，新发起的 Codex 任务和复制的指令默认要求用简体中文写评语。切换语言不会翻译已有消息、示例内容或论文正文。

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

## 在手机上切换模型和推理强度（可选）

Windows 中文版 Codex 桌面用户可在中转通道的 `serve` 命令后加 `--desktop-controls`。先按[桌面控制指南](docs/desktop-controls.md)配置 cua-driver 并绑定原会话，再在手机上点「模型 → 读取设置」。此功能默认关闭，开启后该入口已授权的设备都能更改设置。电脑须保持原会话可见，权限弹窗只能在电脑端处理。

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
