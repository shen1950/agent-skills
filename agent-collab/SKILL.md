---
name: agent-collab
description: >
  跨 Agent 共享记忆与子 Agent 派工（CLI：agenthub）。

  Use when: 用户要求把本次工作的结论/偏好沉淀给其他 Agent 或"记住这件事"；
  查询其他 Agent 是否做过/知道某事、跨工具找回上下文；把子任务派给 codex/claude
  并行或借助其能力执行；跨 Agent 交接（handoff）。会话结束前有重要未沉淀结论时也应使用。
---

<!-- windows-chromium-account-lockout BEGIN -->
## Windows 浏览器启动硬规则（2026-11-18 用户要求）

本机曾因 Agent 反复启动 Chrome/Chromium 新配置，累计 Windows 错误登录而锁定账户，导致正确 PIN 不可用（0xC0000234）。所有 Chrome、Edge、Chromium、Playwright、Puppeteer、agent-browser、browser-act、CDP/MCP 及测试脚本的浏览器启动均适用：

- 启动前必须阅读 `C:/Users/LENOVO/.agents/rules/windows-chromium-account-lockout.md`，先确认是复用还是新启动。
- 禁止循环、并发或短时间反复创建全新浏览器配置。优先复用任务专用浏览器进程；首次启动持久化配置也可能增加失败计数。
- 新启动路径必须核对 Security 4625/4740 基线并做至多一次受控验证；出现新增浏览器失败就停止后续启动、保留证据并告知用户。无日志读取权限不代表没有失败，不得盲目重试。
- 不得自动尝试 Windows PIN/密码，不得以放宽锁定策略、删 NGC、清 TPM、关闭 Hello 或防护来通过测试。换 Edge/Chromium 版本也必须验证。
- 多 Agent 共享同一 Windows 账户计数，不能各自计算“还没到 10 次”。派发浏览器任务时必须传递本规则。
- 规则落盘不代表测试代码已修复，也不保证运行中的会话立即重载。
<!-- windows-chromium-account-lockout END -->

<!-- dotdir-junctions BEGIN -->
## C 盘 dot 目录 Junction 硬规则（2026-11-22 用户要求，2026-12-13 用户要求强制刻入，动 `~` 前必读）

`~` 下的 Agent 点目录（`.claude`、`.codex`、`.workbuddy`、`.zcode`、`.qoder`、`.agents`、`.cache`、`.npm` 等共 103 个）**本体都在 `<数据盘>\AIHome\<同名>`**，C 侧只是 Junction 联接。C 盘是系统盘，只放系统；Agent 的 `.xxx` 目录一律放 D 盘、原位留联接。用户已为此反复强调多次，不再接受"不知道有这回事"。

- 动任何 `~\.<xxx>` 之前，必须先读 `C:/Users/LENOVO/.agents/rules/dotdir-junctions.md`，并先判断它是不是联接（`(Get-Item 路径 -Force).Attributes -band [IO.FileAttributes]::ReparsePoint`）。
- 是联接 → 数据在 D，不算 C 盘占用。禁止当 C 盘垃圾清理，禁止删掉重建，禁止在 C 侧新建同名真实目录。
- 新装 Agent/工具要建点目录时，默认建在 `<数据盘>\AIHome\<名字>` 再 `mklink /J` 回 C，不要先建在 C。
- 遍历会跟进联接：`os.walk`、`Path.rglob`、`Get-ChildItem -Recurse` 默认都把 D 盘内容当成 C 侧文件列出来，清理脚本遍历用户目录前必须先检测 ReparsePoint 并跳过。`robocopy` 必须加 `/XJ`。
- 删联接只删链：`cmd /c rmdir "<联接>"`（不带 /S）或 `os.rmdir`。PowerShell 5.1 的 `Remove-Item -Recurse` 会穿透联接删掉 D 盘真实数据（2026-11-22 实际踩到）。Python `shutil.rmtree` 在 3.13/3.14 上会拒绝作用在联接上，不会穿透。
- 判断是不是联接只能用 `os.lstat(p).st_file_attributes & 0x400`；`os.path.islink()`、`Path.is_symlink()` 对联接都返回 False。
- 留在 C 的例外只有 `.ssh`、`.config`。发现别的点目录变成真实目录 = 联接失效，按故障处理并告知用户。
- 派发涉及文件系统任务的子 Agent 时必须传递本规则。规则落盘不代表运行中的会话立即重载。
<!-- dotdir-junctions END -->

# AgentHub — 多 Agent 共享记忆 + 子 Agent 派工

所有能跑命令行的 Agent（Qoder / Codex / WorkBuddy / QwenWork / Claude Code / ZCode …）
共用一个记忆库（`~/.agenthub/memory.sqlite`），入口是 PATH 上的 `agenthub` 命令。

## 分层：先想清楚这条该进哪一层

记忆不是一个大池子，是四层，越靠下越具体、越优先：

| 层 | 是什么 | 怎么进去 |
|---|---|---|
| **L0 硬规则** | 必须无条件遵守的铁律（部署流程、破坏性操作前置条件） | `--pin --scope global --key <稳定键>` |
| **L1 输出偏好** | 只管形式（语气、字数、表格、字体），不改事实 | `agenthub mem style --write "..."` |
| **L2 项目上下文** | 单个项目的决定与坑 | `--project <项目名>`（在 git 仓库里默认自动归） |
| **L3 相关记忆** | 其余结论与原生原文，按查询检索 | 默认 |

冲突时：L2 覆盖 L0 的事实判断；L1 只约束形式；与当前任务直接冲突时以任务为准并说明。
**写之前先问一句：这条是全机器通用的规矩，还是这个项目的？** 选错层，别的 Agent 要么被无关规则干扰，要么在需要时看不到。

## 写共享记忆（完成有价值的工作后）

```bash
agenthub mem write "结论一句话" --agent 产品名 --kind note --topic 主题 --tags 标签1,标签2
```

- kind 可选 note（默认）/ decision（决定）/ fact（事实）/ handoff（交接）/ digest（摘要，别手写）。
- 一条只写一件事，写结论和坑，不写流水账；目标是让其他 Agent 不必重新摸索。
- 内容为 `-` 时从 stdin 读，适合长文本。
- 典型时机：装好/修好某个工具、发现用户重要偏好、项目关键决定、可复用的命令或路径。

分层与覆盖的开关：

```bash
# 项目层的结论（在 git 仓库里写会自动归到仓库名，不用手填）
agenthub mem write "改 ui/ 必须重新 agsync build" --kind fact --project AgentCockpit

# 硬规则：置顶 = 每次 context 都必带，不依赖关键词命中
agenthub mem write "覆盖前先比 def/class 集合，防回退" --kind fact --scope global --pin \
  --key rule.agenthub.deploy

# 同一个 key 再写一条 = 新覆盖旧：旧条自动标作废，不会再被注入（历史仍可 --all 查）
agenthub mem write "覆盖前先比 def/class 集合 + 顶层常量 + diff -w -B" --kind fact \
  --scope global --pin --key rule.agenthub.deploy
```

- `--key` 是"这条结论的身份证"。会反复修订的规则一定带上它，否则旧版本会一直躺在库里
  和新版本一起被检索出来。
- `--pin` 要克制：只给真正的硬规则。置顶的东西每次对话都占预算，堆多了等于没重点。
- `--supersede <id>` 手动作废某条旧记忆（没有 key 可用时）。

## 查共享记忆

```bash
agenthub mem search "关键词" [--agent qoder-cn] [--since 30d] [--all]
agenthub mem context "本次任务想干什么"          # 分层装配，直接贴进提示词
agenthub mem layers                             # 看四层各自多少条、谁置顶、多少已作废
agenthub mem list [-n 15] / stats / read <id>
```

- `mem context` 不再是一次检索取 top-N，而是**四段装配**：L0 硬规则 → L1 输出偏好 →
  L2 当前项目 → L3 检索结果。前两段不依赖关键词，所以规则和偏好不会因为用词不同而整段消失。
  项目名默认按当前目录最近的 `.git` 根推断，也可 `--project` 指定或 `AGENTHUB_PROJECT` 覆盖。
- 中文 1–2 字也能查（自动退回子串匹配）；一整句自然语言查不到时会拆 3 字块退化重查。
- 默认已过滤「被新结论覆盖的旧条」和「已进摘要的原生切块」；排查旧结论用 `--all`。
- 各产品的原生记忆 md 在**每次查询前已自动增量同步**（45s 节流），不用也不该手动去改那些原生记忆文件；
  `agenthub mem sync` 只是手动补跑一次。同步哪些文件由 `~/.agenthub/sources.json` 决定，见下节。
- 查询结果末尾会附「过程原文」链接：把这条结论接回 AgentFind 里那场真实对话（点开可再一键跳回那个应用）。
  AgentFind 没在运行时这段会安静地不出现，不是出错。

## 输出偏好层（L1）

```bash
agenthub mem style                       # 看当前生效的偏好
agenthub mem style --write "中文回复；结论先行；对比用表格"   # 写一份（全局置顶）
```

事实源是 `~/.agents/style.md`，改文件后重跑 `--write` 即可（`--supersede <旧id>` 作废旧版）。
用户的语气/格式要求写这里，不要写成普通 note —— 普通 note 要检索命中才会被看到。

## 压缩旧条目（蒸馏）

```bash
agenthub mem digest --days 7            # 先看会压成什么（不落库）
agenthub mem digest --days 7 --write    # 落库成 digest，并把原条目标「已入摘要」
```

被标「已入摘要」的条目默认不再参与检索与注入（`--all` 仍可查），所以是降噪不是销毁。
攒到几十条零碎结论、检索开始变吵的时候跑一次。

## 派工给子 Agent

```bash
agenthub call claude "任务描述" --cwd D:\某项目 --mem 相关关键词
agenthub call codex  "任务描述" --cwd D:\某项目 --mem 相关关键词 --write
agenthub agents        # 看谁可派
agenthub log [-n 10] / log --show <id>   # 派工记录与完整输入输出
```

- `--mem 关键词`：派工前自动检索共享记忆注入子 Agent 提示词（子 Agent 因此知道
  其他 Agent 沉淀的背景），强烈建议带上。
- codex 默认只读沙箱，`--write` 才允许改文件；claude 默认拒绝工具调用，`--yolo`
  才跳过权限确认。只给确实需要的权限。
- 默认超时 900s，`--timeout` 可调；超时会强杀整棵进程树并记录退出码 124。
- 派工有成本和延迟：小任务、查资料、纯问答自己做完即可；需要另一种能力或真并行时再派。
- 每次派工自动写一条 dispatch 记忆进共享库，其他 Agent 能看到"谁派了什么、结果如何"。

## 接入新 Agent（本机装了个新产品之后）

共享库对各产品是**只读同步、绝不回写**，所以新 Agent 想吃别人的记忆必须主动查；三条路由省事到麻烦：

1. **命令行**（任何能跑 shell 的产品，零改动）：`agenthub mem search "关键词"` / `agenthub mem context "本次任务"`。
   在它的系统提示词里加一句"开工前先跑 `agenthub mem context`"就够了。
2. **共用 skill**：本 skill 在 `~/.agents/skills/agent-collab`。把新产品的 skills 目录 junction 到
   `~/.agents/skills` 即自动读到（`cmd /c mklink /J "<产品的skills目录>" "<用户目录>\.agents\skills"`；
   目录里已有内容要先合并再链，别覆盖）。
3. **指令文件**：往它的 `AGENTS.md` / `CLAUDE.md` 里加同样那一行。

反过来，把新 Agent 的原生记忆收进池子——**先跑一次扫描，它会列出没接入的源**：

```bash
agenthub mem source scan            # 只报告
agenthub mem source scan --fix      # 一次接入全部并同步
agenthub mem source list            # 现有源 + 各自命中文件数
agenthub mem source add <产品> "<相对home的glob>"   # 手动补一条（如记忆不在常见形状里）
agenthub mem source rm <产品或glob>  # 删掉；该产品的原生记忆同时清出共享库
```

- 扫描只认这些形状：`memory|memories|awareness/**/*.md`、`projects/*/memory/*.md`、
  `automations/*/memory.md`，以及产品目录根上的 `MEMORY/AGENTS/CLAUDE/USER/IDENTITY/SOUL.md`；
  判重按**实际命中的文件**，已有规则的超集不会被重复登记。
- 结果写进 `~/.agenthub/sources.json`，改完即生效，不需要改代码或重装。
- 新产品**对话**不用管：AgentFind 按形状自动发现（jsonl 目录结构 / sqlite 表集合），认不出会在首页点名。
- 卸载某产品后：它的源不再命中文件，下次 sync 自动把它的原生记忆清出共享库（自己写的 note 保留）。
- 记忆不是 md 的产品（sqlite / json / jsonl 形态）目前**同步不到**，`mem source scan` 也扫不出来；
  需要时得为它单独写解析器，别用 `source add` 硬塞非 md 文件（会被后缀白名单挡掉）。

