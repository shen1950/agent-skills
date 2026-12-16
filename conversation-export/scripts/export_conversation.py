#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export one selected session or a filtered batch to offline archives."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOME = Path(os.path.expanduser("~"))
WB = HOME / ".workbuddy"
WB_AI = HOME / ".workbuddy-ai"
AGENTFIND_DB = HOME / ".agentfind" / "index.sqlite"
AGENTHUB_DB = HOME / ".agenthub" / "memory.sqlite"
AGENTHUB_SOURCES = HOME / ".agenthub" / "sources.json"
WB_DB = WB / "workbuddy.db"

import base64
import binascii
import html

if __package__:
    from . import session_sources as sources
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import session_sources as sources

# --------------------------------------------------------------------------
# 脱敏
# --------------------------------------------------------------------------

REDACT_RULES = [
    (
        "private_key",
        re.compile(
            r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----.*?-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
            re.S,
        ),
        "<REDACTED_PRIVATE_KEY>",
    ),
    (
        "quoted_secret",
        re.compile(
            r"""(?i)(\b(?:api[_-]?key|(?:access[_-]?|refresh[_-]?|auth[_-]?)?token|password|secret|cookie|authorization)["']?\s*[:=]\s*)(["'])(?:\\.|(?!\2)[^\\\r\n])*\2"""
        ),
        r"\1\2<REDACTED>\2",
    ),
    ("cookie", re.compile(r"(?im)^([ \t]*(?:set-cookie|cookie):[ \t]*)[^\r\n]+"), r"\1<REDACTED>"),
    ("bearer", re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9\-._~+/]{16,}={0,2}"), r"\1 <REDACTED>"),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
        "<REDACTED_JWT>",
    ),
    (
        "api_key",
        re.compile(r"\b(?:sk|pk|rk|ak|sk-ant|sk-proj)[-_][A-Za-z0-9\-_]{16,}"),
        "<REDACTED_KEY>",
    ),
    ("gh_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), "<REDACTED_GH_TOKEN>"),
    ("gh_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"), "<REDACTED_GH_PAT>"),
    ("slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "<REDACTED_SLACK>"),
    ("aws", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "<REDACTED_AWS_ID>"),
    (
        "kv_secret",
        re.compile(
            r"(?i)([\"']?(?:api[_-]?key|apikey|secret|secret[_-]?key|access[_-]?token|refresh[_-]?token|"
            r"token|auth[_-]?token|id[_-]?token|client[_-]?secret|password|passwd|pwd|cookie|set-cookie|"
            r"authorization|session[_-]?key|private[_-]?key)[\"']?\s*[:=]\s*[\"']?)"
            r"([^\s\"',;}\]]{6,})"
        ),
        r"\1<REDACTED>",
    ),
    (
        "cli_secret",
        re.compile(r"(?i)(--(?:api[-_]?key|token|secret|password|auth)\s+)(\S{6,})"),
        r"\1<REDACTED>",
    ),
    (
        "url_cred",
        re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)([^/\s:@]{1,64}):([^/\s:@]{3,})@"),
        r"\1\2:<REDACTED>@",
    ),
    (
        "long_b64",
        re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{200,}={0,2}(?![A-Za-z0-9+/=])"),
        "<REDACTED_LONG_B64>",
    ),
]

PII_RULES = [
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<REDACTED_EMAIL>"),
    ("cn_phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "<REDACTED_PHONE>"),
    ("cn_id", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "<REDACTED_IDCARD>"),
]

REDACT_STATS: dict[str, int] = {}


def redact(text: str, pii: bool = False) -> str:
    if not text or not isinstance(text, str):
        return text
    for name, pat, repl in REDACT_RULES:
        text, n = pat.subn(repl, text)
        if n:
            REDACT_STATS[name] = REDACT_STATS.get(name, 0) + n
    if pii:
        for name, pat, repl in PII_RULES:
            text, n = pat.subn(repl, text)
            if n:
                REDACT_STATS[name] = REDACT_STATS.get(name, 0) + n
    return text


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------


def ts_fmt(ms) -> str:
    if not ms:
        return ""
    try:
        v = float(ms)
        if v > 1e12:
            v /= 1000.0
        return dt.datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ms)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return f"<读取失败: {e}>"


def ro_conn(db: Path):
    if not db.exists():
        return None
    try:
        return sources.conn(db)
    except Exception:
        return None


def slugify(s: str, maxlen: int = 40) -> str:
    s = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "-", s or "")
    s = re.sub(r"\s+", "-", s).strip("-.")
    return (s[:maxlen] or "session").rstrip("-")


def fence(text: str, lang: str = "") -> str:
    text = text or ""
    tick = "```"
    while tick in text:
        tick += "`"
    return f"{tick}{lang}\n{text}\n{tick}"


def pretty_args(a) -> str:
    if a is None:
        return ""
    if isinstance(a, (dict, list)):
        try:
            return json.dumps(a, ensure_ascii=False, indent=2)
        except Exception:
            return str(a)
    s = str(a)
    try:
        return json.dumps(json.loads(s), ensure_ascii=False, indent=2)
    except Exception:
        return s


def load_shared_memory(scope: str, since: str | None, until: str | None, project: str | None):
    c = ro_conn(AGENTHUB_DB)
    if not c:
        return None
    c.row_factory = sqlite3.Row
    q = (
        "select id,ts,day,agent,kind,topic,tags,content,src,sig,scope,project,mkey,pinned,superseded "
        "from notes where 1=1"
    )
    args = []
    if since:
        q += " and day >= ?"
        args.append(since)
    if until:
        q += " and day <= ?"
        args.append(until)
    if scope == "project":
        q += " and project<>'' and (project=? or project=?)"
        args.extend([project, Path(project).name])
    q += " order by pinned desc, day asc, id asc"
    notes = [dict(r) for r in c.execute(q, args)]
    try:
        dispatches = [
            dict(r)
            for r in c.execute(
                "select id,ts,product,cwd,prompt,exit_code,dur,role from dispatches order by id"
            )
        ]
    except Exception:
        dispatches = []
    if scope != "all" or since or until:
        dispatches = []
    c.close()
    return {"notes": notes, "dispatches": dispatches}


def load_session_meta(sid: str):
    c = ro_conn(WB_DB)
    if not c:
        return {}
    c.row_factory = sqlite3.Row
    out = {}
    try:
        r = c.execute("select * from sessions where id=?", (sid,)).fetchone()
        if r:
            out["session"] = dict(r)
    except Exception:
        pass
    try:
        r = c.execute("select * from session_usage where session_id=?", (sid,)).fetchone()
        if r:
            out["usage"] = dict(r)
    except Exception:
        pass
    c.close()
    return out


def collect_user_memory():
    """用户级 / 全局规则类记忆文件（只复制，不改）。"""
    cands = [
        WB / "memory",
        HOME / ".agents" / "style.md",
        HOME / "AGENTS.md",
        HOME / ".claude" / "CLAUDE.md",
        HOME / ".codex" / "AGENTS.md",
    ]
    out = []
    for p in cands:
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out.extend(sorted(p.glob("*.md")))
    for d in sorted(WB.glob("user-*")):
        if d.is_dir():
            for n in ("MEMORY.md", "SOUL.md", "IDENTITY.md", "USER.md", "workspace-state.json"):
                f = d / n
                if f.is_file():
                    out.append(f)
    return out


def collect_native_sources(max_files=400, max_bytes=256 * 1024):
    """agenthub sources.json 里登记的各产品原生记忆文件。"""
    if not AGENTHUB_SOURCES.exists():
        return [], []
    try:
        cfg = json.loads(read_text(AGENTHUB_SOURCES))
    except Exception:
        return [], []
    files, skipped = [], []
    for s in cfg.get("sources", []):
        if not s.get("enabled"):
            continue
        pat = s.get("glob") or ""
        if not pat or Path(pat).is_absolute() or ".." in Path(pat).parts:
            continue
        for p in HOME.glob(pat):
            if not p.is_file():
                continue
            try:
                size = p.stat().st_size
            except Exception:
                continue
            if size > max_bytes:
                skipped.append((str(p), size, "超过单文件上限"))
                continue
            if len(files) >= max_files:
                skipped.append((str(p), size, "超过文件数上限"))
                continue
            files.append((s.get("product", "unknown"), p))
    return files, skipped


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------

ROLE_LABEL = {"user": "👤 用户", "assistant": "🤖 助手", "system": "⚙️ 系统", "tool": "🔧 工具"}


def extract_context_blocks(text: str):
    """把注入的 <system-reminder> / <memory> 之类上下文块从正文里摘出来单独存档。"""
    blocks = []
    for tag in (
        "system-reminder",
        "memory",
        "user_memory",
        "working_memory_content",
        "project_context",
        "identity_context",
        "skill",
    ):
        for m in re.finditer(rf"<{tag}\b[^>]*>.*?</{tag}>", text, re.S):
            blocks.append((tag, m.group(0)))
    return blocks


def render_conversation_md(events, meta, max_tool_chars: int, redacted: bool, pii: bool):
    L = []
    title = meta.get("title") or "(无标题会话)"
    L.append(f"# 会话记录：{title}\n")
    L.append("| 项 | 值 |\n|---|---|")
    L.append(f"| 来源 | {meta['source']} · {sources.LEVELS[meta['level']]} |")
    for warning in meta["warnings"]:
        L.append(f"| 说明 | {warning} |")
    L.append(f"| 会话 ID | `{meta['sid'].replace('|', ' / ')}` |")
    L.append(f"| 工作区 | `{meta.get('cwd','')}` |")
    L.append(f"| 起止时间 | {ts_fmt(meta.get('first_ts'))} → {ts_fmt(meta.get('last_ts'))} |")
    L.append(f"| 模型 | {', '.join(meta.get('models') or []) or '(未记录)'} |")
    L.append(f"| 原始文件 | `{meta['src_file']}` |")
    L.append(f"| 原始行数 | {meta.get('lines',0)} |")
    cnt = meta.get("counts", {})
    L.append("| 记录类型统计 | " + "，".join(f"{k}={v}" for k, v in sorted(cnt.items())) + " |")
    L.append(f"| 脱敏 | {'已启用' if redacted else '⚠️ 已关闭'} |")
    L.append("")

    ctx_dump = []
    turn = 0
    for ev in events:
        k = ev.get("kind")
        ts = ts_fmt(ev.get("ts"))
        if k == "context":
            ctx_dump.append((turn, "workspace", ev["text"]))
        elif k == "message":
            turn += 1
            role = ev.get("role") or "?"
            body = ev.get("text") or ""
            for tag, blk in extract_context_blocks(body):
                ctx_dump.append((turn, tag, blk))
                body = body.replace(
                    blk, f"\n> _（注入的 {tag} 上下文块，原文见 `context-injections.md`）_\n"
                )
            L.append(f"\n---\n\n## {ROLE_LABEL.get(role, role)} · 第 {turn} 条 · {ts}\n")
            L.append(body.strip() or "_(空)_")
            for im in ev.get("images") or []:
                if im.get("rel"):
                    L.append(f"\n![{im.get('filename') or 'image'}]({im['rel']})\n")
        elif k == "tool_call":
            args = pretty_args(ev.get("args"))
            if max_tool_chars and len(args) > max_tool_chars:
                args = args[:max_tool_chars] + f"\n…（参数被截断，全文见 conversation.jsonl）"
            L.append(f"\n<details><summary>🔧 调用 {ev.get('name')} · {ts}</summary>\n")
            L.append(fence(args, "json"))
            L.append("\n</details>\n")
        elif k == "tool_result":
            txt = ev.get("text") or ""
            if max_tool_chars and len(txt) > max_tool_chars:
                txt = txt[:max_tool_chars] + f"\n…（输出被截断，全文见 conversation.jsonl）"
            L.append(
                f"\n<details><summary>📄 结果 {ev.get('name')} · {ev.get('status')} · {ts}</summary>\n"
            )
            L.append(fence(txt))
            for im in ev.get("images") or []:
                if im.get("rel"):
                    L.append(f"![image]({im['rel']})")
            L.append("\n</details>\n")
        elif k == "file-snapshot":
            files = ev.get("files") or []
            if files:
                L.append(f"\n<details><summary>🗂 文件快照 · {ts} · {len(files)} 个</summary>\n")
                L.append("\n".join(f"- `{x}`" for x in files))
                L.append("\n</details>\n")
        elif k == "context-usage":
            cat = ev.get("usageByCategory") or {}
            parts = [f"{c}={v}" for c, v in cat.items() if c != "version"]
            L.append(
                f"\n_(📊 {ev.get('scope', '用量')} · {ts} · 合计 {ev.get('contextTokens')} tokens"
                + (f" · {' / '.join(parts)}" if parts else "")
                + ")_\n"
            )
        elif k == "turn-end":
            ch = ev.get("turnFileChanges") or []
            L.append(
                f"\n_(⏹ 事件 · {ts} · stopReason={ev.get('stopReason')}"
                f" · finishReason={ev.get('finishReason')} · 改动文件 {len(ch)} 个)_\n"
            )
            for c in ch:
                L.append(f"- `{c.get('operation')}` `{c.get('path')}`")
        elif k in ("session-meta",):
            if ev.get("meta"):
                L.append(
                    f"\n_(session-meta · {ts} · {json.dumps(ev.get('meta'), ensure_ascii=False)})_\n"
                )
        elif k == "unparsed":
            L.append(f"\n_(第 {ev.get('lineno')} 行无法解析为 JSON，已截断保留)_\n")
    return "\n".join(L), ctx_dump


def strip_injections(text: str) -> str:
    """去掉产品注入的上下文块，只留用户真正说的话。"""
    if not text:
        return ""
    m = re.search(r"<user_query>(.*?)</user_query>", text, re.S)
    if m:
        return m.group(1).strip()
    for tag in (
        "system-reminder",
        "memory",
        "user_memory",
        "working_memory_content",
        "project_context",
        "identity_context",
        "skill",
        "current_time",
    ):
        text = re.sub(rf"<{tag}\b[^>]*>.*?</{tag}>", "", text, flags=re.S)
    return text.strip()


def render_work_log(events, meta):
    """工作记录摘要：每轮用户诉求 + 用了哪些工具 + 改了哪些文件 + token 用量。"""
    L = [
        "# 工作记录摘要\n",
        "> 按轮汇总。完整细节见 `conversation.md`，原始事件见 `conversation.jsonl`。\n",
    ]
    turns = []
    cur = None
    for ev in events:
        k = ev.get("kind")
        if k == "message" and ev.get("role") == "user":
            if cur:
                turns.append(cur)
            first = ""
            clean = strip_injections(ev.get("text") or "")
            for ln in clean.splitlines():
                s = ln.strip()
                if s and not s.startswith(("<", ">", "|", "#")) and "system-reminder" not in s:
                    first = s
                    break
            cur = {
                "ts": ev.get("ts"),
                "ask": first or "(见 conversation.md)",
                "tools": {},
                "files": [],
                "tokens": None,
                "cats": {},
                "stop": "",
            }
        elif cur is None:
            continue
        elif k == "tool_call":
            n = ev.get("name") or "?"
            cur["tools"][n] = cur["tools"].get(n, 0) + 1
        elif k == "turn-end":
            cur["files"].extend(ev.get("turnFileChanges") or [])
            cur["stop"] = ev.get("stopReason") or ""
        elif k == "context-usage":
            cur["tokens"] = f"{ev.get('scope','')} {ev.get('contextTokens')}"
            cur["cats"] = ev.get("usageByCategory") or {}
    if cur:
        turns.append(cur)

    if not turns:
        L.append("该来源没有可识别的用户轮次，正文或摘要见 conversation.md。\n")
    L.append("| # | 时间 | 用户诉求（首行） | 工具 | 改动文件 | 末次用量（tokens） |")
    L.append("|---|---|---|---|---|---|")
    for i, t in enumerate(turns, 1):
        tools = "，".join(f"{k}×{v}" for k, v in sorted(t["tools"].items())) or "—"
        files = "<br>".join(f"`{c.get('operation')}` {c.get('path')}" for c in t["files"]) or "—"
        L.append(
            f"| {i} | {ts_fmt(t['ts'])} | {t['ask'][:80].replace('|', '/')} | {tools} | "
            f"{files} | {t['tokens'] if t['tokens'] is not None else '—'} |"
        )

    allfiles = {}
    for t in turns:
        for c in t["files"]:
            allfiles.setdefault(c.get("path"), set()).add(c.get("operation"))
    L.append(f"\n## 来源明确记录的文件变动（{len(allfiles)} 个）\n")
    for p, ops in sorted(allfiles.items()):
        L.append(f"- `{p}` ← {', '.join(sorted(o or '?' for o in ops))}")

    usage = meta.get("usage_series") or []
    if usage:
        toks = [
            u["contextTokens"] for u in usage if isinstance(u.get("contextTokens"), (float, int))
        ] or [0]
        L.append("\n## 用量记录\n")
        L.append(f"- 采样 {len(usage)} 次，峰值 {max(toks)} tokens，末次 {toks[-1]} tokens")
        last = usage[-1].get("usageByCategory") or {}
        if last:
            L.append("- 末次构成：" + " / ".join(f"{c}={v}" for c, v in last.items() if c != "version"))
    L.append("\n## 工具使用总计\n")
    tot = {}
    for e in events:
        if e["kind"] == "tool_call":
            name = e.get("name") or "tool"
            tot[name] = tot.get(name, 0) + 1
    for k, v in sorted(tot.items(), key=lambda x: -x[1]):
        L.append(f"- {k}：{v} 次")
    return "\n".join(L) + "\n", len(turns), allfiles


def _esc(s: str) -> str:
    return html.escape(s)


def _inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(
        r"!\[([^\]]*)\]\((attachments/[a-f0-9]+\.(?:png|jpg|gif|webp|bmp))\)",
        r'<img alt="\1" src="\2" loading="lazy">',
        s,
    )
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def _fence_len(ln: str) -> int:
    s = ln.lstrip()
    if not s.startswith("```"):
        return 0
    return len(s) - len(s.lstrip("`"))


def md_to_html(md: str) -> str:
    """够用的 Markdown→HTML：标题/表格/列表/代码块/图片/行内，以及原样透传的 <details>。"""
    lines = md.split("\n")
    # 1) 按顶层 --- 切段（围栏代码块内的 --- 不算），便于前端按块过滤
    sections, buf, tick = [], [], 0
    for ln in lines:
        fl = _fence_len(ln)
        if fl:
            if not tick:
                tick = fl
            elif fl >= tick:
                tick = 0
            buf.append(ln)
            continue
        if not tick and ln.strip() == "---":
            sections.append(buf)
            buf = []
        else:
            buf.append(ln)
    sections.append(buf)

    def conv(sec):
        o, i, n = [], 0, len(sec)
        while i < n:
            ln = sec[i]
            st = ln.strip()
            fl = _fence_len(ln)
            if fl:
                j, body = i + 1, []
                while j < n and _fence_len(sec[j]) < fl:
                    body.append(sec[j])
                    j += 1
                o.append("<pre><code>" + _esc("\n".join(body)) + "</code></pre>")
                i = j + 1
                continue
            if not st:
                i += 1
                continue
            if st == "</details>" or (st.startswith("<details><summary>") and st.endswith("</summary>")):
                o.append(
                    st
                    if st == "</details>"
                    else "<details><summary>" + html.escape(st[18:-10]) + "</summary>"
                )
                i += 1
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", st)
            if m:
                lv = min(len(m.group(1)) + 1, 6)
                o.append(f"<h{lv}>{_inline(m.group(2))}</h{lv}>")
                i += 1
                continue
            if st.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|\-]+\|$", sec[i + 1].strip()):
                head = [c.strip() for c in st.strip("|").split("|")]
                rows = []
                j = i + 2
                while j < n and sec[j].strip().startswith("|"):
                    rows.append([c.strip() for c in sec[j].strip().strip("|").split("|")])
                    j += 1
                t = (
                    ["<table><thead><tr>"]
                    + [f"<th>{_inline(c)}</th>" for c in head]
                    + ["</tr></thead><tbody>"]
                )
                for r in rows:
                    t.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
                t.append("</tbody></table>")
                o.append("".join(t))
                i = j
                continue
            if re.match(r"^([-*+]|\d+\.)\s+", st):
                items = []
                while i < n and re.match(r"^\s*([-*+]|\d+\.)\s+", sec[i]):
                    items.append(re.sub(r"^\s*([-*+]|\d+\.)\s+", "", sec[i]))
                    i += 1
                o.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
                continue
            if st.startswith(">"):
                o.append(f"<blockquote>{_inline(st.lstrip('> '))}</blockquote>")
                i += 1
                continue
            o.append(f"<p>{_inline(st)}</p>")
            i += 1
        return "\n".join(o)

    return "\n".join(f'<section class="blk">{conv(s)}</section>' for s in sections if s)


def render_html(title: str, md_text: str, stats: dict):
    """单文件、内联、无外部依赖的阅读版。"""
    body = md_to_html(md_text)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
<style>
:root{{--bg:#fbfbfa;--fg:#1f2328;--mut:#6b7280;--card:#fff;--line:#e5e7eb;--acc:#2563eb;--code:#f6f8fa}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1115;--fg:#e6e6e6;--mut:#9aa0a6;--card:#171a1f;--line:#2a2f36;--acc:#6ea8fe;--code:#1d2126}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.75 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
.wrap{{max-width:1100px;margin:0 auto;padding:24px 20px 120px}}
h1{{font-size:22px;margin:0 0 6px}}
h2{{font-size:18px;margin:22px 0 8px;padding-top:6px}}
h3,h4{{font-size:15px;margin:16px 0 6px}}
.meta{{color:var(--mut);font-size:13px;margin-bottom:14px}}
.bar{{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:5;display:flex;gap:8px;align-items:center}}
input[type=search]{{flex:1;padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}}
button{{padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);cursor:pointer;font-size:13px}}
pre{{background:var(--code);border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;white-space:pre-wrap;word-break:break-word;font:13px/1.55 Consolas,"Cascadia Mono",monospace;margin:8px 0}}
code{{background:var(--code);padding:1px 5px;border-radius:4px;font:13px Consolas,monospace}}
pre code{{background:none;padding:0}}
details{{border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:10px 0;background:var(--card)}}
summary{{cursor:pointer;color:var(--acc);font-size:13px}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin:10px 0}}
td,th{{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:var(--code)}}
img{{max-width:100%;border:1px solid var(--line);border-radius:6px;margin:8px 0}}
a{{color:var(--acc)}}
blockquote{{margin:8px 0;padding:6px 12px;border-left:3px solid var(--line);color:var(--mut)}}
ul{{margin:6px 0;padding-left:22px}}
.blk{{padding:2px 0}}
.hidden{{display:none}}
.hit{{outline:1px solid var(--acc);border-radius:6px}}
</style></head><body><div class="wrap">
<h1>{_esc(title)}</h1>
<div class="meta">导出于 {dt.datetime.now():%Y-%m-%d %H:%M:%S} · 事件 {stats.get('events',0)} 条 · 对话 {stats.get('turns',0)} 轮 · 工具调用 {stats.get('tool_calls',0)} 次</div>
<div class="bar">
  <input type="search" id="q" placeholder="全文过滤（只显示命中的块）…">
  <button id="exp">全部展开</button><button id="col">全部折叠</button>
</div>
<div id="body">{body}</div>
</div>
<script>
const q=document.getElementById('q'),blocks=[...document.querySelectorAll('.blk')];
const dets=[...document.querySelectorAll('details')];
q.addEventListener('input',()=>{{
  const t=q.value.trim().toLowerCase();
  blocks.forEach(b=>{{
    const hit=!t||b.textContent.toLowerCase().includes(t);
    b.classList.toggle('hidden',!hit); b.classList.toggle('hit',!!t&&hit);
  }});
  if(t) dets.forEach(d=>d.open=true);
}});
document.getElementById('exp').onclick=()=>dets.forEach(d=>d.open=true);
document.getElementById('col').onclick=()=>dets.forEach(d=>d.open=false);
</script>
</body></html>
"""


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

SECRET_FIELD = re.compile(
    r"(?i)^(?:api[_-]?key|(?:access|auth|refresh|id)?[_-]?token|secret|client[_-]?secret|"
    r"secret[_-]?key|password|passwd|pwd|cookie|set-cookie|authorization|private[_-]?key)$"
)


def sanitize(value, pii):
    if isinstance(value, dict):
        out = {}
        for key, v in value.items():
            if SECRET_FIELD.fullmatch(str(key)) and v:
                out[key] = "<REDACTED>"
                REDACT_STATS["field"] = REDACT_STATS.get("field", 0) + 1
            else:
                out[redact(str(key), pii)] = sanitize(v, pii)
        return out
    if isinstance(value, (list, tuple)):
        return [sanitize(v, pii) for v in value]
    if isinstance(value, str):
        return redact(value, pii)
    return value


def save_image(im, outdir, source, key):
    # No downloads and no arbitrary file reads from untrusted transcript paths.
    data = im.pop("_base64", None)
    maximum = 32 << 20
    try:
        digest = im.get("attachment_id") or ""
        uri = im.get("artifact") or ""
        if source == "dsh" and re.fullmatch("sha256:[a-f0-9]{64}", digest):
            digest = digest[7:]
            base = (HOME / ".dsh" / "attachments" / "v1" / "objects").resolve()
            p = (base / digest[:2] / digest).resolve()
            if not p.is_relative_to(base) or p.stat().st_size > maximum or sha256_of(p) != digest:
                return
            data = base64.b64encode(p.read_bytes()).decode("ascii")
        if source == "zcode" and uri and re.fullmatch(r"[\w-]+", key):
            prefix = "zcode-artifact://" + key + "/"
            ref = uri.removeprefix(prefix)
            if not uri.startswith(prefix) or not re.fullmatch(r"tool-result-[\w-]+", ref):
                return
            base = (HOME / ".zcode" / "cli" / "artifacts").resolve()
            folder = (base / key).resolve()
            if not folder.is_relative_to(base):
                return
            matches = list(folder.glob("*" + ref + ".txt"))
            if (
                len(matches) != 1
                or matches[0].resolve().parent != folder
                or matches[0].stat().st_size > maximum * 1.4
            ):
                return
            data = read_text(matches[0]).strip()
            if not data.startswith("data:image/") or ";base64," not in data:
                return
            data = data.split(",", 1)[1]
        if isinstance(data, str) and len(data) < maximum * 1.4:
            buf = base64.b64decode(data, validate=True)
        else:
            bp = im.get("blob_path")
            if not bp or not isinstance(bp, str) or bp.startswith(("//", "\\\\")):
                return
            p = Path(bp).expanduser().resolve()
            if not any(p.is_relative_to((HOME / src / "blobs").resolve()) for src in sources.FLAT):
                return
            if not p.is_file() or p.stat().st_size > maximum:
                return
            buf = p.read_bytes()
        if not buf or len(buf) > maximum:
            return
        ext = next(
            (
                ext
                for magic, ext in [
                    (b"\x89PNG\r\n\x1a\n", "png"),
                    (b"\xff\xd8\xff", "jpg"),
                    (b"GIF8", "gif"),
                    (b"BM", "bmp"),
                ]
                if buf.startswith(magic)
            ),
            None,
        )
        if buf[:4] == b"RIFF" and buf[8:12] == b"WEBP":
            ext = "webp"
        if ext:
            im["rel"] = "attachments/" + hashlib.sha256(buf).hexdigest()[:24] + "." + ext
            (outdir / "attachments").mkdir(exist_ok=True)
            (outdir / im["rel"]).write_bytes(buf)
    except (binascii.Error, OSError, ValueError, RuntimeError):
        return


def export_one(row, out_root, opts):
    REDACT_STATS.clear()
    events, meta, raw = sources.read(row, AGENTFIND_DB, opts.index_only, opts.strict)
    src_file = Path(meta["src_file"])
    sid = meta["sid"]
    key = sid.split("|", 1)[-1]
    redacted, pii = not opts.no_redact, opts.redact_pii

    def clean(obj):
        return sanitize(obj, pii) if redacted else obj

    title = (
        meta.get("title")
        or next(
            (
                strip_injections(e["text"]).strip()
                for e in events
                if e.get("role") == "user" and e.get("text")
            ),
            "",
        )
        or sid
    )
    meta["title"] = clean(title).splitlines()[0][:120] if title.strip() else "session"
    day = ts_fmt(meta.get("first_ts"))[:10] or dt.date.today().isoformat()
    name = f"{day}_{slugify(meta['source'])}_{slugify(meta['title'])}_{slugify(clean(key),8)}"
    out_root.mkdir(parents=True, exist_ok=True)
    for i in range(10000):
        outdir = out_root / (name if not i else f"{name}_{i}")
        if Path(str(outdir) + ".zip").exists():
            continue
        try:
            outdir.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise FileExistsError("同名导出目录过多")

    def w(rel, content, *, ready=False):
        p = outdir / rel
        if not p.resolve().is_relative_to(outdir.resolve()):
            raise ValueError("无效的导出路径")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            content if ready else clean(content), encoding="utf-8", errors="replace", newline="\n"
        )

    def write_json(rel, obj):
        w(rel, json.dumps(clean(obj), ensure_ascii=False, indent=2, default=str), ready=True)

    def write_lines(rel, rows):
        dest = outdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", encoding="utf-8", errors="replace", newline="\n") as f:
            for obj in rows:
                f.write(json.dumps(clean(obj), ensure_ascii=False, default=str) + "\n")

    for im in meta["attachments"]:
        if not opts.no_attachments:
            save_image(im, outdir, meta["source"], key)
        im.pop("_base64", None)
    copied = sum(bool(im.get("rel")) for im in meta["attachments"])
    if copied < len(meta["attachments"]):
        meta["warnings"].append(
            f"附件引用 {len(meta['attachments'])} 个，已保存 {copied} 个。"
            "其余为外部引用、不可读、超限或已按参数跳过。"
        )
    if meta["level"] == "chunks":
        meta["warnings"].append("正文按产品分块排列，块内发言顺序、工具和附件无法还原。")
    if meta["level"] == "summary":
        meta["warnings"].append("仅有产品生成的摘要，无法还原逐轮对话。")
    stats = {
        "events": len(events),
        "turns": sum(e.get("role") == "user" for e in events),
        "messages": sum(e["kind"] == "message" for e in events),
        "tool_calls": sum(e["kind"] == "tool_call" for e in events),
        "tool_results": sum(e["kind"] == "tool_result" for e in events),
        "usage_samples": len(meta["usage_series"]),
        "attachments_saved": copied,
        "attachment_refs": len(meta["attachments"]),
    }
    if not opts.no_raw and raw:
        write_lines("raw/session.jsonl", (sources.excerpt(sources.public(item)) for item in raw))
        if meta["source"] in sources.FLAT and src_file.stem == key:
            for extra in (
                src_file.with_suffix(".acp-session.json"),
                src_file.with_name(key + ".file-rollback.ndjson"),
            ):
                if extra.is_file() and extra.resolve().parent == src_file.parent.resolve():
                    write_lines(
                        "raw/" + slugify(extra.name, 90), (obj for obj in sources.lines(extra) if obj)
                    )
            tr = src_file.parent / key / "tool-results"
            if tr.is_dir() and tr.resolve().is_relative_to(src_file.parent.resolve()):
                for p in tr.iterdir():
                    if (
                        p.is_file()
                        and p.resolve().parent == tr.resolve()
                        and p.suffix in (".txt", ".json")
                    ):
                        w(
                            "raw/tool-results/" + slugify(clean(p.name), 100),
                            sources.excerpt(read_text(p)),
                        )
    events = sources.excerpt(events)
    write_lines("conversation.jsonl", events)
    # Clean values before rendering/truncation so a truncated credential cannot survive.
    events, meta = clean(events), clean(meta)
    md, ctx_dump = render_conversation_md(events, meta, opts.max_tool_chars, redacted, pii)
    w("conversation.md", md, ready=True)
    worklog, n_turns, changed_files = render_work_log(events, meta)
    w("work-log.md", worklog, ready=True)
    stats.update(work_turns=n_turns, files_changed=len(changed_files))
    if ctx_dump:
        w(
            "context-injections.md",
            "\n".join(f"## 消息 {i} · {tag}\n\n{fence(body)}\n" for i, tag, body in ctx_dump),
            ready=True,
        )

    touched = {}
    for ev in events:
        if ev["kind"] != "tool_call":
            continue
        name = ev.get("name") or "tool"
        args = ev.get("args")
        if isinstance(args, str):
            if name.endswith("apply_patch"):
                for fp in re.findall(r"(?m)^\*\*\* (?:Add|Update|Delete) File: (.+)$", args):
                    touched.setdefault(fp, set()).add(name)
            try:
                args = json.loads(args)
            except ValueError:
                continue
        if isinstance(args, dict):
            for field in (
                "file_path",
                "filePath",
                "path",
                "notebook_path",
                "target_file",
                "cmd",
                "command",
            ):
                if args.get(field):
                    prefix = "$ " if field in ("cmd", "command") else ""
                    touched.setdefault(prefix + sources.text(args[field]), set()).add(name)
    files = ["# 文件与命令\n", "工具参数只说明请求的操作。实际变动以来源记录为准。\n"]
    for fp, info in meta["files_tracked"].items():
        files.append(f"- 快照 {fp} {sources.text(info)}")
    for fp, ops in sorted(changed_files.items()):
        files.append(f"- 来源记录 {fp} {', '.join(ops)}")
    for fp, names in sorted(touched.items()):
        files.append(f"- {fp} ({', '.join(sorted(names))})")
    w("files-touched.md", "\n".join(files) + "\n", ready=True)
    sm = load_session_meta(key) if meta["source"] == ".workbuddy" else {}
    write_json("session-meta.json", {**sm, "export": meta})
    if row.get("n_msg") is not None:
        write_json("session-index.json", row)

    # --- 记忆 ---
    if opts.memory_scope != "none":
        project = row.get("project") or opts.project or opts.cwd
        shared = load_shared_memory(opts.memory_scope, opts.memory_since, opts.memory_until, project)
        if shared:
            notes = shared["notes"]
            md_lines = [
                "# 共享记忆（agenthub memory.sqlite）\n",
                f"> 导出范围：scope={opts.memory_scope}，since={opts.memory_since or '不限'}，"
                f"until={opts.memory_until or '不限'}；共 {len(notes)} 条。"
                "含 pinned（置顶硬规则）/ 全局 / 项目三层，superseded=1 表示已被新版本取代。\n",
            ]
            cur = None
            for n in notes:
                if n["pinned"]:
                    grp = "L0 置顶硬规则"
                elif n["scope"] == "project":
                    grp = f"L2 项目：{n['project'] or '(无)'}"
                else:
                    grp = "L3 全局"
                if grp != cur:
                    md_lines.append(f"\n## {grp}\n")
                    cur = grp
                flags = []
                if n["pinned"]:
                    flags.append("pinned")
                if n["superseded"]:
                    flags.append("已作废")
                md_lines.append(
                    f"\n### #{n['id']} · {n['day']} · {n['kind']} · {n['topic'] or '(无主题)'}"
                    f"{' · ' + ', '.join(flags) if flags else ''}\n"
                    f"- agent=`{n['agent']}` scope=`{n['scope']}` project=`{n['project']}` "
                    f"mkey=`{n['mkey']}` tags=`{n['tags']}`"
                    + (f" src=`{n['src']}`" if n["src"] else "")
                    + "\n\n"
                    + (n["content"] or "").strip()
                    + "\n"
                )
            w("memory/shared-memory.md", "\n".join(md_lines))
            write_json("memory/shared-memory.json", shared)
            stats["shared_notes"] = len(notes)

        ws_mem = Path(opts.cwd) / ".workbuddy" / "memory"
        same_project = (
            not row.get("project")
            or Path(str(project)) == Path(opts.cwd)
            or str(project) == Path(opts.cwd).name
        )
        if ws_mem.is_dir() and same_project:
            for p in sorted(ws_mem.glob("*.md")):
                w(f"memory/workspace-memory/{slugify(clean(p.name),90)}", read_text(p))

        for p in collect_user_memory() if opts.memory_scope == "all" else []:
            rel = (
                f"memory/user-memory/{p.parent.name}/{p.name}"
                if p.parent != HOME
                else f"memory/user-memory/{p.name}"
            )
            w("/".join(slugify(clean(part), 90) for part in rel.split("/")), read_text(p))

        if not opts.no_native and opts.memory_scope == "all":
            files, skipped = collect_native_sources()
            nl = ["# 各产品原生记忆文件（agenthub sources.json 登记的 glob）\n"]
            for i, (product, p) in enumerate(files):
                rel = f"memory/native/{slugify(product)}/{i:04d}_{slugify(p.name, 75)}"
                w("/".join(slugify(clean(part), 90) for part in rel.split("/")), read_text(p))
                nl.append(f"- `{product}` ← `{p}` → `{rel}`")
            if skipped:
                nl.append("\n## 未复制\n")
                for s, size, why in skipped:
                    nl.append(f"- `{s}` ({size} B) — {why}")
            w("memory/native-sources.md", "\n".join(nl) + "\n")
            stats["native_files"] = len(files)

    if not opts.no_html:
        w("index.html", render_html(meta["title"], md, stats), ready=True)
    level = meta["level"]
    rd = [
        f"# {meta['title']}\n",
        f"- {meta['source']} · {sources.LEVELS[level]}",
        f"- 会话 \x60{meta['sid']}\x60",
        f"- 最后可用时间 {ts_fmt(meta['last_ts']) or '来源未记录'}",
        f"- 消息 {stats['messages']} 条，工具调用 {stats['tool_calls']} 次，结果 {stats['tool_results']} 条",
        f"- 凭据脱敏 {'开启' if redacted else '关闭'}，二进制图片未做内容脱敏。",
        *["- " + s for s in meta["warnings"]],
        "",
        "## 文件说明\n",
        "来源未记录的字段无法补全。原生摘录会过滤内部指令、私有推理及不透明字段。",
    ]
    for rel, desc in [
        ("conversation.md", "可读对话"),
        ("conversation.jsonl", "结构化事件，保留完整工具正文"),
        ("index.html", "离线阅读，图片在相对路径中"),
        ("work-log.md", "工作记录与用量"),
        ("files-touched.md", "文件与命令"),
        ("session-meta.json", "会话元数据与解析说明"),
        ("session-index.json", "AgentFind 元数据"),
        ("context-injections.md", "工作区上下文"),
        ("attachments", "本地图片"),
        ("raw", "仅本会话的来源摘录和附属记录"),
        ("memory", "按参数选择的记忆"),
    ]:
        if (outdir / rel).exists():
            rd.append(f"- \x60{rel}\x60 {desc}")
    w("README.md", "\n".join(rd), ready=True)
    manifest = clean(
        dict(
            tool="conversation-export",
            version="2.0.1",
            exported_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            level=level,
            source=meta["source"],
            sid=sid,
            warnings=meta["warnings"],
            options=vars(opts),
            stats=stats,
            files=[],
            session={
                k: v
                for k, v in meta.items()
                if k not in ("attachments", "files_tracked", "usage_series", "turn_changes")
            },
        )
    )
    for p in sorted(outdir.rglob("*")):
        if p.is_file():
            manifest["files"].append(
                dict(path=p.relative_to(outdir).as_posix(), bytes=p.stat().st_size, sha256=sha256_of(p))
            )
    manifest["redaction"] = dict(enabled=redacted, pii=pii, hits=dict(REDACT_STATS))
    w("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2), ready=True)
    if not opts.out:
        try:
            if __package__:
                from . import review_exports
            else:
                import review_exports
            if review_exports.project() is not None and not review_exports.register(outdir):
                print("[提示] 该目录未纳入定期清单", file=sys.stderr)
        except (ImportError, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            print("[提示] 导出已完成，清单登记失败", type(exc).__name__, file=sys.stderr)
    return outdir


def main():
    ap = argparse.ArgumentParser(
        prog="export_conversation.py",
        description="导出一个 Agent 会话的全部对话、工作记录、记忆与附件（只读 + 默认脱敏）",
    )
    ap.add_argument(
        "target", nargs="?", default="current", help="current | list | <sid> | <sid 里的 uuid>"
    )
    ap.add_argument("--sid", help="会话 ID（可带 source 前缀，如 .workbuddy|uuid）")
    ap.add_argument("--project", help="按项目名或路径筛选列表与批量任务")
    ap.add_argument("--source", help="按来源筛选，如 .workbuddy / codex / .qoder-cn")
    ap.add_argument("--since", help="起始日期 YYYY-MM-DD（按索引 day 字段筛）")
    ap.add_argument("--until", help="结束日期 YYYY-MM-DD")
    ap.add_argument("--limit", type=int, default=None, help="列表默认 20，批量默认全部匹配项")
    ap.add_argument("--batch", action="store_true", help="把筛选出的会话全部导出")
    ap.add_argument("--out", help="输出根目录（默认 <cwd>/output/conversation-export）")
    ap.add_argument("--cwd", default=os.getcwd(), help="工作区路径（用于找 .workbuddy/memory）")
    ap.add_argument(
        "--max-tool-chars",
        type=int,
        default=0,
        help="conversation.md 里单个工具参数/输出的截断字数，0=不截断",
    )
    ap.add_argument(
        "--memory-scope",
        choices=["all", "project", "none"],
        default="none",
        help="默认仅导出会话，project 附项目记忆，all 附全部记忆",
    )
    ap.add_argument("--memory-since", help="共享记忆起始日 YYYY-MM-DD")
    ap.add_argument("--memory-until", help="共享记忆结束日 YYYY-MM-DD")
    ap.add_argument("--no-memory", action="store_true")
    ap.add_argument("--no-native", action="store_true", help="不复制各产品原生记忆文件")
    ap.add_argument("--no-attachments", action="store_true")
    ap.add_argument("--no-raw", action="store_true", help="不复制原始 jsonl / tool-results")
    ap.add_argument("--no-html", action="store_true")
    ap.add_argument("--no-redact", action="store_true", help="⚠️ 关闭脱敏（导出含明文凭据）")
    ap.add_argument("--redact-pii", action="store_true", help="额外脱敏邮箱/手机号/身份证")
    ap.add_argument("--zip", action="store_true", help="仅在明确要求压缩包时额外生成 ZIP，默认仅导出文件夹")
    ap.add_argument("--inspect", action="store_true", help="只读检查来源、层级和数量，不写文件")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--index-only", action="store_true", help="只读取 AgentFind 索引")
    group.add_argument("--strict", action="store_true", help="原生解析失败时禁止回退到索引")
    opts = ap.parse_args()
    opts.source = sources.normalize(opts.source)
    for date in (opts.since, opts.until, opts.memory_since, opts.memory_until):
        if date:
            try:
                dt.date.fromisoformat(date)
            except ValueError:
                ap.error("日期请使用 YYYY-MM-DD")
    if (opts.limit is not None and opts.limit < 1) or opts.max_tool_chars < 0:
        ap.error("limit 至少为 1，max-tool-chars 不能为负")
    listing = opts.target == "list" and not opts.sid
    if (opts.since or opts.until or opts.limit) and not listing and not opts.batch:
        ap.error("日期和数量筛选仅用于 list 或 --batch")
    if opts.batch and (
        opts.sid
        or opts.target != "current"
        or not any((opts.project, opts.source, opts.since, opts.until))
    ):
        ap.error("--batch 需指定来源、项目或日期，不能与单次选择混用")
    if opts.no_memory:
        opts.memory_scope = "none"
    if opts.no_redact:
        print("警告：凭据脱敏已关闭，请勿外传。", file=sys.stderr)
    try:
        if listing or opts.batch:
            rows = sources.sessions(
                AGENTFIND_DB,
                HOME,
                opts.source,
                opts.project,
                opts.since,
                opts.until,
                opts.limit or (-1 if opts.batch else 20),
            )
        else:
            rows = [sources.locate(AGENTFIND_DB, HOME, opts.sid or opts.target, opts.source)]
    except (OSError, sqlite3.Error, ValueError) as e:
        print(f"[err] {e}", file=sys.stderr)
        return 2
    if listing:
        for row in rows:
            title = redact(row.get("title") or "", opts.redact_pii).replace("\n", " ")[:60]
            print(row.get("day"), row["sid"], row.get("n_msg", "?"), title)
        print(f"共 {len(rows)} 条")
        return 0
    if not rows:
        print("[err] 没有符合条件的会话", file=sys.stderr)
        return 2
    root = Path(opts.out) if opts.out else Path(opts.cwd) / "output" / "conversation-export"
    failed = 0
    for row in rows:
        try:
            if opts.inspect:
                events, meta, _ = sources.read(row, AGENTFIND_DB, opts.index_only, opts.strict)
                print(
                    json.dumps(
                        dict(
                            source=meta["source"],
                            level=meta["level"],
                            events=len(events),
                            kinds=dict(sources.Counter(e["kind"] for e in events)),
                            attachments=len(meta["attachments"]),
                            warnings=meta["warnings"],
                        ),
                        ensure_ascii=False,
                    )
                )
                continue
            d = export_one(row, root, opts)
            manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            print(f"[{manifest['level']}] {d}")
            for warning in manifest["warnings"]:
                print("[提示]", warning)
            if opts.zip:
                z = Path(str(d) + ".zip")
                with zipfile.ZipFile(z, "x", zipfile.ZIP_DEFLATED) as zf:
                    for p in d.rglob("*"):
                        if p.is_file():
                            zf.write(p, p.relative_to(d.parent))
                print(z)
            print("脱敏匹配", manifest["redaction"]["hits"])
        except Exception as e:
            failed += 1
            print("[err]", row["sid"], type(e).__name__, redact(str(e), True)[:200], file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
