# skills-opensource 状态

## 目标
把本机 7 个未开源的自研 skill 打包公开到 GitHub。

## 当前状态
**已完成**（2026-12-17）。
- 仓库：https://github.com/shen1950/agent-skills （public，MIT，默认分支 main）
- 远端 HEAD 与本地一致：`e94ce9b`，25 个文件，已通过 GitHub API 核对
- 准备目录：`D:\Claude\人工智能产品测试\projects\01-agent-tooling\skills-opensource\`
- 脱敏副本由 `_scratch/2026-12-17/prepare.py` 生成，源目录 `~/.agents/skills/` 只读未改
- 敏感信息复扫 0 命中（个人信息 / 本机路径 / 凭据 / 手机号）
- 工作区门禁 `wsweep check` 退出码 0

## 脱敏项
- `taoci-letter-generator`：老师姓名、目标导师姓名、本机模板路径、示例导师名 → 占位符
- 全部 skill：`C:\Users\LENOVO` → `~`，`D:\AIHome` → `<数据盘>\AIHome`
- 删除：`conversation-export/review.local.json`（本机项目路径）、`agent-sync/bin/agsync.py.bak-*`、所有 `__pycache__`

## 已知坑
- `taoci-letter-generator` 公开版把真实姓名/导师/本机模板路径换成占位符，换机器必须重做 Step 0 run 结构检查，别照抄索引表。
- 公开版是副本，不是联接；后续改 `~/.agents/skills/` 原版要手动重新跑 `prepare.py` 并 push。
- `agent-sync/bin/agsync.py` 公开的是当时快照，与本机运行版本可能分叉。
- `bridge/` 下 5 个桥接脚本未纳入本次开源（不在用户点名的范围内）。
