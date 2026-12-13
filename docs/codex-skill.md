# 在原来的 Codex 会话里用手机审阅

启用 [InkProof Skill](../skills/inkproof/SKILL.md) 后，在已经了解项目的对话里说一句话。

> $inkproof 把刚才的五条意见逐条发到手机。我用流量访问，请在这里等我回复，有疑问先解答，只改我确认的部分，核验后发回让我验收。

还没开始评审时，可以直接说「$inkproof 评审第四章，把问题逐条发到手机，先别改文件」。不需要给 InkProof 上传工程或配置模型。理解项目、修改和核验由原会话负责。

## 一次性准备

在电脑上下载可信的 [InkProof 源码](https://github.com/wind127/InkProof)，保留这个目录。使用 Python 3.10 或更高版本。在 **InkProof 仓库根目录**准备独立环境，已有可用环境可以跳过。

| 系统 | 创建环境 | 安装 InkProof |
| --- | --- | --- |
| Windows | `python -m venv .venv` | `.\.venv\Scripts\python.exe -m pip install .` |
| macOS / Linux | `python3 -m venv .venv` | `.venv/bin/python -m pip install .` |

需要手机流量访问时，再按[远程访问指南](remote.md)在同一个环境编译可选组件。使用 Skill 时，跳过指南里的手动建通道和启动命令。仅用同一可信 Wi-Fi 时，按[局域网配对指南](pairing.md)核验证书。

### 先试一次，不安装 Skill

在已有 Codex 工作区粘贴这句话，把尖括号连同里面的文字换成实际路径。Codex 需要能读取这个目录并运行其中的 Python。

```text
请读取 <InkProof 仓库绝对路径>/skills/inkproof/SKILL.md，按其中的步骤用该仓库的 .venv 把刚才的意见逐条发到手机，我用流量访问，请在本会话等我回复，只改我确认的部分，核验后发回验收。
```

### 希望在任意项目直接用 $inkproof

如果决定安装到个人目录，可以在 **InkProof 仓库根目录**运行下列一组命令。它们会把用户级 Skill 目录链接到这份源码。先检查内容，已有同名 Skill 时保留原目录。更新仓库后链接指向的脚本也会更新。

**Windows PowerShell**

```powershell
$skills = Join-Path $HOME '.agents/skills'
$src = (Resolve-Path 'skills/inkproof').Path
$dst = Join-Path $skills 'inkproof'
if (Test-Path -LiteralPath $dst) { throw '已存在同名 Skill，请先核对' }
New-Item -ItemType Directory -Force -Path $skills | Out-Null
New-Item -ItemType Junction -Path $dst -Target $src
```

**macOS / Linux**

```sh
mkdir -p "$HOME/.agents/skills"
dst="$HOME/.agents/skills/inkproof"
if [ ! -e "$dst" ] && [ ! -L "$dst" ]; then
  ln -s "$PWD/skills/inkproof" "$dst"
else
  echo "Skill already exists. Check its location first."
fi
```

核对 Codex 的技能列表里有 `inkproof`。若未识别，可重启 Codex 并参考 [Codex Skills 官方说明](https://developers.openai.com/codex/skills/)。如果通过其他方式复制了 Skill，告诉 Codex 要用的 Python 绝对路径，或让启动 Codex 的环境提供 `INKPROOF_PYTHON` 指向该解释器。安装 Skill 本身不会安装 Python 依赖或开启访问。

## 从第一次扫码到下一轮

1. **在原会话发出请求。** 默认使用当前项目下的 `.inkproof-review`。已有同名通道会保留原来的讨论。需要并行处理其他任务时，可以说「另用 chapter-5 通道」。各通道的记录、入口和配对相互独立。
2. **首次配对。** 远程访问时，先在电脑上打开 Codex 给出的本机 `remote.html`，按提示授权该通道的 Tailscale 节点。就绪后用手机系统相机扫码，在常用浏览器点「配对并打开」。手机无需安装 App。远程码仅能用一次，10 分钟有效。请收藏配对后的 HTTPS 首页，地址中没有 `/pair/`。
3. **手机逐条回复。** 可以直接提问，或写「仅把 6% 改为 6 分，保留两个原始成绩」。等原会话发回前后对照和核验说明，再通过或退回。已送达的消息保存在电脑上。未发送的草稿请留在原标签页。
4. **中断后续接。** 保持电脑和所选服务在线。服务停止后让 Codex 重开同一项目、同一通道。原会话停止时，已送达的反馈仍可回读，Skill 无法自动唤醒 Codex。回到原会话说「$inkproof 继续收上次的手机反馈，先核对历史，别重复发」。

| 想做什么 | 对原会话说 |
| --- | --- |
| 用已配对的手机继续看 | $inkproof 复用上次的远程入口，把固定首页发我。 |
| 换了浏览器或配对码过期 | $inkproof 给这个通道重新生成一次远程配对码。 |
| 结束外网访问 | $inkproof 关闭本轮远程入口，保留记录。 |
| 手机丢失 | $inkproof 列出本通道已配对的设备，等我核对后撤销指定设备。 |

**隐私提醒**　远程入口有公开域名，浏览器需配对才能读写。关闭入口会保留设备授权。请勿公开二维码、授权页或通道目录，里面有明文讨论和设备凭据。局域网与远程入口各自配对。手动启动的普通局域网服务请继续使用原地址和终端，Skill 只管理自己启动的局域网服务。

## 给接入者的收发示例

[Skill 文件](../skills/inkproof/SKILL.md)包含绑定项目、检查入口和处理反馈的步骤。以下示例沿用其中的 PowerShell `$py` 和 `$session`，后者包含绝对路径、通道名和 `open` 返回的轮次号。仅在测试通道使用这条虚构消息。

```powershell
[Console]::OutputEncoding = $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$packet = @{
    requestId = 'sample-001'
    items = @(@{
        id = 'R1'
        title = '分数差还是百分比？'
        context = '平均分从 72 分升至 78 分，提升了 6%。'
        text = '相差 6 分。是否直接写提高了 6 分？'
    })
}
$packet | ConvertTo-Json -Depth 8 -Compress | & $py @session send -
& $py @session inbox --wait 300
```

等待超时可以再次收件。回复沿用原条目编号，`replyTo` 指向手机消息的 `seq`。同一批消息重试时保留原来的 `requestId` 和内容。收件确认覆盖整个通道，处理完本批所有消息后才确认。详见[收发协议和多轮示例](relay.md)。
