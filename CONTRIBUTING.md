# 贡献指南

欢迎提 Issue 或 Pull Request。这个项目面向多个 AI 客户端和 Windows / macOS / Linux，改动时请优先保持**跨平台可用**和**零额外依赖**。

## 开发环境

- Python 3.10+
- 必需的 FFmpeg / ffprobe（安装命令见 [README](README.md#快速开始)）
- 核心功能只用 Python 标准库；`yt-dlp` 与 `faster-whisper` 仅作可选增强，不要把它们变成硬依赖

## 本地自检

在仓库根目录执行（macOS/Linux 请用 `python3`）：

```sh
python -m py_compile skills/vlm-watch/scripts/vlm_watch.py skills/vlm-watch/scripts/vision_desc.py skills/vlm-watch/scripts/bili_ro.py skills/vlm-watch/scripts/bili_share.py skills/vlm-watch/scripts/bili_qr.py adapters/vlm_watch_mcp.py
python skills/vlm-watch/scripts/vlm_watch.py selftest
python skills/vlm-watch/scripts/bili_ro.py selftest
python -c "import sys; sys.path.insert(0, 'skills/vlm-watch/scripts'); import bili_share; raise SystemExit(bili_share.selftest() or 0)"
```

跑完后确认工作区没有生成 `__pycache__`、`.vlm-watch/`、`cookies.json`、日志或临时缓存；如果不小心生成，请清理后再提交。

## 提交前检查

- [ ] 自检通过，且未把 Cookie、日志、缓存、个人路径或真实账号数据带进仓库
- [ ] 没有引入新的第三方依赖；确需新增时先讨论并按许可证要求补充声明（项目当前无第三方代码）
- [ ] 行为、参数或默认值变更同步更新 `skills/vlm-watch/references/cli.md`（或 `biliro.md`）与 `CHANGELOG.md`
- [ ] 版本号变更时同步 `VERSION`、`plugin.json`、`skills/vlm-watch/SKILL.md`、`vlm_watch.py` 的 `PLUGIN_VERSION`、`bili_ro.py` 默认 `version`、`README.md` / `README.en.md` 当前版本与徽章、`cli.md` / `biliro.md` 标题与 `CHANGELOG.md`（`selftest` 会自动核对仓库根 `VERSION` 与 `PLUGIN_VERSION`）
- [ ] 用户可见内容变更时同步更新 `README.md` 与 `README.en.md`
- [ ] 命令示例在 Windows PowerShell 与 macOS/Linux 上都能看懂（必要时标注 `python3`）
- [ ] 文本文件保持 LF 行尾（仓库通过 `.gitattributes` 统一）
- [ ] 自检夹具与示例使用通用合成数据，不包含真实 UID、BV、rpid、评论或弹幕原文

## 文档权威范围

- 通用参数、默认值、档位、预算与视频命令：`skills/vlm-watch/references/cli.md`
- `bili-ro` 子命令、字段与错误码：`skills/vlm-watch/references/biliro.md`
- 顶层 `README.md` 与 `README.en.md` 只做项目入口与上手引导，两者内容保持同步，不重复维护参数细节

## 问题反馈

提交 Issue 时请附上：

- 操作系统、Python 版本、`ffmpeg -version` 输出
- 使用方式（纯 CLI / Skill 客户端 / MCP）与客户端名称
- 复现命令、完整报错信息（请先去掉 Cookie、账号名、UID 等隐私信息）