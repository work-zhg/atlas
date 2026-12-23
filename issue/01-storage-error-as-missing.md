# 01 · 对象存储出错被当成「文件不存在」，移动文件时会覆盖已有文件

**级别**：P1

## 位置

- `agent-platform/services/agent/src/atlas_agent/providers/filesystem/user_files.py:100`
- `agent-platform/services/agent/src/atlas_agent/providers/filesystem/user_files.py:282`
- `agent-platform/services/agent/src/atlas_agent/providers/filesystem/stores.py:53`
- `agent-platform/services/agent/src/atlas_agent/providers/filesystem/workspace.py:303`
- `agent-platform/services/agent/src/atlas_agent/api/v1/app_workspaces.py:122`

## 现状

`UserFiles.is_file` 和 `ObjectStoreFiles.size` 都用 `except Exception` 接住 `head_object` 的所有错误，返回「不存在」。超时、限流、403、5xx 与 404 没有区分。

`move` 靠 `is_file(目标)` 判断是否重名，判断不到就直接复制覆盖，再删掉源文件。

## 影响

- **丢数据**：移动 / 改名时，如果目标存在、但对目标的 HEAD 失败（SDK 重试后仍失败，或直接 403），目标文件会被覆盖。部署脚本里没有找到开启桶版本控制的配置，覆盖后可能找不回来。
- 智能体编辑文件时会收到 `File not found`，可能转而新建同名文件，盖掉原内容。
- `files/stat` 会把存在的文件报成缺失。

**复现**：取出真实的 `move` / `is_file` / `is_dir` 方法体，接内存版 S3，让目标的第一次 HEAD 抛 503。结果 `b.txt` 的内容从 `PRECIOUS` 变成 `NEW`；HEAD 正常时则正确抛 `FileExistsError`。没有对真实对象存储复现。

## 建议

1. 只把 404 / `NoSuchKey` / `NotFound` 当成不存在，其余异常照常抛出，由接口层转成「存储暂时不可用」。两处共用一个 `head_or_none`。
2. 补测试：HEAD 抛 503、403 时，`move` 失败，且源和目标都不变。
3. 「先查再复制」在并发下仍有窗口；对象存储支持条件写时，复制改用条件写。

**成本**：小。回归工作空间的移动、改名、上传，以及智能体的读、改、删文件。

## 处理（2026-12-23，已修）

- 「有没有这个对象」只在 `providers/filesystem/objects.py` 判断：404 才算没有，其余照常抛出。移动、上传、下载、技能拷贝、智能体读写都用它。
- 接口回 503「系统忙」；智能体看到「文件暂时不可读 / 写，请稍后重试」，不会以为文件没了去新建，也不会打断整轮。
- 第 3 条（复制时用条件写）没做：MinIO、OSS、GCS 的兼容接口支不支持还没验证过。同一刻往同一个名字移动两次，后一个仍可能盖掉前一个。
