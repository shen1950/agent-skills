---
name: workspace-hygiene
description: Use when 任务接近完成需要收尾，或项目目录里堆积了一次性脚本（patch_/probe_/fix/tmp 开头的 py、ps1、bat）、中间产物、截图、导出文件，或用户抱怨"项目文件夹乱七八糟""脚本堆得到处都是""清理一下目录"，或要把一次性脚本与可复用脚本分开、重建项目目录结构。也用于开工前确定临时文件该写到哪里。
---

# workspace-hygiene — 项目目录卫生

## 为什么需要

Agent 干活时会在项目根扔一堆一次性脚本和中间产物，干完就走。下次再来又是新的一批，
最后项目文件夹无法辨认：哪个是交付物、哪个是补丁、哪个能删，全靠考古。

根因不是懒，是**没给临时文件指定合法落点**。所以规矩只有一条：给"乱"留一个位置，
其余地方保持干净。

## 三条铁律

1. **一次性文件只落两个地方**：`<项目>/_scratch/<日期>/` 或 `temp/<agent>/<任务>/`。
   绝不在项目根直接创建 `patch_*.py`、`probe_*.py`、`fix*.ps1`、临时 `.md`/`.csv`/`.png`。
2. **收尾必过门禁**：任务结束前跑收尾命令，退出码不为 0 就是没收拾干净，继续收拾。
3. **移动不删除**：归档只搬位置并留 manifest，删除必须显式且只针对 `temp/`。

<!-- dotdir-junctions BEGIN -->
## 动文件之前先看它是不是 Junction（用户从 2026-11-22 起反复强调，2026-12-13 要求强制刻入）

`~` 下的 Agent 点目录（`.claude`、`.codex`、`.workbuddy`、`.zcode`、`.qoder`、`.agents`、`.cache`、`.npm` 等共 103 个）本体都在 `<数据盘>\AIHome\<同名>`，C 侧只是 Junction 联接。全文规则：`C:/Users/LENOVO/.agents/rules/dotdir-junctions.md`。

- **遍历会跟进联接**：`os.walk`、`Path.rglob`、`Get-ChildItem -Recurse` 默认都把 D 盘内容当成 C 侧文件列出来。归档、搬运、统计体积之前，先确认目标不是联接；`robocopy` 必须加 `/XJ`。
- **判断只能用** `os.lstat(p).st_file_attributes & 0x400`。`os.path.islink()`、`Path.is_symlink()` 对联接都返回 False。
- **删联接只删链**：`cmd /c rmdir "<联接>"`（不带 `/S`）或 `os.rmdir`。PowerShell 5.1 的 `Remove-Item -Recurse` 会穿透联接删掉 D 盘真实数据（2026-11-22 实际踩到）。Python 的 `shutil.rmtree` 在 3.13/3.14 上会拒绝作用在联接上，不会穿透。
- 是联接就不算 C 盘占用，不要当垃圾清理，不要删掉重建。留 C 的例外只有 `.ssh`、`.config`。
- 新装 Agent/工具要建点目录，先建在 `<数据盘>\AIHome\<名字>` 再 `mklink /J` 回 C，不要先建在 C。
<!-- dotdir-junctions END -->

## 落点判断（一个问句）

> 这东西我下周还会再跑一遍吗？

| 答案 | 位置 |
|---|---|
| 会，还要再跑 | `<项目>/scripts/`，并在该目录 README 里写清用途 |
| 不会，就是这次用 | `<项目>/_scratch/`（任务结束可整删） |
| 是给人看的成果 | `<项目>/output/` |
| 跨项目临时用 | `temp/<agent>/<任务>/` |
| 长期可复用的工具 | `tools/<工具名>/`（带 README） |

项目标准结构：

```
<项目>/
├── README.md / STATUS.md   ← 根目录只放这两个 + 配置与入口文件
├── scripts/                ← 可复用脚本
├── output/                 ← 交付物
├── _scratch/               ← 唯一可以乱的地方
└── src/ lib/ app/ ...      ← 业务代码，工具不碰
```

## 工具

工作区若有 `tools/workspace-hygiene/wsweep.py`，优先用它（纯标准库，`py -3` 直跑）：

```bash
py -3 tools/workspace-hygiene/wsweep.py scan                          # 体检，只读
py -3 tools/workspace-hygiene/wsweep.py check --project projects/xxx  # 门禁
py -3 tools/workspace-hygiene/wsweep.py sweep --project projects/xxx  # 看要动什么
py -3 tools/workspace-hygiene/wsweep.py sweep --project projects/xxx --apply
py -3 tools/workspace-hygiene/wsweep.py prune --days 30 --apply       # 清 temp
```

没有该工具时，降级为手工执行同样的顺序：先 `ls` 列出根目录文件 → 分类
（可复用/一次性/产物）→ 一次性移入 `_scratch/archive/<日期>/` → 产物移入 `output/`。
手工移动前先列出清单让用户确认。

## 门禁是基线增量模式

`check` 首次运行会把当前状况封存进 `.wsbaseline.json` 并判为通过，之后只对**新增**污染报警。
这样老项目不会一上线就全红。整理完一批跑 `check --update-baseline` 刷新基线销账。

`.wsbaseline.json` 是欠债清单，要保留；删掉它来"通过门禁"等于清空欠债记录，属于粉饰太平。

## 安全边界

- `archive` / `tidy` 只移动，不删除，`MANIFEST.json` 记录原路径、大小、sha1，可回溯
- 业务目录（`src/`、`lib/`、`app/`、`tests/`）里的脚本最高只到「待判定」，不自动移走
- vendored 运行时（`usage-runtime/python-3.x`、`site-packages`）一律跳过
- `prune` 只碰 `temp/`，带越界校验
- 破坏性操作默认 dry-run，必须显式 `--apply`
- **不要用 `--include-review`** 批量归档，那一档留给人判断

## 收尾检查清单

- [ ] 交付物都在 `output/`，不在根目录
- [ ] 一次性脚本已删或已归档
- [ ] 项目根只剩 README/STATUS 与配置入口文件
- [ ] `sweep --apply` 已跑，`check` 退出码为 0
- [ ] 项目 `STATUS.md` 更新了下一步

## 常见错误

- 把补丁脚本留在根目录"以后再删"——不会再有以后，下次只会有更多
- 把可复用脚本也塞进 `_scratch/`——下次找不到，只能重写一遍
- 一次性 `--apply` 全工作区——先按污染分排序，一批一批来，每批看一眼 manifest
- 用删除代替归档——归档留着 manifest，出问题能找回来；删除不能
