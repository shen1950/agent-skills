#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agsync - 多对话协同同一项目的编译/部署批次编排（零依赖单文件）。

协议核心：项目根 .agent-sync/ 纯文件状态。每个对话把自己的工作登记为
tasks/<id>.md 独立任务文件（互不覆写），编译部署必须经由本工具串行化，
就绪任务被清扫进同一批编译，节省重复编译时间。
"""
import argparse
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SYNC_DIR_NAME = ".agent-sync"
DEFAULT_CONFIG = {
    "build_cmd": None,
    "test_cmd": None,
    "deploy_cmd": None,
    "pre_deploy_cmd": None,
    "grace_wait_s": 60,
    "active_window_s": 600,
    "lock_wait_s": 600,
    "lock_stale_s": 7200,
    "zombie_after_s": 86400,
}
STATUSES = ("editing", "ready", "verifying", "built", "build-failed", "done")


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def now_stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def fail(msg):
    print(f"[agsync] 错误：{msg}", file=sys.stderr)
    sys.exit(1)


def find_root(start=None):
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isdir(os.path.join(d, SYNC_DIR_NAME)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def sync_dir(root):
    return os.path.join(root, SYNC_DIR_NAME)


def load_config(root):
    p = os.path.join(sync_dir(root), "config.json")
    if not os.path.exists(p):
        return dict(DEFAULT_CONFIG)
    with open(p, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    base = dict(DEFAULT_CONFIG)
    base.update(cfg)
    return base


def owner_name(args):
    o = getattr(args, "owner", None) or os.environ.get("AGSYNC_OWNER")
    if not o:
        fail("没有会话标识：请用 --owner 或环境变量 AGSYNC_OWNER 指定（每个对话固定一个名字，如 qoder-win-3）")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", o):
        fail(f"owner 只能含字母数字_.-，当前值：{o!r}")
    return o


# ---------- 任务文件 ----------

def task_path(root, tid):
    return os.path.join(sync_dir(root), "tasks", tid + ".md")


def parse_task(text):
    t = {}
    lines = text.splitlines()
    i = 0
    mode = "header"
    t["files"] = []
    t["note"] = ""
    t["error"] = ""
    while i < len(lines):
        line = lines[i]
        if mode == "header":
            if line.startswith("files:"):
                mode = "files"
            elif line == "note:":
                mode = "note"
            elif line == "error:":
                mode = "error"
            elif ":" in line:
                k, v = line.split(":", 1)
                t[k.strip()] = v.strip()
        elif mode == "files":
            s = line.strip()
            if s.startswith("- "):
                t["files"].append(s[2:].strip())
            elif ":" in line and line.endswith(":"):
                mode = "header"
                i -= 1
            elif line == "note:":
                mode = "note"
            elif line == "error:":
                mode = "error"
            elif s:
                fail(f"任务文件格式错误（files 列表）：{line!r}")
        elif mode == "note":
            if line == "error:":
                mode = "error"
            else:
                t["note"] += line + "\n"
        elif mode == "error":
            t["error"] += line + "\n"
        i += 1
    return t


def serialize_task(t):
    out = []
    for k in ("title", "owner", "status", "created", "updated", "build"):
        if t.get(k):
            out.append(f"{k}: {t[k]}")
    out.append("files:")
    for f in t.get("files", []):
        out.append(f"  - {f}")
    if t.get("note", "").strip():
        out.append("note:")
        out.append(t["note"].rstrip("\n"))
    if t.get("error", "").strip():
        out.append("error:")
        out.append(t["error"].rstrip("\n"))
    return "\n".join(out) + "\n"


def write_task(root, tid, t):
    t["updated"] = now_iso()
    p = task_path(root, tid)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(serialize_task(t))
    os.replace(tmp, p)


def read_task(root, tid):
    p = task_path(root, tid)
    if not os.path.exists(p):
        fail(f"任务不存在：{tid}")
    with open(p, "r", encoding="utf-8") as f:
        return parse_task(f.read())


def all_tasks(root):
    d = os.path.join(sync_dir(root), "tasks")
    out = []
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".md"):
            continue
        tid = name[:-3]
        try:
            with open(os.path.join(d, name), "r", encoding="utf-8") as f:
                t = parse_task(f.read())
        except Exception:
            t = {"title": "(读取失败)", "owner": "?", "status": "broken"}
        t["id"] = tid
        t["mtime"] = os.path.getmtime(os.path.join(d, name))
        out.append(t)
    return out


def new_task_id(owner):
    return f"{owner}-{now_stamp()}-{secrets.token_hex(2)}"


def archive_task(root, tid, prefix=""):
    src = task_path(root, tid)
    if not os.path.exists(src):
        return
    dst = os.path.join(sync_dir(root), "history", prefix + tid + ".md")
    i = 1
    while os.path.exists(dst):
        dst = os.path.join(sync_dir(root), "history", f"{prefix}{tid}.{i}.md")
        i += 1
    shutil.move(src, dst)


# ---------- 锁 ----------

def lock_path(root, kind):
    return os.path.join(sync_dir(root), kind + ".lock")


def _pid_alive(pid):
    """判断锁里记的 pid 是否还活着。跨平台，且对权限不足等情况保守返回 True
    （宁可当成活着，也不要误抢别人正在用的锁）。"""
    if not isinstance(pid, int) or pid <= 0:
        return True
    if os.name == "nt":
        # 不用 tasklist：中文系统的输出是 GBK，"PID eq" 匹配靠本地化字样不可靠。
        # OpenProcess 拿句柄才是权威判断，ERROR_INVALID_PARAMETER(87)=进程不存在。
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if h:
            # 句柄能拿到但可能是僵尸，再确认一次退出码
            code = ctypes.c_ulong()
            got = k32.GetExitCodeProcess(h, ctypes.byref(code))
            k32.CloseHandle(h)
            if got and code.value == 259:  # STILL_ACTIVE
                return True
            return False
        err = k32.GetLastError()
        if err == 87:  # ERROR_INVALID_PARAMETER：没有这个 pid
            return False
        if err == 5:   # ERROR_ACCESS_DENIED：存在但没权限，视为活着
            return True
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return True


def lock_holder_info(root, kind):
    """读锁并附带 pid 存活判断。返回 dict 或 None。"""
    p = lock_path(root, kind)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            h = json.load(f)
    except Exception:
        return {"owner": "?", "pid": None, "age_s": 0, "alive": True}
    h["age_s"] = time.time() - os.path.getmtime(p)
    h["alive"] = _pid_alive(h.get("pid"))
    return h


def acquire_lock(root, kind, owner, stale_s, wait_s, reason=""):
    """返回 True 拿到锁；wait_s<=0 时不等待。"""
    p = lock_path(root, kind)
    deadline = time.time() + wait_s if wait_s > 0 else 0
    while True:
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"owner": owner, "pid": os.getpid(), "since": now_iso(),
                           "reason": reason}, f, ensure_ascii=False)
            return True
        except FileExistsError:
            holder = "?"
            info = lock_holder_info(root, kind)
            if info:
                holder = info.get("owner", "?")
                age = info.get("age_s", 0)
                # ① 持有者进程已经不在了 → 锁一定是死的，立刻抢，别等 stale
                if not info.get("alive", True):
                    print(f"[agsync] {kind}.lock 的持有者（{holder}, pid {info.get('pid')}）"
                          f"已经不在进程表里，判为死锁，抢走")
                    try:
                        os.remove(p)
                    except FileNotFoundError:
                        pass
                    continue
                # ② 活着的进程但锁太久 → 仍按原来口径当过期
                if age > stale_s:
                    print(f"[agsync] {kind}.lock 被 {holder} 持有已 {int(age//60)} 分钟（超过 {int(stale_s//60)} 分钟），视为过期，抢走")
                    os.remove(p)
                    continue
            if time.time() >= deadline:
                fail(f"{kind}.lock 被 {holder} 持有，等了 {wait_s}s 还没释放。用 agsync board 看是谁。")
            print(f"[agsync] {kind}.lock 被 {holder} 持有，等待中…")
            time.sleep(5)


def release_lock(root, kind):
    p = lock_path(root, kind)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                h = json.load(f)
            if h.get("pid") == os.getpid():
                os.remove(p)
        except Exception:
            pass


def lock_holder(root, kind):
    p = lock_path(root, kind)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            h = json.load(f)
        h["age_s"] = int(time.time() - os.path.getmtime(p))
        return h
    except Exception:
        return {"owner": "(坏锁文件)", "age_s": 0}


# ---------- 输出 ----------

def print_board(root):
    cfg = load_config(root)
    tasks = all_tasks(root)
    print(f"项目：{root}")
    if not tasks:
        print("（没有登记中的任务）")
    else:
        print(f"{'状态':<13}{'任务':<36}{'改动方':<16}{'文件':<6}  最后更新")
        order = {"verifying": 0, "editing": 1, "ready": 2, "built": 3, "build-failed": 4, "done": 5}
        for t in sorted(tasks, key=lambda x: (order.get(x.get("status", ""), 9), -x["mtime"])):
            age = int(time.time() - t["mtime"])
            age_s = f"{age//60}m{age%60}s前" if age < 3600 else f"{age//3600}h前"
            print(f"{t.get('status','?'):<13}{t.get('title','?')[:34]:<36}{t.get('owner','?')[:15]:<16}"
                  f"{len(t.get('files',[])):<8}{age_s}")
    for kind in ("build", "deploy"):
        h = lock_holder(root, kind)
        if h:
            print(f"{kind}.lock：{h['owner']} 持有 {h['age_s']//60} 分钟（{h.get('reason','')}）")
    log = os.path.join(sync_dir(root), "build.log")
    if os.path.exists(log):
        with open(log, "r", encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if l.strip()]
        for l in lines[-3:]:
            print(f"  {l}")


PROGRESS_RE = re.compile(
    r"^\s*(Compiling|Finished|Running|Building|Checking|Documenting)\b"
    r"|^\s*error(\[|:)"
    r"|^\s*test result:"
    r"|^\s*-->"
    r"|^\[agsync\]"
)


def _safe_print(text):
    """调用方可能用 `| head` / `| grep` 提前关掉管道。写不进去就当没写，
    绝不能因为 BrokenPipe 把编译中途打断、把锁留在原地。"""
    try:
        print(text, end="", flush=True)
    except (BrokenPipeError, ValueError):
        pass


def run_cmd(cmd, root, log_file, progress=False):
    print(f"[agsync] 执行：{cmd}", flush=True)
    if progress:
        print("[agsync] 进度模式：只显示编译/测试关键行 + 15s 心跳；完整输出见日志文件", flush=True)
    with open(log_file, "a", encoding="utf-8") as lf:
        lf.write(f"\n===== {now_iso()} $ {cmd} =====\n")
        lf.flush()
        proc = subprocess.Popen(cmd, shell=True, cwd=root, text=True,
                                encoding="utf-8", errors="replace",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out_lines = []
        q = queue.Queue()

        def _reader():
            try:
                for line in proc.stdout:
                    q.put(line)
            finally:
                q.put(None)

        threading.Thread(target=_reader, daemon=True).start()
        started = time.time()
        last_beat = started
        last_line = ""
        warnings = 0
        while True:
            try:
                line = q.get(timeout=1.0)
                empty = False
            except queue.Empty:
                line, empty = None, True
            if not empty:
                if line is None:
                    break
                out_lines.append(line.rstrip("\n"))
                lf.write(line)
                lf.flush()
                last_line = line.rstrip("\n")
                if not progress:
                    _safe_print(line)
                elif PROGRESS_RE.search(line):
                    _safe_print(f"[{time.strftime('%H:%M:%S')}] {line}")
                elif line.lstrip().startswith("warning:"):
                    warnings += 1
            now = time.time()
            if progress and now - last_beat >= 15:
                elapsed = int(now - started)
                tail = f" · 最近：{last_line[:70]}" if last_line else ""
                _safe_print(f"[agsync] …仍在跑（已 {elapsed}s，{len(out_lines)} 行日志，"
                            f"{warnings} 条 warning）{tail}\n")
                last_beat = now
        proc.wait()
        if progress:
            elapsed = int(time.time() - started)
            _safe_print(f"[agsync] 命令结束：exit={proc.returncode}，用时 {elapsed}s，"
                        f"{len(out_lines)} 行日志，{warnings} 条 warning\n")
    return proc.returncode, out_lines


def attribute_failures(root, tasks, out_lines, status):
    """按报错行里出现的文件路径把失败归因到具体任务。"""
    for t in tasks:
        owned = t.get("files", [])
        hits = []
        for line in out_lines:
            for f in owned:
                if f and (f in line):
                    hits.append(line)
                    break
        if hits:
            t["status"] = status
            t["error"] = "\n".join(hits[:30])
            write_task(root, t["id"], t)
            print(f"[agsync] 归因：任务「{t['title']}」({t['id']}) 的文件出现在报错里 → {status}")
        else:
            if t.get("status") == "verifying":
                t["status"] = "ready"
                write_task(root, t["id"], t)
            print(f"[agsync] 归因：任务「{t['title']}」的文件没出现在报错里，退回 ready（可能被别人的失败牵连）")


# ---------- 子命令 ----------

def cmd_init(args):
    root = os.path.abspath(args.root or os.getcwd())
    sd = sync_dir(root)
    if os.path.isdir(sd):
        print(f"[agsync] {sd} 已存在，跳过初始化")
    else:
        os.makedirs(os.path.join(sd, "tasks"))
        os.makedirs(os.path.join(sd, "logs"))
        os.makedirs(os.path.join(sd, "history"))
        print(f"[agsync] 已建 {sd}")
    cfg_path = os.path.join(sd, "config.json")
    if not os.path.exists(cfg_path):
        cfg = dict(DEFAULT_CONFIG)
        if args.preset:
            here = os.path.dirname(os.path.abspath(__file__))
            preset = os.path.join(here, "..", "presets", args.preset, "config.json")
            if not os.path.exists(preset):
                fail(f"没有这个预置：{args.preset}（可用：cockpit）")
            with open(preset, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
            print(f"[agsync] 套用预置 {args.preset}")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print(f"[agsync] 已写 {cfg_path}，请按项目实际情况改 build_cmd/test_cmd/deploy_cmd")
    if args.preset == "cockpit":
        here = os.path.dirname(os.path.abspath(__file__))
        src = os.path.join(here, "..", "presets", "cockpit", "deploy.ps1")
        dst = os.path.join(sd, "deploy.ps1")
        if os.path.exists(src) and not os.path.exists(dst):
            shutil.copyfile(src, dst)
            print(f"[agsync] 已复制部署模板 {dst}（改里面两处路径）")
    if os.path.isdir(os.path.join(root, ".git")):
        gi = os.path.join(root, ".gitignore")
        marker = SYNC_DIR_NAME + "/"
        content = open(gi, "r", encoding="utf-8").read() if os.path.exists(gi) else ""
        if marker not in content:
            with open(gi, "a", encoding="utf-8") as f:
                f.write("\n" + marker + "\n" if content and not content.endswith("\n") else marker + "\n")
            print("[agsync] 已把 .agent-sync/ 加进 .gitignore")


def cmd_task(args):
    root = find_root()
    if not root:
        fail("当前目录往上找不到 .agent-sync/，先到项目根跑 agsync init")
    if args.action == "new":
        owner = owner_name(args)
        if not args.title:
            fail("task new 必须带 --title \"一句话说清要改什么\"")
        files = args.files or []
        if not files:
            print("[agsync] 提示：没给 --files，其他对话看不到你改哪些文件，conflicts 也查不全。")
        tid = new_task_id(owner)
        t = {"title": args.title, "owner": owner, "status": "editing",
             "created": now_iso(), "updated": now_iso(), "files": files, "note": args.note or ""}
        write_task(root, tid, t)
        print(f"[agsync] 已登记任务 {tid}：「{args.title}」状态 editing")
    elif args.action == "list":
        mine = args.mine
        for t in all_tasks(root):
            if mine and t.get("owner") != owner_name(args):
                continue
            print(f"{t['id']}  [{t.get('status')}]  {t.get('title')}  改 {len(t.get('files', []))} 个文件")
    elif args.action == "show":
        t = read_task(root, args.task_id)
        print(f"任务：{t.get('title')}  ({t.get('id')})")
        print(f"owner: {t.get('owner')}  状态: {t.get('status')}")
        print(f"created: {t.get('created')}  updated: {t.get('updated')}")
        print("files:")
        for f in t.get("files", []):
            print(f"  {f}")
        if t.get("build"):
            print(f"build: {t['build']}")
        if t.get("note", "").strip():
            print("note:")
            print(t["note"].rstrip())
        if t.get("error", "").strip():
            print("error:")
            print(t["error"].rstrip())
    elif args.action in ("ready", "edit", "done"):
        tid = args.task_id or guess_my_task(root, owner_name(args))
        if not tid:
            fail("没指定任务号，也没找到属于你的唯一任务。用 agsync task list --mine 看。")
        t = read_task(root, tid)
        if t.get("owner") != owner_name(args):
            fail(f"任务 {tid} 属于 {t.get('owner')}，不是你的（{owner_name(args)}）")
        if args.action == "ready":
            t["status"] = "ready"
            print(f"[agsync] 任务 {tid} 已标 ready，等下一批 agsync build 带走")
        elif args.action == "edit":
            t["status"] = "editing"
            print(f"[agsync] 任务 {tid} 回到 editing")
        else:
            t["status"] = "done"
            write_task(root, tid, t)
            archive_task(root, tid)
            print(f"[agsync] 任务 {tid} 已 done 并归档到 history/")
            return
        if args.note:
            t["note"] = t.get("note", "") + args.note + "\n"
        if args.files:
            t["files"] = list(args.files)
        write_task(root, tid, t)
    else:
        fail(f"未知 task 子命令：{args.action}")


def guess_my_task(root, owner):
    mine = [t for t in all_tasks(root) if t.get("owner") == owner]
    if len(mine) == 1:
        return mine[0]["id"]
    return None


def cmd_conflicts(args):
    root = find_root()
    if not root:
        fail("当前目录往上找不到 .agent-sync/")
    mine_files = set(args.files or [])
    my_task = None
    if args.task_id:
        my_task = read_task(root, args.task_id)
        my_task["id"] = args.task_id
        mine_files.update(my_task.get("files", []))
    if not mine_files:
        fail("没给 --files 也没给 --task-id，不知道你要改哪些文件")
    print(f"你要改 {len(mine_files)} 个文件，正在比对他人的活跃任务：")
    found = False
    for t in all_tasks(root):
        if t.get("status") not in ("editing", "ready", "verifying", "built"):
            continue
        if my_task and t.get("id") == my_task.get("id"):
            continue
        theirs = set(t.get("files", []))
        overlap = sorted(f for f in theirs if f in mine_files)
        if overlap:
            found = True
            print(f"  !! 冲突  任务「{t['title']}」({t['owner']}, {t.get('status')}) 也在改：{', '.join(overlap)}")
        else:
            print(f"  ok  无重叠  任务「{t['title']}」({t['owner']}, {t.get('status')}) 改 {len(theirs)} 个文件")
    if found:
        print("[agsync] 有文件重叠：要么等对方 done，要么和对方商量分文件。硬改会互相覆盖。")
    else:
        print("[agsync] 没有文件重叠，可以动工。")


def memory_preflight(action, root):
    """Use the local installation only. Do not execute helpers from the target repository."""
    hub = os.path.join(os.path.expanduser("~"), ".agenthub")
    script = os.path.join(hub, "agenthub.py")
    if not os.path.isfile(script):
        return
    python = os.path.join(hub, "venv", "Scripts", "python.exe")
    env = os.environ.copy()
    env.pop("AGENTHUB_HOME", None)
    try:
        result = subprocess.run([python if os.path.isfile(python) else sys.executable,
                                 "-I", script, "mem", "preflight", action, "--cwd", root],
                                env=env, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        fail(f"规则预检不可用，尚未获取锁：{exc}")
    if result.returncode:
        fail("规则预检未通过，尚未获取锁。请核对 agenthub mem doctor。")


def cmd_build(args):
    root = find_root()
    if not root:
        fail("当前目录往上找不到 .agent-sync/，先到项目根跑 agsync init")
    memory_preflight("build", root)
    cfg = load_config(root)
    owner = owner_name(args)
    build_cmd = args.cmd or cfg.get("build_cmd")
    if not build_cmd:
        fail("config.json 里没配 build_cmd。先改 config，或临时用 agsync build --cmd \"...\"")
    stale = int(cfg.get("lock_stale_s", 7200))
    wait = int(cfg.get("lock_wait_s", 600))
    if not acquire_lock(root, "build", owner, stale, wait, reason=f"build+test（{owner}）"):
        return
    bid = f"b-{now_stamp()}-{secrets.token_hex(2)}"
    print(f"[agsync] 拿到编译锁，批次号 {bid}")
    try:
        grace = int(cfg.get("grace_wait_s", 60)) if not args.no_wait else 0
        window = int(cfg.get("active_window_s", 600))
        waited = 0
        while True:
            editing = [t for t in all_tasks(root)
                       if t.get("status") == "editing" and time.time() - t["mtime"] < window]
            if not editing:
                break
            if waited >= grace:
                print(f"[agsync] 宽限 {grace}s 已到，不再等。仍在改：{', '.join(t['owner'] for t in editing)}（他们赶下一批）")
                break
            print(f"[agsync] 还有对话在改（{', '.join(t['owner'] for t in editing)}），"
                  f"宽限等待已 {waited}s/{grace}s…（等它们标 ready 一起编）")
            time.sleep(3)
            waited += 3
        ready = [t for t in all_tasks(root) if t.get("status") == "ready"]
        if ready:
            print(f"[agsync] 本批 {len(ready)} 个就绪任务：")
            for t in ready:
                print(f"  - {t['id']}  {t['title']}  ({t['owner']})")
        else:
            print("[agsync] 本批没有就绪任务（只编译当前代码状态）")
        for t in ready:
            t["status"] = "verifying"
            t["build"] = bid
            write_task(root, t["id"], t)
        log_file = os.path.join(sync_dir(root), "logs", bid + ".log")
        rc, lines = run_cmd(build_cmd, root, log_file, progress=args.progress)
        if rc != 0:
            print(f"[agsync] 编译失败（exit {rc}），开始归因…")
            attribute_failures(root, ready, lines, "build-failed")
            with open(os.path.join(sync_dir(root), "build.log"), "a", encoding="utf-8") as lf:
                lf.write(f"{now_iso()} {bid} FAILED exit={rc} tasks={len(ready)} by {owner}\n")
            sys.exit(rc)
        print("[agsync] 编译通过")
        test_cmd = args.test_cmd or cfg.get("test_cmd")
        if test_cmd:
            rc, lines = run_cmd(test_cmd, root, log_file, progress=args.progress)
            if rc != 0:
                print(f"[agsync] 测试失败（exit {rc}），开始归因…")
                attribute_failures(root, ready, lines, "build-failed")
                with open(os.path.join(sync_dir(root), "build.log"), "a", encoding="utf-8") as lf:
                    lf.write(f"{now_iso()} {bid} TEST-FAILED exit={rc} tasks={len(ready)} by {owner}\n")
                sys.exit(rc)
            print("[agsync] 测试通过")
        with open(os.path.join(sync_dir(root), "build.log"), "a", encoding="utf-8") as lf:
            lf.write(f"{now_iso()} {bid} OK build+test tasks={len(ready)} by {owner}\n")
        if cfg.get("deploy_cmd"):
            for t in ready:
                t["status"] = "built"
                write_task(root, t["id"], t)
            print(f"[agsync] {len(ready)} 个任务状态 → built，等 agsync deploy 统一部署")
        else:
            for t in ready:
                t["status"] = "done"
                write_task(root, t["id"], t)
                archive_task(root, t["id"])
            print("[agsync] 项目没配 deploy_cmd，任务直接 done 归档")
    finally:
        release_lock(root, "build")


def cmd_deploy(args):
    root = find_root()
    if not root:
        fail("当前目录往上找不到 .agent-sync/，先到项目根跑 agsync init")
    memory_preflight("deploy", root)
    cfg = load_config(root)
    owner = owner_name(args)
    deploy_cmd = args.cmd or cfg.get("deploy_cmd")
    if not deploy_cmd:
        fail("config.json 里没配 deploy_cmd。这步是高风险动作，请先在 config 里写清楚部署命令再跑。")
    stale = int(cfg.get("lock_stale_s", 7200))
    wait = int(cfg.get("lock_wait_s", 600))
    if not acquire_lock(root, "deploy", owner, stale, wait, reason="deploy"):
        return
    print("[agsync] 拿到部署锁")
    try:
        built = [t for t in all_tasks(root) if t.get("status") == "built"]
        if built:
            print(f"[agsync] 本次部署将收尾 {len(built)} 个 built 任务：")
            for t in built:
                print(f"  - {t['id']}  {t['title']}")
        else:
            print("[agsync] 没有 built 任务，直接执行部署（手动部署）")
        pre = cfg.get("pre_deploy_cmd")
        if pre:
            rc, _ = run_cmd(pre, root, os.path.join(sync_dir(root), "logs", f"deploy-{now_stamp()}.log"),
                            progress=getattr(args, "progress", False))
            if rc != 0:
                print(f"[agsync] 部署前检查失败（exit {rc}），中止部署。检查项通常：是否有其他实例在跑、模型是否挂在将被杀死的进程上。")
                sys.exit(rc)
        rc, _ = run_cmd(deploy_cmd, root, os.path.join(sync_dir(root), "logs", f"deploy-{now_stamp()}.log"),
                        progress=getattr(args, "progress", False))
        if rc != 0:
            print(f"[agsync] 部署失败（exit {rc}），任务保持 built 状态。")
            sys.exit(rc)
        with open(os.path.join(sync_dir(root), "deploy.log"), "a", encoding="utf-8") as lf:
            lf.write(f"{now_iso()} DEPLOY OK by {owner} 收尾 {len(built)} 个任务：{', '.join(t['id'] for t in built) or '(无)'}\n")
        for t in built:
            t["status"] = "done"
            write_task(root, t["id"], t)
            archive_task(root, t["id"])
        print("[agsync] 部署成功，built 任务已 done 归档")
    finally:
        release_lock(root, "deploy")


def cmd_gc(args):
    root = find_root()
    if not root:
        fail("当前目录往上找不到 .agent-sync/")
    cfg = load_config(root)
    zombie_s = int(cfg.get("zombie_after_s", 86400))
    stale = int(cfg.get("lock_stale_s", 7200))
    now = time.time()
    for t in all_tasks(root):
        age = now - t["mtime"]
        if t.get("status") == "done":
            archive_task(root, t["id"])
            print(f"[agsync] gc：归档 done 任务 {t['id']}")
        elif t.get("status") in ("editing", "ready", "built", "verifying") and age > zombie_s:
            archive_task(root, t["id"], "[zombie] ")
            print(f"[agsync] gc：任务 {t['id']}（{t.get('owner')}）{int(age//3600)} 小时没动静，标僵尸归档。如果那个对话还活着，去提醒它。")
    for kind in ("build", "deploy"):
        h = lock_holder_info(root, kind)
        if not h:
            continue
        if not h.get("alive", True):
            os.remove(lock_path(root, kind))
            print(f"[agsync] gc：{kind}.lock（{h.get('owner')}, pid {h.get('pid')}）持有者已退出，"
                  f"死锁清除（持有 {int(h.get('age_s',0)//60)} 分钟）")
        elif h.get("age_s", 0) > stale:
            os.remove(lock_path(root, kind))
            print(f"[agsync] gc：{kind}.lock（{h['owner']}）过期 {int(h['age_s']//3600)} 小时，已清除")
    print("[agsync] gc 完成")


def _install_safe_output():
    """把全局 print 换成忽略管道断裂的版本。

    调用方常见写法 `agsync build 2>&1 | grep ... | head -10`：head 收满就关管道，
    之后任何 print 都会 BrokenPipeError→进程退出→finally 还没执行→编译锁不释放、
    cargo/rustc 变孤儿继续烧 CPU。这里把输出降级为“丢弃”，保证协议逻辑跑完。

    注意：只在真的写失败之后才把后续输出指向 devnull，绝不能启动时就重定向，
    否则正常输出也会全部丢失。
    """
    import builtins
    real_print = builtins.print
    state = {"broken": False}

    def safe_print(*a, **kw):
        if state["broken"]:
            return
        kw.setdefault("flush", True)
        try:
            real_print(*a, **kw)
        except (BrokenPipeError, ValueError):
            state["broken"] = True

    builtins.print = safe_print


def main():
    _install_safe_output()
    ap = argparse.ArgumentParser(prog="agsync", description="多对话协同编译部署编排")
    ap.add_argument("--owner", help="本对话的固定标识（或环境变量 AGSYNC_OWNER）")
    sub = ap.add_subparsers(dest="subcmd")

    p = sub.add_parser("init", help="在项目根初始化 .agent-sync/")
    p.add_argument("--root", help="项目根（默认当前目录）")
    p.add_argument("--preset", help="套用预置配置（如 cockpit）")

    p = sub.add_parser("board", help="看板：所有任务+锁+最近编译")
    p = sub.add_parser("gc", help="清理僵尸任务与过期锁")

    p = sub.add_parser("task", help="任务管理")
    p.add_argument("action", choices=["new", "list", "show", "ready", "edit", "done"])
    p.add_argument("task_id", nargs="?", help="任务号（show/ready/edit/done 用，省略时猜你唯一的任务）")
    p.add_argument("--title", help="任务标题（new 用）")
    p.add_argument("--files", nargs="*", help="要改的文件列表，如 src/settings.rs src/main.rs")
    p.add_argument("--note", help="备注")
    p.add_argument("--mine", action="store_true", help="只列自己的（list 用）")

    p = sub.add_parser("conflicts", help="开工前查文件重叠")
    p.add_argument("--task-id", help="我的任务号（自动带上它的 files）")
    p.add_argument("--files", nargs="*", help="或直接列我要改的文件")

    p = sub.add_parser("build", help="拿编译锁→宽限等待→清扫就绪任务→编译+测试→归因")
    p.add_argument("--cmd", help="临时覆盖 build_cmd")
    p.add_argument("--test-cmd", help="临时覆盖 test_cmd")
    p.add_argument("--no-wait", action="store_true", help="不宽限等待")
    p.add_argument("--progress", "-p", action="store_true", default=True,
                   help="进度模式：只打关键行+心跳，适合 Agent 调用（别再自己 grep|head）")

    p = sub.add_parser("deploy", help="拿部署锁→部署前检查→部署→收尾 built 任务")
    p.add_argument("--cmd", help="临时覆盖 deploy_cmd")
    p.add_argument("--progress", "-p", action="store_true", default=True,
                   help="进度模式：只打关键行+心跳")

    args = ap.parse_args()
    if not args.subcmd:
        root = find_root()
        if root:
            print_board(root)
        else:
            ap.print_help()
        return
    {"init": cmd_init, "board": lambda a: print_board(find_root() or fail("找不到 .agent-sync/，先 agsync init")),
     "task": cmd_task, "conflicts": cmd_conflicts, "build": cmd_build,
     "deploy": cmd_deploy, "gc": cmd_gc}[args.subcmd](args)


if __name__ == "__main__":
    main()
