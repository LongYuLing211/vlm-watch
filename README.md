<p align="center">
  <img src="skills/vlm-watch/assets/icon.png" width="112" alt="AI看B站 图标">
</p>

<h1 align="center">AI看B站（vlm-watch）</h1>

<p align="center">
  把 B站 / 本地视频变成带时间码的关键帧拼图和结构化文字稿，<br>
  让视觉大模型看懂视频、定位片段。
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue.svg">
  <a href="VERSION"><img alt="Version 2.16.0" src="https://img.shields.io/badge/version-2.16.0-blue.svg"></a>
  <img alt="Platform: Windows | macOS | Linux" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg">
</p>

<p align="center">
  <strong>中文</strong> · <a href="README.en.md">English</a>
</p>

**AI看B站（vlm-watch）** 是一个通用的 **Agent Skill + 独立 Python CLI + 可选 MCP Server**：给任意能执行本地命令的 AI 客户端使用，支持 B站链接/BV 号、本地视频与其他常见站点链接。

它不绑定任何特定客户端：核心交付是 `skills/vlm-watch/`。把[一句话](#一句话让-ai-用起来)发给你的 AI 客户端，它就能自己安装并使用；也可以用 `npx skills add` 一行安装到本机 AI 客户端，或复制到 Trae CN、Qoder、Claude Code、Codex、Cursor、DeepSeek Harness 等支持 Skills 的客户端，或者通过 stdio MCP 接入 LM Studio、Claude Desktop 等宿主，或者直接在终端里运行。

> *Turn Bilibili or local videos into timestamped contact sheets and a deterministic structured transcript for vision-capable LLMs. Works as an Agent Skill, a standalone CLI, or an optional stdio MCP server.*

**目录**：[一句话让 AI 用起来](#一句话让-ai-用起来) · [看效果](#看效果) · [快速开始](#快速开始) · [安装到你的-ai-客户端](#安装到你的-ai-客户端) · [核心能力](#核心能力) · [常用命令](#常用命令) · [常见问题](#常见问题) · [文档](#文档) · [隐私与边界](#隐私与边界) · [支持这个项目](#支持这个项目) · [许可证](#许可证)

## 一句话让 AI 用起来

复制下面这段话，发给你的 AI 客户端（能执行本地命令、能访问 GitHub 即可，如 Claude Code、Codex、Cursor、Trae CN、Qoder、DeepSeek Harness）：

```text
安装并使用 AI看B站（vlm-watch）技能：https://github.com/LongYuLing211/vlm-watch —— 先读 README 的“快速开始”和 skills/vlm-watch/SKILL.md，检查 Python 3.10+ 和 FFmpeg（缺了先告诉我怎么装）；能用 npx skills add LongYuLing211/vlm-watch --skill vlm-watch -g -y 就直接装，没有 Node.js 或安装失败就按 README 手动安装，装好后告诉我怎么开始看第一个视频。
```

AI 会自己读仓库、检查环境并安装；完成后直接把 B站链接或本地视频路径发给它：

```text
用 vlm-watch 帮我看看这个视频，总结内容并标出关键时间点：https://www.bilibili.com/video/BV1xxxxxxxxx
```

> 只想临时用一次、不想写入 skills 目录？让 AI 改跑 `npx skills use LongYuLing211/vlm-watch@vlm-watch`（需 Node.js 22.20+，下载到临时目录并打印技能说明，不安装）。<br>
> 客户端不能执行命令或访问 GitHub？按下面的[快速开始](#快速开始)手动安装。

## 看效果

下面这张 2×2 拼图由仓库自带的合成演示视频 [`samples/demo.mp4`](samples/demo.mp4) 真实生成：每个格子左上角烧录了帧号和时间码，模型可以直接按时间码定位片段。

<img src="docs/assets/demo-sheet.png" alt="AI看B站 生成的 2x2 关键帧拼图示例" width="860">

```sh
python skills/vlm-watch/scripts/vlm_watch.py frames samples/demo.mp4 --tier low --out ./work/demo
```

同时生成确定性结构化文字稿 `summary.txt`（本地视频的投稿字段显示为“未知”；B站链接会自动带入 UP主、标题、BVID、投稿时间、7 项统计、热评与采样时间窗弹幕）：

```text
作者: 未知 (UID:未知)
标题: demo
BVID: 本地视频
投稿时间: 未知
统计: 播放 未知 | 弹幕 未知 | 点赞 未知 | 投币 未知 | 收藏 未知 | 转发 未知 | 评论 未知
额外内容: 无（评论 0 条、弹幕 0 条）
```

一次调用的主要产物：

- `sheets/sheet_001.png`：关键帧拼图（固定档横屏 2×2、竖屏 3×3）
- `summary.txt`：结构化文字稿（按字数预算裁剪，不是模型总结）
- `manifest.json`：帧、时间码、拼图与文字稿统计的唯一事实来源

输出目录还会包含 `.vlm-watch-owned.json`（自定义 `--out` 的插件归属清单）与 `budget_ledger.json`（预算账本）两个内部记账文件，一般无需查看。

本次演示的实际文字稿保存在 [`docs/assets/demo-summary.txt`](docs/assets/demo-summary.txt)。

## 快速开始

> 最省事的方式是用上面的[一句话让 AI 用起来](#一句话让-ai-用起来)，让 AI 自己检查环境并安装。下面是想自己动手时的步骤。

### 1. 环境准备

- **Python 3.10+**（已测试 Python 3.13）
- **FFmpeg / ffprobe（必需）**：负责抽帧、拼图和音频处理，需确保在 `PATH` 中

| 系统 | 安装命令 |
|---|---|
| Windows | `winget install Gyan.FFmpeg` |
| macOS | `brew install ffmpeg` |
| Ubuntu / Debian | `sudo apt install ffmpeg` |

安装后新开终端验证：

```sh
ffmpeg -version
ffprobe -version
```

如果使用的是便携版 FFmpeg，可以设 `VLM_WATCH_FFMPEG` / `VLM_WATCH_FFPROBE` 指向对应可执行文件。没装时插件也会在首次报错中给出上述安装命令。

核心功能只用 Python 标准库，以下依赖均为可选：

- 其他站点下载：`pip install yt-dlp`（也可设 `VLM_WATCH_YTDLP`）
- 本地语音识别（无字幕兜底）：`pip install faster-whisper`；也支持 `whisper-ctranslate2`、`faster-whisper-xxl`、`whisper` 命令、`openai-whisper` 模块或 `VLM_WATCH_ASR_CMD`
- 拼图中文标签字体：自动探测常见系统字体（微软雅黑/黑体、苹方、Noto Sans CJK、DejaVu 等），也可用 `VLM_WATCH_FONT` 指定

> macOS/Linux 请将下文所有示例中的 `python` 替换为 `python3`。

### 2. 一行安装（需 Node.js 22.20+）

需要 Node.js 22.20+（仅用于安装，技能本身运行不依赖 Node）。Skills CLI 会自动识别本机 AI 客户端，把 `vlm-watch` 安装到用户级 skills 目录（`~/.agents/skills/vlm-watch`，并为检测到的客户端建立链接）：

```sh
npx skills add LongYuLing211/vlm-watch --skill vlm-watch -g -y
```

不确定客户端是否被识别时，可先运行 `npx skills add LongYuLing211/vlm-watch --list`，预期输出 `Found 1 skill` 和 `vlm-watch`。安装后新开对话即可使用；不想装 Node 时请到[安装到你的 AI 客户端](#安装到你的-ai-客户端)手动复制，或继续下面的克隆方式。

### 3. 克隆并自检

```sh
git clone https://github.com/LongYuLing211/vlm-watch.git
cd vlm-watch

python skills/vlm-watch/scripts/vlm_watch.py selftest        # 预期输出 selftest OK
python skills/vlm-watch/scripts/vlm_watch.py frames samples/demo.mp4 --out ./work/demo
```

看 B站视频只需要把输入换成链接或 BV 号：

```sh
python skills/vlm-watch/scripts/vlm_watch.py bili "https://www.bilibili.com/video/BV1xxxxxxxxx" --out ./work/demo
```

不登录也可以匿名查看基础清晰度；需要 B站 AI 字幕或登录态能力时，再按[常见问题](#常见问题)里的登录方式配置 Cookie。

## 安装到你的 AI 客户端

仓库的核心是 `skills/vlm-watch/`：**标准 Skill 目录**（`SKILL.md` + `scripts/` + `references/`）+ 可独立运行的 Python CLI。根目录的 `plugin.json` 是通用 Agent Plugins 1.0.0 清单，不绑定任何客户端，也不是运行必需。

让 AI 自己安装见[一句话让 AI 用起来](#一句话让-ai-用起来)；以下方式适合自己动手，或客户端不能执行命令、访问 GitHub 时使用。

### 方式一：安装为 Skill（一行安装或手动复制）

**一行安装（需 Node.js 22.20+）：**

```sh
npx skills add LongYuLing211/vlm-watch --skill vlm-watch -g -y
```

Skills CLI 会把技能放到 `~/.agents/skills/vlm-watch`，并链接到本机检测到的 AI 客户端 skills 目录；也可加 `--agent '*'` 显式安装到其支持的全部 Agent。

不装 Node 时，把**整个 `skills/vlm-watch/` 目录**复制到客户端对应的 skills 目录，客户端就能在合适时机读取 `SKILL.md` 并调用脚本；同时确保客户端允许执行终端命令和读取本地文件。

**macOS / Linux（以 Claude Code 个人目录为例）：**

```bash
mkdir -p ~/.claude/skills
cp -R skills/vlm-watch ~/.claude/skills/
```

**Windows PowerShell：**

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force "skills\vlm-watch" "$HOME\.claude\skills\"
```

常见目录约定（以各客户端当前版本文档为准）：

- Claude Code：个人 `~/.claude/skills/`，项目 `.claude/skills/`
- Cursor：项目 `.cursor/skills/`（或客户端文档指定的技能目录）
- Codex 及其他 Agent Skills 客户端：`~/.agents/skills/` 或项目 `.agents/skills/`
- Trae CN / Qoder / DeepSeek Harness 等：按客户端文档的 Skills / 规则目录放置 `skills/vlm-watch/`；若客户端没有原生 Skill 目录，也可把 `skills/vlm-watch/SKILL.md` 作为系统提示或会话规则加载，并允许模型执行终端命令

> `SKILL.md` 里的 `<本 Skill>` 指 `skills/vlm-watch/` 目录；如果客户端把 Skill 放到其他位置，调用脚本时替换为实际绝对路径即可。

### 方式二：MCP Server（可选；LM Studio、Claude Desktop、Cursor 等）

Skill 已包含全部核心能力；只有当宿主需要通过 MCP 工具调用时，才需要配置以下适配器。宿主支持 `mcpServers` 时，可以直接用仓库自带的 stdio MCP 适配器 `adapters/vlm_watch_mcp.py`（纯标准库）。

**LM Studio**（`~/.lmstudio/mcp.json`）；Claude Desktop、Cursor 等宿主同理，放到对应的 MCP 配置文件中：

```json
{
  "mcpServers": {
    "vlm-watch": {
      "command": "python3",
      "args": ["/绝对路径/vlm-watch/adapters/vlm_watch_mcp.py"],
      "env": {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

Windows 下把 `command` 改为完整的 `python.exe` 路径、`args` 改为 `"D:/路径/vlm-watch/adapters/vlm_watch_mcp.py"`（正斜杠或双反斜杠均可），保存后重启宿主。

适配器提供常用专用工具：`vlm_watch_bili`、`vlm_watch_frames`、`bili_ro_hot`、`bili_ro_search`、`bili_ro_video`、`bili_ro_favorites` 等；视频工具默认低档，支持 `tier/sheets/grid/sheet_size/text_budget/sample_interval/range/confirm_tier/confirm_advanced/refresh_data`，以及 v2.16.0 默认关闭的可选视觉描述参数 `vision/vision_base_url/vision_model/vision_max_tokens/vision_timeout/vision_max_sheets`（见下文「内置视觉描述兜底」）。默认输出目录按 BV/分P 稳定复用到 `~/.vlm-watch/mcp-runs/<BV>_p<分P>/`，可用 `VLM_WATCH_MCP_OUT` 覆盖。收藏夹内容直接调用 `bili_ro_favorites(folder="标题")` 即可，标题或 `media_id` 均可，省略 `folder` 会列出收藏夹。

### 方式三：导入为 Agent Plugins 插件包

仓库根目录就是一个标准 Agent Plugins 1.0.0 插件包（不绑定特定客户端）：

- `plugin.json`：Agent Plugins 1.0.0 清单（含 `name/version/description/author/license/homepage/repository/keywords`）
- `skills/vlm-watch/`：插件本体（Skill）
- `adapters/vlm_watch_mcp.py`：可选的 stdio MCP 适配器，供方式二手动配置使用，不属于插件自动发现内容

支持 Agent Plugins 1.0.0 的客户端可直接导入本仓库根目录（或打包后的 zip）；打包时只带 `plugin.json` 与 `skills/`（需要一并分发 MCP 适配器时再加 `adapters/`），不要带 `.git`、`.vlm-watch`、`__pycache__` 等运行产物。

### 方式四：只用命令行

不需要任何 AI 客户端也能用：`git clone` 或下载仓库 zip 解压后，直接运行 `python skills/vlm-watch/scripts/vlm_watch.py ...`。核心功能只依赖 Python 与 FFmpeg；如需接入 AI，把输出目录中的拼图 PNG 与 `summary.txt` 交给模型即可。

## 核心能力

### 视频理解：固定档 + 自定义档

默认档位是 **低档**，横屏拼成 2×2、竖屏拼成 3×3：

| 档位 `--tier` | 横屏 2×2（每张4格） | 竖屏 3×3（每张9格） | 文字稿预算 |
|---|---|---|---|
| `minimum` 最低 | 0 张 / 0 帧 | 0 张 / 0 帧 | 512 字 |
| `low` 低（默认） | 1 张 / 4 帧 | 1 张 / 9 帧 | 512 字 |
| `medium` 中 | 3 张 / 12 帧 | 3 张 / 27 帧 | 1024 字 |
| `high` 高 | 6 张 / 24 帧 | 6 张 / 54 帧 | 1024 字 |
| `max` 最高 | 9 张 / 36 帧 | 9 张 / 81 帧 | 1024 字 |

- **按 5 秒/帧估算解锁**：最低/低永久解锁；中/高/最高需要视频时长满足估算（横屏约 >20/60/120 秒，竖屏约 >45/135/270 秒），未解锁只返回提示，不下载、不抽帧；确认后加 `--confirm-tier`。
- **自动补帧**：采样帧数不足以铺满拼图时自动加密补帧，补充帧左上角标“补”，仍按时间顺序入图，不出现黑格。
- **自定义档**：`--tier custom [--sheets N] [--grid CxR] [--sheet-size 1080p|WxH] [--text-budget N] [--sample-interval SEC] [--range START-END] [--resolution 720|1080]`。自动放行 ≤12 张、≤3×3、≤1080P、≤2048 字、间隔 1–30 秒；超出需确认后加 `--confirm-advanced`，不设硬上限。
- **源清晰度**：固定档源视频最高 **720P**（原片没有 720P 自动落到不高于 720P 的最高流），仅自定义档可显式 `--resolution 1080`；全局最高 **1080P**，不下载 4K/8K。
- **下载与编码**：B站默认 **720P HEVC + 64K 音频**（HEVC 不可用时按 AV1、AVC 回退并提示），可用 `--video-codec hevc|avc|av1`、`--audio-quality 64|132|192` 调整。

### 结构化文字稿（`summary.txt`）

- 必填字段：作者昵称与 UID、标题 + BVID + 简介 + tag、投稿时间、播放/弹幕/点赞/投币/收藏/转发/评论 7 项统计。
- 必填内容超出字数预算时：优先删除全部 tag，再在简介末尾从后往前裁剪；仍超预算则保留必填字段并标记，不会丢弃标题与统计。
- 剩余预算按「热评 3 条（跳过带图片/GIF 的评论）→ 采样时间窗内弹幕 1 条」轮流追加；弹幕优先大会员渐变样式、置顶、带色，普通白色剔除；冷门视频没有额外内容时简短告知。
- 字幕与 ASR 另存 `transcript.txt`，不计入文字稿字数预算。
- 预算统计采用本地零依赖 Token 估算，图像与文本分开记账；技术细节见 [`references/cli.md`](skills/vlm-watch/references/cli.md)。

### 内置视觉描述兜底（v2.16.0，默认关闭）

给“宿主主模型收不到图片像素，只拿到拼图路径或占位符”的场景用：显式开启后，插件在拼图生成后逐张调用当前已加载的本地视觉模型（VLM，视觉语言模型）或 OpenAI 兼容端点，把每张拼图转成中文画面描述，写入 CLI JSON `vision`、`manifest.json:vision` 与 `<out>/vision.txt`；MCP 文本内容块前加 `[vision]` 摘要，原 PNG 图片块照常保留，`summary.txt` 不被覆盖。**默认 `off`：不开启时不发请求、不增加耗时，输出与旧版一致。**

```sh
# CLI：LM Studio 已加载一个 VLM（state=loaded、type=vlm）时自动选它
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --tier low --vision-backend lmstudio --out "./work/demo_vision"
# 或指向任意 OpenAI 兼容视觉端点（必须显式指定模型；API key 只放环境变量）
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --vision-backend openai --vision-model "<model-id>" --vision-base-url "http://127.0.0.1:1234"
```

| 配置项 | CLI | MCP 工具参数 | 环境变量 | 默认值 |
|---|---|---|---|---|
| 后端 | `--vision-backend` | `vision` | `VLM_WATCH_VISION_BACKEND` | `off` |
| 服务地址 | `--vision-base-url` | `vision_base_url` | `VLM_WATCH_VISION_BASE_URL` | `http://127.0.0.1:1234` |
| 模型 | `--vision-model` | `vision_model` | `VLM_WATCH_VISION_MODEL` | 空（自动探测） |
| 最大生成词元 | `--vision-max-tokens` | `vision_max_tokens` | `VLM_WATCH_VISION_MAX_TOKENS` | `1536` |
| 单张超时（秒） | `--vision-timeout` | `vision_timeout` | `VLM_WATCH_VISION_TIMEOUT` | `120` |
| 最多描述拼图数 | `--vision-max-sheets` | `vision_max_sheets` | `VLM_WATCH_VISION_MAX_SHEETS` | `4` |
| API key（接口密钥） | 不提供 | 不提供 | `VLM_WATCH_VISION_API_KEY` | 空 |

- **后端**：`off` 关闭；`lmstudio` 只使用 LM Studio 管理接口中已加载（`state=="loaded"`）且 `type=="vlm"` 的模型（多个需显式 `model`，0 个直接报错，不自动加载/切换）；`openai` 调用任意 OpenAI 兼容 `/v1/chat/completions`（必须显式 `model`）；`auto` 先探测 LM Studio 管理接口，**仅 HTTP 404/405** 才回退 `openai`（此时必须显式 `model`），连接失败或超时不回退。API key 只从环境变量 `VLM_WATCH_VISION_API_KEY` 读取（PowerShell：`$env:VLM_WATCH_VISION_API_KEY='...'`），不进命令行/MCP 参数/日志/输出。
- **配置文件与优先级**：`<VLM_WATCH_HOME>/config.json` 顶层 `vision` 段（默认 `~/.vlm-watch/config.json`，可用 `VLM_WATCH_CONFIG` 改路径）；优先级 **单次调用参数 > 环境变量 `VLM_WATCH_VISION_*` > 配置文件 > 内置默认值**；显式 `off` 覆盖下层，空 `model` 视为“未指定/自动”不覆盖下层非空值。
- **覆盖范围与降级**：仅 `bili` / `frames`（MCP 仅 `vlm_watch_bili` / `vlm_watch_frames`）；`sharecard`、`bili-ro`、`cookie`、`files`、`cleanup` 首版不接入。视觉失败不会使主流程失败（返回 `vision.ok=false` 与 `error_code`，拼图与文字稿照常返回）；多张**串行不并发**，超出 `max_sheets` 的拼图明确标 `skipped_max_sheets`。请求只发送拼图（长边 >1024px 或 >4MiB 时在内存缩放，原 PNG 不改）与中性拼图元数据，不发送 B站标题、简介、评论、弹幕、字幕或 Cookie。
- **耗时（opt-in）与 LM Studio 60 秒限制**：默认关闭零额外耗时；开启后每张拼图一次视觉请求，属于主动开启的额外耗时。作者本机（RTX 4050 Laptop 6GB、Qwen3.8-9B IQ3_XXS、`mmproj` 多模态投影器在 CPU）实测：512px 约 5–10 秒/张，1024px / 1080×1920 约 24 秒以上/张，3×3 竖屏 9 格（1024px、最终提示词）单张 43.24 秒。**LM Studio 0.4.28 聊天内 MCP 工具调用约 60 秒固定超时**（超时显示 `MCP error -32001: Request timed out`）：本机低档单张整条实测 52.77 秒（`vision.elapsed_sec=48.38`）得以通过，多张或较慢模型/机器很可能超时——在 LM Studio 里建议低档单张 + `vision_max_sheets=1` 且只加载一个 VLM；需要多张时用 CLI 或不受 60 秒限制的 MCP 客户端，并提高客户端工具超时。`openai` 后端只在 LM Studio 的 `/v1/chat/completions` 上做过协议层冒烟，**独立 OpenAI 兼容视觉端点尚未实测**。
- 完整参数、优先级、输出字段与错误码以 [`references/cli.md`](skills/vlm-watch/references/cli.md)「视觉描述兜底」为准。

### B站只读查询（`bili-ro`）

只读白名单 GET 接口，**不执行点赞、投币、收藏、关注、发评、投稿、删除或标已读**等写操作：

| 分类 | 子命令 |
|---|---|
| 账号 | `profile` `upstat` `followings` `followers` |
| 投稿 | `posts` |
| 收藏追番 | `favorites` `bangumi` |
| 互动 | `coins` `likes` |
| 消息 | `messages`（`my` `reply` `at` `like` `system` `unread`） |
| 搜索推荐 | `hot` `search` `recommend` `related` |
| 视频图文 | `video` `opus` `article` `comment-replies` |

支持视频详情/标签/封面、动态图文与专栏、评论区图片与 GIF（默认缓存，GIF 自动用 ffmpeg 抽帧拼图）、指定收藏夹内容、搜索筛选与热搜推荐等。完整参数、字段和错误码见 [`references/biliro.md`](skills/vlm-watch/references/biliro.md)。

### 更多能力

- **分享卡解析 `sharecard`**：从 B站图片分享截图中离线识别二维码，解析短链并获取视频详情与封面；二维码无法识别时可用 `--title/--up` 走搜索兜底。
- **登录与 Cookie `cookie`**：支持 `set/status/clear/from-browser/qr-start/qr-wait`；二维码由插件本地生成，Cookie 仅保存在本机 `~/.vlm-watch/cookies.json`，不向模型或输出回显。
- **字幕与 ASR `transcript`**：支持 B站 AI 字幕、同名 `.srt/.vtt`、内嵌字幕轨，无字幕时导出 `audio.wav` 并在本机有 faster-whisper/whisper 时自动转写。
- **落盘管理 `files` / `cleanup`**：查看插件登记的产物与缓存，按输出/缓存/时间清理；`cookies.json` 永不删除。
- **共享缓存**：源视频、字幕、B站元数据、弹幕与热评候选统一缓存在 `~/.vlm-watch/cache/`，默认 1GB LRU 配额（`VLM_WATCH_CACHE_MAX_MB` 可调，`0` 关闭），可用 `--refresh-data` 强制刷新。

## 常用命令

以下命令均在仓库根目录执行；macOS/Linux 把 `python` 换成 `python3`。

```sh
# 1. 看视频（默认低档；可换 --tier medium/high/max 或 --tier custom）
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --out "./work/demo"
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --tier high --out "./work/demo_high"
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --tier custom --sheets 2 --grid 2x2 --range 01:10-02:30 --out "./work/demo_part"
python skills/vlm-watch/scripts/vlm_watch.py frames "./path/to/video.mp4" --out "./work/local"

# 2. 单帧补看（从档位产物 manifest 读取帧号/时间码；frame 支持 --crop / --max-edge）
python skills/vlm-watch/scripts/vlm_watch.py frame "./path/to/video.mp4" 01:02.5 --out "./work/demo"
python skills/vlm-watch/scripts/vlm_watch.py zoom "./path/to/video.mp4" 2 --out "./work/demo"

# 3. 字幕与台词切片
python skills/vlm-watch/scripts/vlm_watch.py transcript "./path/to/video.mp4" --out "./work/demo" --grep 关键词

# 4. B站只读查询
python skills/vlm-watch/scripts/vlm_watch.py bili-ro hot --limit 10
python skills/vlm-watch/scripts/vlm_watch.py bili-ro video "BV1xxxxxxxxx" --comments 20
python skills/vlm-watch/scripts/vlm_watch.py bili-ro favorites                       # 列出收藏夹
python skills/vlm-watch/scripts/vlm_watch.py bili-ro favorites --folder "<media_id>" # 指定收藏夹内容
python skills/vlm-watch/scripts/vlm_watch.py bili-ro recommend --limit 10
python skills/vlm-watch/scripts/vlm_watch.py bili-ro messages my

# 5. 分享卡解析（二维码无法识别时可加 --title "标题" --up "UP主" 兜底）
python skills/vlm-watch/scripts/vlm_watch.py sharecard "./sharecard.jpg"

# 6. 扫码登录（二维码由插件生成；Cookie 不回显；默认返回 qr_png 路径）
python skills/vlm-watch/scripts/vlm_watch.py cookie qr-start
python skills/vlm-watch/scripts/vlm_watch.py cookie qr-wait

# 7. 产物与清理
python skills/vlm-watch/scripts/vlm_watch.py files
python skills/vlm-watch/scripts/vlm_watch.py cleanup --dry-run

# 8. 可选：让已加载的本地视觉模型把拼图转成中文描述（默认 off；LM Studio 聊天里建议再加 --vision-max-sheets 1）
python skills/vlm-watch/scripts/vlm_watch.py bili "BV1xxxxxxxxx" --tier low --vision-backend lmstudio --out "./work/demo_vision"
```

更多参数和场景见：

- 通用参数、默认值、档位与预算：[`skills/vlm-watch/references/cli.md`](skills/vlm-watch/references/cli.md)
- `bili-ro` 子命令、字段与错误码：[`skills/vlm-watch/references/biliro.md`](skills/vlm-watch/references/biliro.md)
- 场景工作流：[视频理解](skills/vlm-watch/references/workflows-video.md) · [只读查询与分享卡](skills/vlm-watch/references/workflows-biliro-sharecard.md) · [文件清理](skills/vlm-watch/references/workflows-cleanup.md)

## 常见问题

**需要登录 B站吗？**
不登录也能匿名使用基础清晰度；B站 AI 字幕、部分需要登录态的内容需要 Cookie。登录方式：`python skills/vlm-watch/scripts/vlm_watch.py cookie qr-start` 后用 B站 App 扫码，再执行 `cookie qr-wait`。Cookie 只保存在本机 `~/.vlm-watch/cookies.json`（权限 0600），不会输出给模型。

**会在我的 B站账号上执行写操作吗？**
不会。`bili-ro` 只调用白名单内的只读 GET 接口，没有点赞、投币、收藏、关注、发评、投稿、删除或标已读操作。Cookie 只用于请求时鉴权。

**支持 macOS / Linux 吗？**
支持 Windows / macOS / Linux。命令示例里的 `python` 在 macOS/Linux 上请改用 `python3`。浏览器 Cookie 自动读取有限制：Chromium 系（Edge/Chrome/夸克/Brave）自动读取仅 Windows；macOS/Linux 自动读取仅 Firefox，其他浏览器请用扫码登录或 `cookie set`。

**没有安装 ffmpeg 会怎样？**
插件会明确提示缺少 ffmpeg/ffprobe，并给出 Windows/macOS/Ubuntu 安装命令与 `VLM_WATCH_FFMPEG` / `VLM_WATCH_FFPROBE` 环境变量提示。安装后执行 `ffmpeg -version` 验证即可。

**视频没有字幕怎么办？**
有 B站 AI 字幕、同名字幕文件或内嵌字幕轨时直接导出 `transcript.txt`；没有字幕时会导出 `audio.wav`（16kHz 单声道），本机安装 `faster-whisper` / `whisper` 或配置 `VLM_WATCH_ASR_CMD` 后会自动转写，否则只导出音轨供上层处理。

**能下载 4K / 8K 吗？**
不会。全局硬上限是 **1080P**；固定档源视频最高 720P，只有自定义档可显式指定 `--resolution 1080`。

**缓存占空间怎么办？**
运行缓存和 MCP 默认输出都在 `~/.vlm-watch/` 下（默认 1GB LRU，可用 `VLM_WATCH_CACHE_MAX_MB` 调整，设为 `0` 关闭配额）。用 `files` 查看、`cleanup --dry-run` 预览、`cleanup` 清理；Cookie 文件受保护不会删除。

**我的 AI 客户端不在上面的列表里，能用吗？**
只要客户端能执行本地命令并读取文件，就能直接调用 Python CLI；支持 Skills 的客户端可以加载 `skills/vlm-watch/SKILL.md` 和整个目录；不能执行本地命令但支持 stdio MCP 的宿主，可以配置 `adapters/vlm_watch_mcp.py`。视频理解还需要模型支持读取 PNG 图片（纯文本模型仍可读 `summary.txt` 与 `manifest.json`）。

**为什么使用中/高/最高档或自定义参数时会让我确认？**
中/高/最高按 5 秒/帧估算是否足够解锁；自定义档张数 >12、网格任一边 >3、画布 >1080P、文字 >2048 字或采样间隔不在 1–30 秒时需要 `--confirm-advanced`。未确认时只返回提示，不下载、不抽帧。用户明确要求后再加 `--confirm-tier` 或 `--confirm-advanced`。

**我的模型收不到图片像素，只能拿到拼图路径和文字稿怎么办？**
显式开启 v2.16.0 的视觉描述兜底：`--vision-backend lmstudio`（LM Studio 已加载视觉模型时自动使用）或 `--vision-backend openai --vision-model "<id>"`；MCP 视频工具传 `vision="lmstudio"`。完成后读 `<out>/vision.txt` 或 JSON `vision.summary`（MCP 文本块 `[vision]` 前缀）即可；默认关闭，不会产生额外耗时。注意 LM Studio 0.4.28 聊天内 MCP 工具约 60 秒超时，建议低档单张并设 `vision_max_sheets=1`，多张请用 CLI。

## 文档

| 文档 | 内容 |
|---|---|
| [`skills/vlm-watch/SKILL.md`](skills/vlm-watch/SKILL.md) | 30 秒速查卡与路由，供 AI 客户端加载 |
| [`references/cli.md`](skills/vlm-watch/references/cli.md) | 通用参数、默认值、档位、预算、视觉描述兜底与视频命令的唯一权威 |
| [`references/biliro.md`](skills/vlm-watch/references/biliro.md) | `bili-ro` 子命令、字段与错误码的唯一权威 |
| [`references/workflows-video.md`](skills/vlm-watch/references/workflows-video.md) | 视频理解与片段补看流程 |
| [`references/workflows-biliro-sharecard.md`](skills/vlm-watch/references/workflows-biliro-sharecard.md) | B站只读查询与分享卡流程 |
| [`references/workflows-cleanup.md`](skills/vlm-watch/references/workflows-cleanup.md) | 落盘查看与清理流程 |
| [`references/CHANGELOG.md`](skills/vlm-watch/references/CHANGELOG.md) | 版本更新日志 |

## 目录结构

```text
.
├── adapters/vlm_watch_mcp.py    # 可选 stdio MCP 适配器（按需手动配置）
├── docs/assets/                 # README 演示拼图与示例文字稿
├── samples/demo.mp4             # 合成演示视频（20 秒，可复现上方效果）
├── plugin.json                  # Agent Plugins 1.0.0 清单（通用，可忽略）
├── VERSION                      # 语义化版本
├── LICENSE                      # MIT 许可证
├── CONTRIBUTING.md              # 贡献与自检说明
├── README.md / README.en.md     # 中英文项目入口
├── .gitattributes               # 统一 LF 行尾
├── .github/ISSUE_TEMPLATE/      # Issue 模板（Bug / Feature）
└── skills/vlm-watch/
    ├── SKILL.md                 # 30 秒速查卡与路由
    ├── assets/icon.png
    ├── references/
    │   ├── cli.md               # 通用参数/默认值/预算/视频命令
    │   ├── biliro.md            # bili-ro 子命令/字段/错误码
    │   ├── workflows-*.md       # 场景工作流
    │   └── CHANGELOG.md         # 更新日志
    └── scripts/
        ├── vlm_watch.py         # 主 CLI
        ├── vision_desc.py       # 可选视觉描述兜底（v2.16.0，默认 off）
        ├── bili_ro.py           # bili-ro 只读能力
        ├── bili_share.py        # 分享卡解析
        └── bili_qr.py           # 二维码生成
```

## 隐私与边界

- **只读**：`bili-ro` 只调用白名单 GET 接口，不执行任何账号写操作。
- **Cookie 不回显**：登录凭证只存本机 `~/.vlm-watch/cookies.json`（原子写、权限 0600，可用 `VLM_WATCH_HOME` 调整位置）；插件不向模型或标准输出打印 Cookie / CSRF / 账号名。
- **缓存边界**：运行缓存默认位于 `~/.vlm-watch/cache/`，MCP 默认输出位于 `~/.vlm-watch/mcp-runs/`，均可用 `files` 查看、`cleanup` 清理；缓存与 Cookie 不会进入本仓库。
- **公开仓库干净**：不包含 `cookies.json`、`qr_login.json`、运行日志、缓存或本地临时文件；`samples/demo.mp4` 为合成演示视频。
- 本项目为第三方非官方工具，与哔哩哔哩官方无关；请遵守平台条款与相关法律法规，合理控制请求频率。

## 支持这个项目

如果 vlm-watch 帮到了你，欢迎顺手支持一下（完全自愿，不影响任何功能与许可）：

- 来 B 站关注我、给视频点个赞：[对月饮酒醉](https://space.bilibili.com/487401248)
- 给仓库点个 Star：[LongYuLing211/vlm-watch](https://github.com/LongYuLing211/vlm-watch)
- 发现 Bug 或有新点子，欢迎提 Issue 或 PR

## 许可证

本项目采用 [MIT License](LICENSE)，版权归 LongYuLing211 所有。二维码编码器为按 ISO/IEC 18004 独立实现的纯标准库代码，不包含第三方代码。

> 本项目按“现状”提供，不附带任何明示或暗示的担保；使用本项目产生的风险由使用者自行承担，作者不对因使用或无法使用本项目造成的任何损失负责。使用非官方 B 站接口与登录态前，请自行评估账号与平台规则风险。

## 更新日志

近期变更见 [`skills/vlm-watch/references/CHANGELOG.md`](skills/vlm-watch/references/CHANGELOG.md)。