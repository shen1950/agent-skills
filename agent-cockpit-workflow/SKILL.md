---
name: agent-cockpit-workflow
description: AgentCockpit 的开发与发布工作流：L0-L4 验证分级、提交纪律、CHANGELOG、版本唯一源、三档发布与发布检查单。当在 AgentCockpit 项目中开发、审查、提交或发布时使用。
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

# AgentCockpit 开发与发布工作流

- 生效日期：2026-11-05
- 位置：本机 `~/.agents/skills/agent-cockpit-workflow/`，不进入 AgentCockpit 产品仓库
- 适用范围：在这台机器上参与 AgentCockpit 的所有 Agent 对话
- 效力：本文件是完整规则；产品仓库的 `AGENTS.md` 只保留构建与部署协作规则
- 设计理由与完整决策记录：`references/design.md`

## 0. 当前执行状态

工作流分两部分落地：规则立即生效，自动化工具按阶段补齐。在工具补齐之前，按本节的“当前做法”执行，不得因为脚本不存在就跳过检查。

| 项目 | 状态 | 当前做法 |
|---|---|---|
| 分层验证 L0 到 L4 | 立即生效 | 按第 4 节人工执行，证据写进任务 note |
| 提交纪律 | 立即生效 | 按第 5 节手工暂存，禁止 `git add -A` |
| CHANGELOG 条目 | 立即生效 | 按第 6 节当场写入 `[Unreleased]` |
| 版本号同步 | 立即生效 | 按第 7.1 节手工核对五处 |
| 发布 tag 三模式 | 立即生效 | 按第 7.5 节手工创建带注解的 tag |
| 冻结与发布锁 | 立即生效 | 按第 9 节手工创建文件 |
| `tests/offline.txt`、`tests/live.txt`、`run_offline.py` | 尚未建立 | 按第 8 节人工分档执行；runner 落地后改为强制清单 |
| `tools/release.py`、`tools/stage_task.py` | 尚未建立 | 按第 7.6 节人工检查单替代 |
| GitHub Actions 工作流 | 尚未建立 | 发布前必须在本机做“干净克隆构建 + 安装验收”，见第 7.6 节 |

工具落地后，本文会同步更新，删除对应的“当前做法”并换成命令。规则本身不变。

## 1. 五个不变量

违反任意一条，本次发布即视为失败。

1. 发布物只能从干净检出构建。本机带着未提交文件的编译结果不能作为发布包。
2. 版本号只有一个源：`src-tauri/tauri.conf.json`。其余四处必须与它一致。
3. 每个用户可见变更必须在 `CHANGELOG.md` 里有条目。
4. 发布时不允许存在未跟踪的源码文件。
5. 只有发布负责人能打 tag、推 tag、公开 Release。

## 2. 角色与权限

| 角色 | 担任者 | 可以做 | 不可以做 |
|---|---|---|---|
| 实现者 | 每个改代码的 Agent 对话 | 改已登记的文件、跑 L0/L1/L2、提交本任务文件、写 CHANGELOG | 打 tag、推 tag、改版本号、`git add -A`、改别人的任务文件 |
| 复核者 | 另一个对话或子 Agent，不能是实现者自己 | 只读代码、跑 L1/L2/L3、出结论、打回问题 | 直接改源码、代替实现者提交 |
| 发布负责人 | 维护者本人或指定的固定对话（如 `release-captain`） | 改版本号、创建冻结、打 tag、推 tag、核对发布物、发布 | 跳过检查、代替实现者改代码 |
| 维护者 | 项目所有者 | 决定 MAJOR/MINOR/PATCH、点发布、处理争议 | 无 |

必须独立复核的改动：账号档案与凭据、反向代理与 8788、文件复制删除与进程管理、账单额度签到等会对外发请求的逻辑、版本号与打包配置、CI 配置。纯文案、纯样式、纯文档、测试代码允许实现者自证，但证据必须留下。

## 3. 开工与完成定义

### 3.1 开工

1. 固定身份：`export AGSYNC_OWNER=<本对话固定名>`，整个会话不换。
2. 看板：`agsync board`。
3. 登记：`agsync task new --title "一句话" --files <要改的文件>`。
4. 查冲突：`agsync conflicts --task-id <任务号>`。有重叠就换文件或等对方完成。
5. 在任务 note 写三行：做什么、用户可见变化是什么、怎么验收。
6. 查冻结：`.agent-sync/RELEASE_FREEZE` 存在且未过期时，只允许修发布阻断项，不接新功能。

### 3.2 完成定义

一个任务同时满足以下七条才算完成：

1. 任务已登记，冲突已查，风险等级已判断。
2. 代码和对应测试已写。
3. 按第 4 节完成了最低验证等级，命令和结果写进任务 note。
4. `CHANGELOG.md` 的 `[Unreleased]` 下已有条目，内部改动标注“内部”。
5. 需要独立复核的改动已有复核结论。
6. 提交只包含本任务的文件，提交信息符合第 5 节模板。
7. 按 agent-sync 状态机收尾，并写五行交接：改了什么、验证到哪级、没做什么、有什么风险、下一位从哪接手。

## 4. 验证分级

### 4.1 五级定义

| 级别 | 名称 | 什么时候必须做 | 做什么 | 通过标准 |
|---|---|---|---|---|
| L0 | 静态检查 | 每次改完一个逻辑单元 | 改动的 JS 执行 `node --check`；JSON/TOML 可解析；`git diff --check`；版本号一致性 | 命令全部返回 0 |
| L1 | 离线自动测试 | 每次提交前、每次标 ready 前 | `agsync build`（cargo build + cargo test）；本次改动涉及的 `tests/` 用例；隐私扫描和许可报告在发布前必跑 | 无失败、无跳过 |
| L2 | 浏览器 mock 验证 | 改了 `ui/` 下任意 CSS/JS/HTML，且不依赖 Tauri 运行时 | 起本地静态服务，mock.js 接管；查白屏、console 报错、文本重叠、滚动跳变；940×620 和 1320×860 各看一遍；关键交互点一遍 | 无 console error、无重叠、两个尺寸布局完整、交互可用 |
| L3 | 本机真机验证 | 碰了 Rust 后端、Tauri API、进程或文件、账号档案、反代 8788、托盘、单实例、安装升级 | `agsync build` + `agsync deploy` 起真实 exe；按功能挑冒烟脚本；核对标题栏版本号、PID、托盘、端口、目标流程 | 目标流程真实走通，日志无异常，版本号正确 |
| L4 | 发布候选验收 | 每个版本发布前一次 | 干净克隆构建；安装包安装到临时目录；断言主 exe 和 sidecar 都在；便携包解压后同样断言；校验和匹配 | 安装成功、文件齐全、zip 完整、SHA256 一致 |

L2 的具体命令：

```bash
python -m http.server 8899 --bind 127.0.0.1 --directory ui
```

浏览器和 Playwright 都要设置 `NO_PROXY=127.0.0.1,localhost`，否则本机 `http_proxy` 会劫持回环请求。截图存到 `.agent-sync/<任务号>-evidence/`。

### 4.2 改动类型到最低验证级别

| 改动内容 | L0 | L1 | L2 | L3 | L4 |
|---|---|---|---|---|---|
| README、文档、注释 | 必做 | 不必 | 不必 | 不必 | 跟随版本 |
| 只改 `ui/` 布局、文案、样式 | 必做 | 必做 | 必做 | 不必 | 跟随版本 |
| `ui/` 与后端数据契约 | 必做 | 必做 | 必做 | 必做 | 跟随版本 |
| Rust 后端、Windows 集成、反代、账号凭据 | 必做 | 必做 | 界面同时改动才做 | 必做 | 跟随版本 |
| 版本号、打包、依赖、安装升级 | 必做 | 必做 | 不必 | 必做 | 必做 |
| 测试代码本身 | 必做 | 必做 | 按被测对象 | 按被测对象 | 跟随版本 |

同时包含界面和后端时，按更高的等级执行。依赖升级按“打包与依赖”处理，发布前必须 L4。

### 4.3 不能替代验证的说法

| 说法 | 为什么不算 |
|---|---|
| “浏览器 devtools 里看着没问题” | 没覆盖窄窗、滚动位置和 console 报错，不算 L2 |
| “cargo test 过了” | 不证明真实 exe、账号和端口可用，不算 L3 |
| “本机编译出来的 exe 能跑” | 可能夹带未提交文件，不算 L4 |
| “上个版本也是这样” | 不能证明本次没有破坏安装或升级 |

## 5. 提交纪律

共享工作区只有一个 git 索引，提交纪律是防止夹带别人改动的关键。

1. 一次提交只做一个任务。
2. 只暂存任务登记的文件、本任务新增的测试、`CHANGELOG.md`。禁止 `git add -A` 和 `git add .`。
3. 暂存前确认索引为空。执行 `git diff --cached --name-only`，有内容就停下，先弄清是谁的。
4. 用显式路径暂存：`git add -A -- <路径1> <路径2>`。允许任务内删除文件。
5. 提交后立刻 `git status --short` 核对，确认没有夹带别人的改动。
6. 提交信息模板：

```
<类型>(<范围>): <一句话说明>

原因：<为什么改>
影响：<用户可见变化或内部影响>
验证：<验证等级 + 命令 + 结果>
任务：<agsync 任务号>
```

类型限定为 `feat`、`fix`、`docs`、`test`、`refactor`、`chore`、`ci`。

## 6. CHANGELOG 约定

`CHANGELOG.md` 顶部固定保留 `## [Unreleased]`，分类沿用现有四项：新增、改进、修复、内部。

1. 实现者在任务完成前当场写条目，不等到发布时回忆。
2. 用户可见的写用户能看懂的结果，不写实现手段。
3. 纯内部改动写进“内部”，同样不能省略。
4. 一条只描述一个变化，不把多个修复塞进一句。
5. 发布时把 `[Unreleased]` 改成 `## [X.Y.Z] — YYYY-MM-DD`，并在顶部插入新的空 `[Unreleased]`。
6. Release 正文直接取该版本段落，不另写一份。

## 7. 版本与发布

### 7.1 唯一版本源

权威版本号在 `src-tauri/tauri.conf.json` 的 `version` 字段，因为界面标题通过 `app.getVersion()` 读取它。

每次改版本必须同步五处：

| 文件 | 字段 |
|---|---|
| `src-tauri/tauri.conf.json` | `version` |
| `package.json` | `version` |
| `package-lock.json` | 根级 `version` 和 `packages[""].version` |
| `src-tauri/Cargo.toml` | `[package].version` |
| `src-tauri/Cargo.lock` | `name = "agent-cockpit"` 那个包的 `version` |

同步后手工核对五处完全一致，再提交。

### 7.2 版本级别

| 级别 | 判定 |
|---|---|
| MAJOR | 数据目录或配置格式不兼容、需要用户手工迁移、删除已有功能、账号档案处理方式发生不兼容变化 |
| MINOR | 新增功能、新增 Agent 适配、新增用户可见页面或能力 |
| PATCH | 缺陷修复、文案调整、性能优化，且不新增功能 |

### 7.3 发布窗口

- 常规窗口：每周五下午，允许空过。
- 紧急修复：随时，但只允许 PATCH。
- 冻结：发布负责人创建 `.agent-sync/RELEASE_CAPTAIN` 和 `.agent-sync/RELEASE_FREEZE`。
- 冻结持续到发布物核验通过或发布中止，不因为 tag 打完就解除。
- 负责人锁超过 2 小时视为过期，可被新的发布负责人接管。

### 7.4 分支规则

| 分支 | 用途 | 规则 |
|---|---|---|
| `main` | 日常开发主干 | 永远可构建；只进已完成任务；不 force push |
| `release/x.y` | 一个次版本线的发布冻结分支 | 冻结时从 `main` 切出；只接受发布阻断修复；tag 打在该分支上；保留下一个次版本发布前，供 PATCH 复用 |
| `feat/*`、`fix/*` | 外部贡献者 PR | 合并后删除 |

发布公开后把 `release/x.y` 合回 `main`，确认 tag 已成为 `main` 的祖先。

### 7.5 发布方式：由 tag 注解决定

tag 名保持 `vX.Y.Z`，模式写在注解里：

```
release mode=auto version=2.3.1 date=2026-11-05
```

| 模式 | 命令 | 行为 | 适用 |
|---|---|---|---|
| `manual`（默认） | `git tag -a vX.Y.Z -m "release mode=manual version=X.Y.Z date=YYYY-MM-DD"` | 只生成草稿，停下来等人 | 大版本、有数据迁移、维护者不在场、首次演练 |
| `auto` | 注解写 `mode=auto` | 全部检查通过后自动公开 | 小修复、文案、风险已确认低 |
| `auto-prerelease` | 注解写 `mode=auto-prerelease` | 自动公开但标记为预发布，不占 latest | 先让人试用，不影响正式下载 |

硬约束：

1. `auto` 只省掉点击，不省检查。任何检查失败都必须停在草稿。
2. 发布正文第一行写明“发布方式：manual / auto / auto-prerelease”，事后可审计。
3. 缺失注解或无法识别的注解一律按 `manual` 处理。

### 7.6 发布前检查单

自动化工具和 CI 落地前，发布负责人逐条手工完成并留证：

1. `git status --short` 为空。`.agent-sync/` 等被忽略文件不算。
2. `git ls-files --others --exclude-standard` 在 `src-tauri/src`、`ui`、`tools`、`tests`、`docs` 下没有源码残留。
3. 第 7.1 节五处版本号一致。
4. `CHANGELOG.md` 的 `[Unreleased]` 非空，且每个条目说清用户可见结果。
5. `agsync build` 通过；本次改动涉及的测试全部通过；隐私扫描和许可报告通过。
6. 本次所有改动类型对应的 L2、L3 证据齐全。
7. 干净克隆构建：把当前提交克隆到仓库外的新目录，在该目录完成 release 构建和打包，确认不会因为缺文件失败。
8. 安装包装到临时目录，确认主 exe 和 `codex-shared-resume.exe` 都在；便携包解压后同样确认。
9. 生成并核对 SHA256。
10. 创建带注解的 tag，推送。
11. 在 GitHub 创建草稿 Release，上传安装包、便携包、校验和；按模式决定是否转为公开。
12. 公开后核对正文、附件、版本号和发布方式。
13. 把 `release/x.y` 合回 `main`。
14. 解除冻结和发布锁。

### 7.7 发布后与回滚

| 时机 | 处理 |
|---|---|
| 尚未公开的草稿 | 删除草稿和未公开的 tag，修复后重打 |
| 已经公开 | 不删除、不移动 tag；发新的 PATCH；在出问题的 Release 正文顶部加警示；保留旧版本附件 |
| 本机部署回退 | 使用 `bin/` 下的 `.bak-*` 副本；只保留最近三个 |

任何会改变配置或数据目录格式的版本，必须带迁移逻辑，并在 L4 中验证“旧版安装后升级到新版，数据仍在”。

### 7.8 热修复

1. 从现有 `release/x.y` 切出修复，或从上一个 tag 创建 `release/x.y`。
2. 只修阻断问题，不顺手重构。
3. 版本号按 PATCH 递增。
4. 走完整的发布前检查单。
5. 发布后合回 `main`，确保修复不会在下一个版本丢失。

## 8. 测试分档

`tests/` 下的用例分两类：

- 离线用例：不依赖真实账号、真实密钥、真实 app 实例。每次提交前和 CI 都要跑。
- 真机用例：需要真机、真实密钥或真实账号。只在 L3 人工执行。

以下脚本当前属于真机用例，未建立清单前按此列表识别：

```
python tests/gateway-live.py
python tests/usage-live-probe.py
python tests/usage-rate-live.py
python src-tauri/scripts/test-shared-resume.py
powershell -NoProfile -File tests/check-chatgpt.ps1
powershell -NoProfile -File tests/check-rate.ps1
powershell -NoProfile -File tests/check-trend-scroll.ps1
powershell -NoProfile -File tests/check-usage.ps1
powershell -NoProfile -File tests/check-windows-shell.ps1
powershell -NoProfile -File tests/chatgpt-desktop-smoke.ps1
powershell -NoProfile -File tests/restart-tray-smoke.ps1
powershell -NoProfile -File tests/zcode-quota-probe.ps1
```

其余 `tests/*.test.*` 和 `tests/paste-test.js` 属于离线用例。在 `run_offline.py` 落地前，至少执行 `powershell -NoProfile -File tests/check-gateway.ps1` 和本次改动直接涉及的用例；runner 落地后“全量”才按清单强制执行。

新增测试必须同时登记进离线或真机清单。`tests/offline.txt`、`tests/live.txt` 建立后，未登记的新测试视为缺失。

## 9. 冻结与发布锁

| 文件 | 内容 | 规则 |
|---|---|---|
| `.agent-sync/RELEASE_CAPTAIN` | owner、开始时间、目标 tag | 同一时刻只能有一个 owner；超过 2 小时视为过期 |
| `.agent-sync/RELEASE_FREEZE` | owner、开始时间、过期时间、原因 | 存在且未过期时，所有 Agent 只修发布阻断项 |

发布负责人开始发布前创建两个文件，发布物核验通过或发布中止后删除。看到冻结文件的 Agent 必须先确认自己的改动是否属于发布阻断项，不属于就停下。

## 10. 禁止事项

1. 禁止直接 `cargo build`、`cargo test`、`npx tauri build` 绕过 agsync。
2. 禁止 `git add -A`、`git add .`。
3. 禁止实现者自己打 tag、推 tag、修改版本号。
4. 禁止在冻结期间开始新功能。
5. 禁止把本机数据、日志、`.bak-*`、账户信息提交进仓库或放进 Release 附件。
6. 禁止用“本机能跑”代替干净克隆验收。
7. 禁止发布空 `[Unreleased]` 对应的版本。
8. 禁止在已经公开的版本上删除或移动 tag。

## 11. 自动化落地后的替换关系

| 自动化组件 | 落地后替代 |
|---|---|
| `tools/release.py check` | 第 7.6 节第 1 到 5 步的人工核对 |
| `tools/release.py bump` | 第 7.1 节手工同步五处 |
| `tools/release.py freeze` / `thaw` | 第 9 节手工创建和删除文件 |
| `tools/release.py tag` | 第 7.5 节手工创建注解 tag |
| `tools/release.py verify` | 第 7.7 节的发布后人工核对 |
| `tools/stage_task.py` | 第 5 节手工暂存 |
| `tests/offline.txt` + `run_offline.py` | 第 8 节人工挑用例 |
| `.github/workflows/ci.yml` | 每次推送的离线测试与版本检查 |
| `.github/workflows/release.yml` | 第 7.6 节第 7 到 11 步的构建、打包、草稿 Release |

自动化组件的设计细节见 `references/design.md` 第 11 节。
