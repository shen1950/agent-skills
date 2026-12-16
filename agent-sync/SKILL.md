---
name: agent-sync
description: Use when 项目根存在 .agent-sync/ 目录，或同一项目有多个对话/多个 Agent 并行修改代码并需要编译、测试、部署（Rust/Tauri 等编译耗时项目尤其适用），或需要把多对话的改动合并成一批编译部署、避免互相踩踏和重复编译。
---

# agent-sync — 多对话协同编译部署

## Overview

多条对话并行改同一个项目时，编译/测试/部署是共享资源：各自编一遍浪费几分钟到几十分钟，部署还会互相覆盖。本协议把每个对话的改动登记成独立任务文件，编译部署串行化、改动合并成批次，一次编完所有人就绪的活。状态全在项目根 `.agent-sync/` 纯文件里，入口是 `agsync` 命令。

## 何时遵守

```
项目根有 .agent-sync/ 目录吗？
 ├─ 有 → 你必须遵守本协议全部铁律，没有例外。
 └─ 没有 → 只有你一个对话在改时照常工作；一旦要并行多开，先 agsync init。
```

## 铁律

1. **动工前登记**：改任何代码前 `agsync task new --title "一句话" --files 要改的文件`，再跑 `agsync conflicts --task-id 任务号` 查和别人重不重叠。重叠就换文件或等对方 done。
2. **改完标记**：`agsync task ready`。没标 ready 的改动不会被编进去，等于白干。
3. **编译只走 agsync**：任何编译、测试必须 `agsync build`，**禁止直接 cargo build / cargo test / npm run build**。它会拿锁、宽限等待、把全部就绪任务一次编完。
4. **部署只走 agsync**：`agsync deploy`。它会做部署前检查和收尾归档。
5. **会话开始定身份**：`export AGSYNC_OWNER=<本对话固定名>`（Windows cmd 用 `set`），整个会话不许换。

## 命令速查

| 命令 | 作用 |
|---|---|
| `agsync board` | 看板：谁在改什么、锁在谁手里、最近编译结果 |
| `agsync init [--preset cockpit]` | 项目根初始化（驾驶舱项目用 cockpit 预置） |
| `agsync task new --title "..." --files a.rs b.rs` | 登记任务（editing） |
| `agsync task ready [任务号]` | 标就绪，等下一批编译 |
| `agsync task edit [任务号]` / `task done [任务号]` | 回到编辑中 / 收尾归档 |
| `agsync task list --mine` / `task show 任务号` | 看自己的任务 / 任务详情 |
| `agsync conflicts --task-id 任务号` | 开工前查文件重叠 |
| `agsync build` | 编译+测试批次（锁→宽限等待→清扫→归因） |
| `agsync build --progress` | 同上，只打关键行+15s 心跳，**Agent 调用一律用这个** |
| `agsync deploy` | 部署（锁→部署前检查→部署→收尾） |
| `agsync gc` | 清理僵尸任务和过期锁 |

命令不在 PATH 时用 `python ~/.agents/skills/agent-sync/bin/agsync.py` 代替。更多参数看 `agsync <子命令> --help`。

## 调用方式铁律（Agent 尤其注意）

**禁止给 `agsync build` / `agsync deploy` 接 `| grep | head` 这类会提前关管道的管道。**

```bash
# ❌ 错误：head 收满就关管道 → agsync 的 print 抛 BrokenPipeError → 进程退出
#    → finally 没执行 → 编译锁不释放、cargo/rustc 变孤儿进程继续烧 CPU，
#    界面上就是"一直停滞不动但 CPU 在跑"
agsync build 2>&1 | grep -E "^error" | head -10

# ✅ 正确：用 --progress，工具自己只打关键行 + 每 15s 一条心跳
agsync build --progress

# ✅ 需要完整输出时直接读日志，别靠管道筛
tail -f .agent-sync/logs/$(ls -t .agent-sync/logs/ | head -1)
```

`--progress` 去掉了 warning 噪音（只累计条数），保留 `Compiling / Finished / error / test result / -->` 与心跳。Rust 全量 LTO 单单元编译静默几分钟是常态，心跳每 15s 报一次「仍在跑 · 已 Ns · 最近一行」，界面因此不会看起来像死机。

`agsync` 自身已对管道断裂做了兜底（即使被 `| head` 截断也不会中断批次或留下锁），但那只是安全网，不是推荐用法。

## 任务状态机

```
editing → ready → verifying → built → done（归档 history/）
                ↘ build-failed（你的文件出现在编译/测试报错里）
```

- 编译失败后**先读自己任务文件的 error: 段**。报错指向你的文件 → 修你的；报错与你无关 → 你的任务已自动退回 ready，别去动别人的文件，等对方修。
- 编译成功后任务变 built，等 `agsync deploy` 统一部署后 done 归档。项目没配部署命令则直接 done。
- 宽限期（默认 60s）内标 ready 的对话能赶上本批，来不及就下批。不要为赶批次催别人。

## AgentCockpit 项目专属

初始化用 `agsync init --preset cockpit`。部署前除 config 里的检查外，你必须逐条确认：

1. **实例竞态**：`pre_deploy_cmd` 会查有没有多个驾驶舱实例在跑；超过一个就中止部署，先去关掉多开的。
2. **8788 自托管陷阱**：驾驶舱窗口和 8788 反代是同一个进程。如果你当前会话的模型正挂在 8788 上，部署换 exe 就是杀掉自己的模型。先确认会话模型不在 8788 上再部署。
3. **零停机换件**：模板 deploy.ps1 走"改名运行中的 exe + 拷入新 exe + 重启"流程，改好里面的路径再用。

## 红旗 — 想绕过时 STOP

| 理由 | 现实 |
|---|---|
| "那个 .agent-sync 目录只是同步元数据，不用管" | 它就是协同协议本体，里面是别的对话正在干的活；忽略它 = 把别人改一半的代码编进去 |
| "我就直接 cargo build 一下" | 你编进去的是别人改到一半的代码，还可能和正在编译的对话撞车；批次里你的改动也没登记 |
| "就我一个人在改，不用登记" | 另一个对话可能已经开始但没登记；`board` 一看便知，别猜 |
| "改完再补登记也一样" | conflicts 查的是登记在案的文件，事后补登查不出你改时别人也在改 |
| "等宽限那几十秒是浪费时间" | 一个 Rust 编译几分钟，宽限换来的是别人不用再编一遍，净省 |
| "别人的任务状态没更新，我帮它改" | 任务归 owner 所有，跨对话改任务文件会互相覆盖 |
| "失败归因没指到我，但肯定是我引起的" | 以报错文件路径为准，先修自己的，别把别人的任务改坏 |

**违反铁律的编译部署，和没改代码一样是失败。**
