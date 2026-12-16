#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盘点本机多个 Agent 的 skill 分布：目录、大小、Junction 状态、跨 Agent 重名。

只读扫描，不修改任何文件。用法：
    python scan_agents_skills.py          # 控制台报告
    python scan_agents_skills.py --json   # 额外输出 JSON（供后续处理）
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
ATTR_REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT (junction/symlink)

# 已知 Agent 用户级 skills 根（只看 <root>/skills 这一层，不深入 builtin/插件缓存）
KNOWN_ROOTS = [
    ".agents", ".claude", ".codex", ".workbuddy",
    ".qoderworkcn", ".qwenworkcn", ".trae-cn",
    ".qoder", ".qoder-cn", ".qodersec", ".qoderwork", ".catpaw",
    ".opencode", ".cursor", ".gemini", ".windsurf", ".qwen", ".zcode",
    ".config/agents",
]


def is_reparse(p: Path) -> bool:
    """判断路径是否为 Junction/符号链接（Windows reparse point）。"""
    try:
        return bool(os.stat(p, follow_symlinks=False).st_file_attributes & ATTR_REPARSE)
    except (OSError, AttributeError):
        return False


def real_size(p: Path) -> int:
    """目录真实字节大小（junction 目标内容正常计入一次）。"""
    total = 0
    for f in p.rglob("*"):
        try:
            if os.path.isfile(f):
                total += os.stat(f).st_size
        except OSError:
            pass
    return total


def fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n}B"
    if n < 1024 * 1024:
        return f"{n/1024:.0f}K"
    return f"{n/1024/1024:.1f}M"


def junction_target(p: Path) -> str:
    try:
        return os.readlink(p).replace("\\\\?\\", "")
    except OSError:
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            handle = ctypes.windll.kernel32.CreateFileW(
                str(p), 0, 1, None, 3, 0x02000000, None)
            ctypes.windll.kernel32.GetFinalPathNameByHandleW(handle, buf, 1024, 0)
            return buf.value.replace("\\\\?\\", "")
        except Exception:
            return "?"


def scan_root(root_rel: str):
    """扫描一个 Agent 的 <root>/skills，返回该根的信息。"""
    skills_dir = HOME / root_rel / "skills"
    if not skills_dir.exists():
        return None
    info = {
        "root": root_rel,
        "skills_dir": str(skills_dir),
        "dir_is_junction": is_reparse(skills_dir),
        "skills": [],   # {name, is_junction, target, size, has_skill_md}
        "loose_files": [],
    }
    if info["dir_is_junction"]:
        info["junction_target"] = junction_target(skills_dir)
    for entry in sorted(skills_dir.iterdir()):
        try:
            if entry.is_file():
                info["loose_files"].append(entry.name)
                continue
            if not entry.is_dir():
                continue
            s = {
                "name": entry.name,
                "is_junction": is_reparse(entry),
                "has_skill_md": (entry / "SKILL.md").exists(),
                "size": real_size(entry),
            }
            if s["is_junction"]:
                s["target"] = junction_target(entry)
            info["skills"].append(s)
        except OSError as e:
            info["skills"].append({"name": entry.name, "error": str(e)})
    return info


def main():
    roots = []
    for rel in KNOWN_ROOTS:
        r = scan_root(rel)
        if r:
            roots.append(r)

    # 跨 Agent 重名（skills 目录本身是 Junction 的，其条目视为共享，不算真实副本）
    by_name = {}
    for r in roots:
        shared_root = r["dir_is_junction"]
        for s in r["skills"]:
            if s.get("has_skill_md"):
                by_name.setdefault(s["name"], []).append(
                    {"root": r["root"], "junction": shared_root or s.get("is_junction", False)}
                )

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"== Agent Skill 盘点报告 {now} ==")
    print(f"主机目录: {HOME}\n")

    real_total = 0
    for r in roots:
        if r["dir_is_junction"]:
            tag = "Junction→" + r.get("junction_target", "?")
            own_size = 0  # 内容已计入真实目标根
        else:
            tag = "真实目录"
            own_size = sum(s.get("size", 0) for s in r["skills"] if not s.get("is_junction"))
            real_total += own_size
        n = len([s for s in r["skills"] if s.get("has_skill_md")])
        print(f"[{tag}] ~\\{r['root']}\\skills — {n} 个 skill，独占 {fmt_size(own_size)}")
        for s in r["skills"]:
            jt = f" (Junction→{s['target']})" if s.get("is_junction") else ""
            flag = "" if s.get("has_skill_md") else " [无SKILL.md，非skill目录]"
            print(f"    - {s['name']}{jt}{flag} {fmt_size(s.get('size', 0))}")
        for f in r["loose_files"]:
            print(f"    - {f} [散文件]")
        print()

    print("== 跨 Agent 重名 skill ==")
    unified_lib = [x for x in by_name.items() if any(i["root"] == ".agents" for i in x[1])]
    for name, locs in sorted(by_name.items()):
        if len(locs) < 2:
            continue
        desc = ", ".join(
            f"{i['root']}({'link' if i['junction'] else '真实'})" for i in locs
        )
        if any(i["root"] == ".agents" for i in locs):
            status = "已统一" if all(
                i["junction"] or i["root"] == ".agents" for i in locs
            ) else "存在未链接的真实副本，需处理"
        else:
            status = "市场/程序管理，保持原位（或按需统一）"
        print(f"  {name}: {desc} → {status}")
    print(f"\n统一库成员: {len(unified_lib)} 个；其余重名见上。")

    print(f"\n== 汇总 ==\n真实独占总占用: {fmt_size(real_total)}（Junction 共享部分不重复计入）")

    if "--json" in sys.argv:
        out = HOME / ".agents" / "skills-scan-report.json"
        out.write_text(json.dumps({"generated": now, "roots": roots}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON 报告: {out}")


if __name__ == "__main__":
    main()
