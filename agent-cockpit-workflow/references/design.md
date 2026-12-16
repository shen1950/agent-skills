# AgentCockpit 发布工作流设计

- 日期：2026-11-05
- 状态：已批准（2026-11-05）。执行版见技能根目录 `SKILL.md`；本文件不进入产品仓库
- 适用范围：在这台机器上参与 AgentCockpit 的所有 Agent 对话
- 关联文档：本技能 `SKILL.md`；产品仓库的 `CONTRIBUTING.md`、`docs/DEVELOPMENT.md`、`CHANGELOG.md`

> 2026-11-05 调整：工作流与设计文档不进入 AgentCockpit 产品仓库，执行版位于本机 `~/.agents/skills/agent-cockpit-workflow/SKILL.md`。文中出现的 `docs/WORKFLOW.md`、`docs/RELEASE.md` 等产品仓库内路径属于原设计草案，不再按该位置落地；自动化脚本和 CI 仍可在产品仓库实现。

## 1. 背景

### 1.1 现状证据

以下结论来自 2026-11-05 对本地 git 状态和 GitHub API 的实际核对。

| 环节 | 现状 | 直接后果 |
|---|---|---|
| 入库 | 88 个文件已修改未提交，68 个文件未跟踪；其中 19 个 Rust 源文件、14 个测试、9 个 `ui/` 文件没有进 git | 从仓库克隆或 CI 构建出来的包缺模块，本机能跑只是因为文件恰好在磁盘上 |
| 忽略规则 | `.gitignore` 第 9 行的 `bin/` 同时命中了 `src-tauri/src/bin/codex-shared-resume.rs` | 附带二进制的源码永远进不了仓库 |
| 版本号 | `package.json`、`package-lock.json`、`src-tauri/Cargo.toml`、`src-tauri/tauri.conf.json` 四处各有一份，当前都是 2.3.0，但没有脚本校验 | 下次漏改一处不会被发现 |
| 提交 | 最后一次提交是 2026-11-05 12:42，之后的功能都停留在工作区 | 任意一个提交都还原不出已经发布的东西 |
| 标签与 Release | 远端标签只到 `v2.2.0`，2.3.0 没有标签也没有 Release | README 让用户去 Releases 下载，但找不到 2.3.0 |
| 安装包 | `tauri.conf.json` 只配置了 nsis，但最近 9 个 Release 全部只挂便携 exe；`AgentCockpit-Setup.exe` 停在 v2.0.0 | README 承诺的安装包和事实不符 |
| 附带二进制 | `codex-shared-resume.exe` 只由 `deploy.ps1` 手工复制到主 exe 同目录，没有进入 Tauri 打包清单 | 安装版缺少该文件，共享会话功能直接失效 |
| CI | 没有 `.github/workflows` | 发布完全依赖本机，没有第二道独立构建 |
| 测试口径 | agsync 的 `test_cmd` 只有 `cargo test`；`tests/` 下 40 多个前端与 Python 用例需要人工挑 | “测过了”没有固定含义，回归依赖记忆 |
| 交接 | `HANDOFF.md` 已增长到 217 KB，按日期无限追加；`CHANGELOG.md` 维护质量较好 | 过程记录很多，但没有“该做未做”的闭环清单 |

### 1.2 根因

问题不是某一次粗心，而是缺少三个固定物：

1. **唯一版本源**：版本号散落在四个文件里，手工同步，没有校验。
2. **发布单**：从“改完”到“用户能下载”之间没有必须逐项完成的清单。
3. **分层验证的准入标准**：没有规定什么改动必须走浏览器、什么改动必须起本地 exe、什么改动必须由 CI 构建。

### 1.3 已确认的方向性决定

| 编号 | 决定 | 说明 |
|---|---|---|
| D1 | 共享工作区 + 主干开发 | 保持现有 agent-sync 单工作区模型，日常直接提交 `main`，只有发布冻结时创建 `release/x.y` 分支 |
| D2 | 正式发布包由 GitHub Actions 构建 | 发布物只从干净检出生成，本机编译结果不作为发布依据 |
| D3 | 发布方式三档 | `manual`、`auto`、`auto-prerelease`，由 tag 注解决定，默认 `manual` |
| D4 | 不处理历史积压 | 当前 88 个修改和 68 个未跟踪文件由维护者自行处理；本流程只新增规则、脚本和 CI |
| D5 | 不切换每 Agent 独立 worktree | 避免分裂 Rust 增量缓存，也避免重做 agent-sync 的共享编译锁 |
| D6 | 默认发布窗口为周五下午 | 没有用户可见变更时允许空过；紧急修复不受窗口限制 |

## 2. 目标与非目标

### 2.1 目标

1. 任何一个发布版本都能由“标签 + 干净检出”完整复现。
2. 版本号、CHANGELOG、标签、Release 四者始终一致。
3. 每次改动都有明确的验证等级和可查证据，不再用“我试过了”作为结论。
4. 新增测试不会被遗忘，未入库源码不能在发布时蒙混过关。
5. 发布方式可以按版本选择人工确认或自动公开，自动模式仍然要通过全部检查。
6. 多 Agent 并行时，提交只包含本任务的文件，不夹带别人的半成品。

### 2.2 非目标

1. 不引入代码签名证书。未签名带来的 SmartScreen 提示通过发布说明告知用户。
2. 不把 GUI 交互放进 CI。CI 只验证构建、文件齐全和静默安装，真实界面操作留在本机 L3。
3. 不自动决定版本号。MAJOR、MINOR、PATCH 由发布负责人判断。
4. 不重写 `HANDOFF.md`，也不清理历史内容。
5. 不实现 PR 机器人、自动合并或自动回滚。

## 3. 总体模型

整套流程有三道门和一个唯一出口。

```
开工门                合并门                      发布门                唯一出口
------                ------                      ------                --------
任务登记              分层验证 L0-L4              版本+清单+构建         tag -> CI -> Release
冲突检查     ---->    独立复核        ---->       机器检查全绿  ---->   draft 或自动公开
三行验收标准          CHANGELOG 条目              发布冻结              verify 后收尾
```

### 3.1 五个不变量

违反任意一条，发布流程即视为失败。

| 编号 | 不变量 | 检查点 |
|---|---|---|
| I1 | 发布物只能由 CI 从干净检出构建 | `release.yml` 的构建步骤 |
| I2 | 版本号只有一个源，其余三处由脚本同步 | `release.py check` |
| I3 | 每个用户可见变更都有 CHANGELOG 条目 | `release.py check` |
| I4 | 发布时不得存在未跟踪的源码文件 | `release.py check` 本地模式 |
| I5 | 只有发布负责人能打 tag、推 tag、公开 Release | 发布锁文件 + 分支权限 |

## 4. 角色与权限

| 角色 | 担任者 | 可以做 | 不可以做 |
|---|---|---|---|
| 实现者 Implementer | 每个改代码的 Agent 对话 | 修改已登记的文件、执行 L0/L1/L2、提交本任务文件、在 `[Unreleased]` 写 CHANGELOG | 打 tag、推 tag、修改版本号、`git add -A`、修改别人的任务文件 |
| 复核者 Verifier | 另一个对话或子 Agent，不能是实现者本身 | 只读代码、执行 L1/L2/L3、写验证报告、打回问题 | 直接修改源码、代替实现者提交 |
| 发布负责人 Release Captain | 维护者本人，或维护者指定的一个固定对话（如 `release-captain`） | 执行 `release.py bump/check/freeze/tag/verify`、推送 tag、核对 draft、发布 | 跳过检查、代替实现者改代码、同时存在两个负责人 |
| 维护者 | 项目所有者 | 最终决定版本级别、点发布、处理争议、配置 GitHub 设置 | 无 |

### 4.1 风险分级与独立复核

| 改动触及的内容 | 是否必须独立复核 |
|---|---|
| 账号档案、登录态、凭据、加密数据 | 必须 |
| 反向代理、端口 8788、上游请求、模型路由 | 必须 |
| 文件复制、删除、进程管理、安装升级 | 必须 |
| 账单、额度、签到等会对外发请求的逻辑 | 必须 |
| 纯文案、纯样式、纯文档、测试代码 | 不强制，实现者自证并留证据 |
| 版本号、打包配置、CI 配置 | 必须 |

## 5. 日常开发流程

### 5.1 开工

每个对话开始处理具体改动前，依次完成：

1. 固定身份：`export AGSYNC_OWNER=<本对话固定名>`，整个会话不换。
2. 看板：`agsync board`。
3. 登记：`agsync task new --title "一句话" --files <要改的文件>`。
4. 查冲突：`agsync conflicts --task-id <任务号>`。有重叠就换文件或等对方完成。
5. 在任务 `note` 里写三行：做什么、用户可见变化是什么、怎么验收。
6. 检查冻结：如果 `.agent-sync/RELEASE_FREEZE` 存在且未过期，只允许修发布阻断项，不接新功能。

### 5.2 完成定义 Definition of Done

一个任务只有同时满足以下七条才算完成：

1. 任务已登记，冲突已查，风险等级已判断。
2. 代码和对应测试已写；逻辑改动优先先写测试。
3. 按第 6 节矩阵完成了最低验证等级，并把命令和结果写进任务 `note`。
4. `CHANGELOG.md` 的 `## [Unreleased]` 下已有条目；内部改动标注“内部”。
5. 需要独立复核的改动，已由复核者出具结论。
6. 提交只包含本任务的文件，提交信息符合模板。
7. 按 agent-sync 状态机收尾，并写五行交接：改了什么、验证到哪级、没做什么、有什么风险、下一位从哪接手。

### 5.3 提交纪律

共享工作区只有一个 git 索引，提交纪律是防止夹带别人改动的关键。

1. 一次提交只做一个任务。
2. 只暂存任务登记的文件、本任务新增的测试、`CHANGELOG.md`。禁止 `git add -A` 和 `git add .`。
3. 使用 `tools/stage_task.py` 完成暂存和提交。该脚本会：
   - 获取 `.agent-sync/commit.lock`，拿不到就等待或退出；
   - 确认当前索引为空，索引里已有别人暂存的文件则中止；
   - 按任务文件清单执行 `git add -A -- <路径>`，允许删除；
   - 默认带上已修改的 `CHANGELOG.md`；
   - 打印本次提交的文件和仍未暂存的脏文件；
   - 按模板生成提交信息并提交；
   - 释放锁。
4. 提交信息模板：

```
<类型>(<范围>): <一句话说明>

原因：<为什么改>
影响：<用户可见变化或内部影响>
验证：<验证等级 + 命令 + 结果>
任务：<agsync 任务号>
```

类型限定为 `feat`、`fix`、`docs`、`test`、`refactor`、`chore`、`ci`。

5. 提交后立刻运行 `git status --short` 核对，确认没有把别人的文件带进来。

### 5.4 交接

- 任务交接写在任务文件的 `note` 里，五行以内。
- `HANDOFF.md` 只保留“当前状态、下一步、已知风险”，不再按日期追加长篇过程记录。
- 历史过程由 git 提交和 CHANGELOG 承担，不重复抄写。

## 6. 验证分级

### 6.1 五级定义

| 级别 | 名称 | 触发条件 | 执行内容 | 通过标准 | 证据 |
|---|---|---|---|---|---|
| L0 | 静态检查 | 每次改完一个逻辑单元，1 分钟内 | 对改动的 `ui/*.js` 执行 `node --check`；JSON/TOML 可解析；`git diff --check`；版本号一致性 | 命令全部返回 0 | 记录命令与结果到任务 note |
| L1 | 离线自动测试 | 每次提交前、每次 `agsync task ready` 前 | `agsync build`（cargo build + cargo test）、`npm run test:offline`、隐私扫描、许可报告 | 全部用例通过，无失败、无跳过 | `agsync build` 日志与测试汇总 |
| L2 | 浏览器 mock 验证 | 改动 `ui/` 下任意 CSS/JS/HTML，且不依赖 Tauri 运行时 | `python -m http.server 8899 --bind 127.0.0.1 --directory ui`，浏览器和 Playwright 都设置 `NO_PROXY=127.0.0.1,localhost`，mock.js 自动接管；检查白屏、console 报错、文本重叠、滚动跳变；940×620 与 1320×860 两个尺寸；关键交互点一遍 | 无 console error、无重叠、两个尺寸布局完整、交互可用 | 截图存入 `.agent-sync/<任务号>-evidence/` |
| L3 | 本机真机验证 | 触及 Rust 后端、Tauri API、进程/文件、账号档案、反代 8788、托盘、单实例、安装升级 | `agsync build` + `agsync deploy` 启动真实 exe；按功能选择对应冒烟脚本；核对标题栏版本号、PID、托盘、端口、目标流程 | 目标流程真实走通，日志无异常，版本号正确 | 脚本输出、PID、版本号、关键日志片段 |
| L4 | 发布候选验收 | 每个版本发布前一次 | CI 从干净检出构建；NSIS 静默安装到临时目录；断言主 exe 与 sidecar 都存在；便携 zip 解压后同样断言；校验和匹配 | 安装成功、文件齐全、zip 完整、SHA256 一致 | CI 日志与 Release 附件 |

### 6.2 改动类型到最低验证级别

| 改动内容 | L0 | L1 | L2 | L3 | L4 |
|---|---|---|---|---|---|
| README、文档、注释 | 必做 | 不必 | 不必 | 不必 | 跟随版本 |
| 只改 `ui/` 布局、文案、样式 | 必做 | 必做 | 必做 | 不必 | 跟随版本 |
| `ui/` 与后端数据契约（invoke 或返回结构） | 必做 | 必做 | 必做 | 必做 | 跟随版本 |
| Rust 后端、Windows 集成、反代、账号凭据 | 必做 | 必做 | 界面同时改动才做 | 必做 | 跟随版本 |
| 版本号、打包、依赖、安装升级 | 必做 | 必做 | 不必 | 必做 | 必做 |
| 测试代码本身 | 必做 | 必做 | 按被测对象 | 按被测对象 | 跟随版本 |

### 6.3 边界判定

- 改动同时包含界面和后端时，按两者中更高的等级执行。
- 只改 `ui/mock.js` 属于前端改动，按 L2 处理；但它会影响浏览器测试的可信度，必须跑 L1。
- 依赖升级即使没有业务代码改动，也按“打包与依赖”处理，必须 L3，发布前 L4。
- 只改测试代码不降低等级；测试本身必须能证明它测的对象真的变了。
- 文档改动如果改了安装步骤、下载地址、版本引用，发布前必须人工对照实际 Release 附件。

### 6.4 不能替代的结论

| 常见说法 | 为什么不算 |
|---|---|
| “浏览器 devtools 里看着没问题” | 没有覆盖窄窗、滚动位置和 console 报错，不算 L2 |
| “cargo test 过了” | 只证明单元逻辑，不证明真实 exe、账号和端口可用，不算 L3 |
| “本机编译出来的 exe 能跑” | 可能夹带未提交文件，不算 L4 |
| “上个版本也是这样” | 不能证明本次改动没有破坏安装或升级 |
| “截图看起来正常” | 截图不能替代命令输出和文件存在性断言 |

## 7. 测试清单与 CI

### 7.1 测试分档

`tests/` 下分两份清单：

- `tests/offline.txt`：不依赖真实账号、真实密钥、真实 app 实例的用例，CI 每次都跑。
- `tests/live.txt`：需要真机、真实密钥或真实账号的用例，只在 L3 人工执行。

清单每行是一条完整命令，工作目录为仓库根。示例：

```
node --test tests/proxy-fold-and-stats.test.cjs
node tests/gateway-routes.test.cjs
python tests/privacy-check.test.py
```

`tests/live.txt` 初始包含以下需要真实环境的脚本：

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

`tests/` 下所有匹配 `*.test.js`、`*.test.cjs`、`*.test.mjs`、`*.test.py` 的文件，加上 `paste-test.js`，必须出现在任一清单中。其余文件属于辅助脚本或人工入口，不参与覆盖检查。

### 7.2 离线测试入口

新增 `tests/run_offline.py`，行为如下：

1. 读取 `tests/offline.txt`，逐行执行。
2. 任一条失败立即停止，打印失败命令、退出码和最后 40 行输出。
3. 全部通过时打印总数和总耗时。
4. 支持 `--filter <子串>` 只跑匹配项，便于本地定位。
5. 不自行编译 Rust；Rust 测试由 `agsync build` 负责，避免抢锁。

`package.json` 增加脚本 `"test:offline": "python tests/run_offline.py"`。

### 7.3 覆盖检查

`release.py check` 会扫描测试目录，发现以下情况即失败：

- 新增了 `*.test.*` 文件但没有登记进任一清单。
- 同一文件同时出现在两份清单。
- 清单里引用的文件不存在。

### 7.4 持续集成工作流

`.github/workflows/ci.yml`：

- 触发：推送到 `main`、向 `main` 提 PR。
- 并发：同一分支新任务取消旧任务。
- 步骤：
  1. 检出代码。
  2. 安装 Node 22、稳定版 Rust，启用 Rust 缓存。
  3. `python tools/release.py check --ci`：版本一致性、CHANGELOG、测试清单、sidecar 配置、忽略规则。
  4. `python tests/privacy-check.test.py` 与 `python tests/license-report.test.py`。
  5. `cargo test --locked`，放在 `src-tauri` 目录执行。
  6. `npm run test:offline`。
  7. 对 `ui/` 下所有 JS 执行 `node --check`。
- 不在每次推送时执行 `tauri build`，避免每次十几分钟的打包开销；构建验证由 release 工作流负责。

## 8. 版本管理

### 8.1 唯一版本源

权威版本号放在 `src-tauri/tauri.conf.json` 的 `version` 字段，因为应用标题栏通过 `app.getVersion()` 读取它。

`release.py bump` 负责同步以下五处：

| 文件 | 字段 |
|---|---|
| `src-tauri/tauri.conf.json` | `version` |
| `package.json` | `version` |
| `package-lock.json` | 根级 `version` 和 `packages[""].version` |
| `src-tauri/Cargo.toml` | `[package].version` |
| `src-tauri/Cargo.lock` | `name = "agent-cockpit"` 那个包的 `version` |

脚本写完后用 `tomllib` 重新解析两个 TOML 文件，解析失败即中止。`Cargo.lock` 的修改只允许发生在本地包条目，不允许改动依赖版本。

### 8.2 语义化版本口径

| 级别 | 判定 |
|---|---|
| MAJOR | 数据目录或配置格式不兼容、需要用户手工迁移、删除已有功能、账号档案处理方式发生不兼容变化 |
| MINOR | 新增功能、新增 Agent 适配、新增用户可见页面或能力 |
| PATCH | 缺陷修复、文案调整、性能优化，且不新增功能 |

预发布版本只用于测试，格式为 `X.Y.Z-rc.N`，不作为正式 Release 的 latest。

### 8.3 CHANGELOG 约定

`CHANGELOG.md` 顶部固定保留 `## [Unreleased]`，分类沿用现有四项：

- **新增**
- **改进**
- **修复**
- **内部**

规则：

1. 实现者在任务完成前当场写条目，不等到发布时回忆。
2. 用户可见的写用户能看懂的结果，不写实现手段。
3. 纯内部改动写进“内部”，同样不能省略。
4. 一条条目只描述一个变化，不把多个修复塞进一句。
5. `release.py bump` 把 `## [Unreleased]` 改成 `## [X.Y.Z] — YYYY-MM-DD`，并在顶部插入新的空 `## [Unreleased]`。
6. Release 正文直接取该版本段落，不另写一份。

### 8.4 文档中的版本引用

- README 不写具体版本号，只链接 Releases 页面。
- 安装包和便携包的文件名包含版本号，用户能直接区分。
- 发布说明里的安装步骤必须与实际附件一致。

## 9. 发布流程

### 9.1 发布窗口与冻结

- 常规窗口：每周五下午，允许空过。
- 紧急修复：随时，但只允许 PATCH，且必须走 `release/x.y` 分支。
- 发布负责人在开始前写 `.agent-sync/RELEASE_CAPTAIN`，内容包含 owner、开始时间、目标 tag。
- 冻结：`python tools/release.py freeze --minutes 30` 写入 `.agent-sync/RELEASE_FREEZE`。
- 冻结期间所有 Agent 只能修发布阻断项；draft 核验通过或发布中止后才执行 `thaw`，避免中途需要重打 tag 时失去冻结。
- 负责人锁超过 2 小时自动视为过期，可被新的发布负责人接管。

### 9.2 分支模型

| 分支 | 用途 | 规则 |
|---|---|---|
| `main` | 日常开发主干 | 永远可构建；只进已完成任务；不 force push |
| `release/x.y` | 一个次版本线的发布冻结分支 | 在冻结时从 `main` 切出；只接受发布阻断修复；tag 打在该分支上 |
| `feat/*`、`fix/*` | 外部贡献者的 PR 分支 | 只用于 PR；合并后删除 |

发布公开后把 `release/x.y` 合回 `main`，保留该分支直到下一个次版本发布，供 PATCH 复用。合回完成后 tag 必须成为 `main` 的祖先，由 `release.py verify --final` 检查。

### 9.3 发布方式：由 tag 注解决定

tag 名保持 `vX.Y.Z`，模式写在注解消息里。

| 模式 | 打标签方式 | CI 行为 | 适用 |
|---|---|---|---|
| `manual`（默认） | `python tools/release.py tag --mode manual` | 构建、生成 draft，停下等人 | 大版本、有数据迁移、维护者不在场、首次演练 |
| `auto` | `python tools/release.py tag --mode auto` | 全部检查通过后自动公开 | 小修复、文案、风险已确认低 |
| `auto-prerelease` | `python tools/release.py tag --mode auto-prerelease` | 自动公开但标记为 pre-release，不占 latest | 想先让人试用，不改变正式下载 |

注解格式固定：

```
release mode=auto version=2.3.1 date=2026-11-05
```

CI 读取方式：

1. 检出时使用完整历史（`fetch-depth: 0`）。
2. 执行 `git tag -l --format='%(contents)' "$TAG"`。
3. 解析 `mode=(\w+)`；缺失或无法识别一律按 `manual` 处理。

硬约束：

1. `auto` 只省掉点击，不省检查。任何检查失败都会让工作流停在 draft。
2. 自动公开前，安装冒烟和附件断言必须已经通过。
3. Release 正文第一行写明“发布方式：manual / auto / auto-prerelease”，事后可审计。
4. 临时改变主意时，可在 Actions 页面手动运行 release 工作流，输入已有 tag，选择 `publish`，直接发布已生成的 draft，不需要删 tag 重推。

### 9.4 发布流水线

`.github/workflows/release.yml`：

- 触发：
  - 推送 `v*` 标签。
  - `workflow_dispatch`，输入 `tag` 和 `action`（`rebuild` 或 `publish`），以及 `dry_run` 开关。
- 并发：同一 tag 不取消正在进行的任务。
- 权限：`contents: write`。
- 步骤：

1. 检出代码，获取完整 tag 历史。
2. 解析 tag 注解，得到发布模式；`dry_run` 为真时强制按 `manual` 且不创建 Release。
3. `python tools/release.py check --tag "$TAG" --ci`。
4. 运行隐私扫描、许可报告、`cargo test --locked`、`npm run test:offline`。
5. `cargo build --release --bin codex-shared-resume`。
6. 执行 `tools/prepare-sidecar.ps1`，把 sidecar 复制为 `src-tauri/binaries/codex-shared-resume-x86_64-pc-windows-msvc.exe`。
7. `npx tauri build --bundles nsis`。
8. 把 NSIS 产物重命名为 `AgentCockpit-v$VERSION-setup.exe`。
9. 把主 exe 和 sidecar 打成 `AgentCockpit-v$VERSION-portable.zip`。
10. 生成 `SHA256SUMS.txt`。
11. NSIS 静默安装冒烟：安装到 `C:\cockpit-smoke`，断言主 exe 与 `codex-shared-resume.exe` 都存在。
12. 用 `release.py notes` 生成正文，创建 draft Release 并上传三个附件。
13. `manual` 模式到此结束；`auto` 和 `auto-prerelease` 在所有前置步骤成功后执行 `gh release edit --draft=false`，预发布模式额外加 `--prerelease`，随后运行 `release.py verify`，失败则重新置为 draft。
14. `publish` 手动动作跳过 5 到 12 步，直接发布已存在的 draft。

### 9.5 发布资产

| 资产 | 内容 |
|---|---|
| `AgentCockpit-vX.Y.Z-setup.exe` | NSIS 安装包 |
| `AgentCockpit-vX.Y.Z-portable.zip` | `AgentCockpit.exe` 与 `codex-shared-resume.exe` |
| `SHA256SUMS.txt` | 上面两个文件的 SHA256 |

GitHub 自动生成的源码 zip 和 tar 不算发布资产，也不在正文中承诺。

### 9.6 发布后核验

分两次核验，避免“还没合回 main”被误判为失败。

**公开后立即执行** `python tools/release.py verify vX.Y.Z`：

1. Release 存在，且不是 draft。
2. tag 名与版本号一致。
3. 三个附件都存在且大小大于 0。
4. `SHA256SUMS.txt` 中列出的文件与实际附件一致。
5. `auto-prerelease` 的 Release 带有预发布标记。
6. Release 正文第一行的发布方式与 tag 注解一致。

**合回 main 后执行** `python tools/release.py verify vX.Y.Z --final`：

7. tag 指向的提交是 `main` 的祖先。

立即核验 1 到 6 任一项失败，人工把 Release 转回 draft，修复后发 PATCH 版本。final 核验失败说明合回步骤没做，补合并即可，不改发布物。

### 9.7 回滚

| 时机 | 处理 |
|---|---|
| 尚未公开的 draft | 删除 draft 和未公开的 tag，修复后重新打 tag |
| 已经公开 | 不删除、不移动 tag；发新的 PATCH；在出问题的 Release 正文顶部加警示；保留旧版本附件供回退 |
| 本机部署回退 | 使用 `bin/` 下的 `.bak-*` 副本；只保留最近三个，避免无限堆积 |

数据兼容性要求：任何会改变配置或数据目录格式的版本，必须带迁移逻辑，并在 L4 中验证“旧版安装后升级到新版，数据仍在”。

### 9.8 热修复

1. 从现有 `release/x.y` 切出修复，或从上一个 tag 创建 `release/x.y`。
2. 只修改阻断问题，不做顺手重构。
3. 版本号按 PATCH 递增。
4. 走完整的 release 工作流。
5. 发布后把分支合回 `main`，确保修复不会在下一个版本丢失。

## 10. 历史问题到机制的映射

| 历史问题 | 对应机制 | 在哪一步被发现 |
|---|---|---|
| 源码没入库，本机能跑但别人编不过 | CI 从干净检出构建；`release.py check` 禁止未跟踪源码 | 推送 tag 时 |
| `bin/` 规则误伤 sidecar 源码 | `.gitignore` 改为 `/bin/`；`check` 用 `git check-ignore` 验证必需源码未被忽略 | 本地 check 与 CI |
| 版本号漏改一处 | 唯一版本源 + `release.py bump/check` | 每次提交的 CI |
| 修复没写说明 | CHANGELOG 当场写 + 提交模板强制“原因/影响/验证” | 合并门 |
| 编译没带 sidecar | `externalBin` + `prepare-sidecar.ps1` + 安装冒烟断言 | 发布构建 |
| 版本更新没发布 | tag 触发 draft 或自动公开；`release.py verify` 核验 | 发布后 |
| 安装包承诺和事实不符 | 每版固定产出安装包与便携包，发布检查单核对 README | 发布前 |
| 测试靠记性挑 | 测试清单 + 覆盖检查 | 每次 CI |
| 多 Agent 提交互相夹带 | `stage_task.py` 精确暂存 + 提交锁 | 提交时 |
| 分支对不齐 | 主干开发 + 只在发布期使用 `release/x.y` + 发布后合回 | 发布流程 |

## 11. 自动化组件契约

### 11.1 `tools/release.py`

| 命令 | 行为 | 失败条件 |
|---|---|---|
| `check` | 本地发布前检查；默认要求工作区干净 | 有未提交改动、未跟踪源码、版本不一致、CHANGELOG 缺段落、测试清单不覆盖、必需源码被忽略、sidecar 配置缺失 |
| `check --ci` | CI 模式，跳过工作区干净检查，其余相同 | 同上 |
| `check --tag vX.Y.Z` | 额外校验 tag 已存在、指向当前提交、名称与版本一致 | tag 不存在、不指向当前提交、或与版本不符 |
| `check --fast` | 只做版本一致性、JSON/TOML 解析、JS 语法检查 | 任一解析或语法失败 |
| `bump major\|minor\|patch` | 计算新版本，同步五处，重排 CHANGELOG，输出变更摘要 | 工作区不干净、`[Unreleased]` 为空 |
| `freeze --minutes N` / `thaw` | 写入或删除 `.agent-sync/RELEASE_FREEZE` | 已有未过期冻结由其他负责人持有 |
| `tag --mode manual\|auto\|auto-prerelease` | 先跑不带 tag 的基础检查，再创建带注解的 tag；`--push` 时推送 | 基础检查失败、冻结不存在、tag 已存在、负责人锁被他人持有 |
| `notes vX.Y.Z` | 输出该版本的 CHANGELOG 段落和固定 footer | 找不到段落或段落为空 |
| `verify vX.Y.Z [--final]` | 通过 GitHub API 核验 Release 与附件；`--final` 额外检查 tag 是否为 `main` 祖先 | 任一项不符 |
| `jscheck` | 对 `ui/` 下所有 JS 执行 `node --check` | 任一语法错误 |

所有命令以中文输出 `PASS` 或 `FAIL` 行和原因，退出码 0 表示通过，非 0 表示失败。

### 11.2 `tools/stage_task.py`

| 参数 | 作用 |
|---|---|
| `--task <id>` | 指定任务，允许使用唯一前缀；省略时取 `AGSYNC_OWNER` 最新处于 editing 或 ready 的任务 |
| `--type`、`--scope`、`--summary` | 生成提交信息 |
| `--add <path>` | 追加任务登记之外的文件，例如新增测试 |
| `--dry-run` | 只打印将暂存的文件，不提交 |
| `--keep-lock` | 调试用，保留提交锁 |

行为约束：

1. 索引非空时中止，防止覆盖别人暂存的内容。
2. 只暂存任务 `files:` 列表、`--add` 指定项和 `CHANGELOG.md`。
3. 使用 `git add -A -- <路径>`，允许任务内删除文件。
4. 提交前打印文件清单和 diff 统计，提交后打印 `git status --short`。
5. 提交锁 `.agent-sync/commit.lock` 以独占方式创建，超过 60 秒视为过期。

### 11.3 打包配置

`src-tauri/tauri.conf.json` 的 `bundle` 增加：

```json
"externalBin": ["binaries/codex-shared-resume"]
```

`tools/prepare-sidecar.ps1` 负责：

1. 解析 `rustc -vV` 得到 host triple，默认 `x86_64-pc-windows-msvc`。
2. 确认 `src-tauri/target/release/codex-shared-resume.exe` 存在。
3. 创建 `src-tauri/binaries/`。
4. 复制为 `codex-shared-resume-<triple>.exe`。
5. 脚本正文保持纯 ASCII，避免 PowerShell 5.1 编码问题。

`.gitignore` 增加 `src-tauri/binaries/*.exe` 和 `release-assets/`，保留 `.gitkeep` 让目录存在。

### 11.4 规则文档

| 文件 | 改动 |
|---|---|
| `AGENTS.md` | 增加发布纪律、提交纪律、验证矩阵摘要、冻结检查、角色权限；链接 `docs/RELEASE.md` |
| `docs/RELEASE.md` | 新增：完整发布手册、检查单、三种模式、回滚、热修复、GitHub 一次性设置 |
| `docs/DEVELOPMENT.md` | 测试章节改为指向 `npm run test:offline` 和验证矩阵，删除手工挑用例的表述 |
| `CONTRIBUTING.md` | 增加 PR 必须通过 CI、发布只由维护者执行、新增测试必须登记清单 |
| `CHANGELOG.md` | 增加 `## [Unreleased]` 和条目约定 |

### 11.5 GitHub 一次性设置

由维护者在仓库设置中完成，写入 `docs/RELEASE.md`：

1. Actions 允许运行工作流。
2. 对 `v*` 标签建立规则，禁止删除和移动。
3. 不开启“必须通过 PR 才能推送 main”，因为项目采用共享工作区直接提交；CI 状态作为信号使用。
4. 不在仓库密钥中存放任何账号凭据；发布只需要默认 `GITHUB_TOKEN`。

## 12. 边界与已知限制

| 限制 | 影响 | 处理 |
|---|---|---|
| 没有代码签名 | Windows 可能提示“未知发布者” | 发布正文固定写明，不承诺消除 |
| CI 不能做 GUI 交互 | 真实窗口、托盘、登录流程只能在 L3 验证 | L3 保留为发布准入条件 |
| 共享工作区只有一个 git 索引 | 两个 Agent 同时提交存在竞争 | `stage_task.py` 提交锁 + 索引非空中止 |
| 标签模式依赖负责人遵守 | 手写轻量标签会退回 manual | `release.py tag` 是唯一支持路径；CI 对缺失注解按 manual 处理 |
| 首次 CI 构建可能失败 | 未入库源码和锁文件不同步会在 CI 暴露 | 这正是流程要抓的问题；由维护者清完积压后转绿 |
| Rust 构建耗时 | release 工作流单次约 15 到 25 分钟 | 启用 Rust 缓存；不在每次推送时打包 |
| Playwright 依赖 Chrome | 无 Chrome 的机器跑不了部分 L2 用例 | CI 使用 windows-latest 自带 Chrome；本机缺 Chrome 时先安装 |

## 13. 验收标准

以下条件全部满足，视为流程落地成功。

1. `git check-ignore src-tauri/src/bin/codex-shared-resume.rs` 返回非零，源码不再被忽略。
2. 在干净工作区执行 `python tools/release.py check` 返回 0；存在未跟踪源码或版本不一致时返回非零并列出原因。
3. `npm run test:offline` 在 CI 和本机都能独立跑完，失败时打印失败命令。
4. 新增一个未登记的 `*.test.cjs` 文件时，`release.py check` 失败并指出文件名。
5. 版本号只改 `tauri.conf.json` 时，CI 失败并指出另外四处不一致。
6. `dry_run` 发布演练能产出安装包、便携 zip 和校验和，且不创建 Release。
7. `manual` 模式推 tag 后只出现 draft，附件三个齐全，`release.py verify` 在公开前按预期报告 draft。
8. 人工公开后 `release.py verify vX.Y.Z` 返回 0。
9. 静默安装后目标目录同时存在主 exe 和 `codex-shared-resume.exe`。
10. 发布正文第一行的发布方式与 tag 注解一致。

## 14. 实施阶段

1. **清障与打包**：修正 `.gitignore`，增加 `externalBin`，新增 `prepare-sidecar.ps1`。
2. **本地闸门**：实现 `release.py`、`stage_task.py`、测试清单与 `run_offline.py`，补 package 脚本。
3. **规则与手册**：更新 `AGENTS.md`、`docs/RELEASE.md`、`DEVELOPMENT.md`、`CONTRIBUTING.md`、`CHANGELOG.md`。
4. **持续集成**：新增 `ci.yml` 和 `release.yml`。
5. **演练**：先 dry-run，再走一次 `manual` 的完整 draft 流程并核验，最后删除演练 Release；连续一次真实 `manual` 发布成功后，才允许使用 `auto`。

演练的前置条件：`src-tauri/src/bin/codex-shared-resume.rs` 以及所有被功能引用的未跟踪源码必须已由维护者提交进仓库。否则 CI 从 tag 检出的代码编不出 sidecar，dry-run 会按预期失败，这不是流程问题，是积压未清。

## 15. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 维护者未清积压时 CI 一直红 | `ci.yml` 先落地但暂不作为强制门；发布门独立，`release.yml` 从 tag 检出，只受 tag 内容影响 |
| NSIS 静默安装在某些 Windows 版本上行为不同 | 使用无空格安装路径；安装断言作为发布阻断项；失败时保留日志并人工复现 |
| 自动发布绕过了人的判断 | 默认 manual；auto 必须由负责人显式在 tag 注解中选择；所有检查先行 |
| Agent 忘记写 CHANGELOG | `release.py check` 在发布前拦截空 `[Unreleased]`；任务完成定义里列为必做 |
| 提交锁被异常进程占用 | 60 秒过期；`--keep-lock` 仅调试使用；锁文件写入 owner 与时间便于排查 |
| 测试清单与实际用例漂移 | 覆盖检查在每次 CI 执行；新增测试不登记直接失败 |

## 16. 决策记录

| 编号 | 决定 | 日期 |
|---|---|---|
| D1 | 共享工作区 + 主干开发，发布期才用 `release/x.y` | 2026-11-05 |
| D2 | 正式包由 GitHub Actions 构建 | 2026-11-05 |
| D3 | 发布方式由 tag 注解三选一，默认 manual | 2026-11-05 |
| D4 | 历史积压由维护者自行处理，流程只新增文件与三个零件修复 | 2026-11-05 |
| D5 | 不切换独立 worktree | 2026-11-05 |
| D6 | 常规发布窗口为周五下午，允许空过 | 2026-11-05 |