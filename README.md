# Agent skills

本机自用、跨多个 AI Agent 共享的 7 个 skill，一次性打包公开。全部为 Windows 本机场景设计，零第三方依赖（除非单个 skill 另有说明）。

## 安装

把任意子目录整个复制到目标 Agent 的 `skills/` 下即可，例如：

```bash
cp -r conversation-export ~/.agents/skills/
cp -r conversation-export ~/.claude/skills/
cp -r conversation-export ~/.codex/skills/
```

源目录保持一份、其余 Agent 用 Junction 联接是更省心的做法（见 `workspace-hygiene`）。

## 清单

| skill | 作用 |
|---|---|
| `taoci-letter-generator` | 保研/推免套磁信与陈述信生成：调研导师 → 读文献 → 用 python-docx 做 run 级占位符替换。公开版已去掉真实姓名、目标导师和本机模板路径，示例改为占位符；模板需按自己的 docx 结构重新做 Step 0 检查。 |
| `conversation-export` | 把一次 Agent 会话（对话 + 工作记录 + 记忆 + 附件）导成自包含目录，全程只读、默认脱敏。支持 `current` / `list --project` / `--sid` / `--batch`。 |
| `agent-sync` | 多对话协同协议（agsync）：`task new` 登记 → `conflicts` 查重叠 → `task ready` → 统一 `build` / `deploy`。自带 `bin/agsync.py`、cockpit 预设和冒烟测试。 |
| `agent-collab` | 跨 Agent 派工与协作约定：AgentHub / AgentFind 的分工、频道派工、人工共创产物与验收队列。 |
| `agent-cockpit-workflow` | AgentCockpit 的发布与验证工作流：版本号、CHANGELOG、privacy check、build、tag、Release 的顺序约定。 |
| `workspace-hygiene` | 工作区文件卫生门禁 `wsweep`：一次性脚本归档、根目录产物收纳、基线增量检查，移动不删除。 |
| `unified-skill-management` | 跨多个 Agent 的 skills 目录统一扫描与管理（`scripts/scan_agents_skills.py`）。 |

## 说明

- 这些 skill 只对**原作者本机环境**做过实测；换机器后路径、预设、模板都要按本地情况调整。
- 不含任何凭据、账号数据或真实文书。
- 许可证：MIT。
