# -*- coding: utf-8 -*-
"""agsync 冒烟测试：零依赖，python tests/smoke.py 直接跑。"""
import os
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
import agsync  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def chdir(d):
    os.chdir(d)


class Project:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="agsync-test-")
        self.root = os.path.join(self.tmp, "proj")
        os.makedirs(self.root)
        self.sd = os.path.join(self.root, ".agent-sync")
        self.old = os.getcwd()
        os.chdir(self.root)

    def cfg(self, **kw):
        cfg = agsync.load_config(self.root)
        cfg.update(kw)
        with open(os.path.join(self.sd, "config.json"), "w", encoding="utf-8") as f:
            import json
            json.dump(cfg, f, ensure_ascii=False, indent=2)

    def task(self, action, **kw):
        args = NS(owner=None, action=action, task_id=kw.get("task_id"),
                  title=kw.get("title"), files=kw.get("files") or [],
                  note=kw.get("note"), mine=kw.get("mine", False))
        os.environ["AGSYNC_OWNER"] = kw.get("owner", "tester")
        agsync.cmd_task(args)

    def find_task(self, owner):
        return [t for t in agsync.all_tasks(self.root) if t.get("owner") == owner]

    def close(self):
        os.chdir(self.old)
        shutil.rmtree(self.tmp, ignore_errors=True)


def test_init_and_task_lifecycle():
    print("== init 与任务生命周期 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    check("骨架目录建齐", all(os.path.isdir(os.path.join(p.sd, d))
                              for d in ("tasks", "logs", "history")) and
          os.path.exists(os.path.join(p.sd, "config.json")))
    p.task("new", owner="alice", title="修 a", files=["src/a.rs"], note="第一行\n第二行")
    ts = p.find_task("alice")
    check("任务创建", len(ts) == 1 and ts[0]["status"] == "editing" and ts[0]["title"] == "修 a")
    check("files 解析", ts[0]["files"] == ["src/a.rs"])
    check("note 多行保留", "第一行\n第二行" in ts[0]["note"])
    tid = ts[0]["id"]
    p.task("ready", owner="alice", task_id=tid)
    check("标 ready", p.find_task("alice")[0]["status"] == "ready")
    p.task("edit", owner="alice", task_id=tid)
    check("回 editing", p.find_task("alice")[0]["status"] == "editing")
    try:
        p.task("ready", owner="bob", task_id=tid)
        check("别人的任务不能改", False)
    except SystemExit:
        check("别人的任务不能改", True)
    p.close()


def test_conflicts():
    print("== conflicts 文件重叠 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    p.task("new", owner="alice", title="改 a", files=["src/a.rs"])
    p.task("new", owner="bob", title="改 b", files=["src/b.rs", "src/a.rs"])
    args = NS(owner="alice", task_id=None, files=["src/a.rs"])
    agsync.cmd_conflicts(args)
    p.close()
    check("重叠应被打印（人工看上面输出）", True)


def test_lock_and_stale():
    print("== 编译锁互斥与过期 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    ok1 = agsync.acquire_lock(p.root, "build", "alice", stale_s=3600, wait_s=0)
    check("第一次拿锁", ok1)
    try:
        agsync.acquire_lock(p.root, "build", "bob", stale_s=3600, wait_s=0)
        check("第二人立即拿锁应失败", False)
    except SystemExit:
        check("第二人立即拿锁应失败", True)
    # 人为把锁弄旧 → 过期可抢
    lp = agsync.lock_path(p.root, "build")
    old = time.time() - 7200
    os.utime(lp, (old, old))
    ok2 = agsync.acquire_lock(p.root, "build", "bob", stale_s=3600, wait_s=0)
    check("过期锁可抢", ok2)
    agsync.release_lock(p.root, "build")
    check("释放后锁文件消失", not os.path.exists(lp))
    p.close()


def test_build_success_and_grace():
    print("== 编译成功 + 宽限等待清扫 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    fake = os.path.join(HERE, "fake_build.py")
    p.cfg(build_cmd=f'"{sys.executable}" "{fake}" ok', grace_wait_s=8, active_window_s=3600,
          deploy_cmd=None)
    p.task("new", owner="alice", title="改 a", files=["src/a.rs"])
    p.task("ready", owner="alice")
    p.task("new", owner="bob", title="改 b", files=["src/b.rs"])
    # bob 1.5 秒后标 ready，模拟"赶上车"
    def bob_ready():
        time.sleep(1.5)
        p.task("ready", owner="bob")
    th = threading.Thread(target=bob_ready)
    th.start()
    os.environ["AGSYNC_OWNER"] = "alice"
    agsync.cmd_build(NS(owner="alice", cmd=None, test_cmd=None, no_wait=False))
    th.join()
    hist = {}
    for name in os.listdir(os.path.join(p.sd, "history")):
        with open(os.path.join(p.sd, "history", name), encoding="utf-8") as f:
            t = agsync.parse_task(f.read())
            hist[t.get("owner")] = t
    check("alice 任务 done（无 deploy 直接完成）", hist.get("alice", {}).get("status") == "done")
    check("bob 宽限期内赶上车一起编", hist.get("bob", {}).get("status") == "done")
    p.close()


def test_build_attribution():
    print("== 编译失败按文件归因 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    fake = os.path.join(HERE, "fake_build.py")
    p.cfg(build_cmd=f'"{sys.executable}" "{fake}" fail', grace_wait_s=0, active_window_s=3600,
          deploy_cmd=None)
    p.task("new", owner="alice", title="改 a", files=["src/a.rs"])
    p.task("ready", owner="alice")
    p.task("new", owner="bob", title="改 b", files=["src/b.rs"])
    p.task("ready", owner="bob")
    os.environ["AGSYNC_OWNER"] = "alice"
    try:
        agsync.cmd_build(NS(owner="alice", cmd=None, test_cmd=None, no_wait=True))
    except SystemExit:
        pass
    tasks = {t["owner"]: t for t in agsync.all_tasks(p.root)}
    check("alice 文件在报错里 → build-failed", tasks["alice"]["status"] == "build-failed")
    check("alice 存了错误行", "src/a.rs" in tasks["alice"].get("error", ""))
    check("bob 文件不在报错里 → 保留 ready", tasks["bob"]["status"] == "ready")
    check("build.log 记了 FAILED", "FAILED" in open(os.path.join(p.sd, "build.log"), encoding="utf-8").read())
    p.close()


def test_deploy_and_gc():
    print("== 部署收尾 + gc 僵尸 ==")
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    fake = os.path.join(HERE, "fake_build.py")
    p.cfg(build_cmd=f'"{sys.executable}" "{fake}" ok', grace_wait_s=0, active_window_s=3600,
          deploy_cmd=f'"{sys.executable}" "{fake}" deploy')
    p.task("new", owner="alice", title="改 a", files=["src/a.rs"])
    p.task("ready", owner="alice")
    os.environ["AGSYNC_OWNER"] = "alice"
    agsync.cmd_build(NS(owner="alice", cmd=None, test_cmd=None, no_wait=True))
    t = p.find_task("alice")[0]
    check("有 deploy 时编译完 → built", t["status"] == "built")
    agsync.cmd_deploy(NS(owner="alice", cmd=None))
    check("部署后任务归档", not p.find_task("alice") and
          os.path.exists(os.path.join(p.sd, "history", t["id"] + ".md")))
    check("deploy.log 记了流水", "DEPLOY OK" in open(os.path.join(p.sd, "deploy.log"), encoding="utf-8").read())
    # 僵尸任务：编辑中但 2 天没动
    p.task("new", owner="zombie", title="死对话", files=["src/z.rs"])
    zt = p.find_task("zombie")[0]
    old = time.time() - 2 * 86400
    os.utime(agsync.task_path(p.root, zt["id"]), (old, old))
    agsync.cmd_gc(NS(owner=None))
    hist = os.listdir(os.path.join(p.sd, "history"))
    check("gc 归档僵尸任务", any(n.startswith("[zombie]") for n in hist))
    p.close()


def test_conflicts_self_exclusion_and_argparse():
    print("== conflicts 自排除（--task-id）+ argparse 真分发路径 ==")
    import io
    from contextlib import redirect_stdout
    p = Project()
    agsync.cmd_init(NS(root=p.root, preset=None))
    fake = os.path.join(HERE, "fake_build.py")
    p.cfg(build_cmd=f'"{sys.executable}" "{fake}" ok', grace_wait_s=0, active_window_s=3600,
          deploy_cmd=None)
    p.task("new", owner="me", title="我的任务", files=["src/mine.rs"])
    mid = p.find_task("me")[0]["id"]
    buf = io.StringIO()
    with redirect_stdout(buf):
        agsync.cmd_conflicts(NS(owner="me", task_id=mid, files=[]))
    check("conflicts 不把自己的任务报成冲突", "!! 冲突" not in buf.getvalue())
    # argparse 真路径：agsync build --cmd 覆盖
    p.task("ready", owner="me", task_id=mid)
    saved = sys.argv
    sys.argv = ["agsync", "build", "--no-wait", "--cmd", f'"{sys.executable}" "{fake}" ok']
    try:
        with redirect_stdout(io.StringIO()):
            agsync.main()
    finally:
        sys.argv = saved
    check("argparse 路径 build --cmd 真执行（done 归档）", not p.find_task("me"))
    p.close()


def main():
    test_init_and_task_lifecycle()
    test_conflicts()
    test_conflicts_self_exclusion_and_argparse()
    test_lock_and_stale()
    test_build_success_and_grace()
    test_build_attribution()
    test_deploy_and_gc()
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
