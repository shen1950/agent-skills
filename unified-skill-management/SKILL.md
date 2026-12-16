---
name: unified-skill-management
description: 整理、归纳、汇总和管理本机多个 Agent 的 Skill。当用户要求盘点/扫描各 Agent 的 skill、查找重复 skill、统一/迁移/去重 skill、安装或更新 skill、排查 skill 布局问题时必须使用。以 ~/.agents/skills 为唯一真实全局目录，市场管理 skill 保持原位。
version: 2.1.0
---

# 跨 Agent Skill 盘点与统一管理

管理本机多个 AI Agent（WorkBuddy、Claude Code、Codex、QoderWork、QwenWork、TRAE 等）的用户级 skill。核心原则：**一份 Skill、多 Agent 共用**——`~\.agents\skills` 是唯一真实全局目录，各 Agent 通过原生支持或 Windows Junction 读取同一份内容。

## 工作流：盘点 → 归纳 → 整理 → 管理

### 第一步：盘点（汇总现状）

运行只读扫描脚本，一次得到全部 Agent 的 skill 清单、大小、Junction 状态和跨 Agent 重名分析：

```
"C:/Users/LENOVO/.workbuddy/binaries/python/versions/3.13.12/python.exe" "C:/Users/LENOVO/.agents/skills/unified-skill-management/scripts/scan_agents_skills.py"
```

加 `--json` 参数可额外输出 JSON 报告到 `~\.agents\skills-scan-report.json`。

脚本覆盖 KNOWN_ROOTS 列出的全部 Agent 目录（含不存在的，自动跳过）。新装 Agent 后往脚本 `KNOWN_ROOTS` 列表加一行即可。报告要点：
- `[真实目录]` = 内容实打实占磁盘；`[Junction→…]` = 链接，独占 0B，内容已计入目标根。
- `跨 Agent 重名` 区分三种状态：**已统一**（真实份在 .agents，其余全是链接）、**存在未链接的真实副本，需处理**、**市场/程序管理，保持原位**。

### 第二步：归纳（分类定性）

对盘点报告中的每个 skill 判定归属，规则按优先级：

| 判定标志 | 分类 | 处置 |
|---|---|---|
| 用户自建（SKILL.md 有个人定制内容，如 taoci-letter-generator） | 自装 | 统一到 `.agents\skills` |
| 从 GitHub 手动安装、无官方更新渠道（特征：带 .gitignore/README 双语/evals、全部文件同一时间戳、无市场元数据，如 nature-* 社区合集、academic 四件套） | 自装 | 统一到 `.agents\skills` |
| 同名出现在多个互不相通的 Agent 目录、内容随各程序更新（lark-*、docx/pdf/pptx/xlsx、find-skills、dws、plugin-creator、qw-pages*、media-generation、anysearch 等） | 市场管理 | **保持原位，禁止 Junction**（会破坏官方自动更新） |
| `.trae-cn\builtin\`、`design_libraries\`、`.codex\skills\.system\` 下的 | 程序内置 | 一律不动 |
| 只跟某个项目有关的 | 项目级 | 放 `<项目>\.agents\skills\`，不放全局 |

拿不准时问一句：这个 skill 谁来更新？程序自动更新 → 保持原位；只有我自己更新 → 可统一。

### 第三步：整理（去重与统一）

发现「存在未链接的真实副本」时，逐个 skill 处理，**每个 skill 一小批，处理完验证再下一个**：

1. **备份**：复制旧副本到 `~\.skill-backup-<日期>\<agent>-<skill名>\`。
2. **版本合并**：先 `diff -rq` 各副本；有内容分叉时以内容最新/最全的为基，把其他副本独有的增量段落并进去，形成合并版放入 `.agents\skills\<name>`（参考下方 taoci 合并案例）。**不要直接丢弃看似"旧"的副本——它可能含有别的副本没有的修订**。
3. **建链**，两种模式按场景选：
   - **目录级 Junction**：该 Agent 的 skills 目录只放共享 skill（如 `.workbuddy\skills`、`.claude\skills`）。目标目录必须不存在，然后 PowerShell：
     `New-Item -ItemType Junction -Path "<agent>\skills" -Target "~\.agents\skills"`
   - **skill 级 Junction**：该 Agent 的 skills 目录混有市场管理 skill、不能整体替换（如 qoderworkcn/qwenworkcn/trae-cn）。先 `Remove-Item "<agent>\skills\<name>" -Recurse -Force`，再：
     `New-Item -ItemType Junction -Path "<agent>\skills\<name>" -Target "~\.agents\skills\<name>"`
4. **验证**：PowerShell 工具经常无回显，必须回 bash 验证 `ls -ld <路径>`（应显示 `->` 指向）或 `fsutil reparsepoint query <路径>`，并确认能读到 SKILL.md 正确版本。

### 第四步：管理（日常维护）

- **安装共享 skill**：装到 `.agents\skills\<name>`，别装到 Junction 路径（写入虽透传，但显式真实路径更清晰）。装完必须到 `~\.agents\catalog.json` 登记（来源、版本、更新方式、链接了哪些 Agent）。
- **可见性控制（防注意力稀释）**：全局库存放全部真身，但模型默认可见的只留日常高频（目标 ≤5 个）。低频/场景型 skill 在 SKILL.md frontmatter 的 `name:` 行后加一行 `disable-model-invocation: true`——效果：不进模型自动触发列表，用户仍可 `/skill名` 手动调用。Qoder CN、WorkBuddy 已验证认识此字段；其他 Agent 不认识时会忽略（无害）。想恢复自动触发就删掉该行。
- **安装 Agent 专属 skill**：放该 Agent 真实目录（目前仅 `.codex\skills` 是这种）。
- **更新 skill**：只改 `.agents\skills\<name>`，全部 Agent 下次会话生效。禁止再复制到专属目录。
- **删除 Junction**：`rmdir <链接路径>` 只删联接本身，不动真实文件。
- **定期盘点**：装了新 Agent、或怀疑云同步把 Junction 覆盖成普通目录时，重跑第一步脚本核对「已统一」状态。
- **备份清理**：确认运行正常后可删 `.skill-backup-*` 目录。

## 当前布局（2026-08-28 盘点确认）

```
~\.agents\skills\      ← 唯一真实全局目录（38 个真身，~57M）
~\.agents\catalog.json ← 来源登记（每个非市场 skill 的出处/版本/更新方式）
~\.workbuddy\skills   → 目录级 Junction（WorkBuddy）
~\.claude\skills      → 目录级 Junction（Claude Code）
~\.codex\skills       ← 真实目录：hatch-pet 专属；共享 skill 走 Codex 原生读取
.\{qoder-cn,qwenworkcn,trae-cn}\skills\taoci-letter-generator
                                      → skill 级 Junction（这三家混有市场 skill，只能单点链）
.\.qwenworkcn\skills\<29 个学术类>   → skill 级 Junction（2026-08-28 从该目录迁入全局）
.qoder-cn 本身原生读取全局库；.qodersec/.qoderwork/.qoder/.catpaw/.zcode ← 无 skills 目录
```

### Skill 清单（.agents\skills\，按可见性分组）

**模型可见（5 个高频）**：paper-quick-reader、scientific-figure-making、software-copyright-materials、taoci-letter-generator、unified-skill-management

**仅手动 /调用（33 个，加了 disable-model-invocation）**：
- 自建学术组：office-academic-skill、research-writing-skill、scientific-toolkit-skill、professor-meeting-prep
- academic 四件套：academic-paper、academic-paper-reviewer、academic-pipeline、deep-research
- nature-* 社区合集 19 个（nature-figure 34M 大头是 assets 示例图库）
- 工具类：agent-browser-core、agently-mail、canvas-design、minimax-xlsx、browser-act、patent-disclosure-skill

**市场管理、保持原位（不入全局库）**：各家的 lark-*、docx/pdf/pptx/xlsx、dws、find-skills、create-skill、plugin-creator、qwenwork-guidance、qw-pages*、anysearch、media-generation、good-story、guizang-ppt-skill 等。

## 命令陷阱（实测）

1. Git Bash 中 `cmd //c 'mklink /J …'` 单引号形式会打开交互式 CMD 且建链失败——必须用 PowerShell `New-Item -ItemType Junction`。
2. PowerShell 工具执行可能无任何回显（含错误），每步建链/删除后都要回 bash 用 `ls -ld` 验证。
3. 批量循环建链可能中途失败（某家删了没链上），务必逐个验证、失败单独补救。
4. Git Bash 传给 python 的路径用 `/c/Users/…` 会被解析成相对路径，要用 `C:/Users/…` 形式。
5. Junction 的 skills 目录里，其子目录**不会**显示 reparse 属性——判断共享与否要看 skills 目录本身是不是 Junction（扫描脚本已处理）。

## 判断 skill 是否值得装（来自管理经验）

- 教模型"怎么思考"的 skill 随模型能力提升价值下降，谨慎安装。
- 判断方法：同一任务分别在不使用/使用该 skill 下跑一次，对比质量、耗时、token 增量。
- 全局 skill 数量保持很少（当前 10 个已偏多，多为工具型可接受）；项目相关的放项目级 `.agents\skills`。

## 版本合并记录

- **taoci-letter-generator v1.2.0 合并版（2026-08-21）**：以 WorkBuddy 版为基（含 2026-07-14 套磁信 run 结构警告与修正表），并入 qwenworkcn/qoderworkcn 版独有的「陈述信 Para[3] 综测 96.25 模板修订」段。全机 6 份副本收敛为 1 份。旧副本备份于 `.skill-backup-20260821\`。
- **本 skill v2.0.0（2026-08-23）**：由布局记录升级为完整四步工作流，新增只读盘点脚本 `scripts\scan_agents_skills.py`。
- **software-copyright-materials v1.3（2026-08-24）**：从 GitHub 仓库 `Fokkyp/SoftwareCopyright-Skill` 完整安装到 `.agents\skills\software-copyright-materials\`。含 SKILL.md（11 步工作流 + 7 个人工门禁）、11 个 Python 脚本、`references/application_fields.md`、`vendor/docx-toolkit/`（含 env_check/setup/docx_preview/doc_to_docx 4 个 sh 脚本 + setup.ps1 + dotnet 完整项目：DocxToolkit.Cli + DocxToolkit.Core 含 Commands/OpenXml/Typography/Validation/Samples 共 40+ 个 .cs 文件 + DocxToolkit.slnx 解决方案）。安装方式：WebFetch 拉取 raw.githubusercontent.com 单文件 + Write 写入（GitHub 被墙无法 git clone）。
- **本 skill v2.1.0 大迁移（2026-08-28）**：参照成一C《分享一下我的skill管理经验》补齐 WorkBuddy 此前不到位的三块——① 把 `.qwenworkcn\skills` 下 29 个手装/自建 skill（自建学术组 4、academic 四件套、nature-* 19、browser-act、patent-disclosure）真身迁入全局库，qwenworkcn 原位建 29 条 skill 级 Junction，QwenWork 读取不受影响；② 全部加 `disable-model-invocation: true`，模型可见列表从 40 个收敛回 5 个（Qoder CN 已验证生效），高频 5 个保持可见；③ 新建 `~\.agents\catalog.json` 来源登记。同期清理：精简 3 个浏览器自动化 skill 只留 agent-browser-core（唯一 CLI 已装的），删过期备份 `.skill-backup-20260821`（7.2M）、2 个迁移标记文件、`.temp` 空目录。迁移前全量备份在 `.skill-backup-20260828\`（含 qwenworkcn 29 个 + 被精简的 2 个浏览器 skill）。
