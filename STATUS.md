# skills-opensource 状态

## 目标
把本机 7 个未开源的自研 skill 打包公开到 GitHub。

## 当前状态
- 脱敏副本已生成（源目录只读，副本在仓库根），敏感信息复扫 0 命中。
- 仓库：`https://github.com/shen1950/agent-skills`，MIT。
- 已删除：`conversation-export/review.local.json`（本机路径）、`agent-sync/bin/*.bak`。

## 已知坑
- `taoci-letter-generator` 公开版把真实姓名/导师/本机模板路径换成占位符，换机器必须重做 Step 0 run 结构检查，别照抄索引表。
- 这 7 个 skill 的原版仍在 `~/.agents/skills/`，公开版是副本，不是联接；后续改原版要手动同步。
- `agent-sync/bin/agsync.py` 与本机运行中版本可能分叉，公开的是当时的快照。
