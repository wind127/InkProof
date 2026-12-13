# 用手机流量访问 InkProof

在电脑上为一个中转通道开启 [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel)。手机用系统相机和浏览器即可，无需安装 App、VPN 或证书。电脑要保持开机、联网，关闭休眠时请自行考虑耗电。默认不开启远程服务。

## 安装一次

在可信的 InkProof 仓库根目录中操作。电脑需要 Python 3.10+、[Go](https://go.dev/dl/)（版本见 [go.mod](../funnel/go.mod)）和一个有权启用 Funnel 的 Tailscale 账号。Go 仅用于编译远程组件。首次构建会下载依赖，请预留几 GB 缓存空间。仅用局域网可跳过本页。

Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
$env:CGO_ENABLED = "0"
go -C funnel build -mod=readonly -tags=ts_omit_logtail -trimpath -ldflags="-s -w" -o ../.venv/Scripts/inkproof-funnel.exe .
.\.venv\Scripts\Activate.ps1
```

macOS 或 Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
CGO_ENABLED=0 go -C funnel build -mod=readonly -tags=ts_omit_logtail -trimpath -ldflags="-s -w" -o ../.venv/bin/inkproof-funnel .
. .venv/bin/activate
```

**每次新开终端**，回到仓库根目录，重复对应代码块的最后一行来激活 `.venv`。InkProof 只在当前 Python 环境的脚本目录查找远程组件。若无法激活，请将下文的 `inkproof` 换成 `.\.venv\Scripts\inkproof.exe`（Windows）或 `.venv/bin/inkproof`（macOS、Linux）。

## 首次连接

下面用两条虚构意见试用。已有中转通道时，跳过第一行，把下文的 `-w .inkproof-remote-example` 换成 `-w "原通道的绝对路径"`。远程访问仅支持中转模式，不能与 `--codex` 同用。

```sh
inkproof -w .inkproof-remote-example relay "远程体验 · 虚构数据" --items examples/relay.json
inkproof -w .inkproof-remote-example serve --remote --remote-page
```

1. 在电脑浏览器中打开终端显示的本机文件 `remote.html`。Windows 可按 Ctrl+O，粘贴文件的完整路径。不要把此文件上传或发送给他人。
2. 点「前往 Tailscale 授权」。确认节点名和终端中的 `inkproof-…` 一致后连接。仅登录管理控制台不会自动添加节点。需要设备审批时由网络管理员批准。回到本机连接页，如提示启用 HTTPS 和 Funnel，请读清授权范围再确认。首次授权和审批等待上限为 30 分钟。
3. 回到本机连接页。证书就绪后，用手机系统相机扫描二维码，切换到常用浏览器，点「配对并打开」。请勿忽略证书警告。**每个码只能使用一次，10 分钟有效**。持有码的人可以抢先完成配对。
4. 收藏手机当前的 HTTPS 首页，形如 `https://inkproof-xxxxxxxxxx.example-tail.ts.net/`，不含 `/pair/`。浏览器授权最长 90 天。清理网站数据、切换浏览器或使用无痕模式后可能需要再配对。局域网入口和远程入口分别配对。
5. 让原工作区运行 `inkproof -w .inkproof-remote-example inbox --wait 300` 收取手机反馈，再按[收发约定](relay.md)回应。通道不读取其他文件，也不启动模型。原会话暂停时，已经送达的消息仍保存在电脑上。

不想写入本机授权页面时，把启动命令里的 `--remote-page` 换成 `--qr`。授权链接和一次性配对码会打印到终端，请关闭终端录屏和共享日志。

## 日常使用

| 需要做什么 | 在电脑上操作 |
| --- | --- |
| 重启服务 | 原目录运行 `inkproof -w .inkproof-remote-example serve --remote`。保留节点状态和配对数据库，沿用同一账号和域名时，原收藏与未到期的授权可继续使用 |
| 重新显示二维码 | 保持服务运行，另开终端运行 `inkproof -w .inkproof-remote-example pair --remote --qr` |
| 查看或撤销浏览器 | `inkproof -w .inkproof-remote-example devices` 查看设备 ID，再运行 `inkproof -w .inkproof-remote-example revoke 设备ID`。只撤销对应浏览器，`revoke all` 会同时撤销该通道所有入口和未使用的配对码 |
| 关闭远程访问 | 在服务终端按 Ctrl+C，或在另一终端运行 `inkproof -w .inkproof-remote-example stop-remote` 关闭已就绪的入口。此操作不会撤销已配对的浏览器，也不会停止另一个终端的局域网服务 |
| 保留局域网访问 | 另开终端运行 `inkproof -w .inkproof-remote-example serve --lan --pair --qr`，按[局域网配对指南](pairing.md)操作 |

服务不修改系统路由、不设置开机自启。节点密钥过期、节点被移除、改名或换账号时可能需要重新登录或更换收藏。新建通道会生成另一个节点。私有目录丢失后无法保证保留地址。

**网络切换时保持原标签页打开。** 网页会在恢复联网或切回前台后检查记录。只有点过发送且电脑尚未收到的消息才会补发，同一个请求编号只入库一次。同一条意见有新回复时需要先核对。编辑待发内容或停止重试可取消后续补发，已送达的消息无法撤回。未发送的草稿只在当前标签页暂存，关闭标签、清理浏览器存储或配对失效可能丢失。页面完全关闭时不会在后台发送。

## 隐私和故障处理

- [tsnet](https://pkg.go.dev/tailscale.com/tsnet) 在电脑上运行独立节点。Funnel 的公网中继转发加密连接，TLS 在本机组件终止。中继仍能看到连接元数据。节点域名会出现在[公开证书记录](https://tailscale.com/docs/how-to/set-up-https-certificates)中，请勿用敏感内容命名。
- 公网可以打开配对页面。读取消息和提交操作需要本轮远程浏览器授权。组件只转发给本机回环地址的临时端口，限制请求大小、并发和速率。InkProof 核对来源、内部连接凭据和浏览器 Cookie。不要开放路由器端口或把普通 HTTP 服务暴露到公网。
- 保护整个通道目录。它包含本地 SQLite 明文记录、节点密钥、一次性链接和证书。不要提交到 Git 或共享同步盘。撤销只阻止后续访问，不能清除已被看到的内容。节点密钥疑似泄露时，停止服务并在 Tailscale 管理台撤销该节点。
- 首次使用时，域名解析、证书签发和路由生效可能需要等待。连接失败请先确认电脑在线，检查本机连接页、节点审批、MagicDNS、HTTPS 和 Funnel 权限。不同网络访问中继的速度和可用性可能不同。服务启动成功仍须用实际手机网络检查。
- 该功能依赖第三方 Funnel 服务，限制和可用性以[官方说明](https://tailscale.com/docs/features/tailscale-funnel)为准。账户策略变更可能影响同一网络的其他成员，开通前请核对管理台提示。

## 验收

在隔离的虚构通道中，手机关闭 Wi-Fi，扫码后发送一条带换行的要求。电脑用 `inbox` 核对原文，按 `send` 协议回传示例差异。手机核对后验收。发送时切换网络并刷新，确认只有一份反馈。保持原目录重启服务，确认收藏和消息仍能使用。另用未配对浏览器打开首页，确认无法查看记录，再撤销测试设备复查。最后检查局域网入口。

无需公网的自动检查包括 `python -m pytest tests/test_remote_cli.py tests/test_remote_http.py`、`go -C funnel test -tags=ts_omit_logtail ./...` 和 `python scripts/relay_browser_check.py`。这些检查使用合成数据，不会注册真实节点。
