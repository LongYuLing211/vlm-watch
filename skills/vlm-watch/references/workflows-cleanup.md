# AI看B站 · 落盘、清理与执行边界（files / cleanup）

> 只读本文件执行流程；登记结构、筛选参数、预算预检、输出字段与保护规则的唯一权威在 `references/cli.md`「落盘与清理（`files` / `cleanup`）」「预算」。

1. **先查再清**：问“生成了什么/占多少空间”先 `files`；要清理先 `cleanup --dry-run`，确认列表后再执行 `cleanup`。不要手删用户文件。
2. **按需筛选**：可用 `--outputs-only`/`--caches-only`、`--id`、`--path`、`--command`、`--older-than`、`--keep N` 精确选择；默认清 output+cache+temp。
3. **保护边界**：`cookies.json` 与活跃扫码文件永不删；自定义 `--out` 只按 `.vlm-watch-owned.json` 删插件归属文件，用户文件保留；归属清单缺失/损坏不删；`VLM_WATCH_HOME` 指普通目录时不整目录删；空目录修剪不越输出根。缓存默认总配额 1GB（`VLM_WATCH_CACHE_MAX_MB` 可调，0 关闭），超限自动按 mtime 淘汰旧缓存；新缓存统一在 `<home>/cache/{videos,bili,media}`，旧顶层缓存目录兼容读取并参与清理/配额。
4. **预算先传一次**：独立命令默认单次预算不残留，仅显式 `--ledger-dir`/`VLM_WATCH_LEDGER_DIR` 共享；`cleanup` 在删除前预检，不足会直接失败（rc=2）且不会删任何文件。
5. **缺件处理**：缺必需文件/路径/参数先告知并请用户补充；缺 ffmpeg/ffprobe 按报错提示安装；本地 ASR 仅在允许本机执行时使用，无引擎不假装转写；不编造结果。
6. **凭证与缓存**：Cookie 在 `~/.vlm-watch/cookies.json`（`cleanup` 不删），扫码状态在 `qr_login.json`（0600），头像在 `cache/media/avatars/`；**绝不读取或输出其中凭证内容**。输入输出错误按工具真实结果汇报，不绕过权限。