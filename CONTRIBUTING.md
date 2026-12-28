# 参与 InkProof

欢迎从一次具体的审阅体验开始。提 [Issue](https://github.com/wind127/InkProof/issues) 时请写明操作系统、浏览器、连接方式、复现步骤、预期和实际结果。可以用英文或中文。请用虚构文本复现，公开截图前遮住地址、配对码和设备信息。

## 从源码运行

在仓库根目录使用 Python 3.10 或更高版本。只想体验收发界面时运行 `python -m examples.preview` 即可。开发时建议使用独立虚拟环境。

```sh
python -m pip install -e ".[test,browser]"
ruff check
ruff format --check
python -m pytest -q
```

## 按改动选择验证方式

| 改了哪里 | 怎么验证 |
| --- | --- |
| 手机收发或界面 | 安装浏览器后运行下面的浏览器检查。检查窄屏、草稿、重连、退回和重试去重 |
| 工作区协议 | 对照[收发约定](docs/relay.md)，验证原始留言、回复引用、收件确认和中断后重放 |
| 远程入口 | 在仓库根目录运行 `go -C funnel test -mod=readonly -tags=ts_omit_logtail ./...` 和 `python -m pytest tests/test_remote_cli.py tests/test_remote_http.py`，见[远程验收](docs/remote.md) |
| 文档模式 | 运行 `python scripts/evaluate.py --json reports/evaluation.json`。参见[用例与口径](docs/evaluation.md)，48 项只衡量文档操作 |
| 安装和打包 | 在一次性虚拟环境中运行 `python -m pip install .`，再运行 `python -I scripts/wheel_smoke.py`。检查会从源码目录外调用命令行和读取网页资源 |

```sh
python -m playwright install chromium
python scripts/relay_browser_check.py
python scripts/desktop_browser_check.py
python scripts/browser_check.py
python scripts/language_browser_check.py
```

已安装 Edge 时，可跳过浏览器安装，在各检查命令末尾加 `--channel msedge`。这些测试只需合成数据和本机连接。桌面控制检查模拟模型菜单，不操作真实聊天。真机跨网络验收请使用专用示例通道。

## 提交前

- 给行为变更补一个可复现的用例。涉及界面时附上改动后的窄屏截图。
- 检查 `git diff --cached --check` 和待提交文件列表。工作区、报告、未公开原文、访问链接、密钥和本机日志请留在本地。
- 新功能优先解决阅读、反馈、收发或验收问题。项目理解、专业评审、改文件和验证交给原工作区。
