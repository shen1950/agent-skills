"""Read one selected session. No writes, network requests or model calls."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
import json
import os
import re
import sqlite3

FLAT = {".workbuddy", ".workbuddy-ai", ".codebuddy"}
NESTED = {".claude", ".qoder", ".qoder-cn", ".qwenworkcn", ".catpaw"}
ROLLOUT = {"codex", "astudio"}
DATABASE = {"zcode", "opencode", "raccoon", "antigravity"}
KNOWN = FLAT | NESTED | ROLLOUT | DATABASE | {"dsh", "doubao", "trae-cn"}
LEVELS = {"native": "原生会话", "chunks": "本地正文分块", "summary": "产品摘要", "indexed": "索引正文"}
ENV = {
    "CODEX_THREAD_ID": "codex",
    "CLAUDE_CODE_SESSION_ID": ".claude",
    "WORKBUDDY_SESSION_ID": ".workbuddy",
    "CODEBUDDY_SESSION_ID": "",
    "QODER_SESSION_ID": ".qoder",
    "OPENCODE_SESSION_ID": "opencode",
    "ZCODE_SESSION_ID": "zcode",
    "DSH_SESSION_ID": "dsh",
}


def normalize(s):
    if not s:
        return ""
    s = s.lower()
    return "." + s if "." + s in KNOWN else s


def epoch(t):
    if t is None:
        return None
    try:
        x = float(t)
        if x > 1e12:
            x /= 1000
        datetime.fromtimestamp(x)
        return x
    except (ValueError, TypeError, OSError, OverflowError):
        try:
            return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
        except (ValueError, OSError, OverflowError):
            return None


def conn(path):
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    c.row_factory = sqlite3.Row
    c.execute("begin")
    return c


def roots(home, source):
    if source in FLAT | NESTED:
        yield home / source / "projects", "*/*.jsonl"
    if source == "codex":
        base = Path(os.environ.get("CODEX_HOME") or home / ".codex")
        yield base / "sessions", "*/*/*/*.jsonl"
        yield base / "archived_sessions", "*.jsonl"
    if source == "astudio" and os.getenv("AGENTFIND_ASTUDIO_HOME"):
        yield Path(os.environ["AGENTFIND_ASTUDIO_HOME"]), "*/*/*/*.jsonl"
    if source == "dsh":
        yield home / ".dsh" / "sessions", "*/*/session.*.jsonl.zstd"


def local_rows(home, source="", target=""):
    for src in [source] if source else sorted(KNOWN):
        for root, pattern in roots(home, src):
            if not root.is_dir():
                continue
            for p in root.glob(pattern):
                key = p.parent.name if src == "dsh" else p.stem
                if src in ROLLOUT:
                    key = re.sub(r"^rollout-\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d-", "", key)
                if target and key != target:
                    continue
                try:
                    stamp = p.stat().st_mtime
                    cwd = ""
                    if src != "dsh":
                        with p.open(encoding="utf-8-sig", errors="replace") as f:
                            for _ in range(12):
                                line = f.readline()
                                if not line:
                                    break
                                item = json.loads(line)
                                if not isinstance(item, dict):
                                    continue
                                if item.get("type") == "session_meta":
                                    item = item.get("payload") or {}
                                    key = item.get("id") or key
                                cwd = item.get("cwd") or ""
                                if cwd:
                                    break
                    if not target or key == target:
                        yield dict(
                            sid=src + "|" + key,
                            source=src,
                            src_file=str(p),
                            project=cwd,
                            ended=stamp,
                            day=datetime.fromtimestamp(stamp).date().isoformat(),
                        )
                except (ValueError, OSError):
                    continue


def sessions(db, home, source="", project="", since="", until="", limit=20, key=""):
    filters, args = [], []
    for expr, val in [("source=?", source), ("day>=?", since), ("day<=?", until)]:
        if val:
            filters.append(expr)
            args.append(val)
    if project:
        filters.append("(instr(lower(project),lower(?)) or instr(lower(project_name),lower(?)))")
        args.extend([project, project])
    if key:
        filters.append("(sid=? or substr(sid,instr(sid,'|')+1)=?)")
        args.extend([key, key])
    where = " where " + " and ".join(filters) if filters else ""
    rows = []
    if db.is_file():
        with closing(conn(db)) as c:
            sql = "select * from session" + where + " order by started desc limit ?"
            rows = [dict(r) for r in c.execute(sql, [*args, limit])]
    if rows:
        return rows
    for row in local_rows(home, source, key):
        if project and project.casefold() not in row["project"].casefold():
            continue
        if (since and row["day"] < since) or (until and row["day"] > until):
            continue
        rows.append(row)
    return sorted(rows, key=lambda r: r["ended"], reverse=True)[: limit if limit > 0 else None]


def locate(db, home, target, source=""):
    source = normalize(source)
    if target in ("current", "this"):
        candidates = set()
        for var, src in ENV.items():
            if os.environ.get(var) and (not source or source == src or (not src and source in FLAT)):
                candidates.add((source or src, os.environ[var]))
        if len(candidates) == 2:
            # WorkBuddy can expose the same identifier under both product names.
            for provider, value in list(candidates):
                if provider in FLAT:
                    candidates.discard(("", value))
        if len(candidates) != 1:
            raise ValueError("当前会话标识缺失或有歧义，请用 list 核对后传 --sid 来源|ID")
        source, target = candidates.pop()
    if "|" in target:
        prefix, target = target.split("|", 1)
        if source and source != normalize(prefix):
            raise ValueError("--source 与会话前缀冲突")
        source = normalize(prefix)
    if not target.strip() or target in (".", "..") or "|" in target:
        raise ValueError("缺少会话 ID")
    rows = sessions(db, home, source, key=target, limit=2)
    if len(rows) != 1:
        raise ValueError("会话不存在或有多个匹配，请用 list 核对来源及完整 ID")
    return rows[0]


def lines(path):
    if path.suffix == ".zstd":
        try:
            from compression import zstd
        except ImportError:
            import zstandard as zstd
        stream = zstd.open(path, "rb")
    else:
        stream = path.open("rb")
    with stream:
        for line in stream:
            if line.strip():
                try:
                    obj = json.loads(line)
                    yield obj if isinstance(obj, dict) else None
                except (ValueError, UnicodeError):
                    yield None


def database_records(path, src, key):
    # Read only this session, including committed WAL data. Never copy the database.
    with closing(conn(path)) as c:
        if src in ("zcode", "opencode"):
            seq = (
                "sequence,"
                if any(r[1] == "sequence" for r in c.execute("pragma table_info(part)"))
                else ""
            )
            row = c.execute("select title,directory from session where id=?", (key,)).fetchone()
            if not row:
                return
            yield {"type": "info", "title": row["title"], "cwd": row["directory"]}
            parts = {}
            for r in c.execute(
                "select message_id,data from part where session_id=? order by "
                + seq
                + "time_created,id",
                (key,),
            ):
                parts.setdefault(r["message_id"], []).append(json.loads(r["data"]))
            for r in c.execute(
                "select id,time_created,data from message where session_id=? "
                "order by time_created,id",
                (key,),
            ):
                m = json.loads(r["data"])
                yield dict(
                    type="message",
                    timestamp=r["time_created"],
                    id=r["id"],
                    role=m.get("role"),
                    model=m.get("modelID") or m.get("model"),
                    usage=m.get("tokens"),
                    content=parts.get(r["id"], []),
                )
        elif src == "raccoon":
            for r in c.execute(
                "select role,seq,created_at_ms,payload_json from messages "
                "where session_id=? and active=1 and visible=1 order by seq",
                (key,),
            ):
                payload = json.loads(r["payload_json"])
                body = payload.get("content")
                if isinstance(body, dict):
                    body = body.get("stages", [body])
                yield dict(
                    type="message",
                    id=r["seq"],
                    timestamp=r["created_at_ms"],
                    role=r["role"],
                    content=body,
                )
        else:
            for r in c.execute(
                "select chunk_index,user_body,agent_body from conversations_fts "
                "where conversation_id=? and chunk_index>=0 order by chunk_index",
                (key,),
            ):
                for role, col in [("user", "user_body"), ("assistant", "agent_body")]:
                    if r[col]:
                        yield dict(type="message", role=role, content=r[col], chunk=r["chunk_index"])


def text(x):
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    if isinstance(x, list):
        return "\n".join(text(i) for i in x)
    if isinstance(x, dict) and isinstance(x.get("text"), str):
        return x["text"]
    return json.dumps(x, ensure_ascii=False)


def public(value):
    """Exclude private/internal blocks and opaque payloads even in source excerpts."""
    if isinstance(value, list):
        return [public(x) for x in value if not private(x)]
    if isinstance(value, dict):
        return {
            k: public(v)
            for k, v in value.items()
            if k
            not in {
                "encrypted_content",
                "base_instructions",
                "developer_instructions",
                "internal_chat_message_metadata_passthrough",
                "reasoningContent",
                "reasoning_content",
                "thinking",
                "signature",
                "rawContent",
                "stream",
                "requestTokenAnchor",
                "systemPrompt",
                "instructions",
            }
            and not private(v)
        }
    return value


def private(x):
    return isinstance(x, dict) and (
        x.get("type")
        in (
            "thinking",
            "redacted_thinking",
            "reasoning",
            "reasoning_text",
            "encrypted_content",
            "think",
            "agent_reasoning",
        )
        or x.get("role") in ("system", "developer")
        or x.get("channel") == "analysis"
    )


def excerpt(obj):
    """Keep images exclusively in attachments/, independent of redaction flags."""
    if isinstance(obj, list):
        return [excerpt(x) for x in obj if not private(x)]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if (k == "data" and obj.get("type") == "base64") or (
                k == "result" and obj.get("type") == "image_generation_call"
            ):
                out[k] = "[image]"
            else:
                out[k] = excerpt(v)
        return out
    if isinstance(obj, str) and "data:image/" in obj:
        return re.sub(r"data:image/[\w.+-]+;base64,[A-Za-z0-9+/=]+", "[image]", obj)
    return obj


def image_ref(b):
    src = b.get("source") or b.get("image_url") or b.get("imageUrl") or b.get("url") or {}
    src = src if isinstance(src, dict) else {"url": src}
    url = str(src.get("url") or "")
    data = src.get("data") if src.get("type") == "base64" else None
    if url.startswith("data:image/") and ";base64," in url:
        data = url.split(",", 1)[1]
    attachment = b.get("attachment") or {}
    return dict(
        attachment_id=attachment.get("attachmentId"),
        artifact=url if url.startswith("zcode-artifact://") else None,
        filename=attachment.get("name") or b.get("original_filename") or b.get("filename") or "image",
        mime=b.get("mime") or src.get("media_type"),
        blob_path=b.get("blob_path"),
        _base64=data,
        remote=url.startswith(("https://", "http://")),
    )


class Session:
    def __init__(self, row, level):
        self.src = row["source"]
        self.key = row["sid"].split("|", 1)[-1]
        self.meta = dict(
            sid=row["sid"],
            source=self.src,
            level=level,
            src_file=row.get("src_file") or "",
            title=row.get("title") or "",
            cwd=row.get("project") or "",
            models=[],
            files_tracked={},
            attachments=[],
            usage_series=[],
            turn_changes=[],
            warnings=[],
            counts=Counter(),
            lines=0,
        )
        self.events, self.raw = [], []
        self.calls = {}
        self.fallback = []
        self.parent_ids = set()
        self.inherited = False
        self.fork_time = None
        self.ts = None

    def emit(self, kind, **data):
        self.events.append(dict(kind=kind, ts=self.ts, **data))

    def call(self, b):
        call = (
            b.get("call_id") or b.get("callId") or b.get("toolCallId") or b.get("callID") or b.get("id")
        )
        fn = b.get("function") or b
        name = fn.get("name") or fn.get("toolName") or fn.get("tool") or "tool"
        args = next((fn[k] for k in ("arguments", "input", "args", "toolParams") if k in fn), {})
        if call:
            self.calls[call] = name
        self.emit("tool_call", name=name, args=args, callId=call, status=b.get("status"))

    def result(self, b, content):
        call = (
            b.get("call_id")
            or b.get("callId")
            or b.get("toolCallId")
            or b.get("tool_use_id")
            or b.get("tool_call_id")
            or b.get("callID")
        )
        name = b.get("name") or b.get("toolName") or self.calls.get(call, "tool")
        status = "error" if b.get("is_error") or b.get("isError") else b.get("status")
        images = []
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") in IMAGE_TYPES:
                    images.append(image_ref(block))
                    parts.append("[图片]")
                else:
                    parts.append(text(block))
            content = "\n".join(parts)
        self.meta["attachments"].extend(images)
        self.emit(
            "tool_result", callId=call, name=name, status=status or "", text=text(content), images=images
        )

    def usage(self, data, total=None, scope="用量"):
        if not isinstance(data, dict):
            return
        if total is None:
            total = data.get("total_tokens", data.get("totalTokens", data.get("total")))
        if total is None:
            nums = [data.get(k) for k in ("input_tokens", "output_tokens", "input", "output")]
            if any(isinstance(x, (int, float)) for x in nums):
                total = sum(x for x in nums if isinstance(x, (int, float)))
                scope = "输入与输出合计"
        if total is None and not data:
            return
        self.emit("context-usage", contextTokens=total, usageByCategory=data, scope=scope)
        self.meta["usage_series"].append(self.events[-1])

    def changes(self, files, reason=""):
        clean = []
        for f in files or []:
            if isinstance(f, str):
                f = {"path": f}
            if isinstance(f, dict) and (f.get("path") or f.get("relativePath")):
                clean.append(
                    dict(
                        path=f.get("path") or f.get("relativePath"),
                        operation=f.get("operation") or f.get("changeType") or f.get("type") or "记录",
                    )
                )
        self.emit("turn-end", turnFileChanges=clean, stopReason=reason, finishReason="")
        self.meta["turn_changes"].append(self.events[-1])

    def message(self, m, outer):
        role = m.get("role") or outer.get("type")
        if role not in ("user", "assistant", "tool", "summary"):
            return
        content = m.get("content")
        if (
            role == "tool"
            and self.src != ".catpaw"
            and not (
                isinstance(content, list)
                and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in content)
            )
        ):
            self.result(m, content)
            return
        blocks = content if isinstance(content, list) else [content]
        parts, images = [], []
        usage = m.get("usage")

        def flush():
            if parts or images:
                body = "\n".join(parts)
                # Codex stores environment metadata as a separate user record.
                if self.src in ROLLOUT and body.lstrip().startswith(
                    (
                        "# AGENTS.md instructions for ",
                        "<environment_context>",
                        "<permissions instructions>",
                    )
                ):
                    self.emit("context", text=body)
                else:
                    self.emit(
                        "message",
                        role=role,
                        text=body,
                        images=list(images),
                        id=outer.get("uuid") or outer.get("id") or m.get("id"),
                        parentId=outer.get("parentUuid") or outer.get("parentId"),
                        phase=m.get("phase"),
                    )
                self.meta["attachments"].extend(images)
                parts.clear()
                images.clear()

        for b in blocks:
            if not isinstance(b, dict):
                if b:
                    parts.append(text(b))
                continue
            typ = b.get("type")
            if b.get("synthetic") or b.get("ignored"):
                if b.get("text"):
                    self.emit("context", text=b["text"])
                continue
            if typ in ("text", "input_text", "output_text", "generate", "markdown", None):
                body = b.get("text") or b.get("content") or b.get("markdown") or b.get("value")
                if body:
                    parts.append(text(body))
            elif typ in IMAGE_TYPES:
                images.append(image_ref(b))
                details = b.get("content") if isinstance(b.get("content"), dict) else b
                if details is not b:
                    images[-1] = image_ref(details)
                parts.append(
                    "[图片]"
                    if typ != "file"
                    else "[附件 " + str(details.get("filename") or details.get("path") or "") + "]"
                )
            elif typ == "tool_use":
                flush()
                self.call(b)
            elif typ == "tool_result":
                flush()
                self.result(b, b.get("content", b.get("toolResult")))
            elif typ in ("tool", "local_agent_tool_call"):
                flush()
                st = b.get("state") or b.get("content") or {}
                if not isinstance(st, dict):
                    continue
                tool = {**b, **st}
                self.call(tool)
                if "output" in st or "error" in st:
                    self.result(tool, st.get("output") or st.get("error"))
                for attachment in st.get("attachments") or []:
                    if isinstance(attachment, dict):
                        images.append(image_ref(attachment))
            elif typ == "step-finish":
                usage = b.get("tokens") or usage
            elif typ == "patch":
                self.changes(b.get("files"))
            elif typ == "change_set":
                self.changes((b.get("content") or {}).get("filesPreview"))
        for link in m.get("image_link_list") or []:
            images.append(image_ref({"url": link if isinstance(link, str) else ""}))
        flush()
        for call in m.get("tool_calls") or []:
            self.call(call)
        if usage:
            self.usage(usage, scope="消息用量")

    def ingest(self, raw):
        if not raw:
            self.meta["counts"]["malformed"] += 1
            return
        typ = raw.get("type", "")
        src = self.src
        if src in FLAT | NESTED and raw.get("sessionId") not in (None, "", self.key):
            return
        if src in ROLLOUT:
            payload = raw.get("payload") or {}
            if not isinstance(payload, dict):
                return
            if typ == "session_meta":
                owner = payload.get("id")
                if owner in self.parent_ids:
                    self.inherited = True
                    if "已跳过继承的父会话历史" not in self.meta["warnings"]:
                        self.meta["warnings"].append("已跳过继承的父会话历史")
                    return
                if owner not in (None, self.key):
                    raise ValueError("会话 ID 不符")
                self.parent_ids.update(
                    x for x in (payload.get("forked_from_id"), payload.get("parent_thread_id")) if x
                )
                self.fork_time = epoch(payload.get("timestamp") or raw.get("timestamp"))
                self.inherited = False
            if self.inherited:
                stamp = epoch(raw.get("timestamp"))
                if payload.get("thread_id") == self.key or (
                    self.fork_time
                    and stamp
                    and stamp >= self.fork_time
                    and typ == "event_msg"
                    and payload.get("type") == "task_started"
                ):
                    self.inherited = False
                else:
                    return
        if src == "dsh" and typ == "session" and raw.get("id") not in (None, self.key):
            raise ValueError("DSH 会话 ID 不符")
        if src == "trae-cn" and "trae:" + str(raw.get("message_id")) != self.key:
            return
        self.ts = epoch(
            raw.get("timestamp")
            or raw.get("time")
            or raw.get("createdAt")
            or raw.get("message_summary_time")
        )
        self.meta["lines"] += 1
        self.meta["counts"][typ or raw.get("role") or "summary"] += 1
        if private(raw):
            return
        if src in ROLLOUT and typ in ("response_item", "session_meta", "event_msg", "turn_context"):
            o = raw.get("payload") or {}
            if private(o):
                return
            t = o.get("type") or typ
            if typ == "event_msg" and t in ("user_message", "agent_message"):
                if o.get("message"):
                    self.fallback.append(
                        dict(
                            kind="message",
                            ts=self.ts,
                            text=o["message"],
                            role="user" if t == "user_message" else "assistant",
                        )
                    )
                return
            if t not in (
                "session_meta",
                "turn_context",
                "message",
                "function_call",
                "custom_tool_call",
                "function_call_output",
                "custom_tool_call_output",
                "token_count",
                "patch_apply_end",
                "task_complete",
                "turn_aborted",
                "web_search_call",
                "image_generation_call",
            ):
                return
            if t in ("session_meta", "turn_context"):
                o = {
                    k: o[k]
                    for k in (
                        "id",
                        "cwd",
                        "timestamp",
                        "model",
                        "turn_id",
                        "cli_version",
                        "model_provider",
                    )
                    if k in o
                }
            elif t == "token_count":
                o = dict(type=t, info=o.get("info"))
            raw = {**raw, "payload": o}
        elif src == "dsh":
            if typ not in (
                "user/message",
                "assistant/message",
                "tool/call",
                "tool/result",
                "turn/end",
                "session",
                "session/title",
                "workspace/changes",
            ):
                return
            o = raw.get("data") or raw
            t = typ
        else:
            t, o = typ, raw
            if src in ROLLOUT and typ != "token_usage_record":
                return
        m = o.get("message") if isinstance(o.get("message"), dict) else o
        if src == "dsh" and typ == "user/message" and isinstance(o.get("source"), dict):
            if o["source"].get("kind") not in (None, "user", "user-approval"):
                return
        if private(m) or raw.get("isMeta"):
            return
        if t not in (
            "info",
            "session_meta",
            "turn_context",
            "session",
            "session-meta",
            "ai-title",
            "workspace-directories",
            "runtime-config",
            "session/title",
            "token_usage_record",
            "file-history-snapshot",
            "context-usage",
            "acp-terminal-state",
            "token_count",
            "function_call",
            "custom_tool_call",
            "tool/call",
            "function_call_result",
            "function_call_output",
            "custom_tool_call_output",
            "tool/result",
            "patch_apply_end",
            "task_complete",
            "turn_aborted",
            "turn/end",
            "workspace/changes",
            "web_search_call",
            "image_generation_call",
            "user/message",
            "assistant/message",
            "message",
            "user",
            "assistant",
            "tool",
            "",
        ) and not m.get("role"):
            self.meta["counts"]["other"] += 1
            return
        self.raw.append(raw)
        o = public(o)
        m = o.get("message") if isinstance(o.get("message"), dict) else o
        pd = o.get("providerData") or {}
        if o.get("cwd"):
            self.meta["cwd"] = o["cwd"]
        model = m.get("model") or pd.get("model") or pd.get("requestModelName") or o.get("model")
        if isinstance(model, dict):
            model = model.get("modelID")
        if model and str(model) not in self.meta["models"]:
            self.meta["models"].append(str(model))
        if src == "trae-cn":
            body = "\n".join(
                tag + " " + text(o[k])
                for tag, k in [
                    ("意图", "intent"),
                    ("动作", "actions"),
                    ("结论", "outcome"),
                    ("经验", "learned"),
                ]
                if o.get(k)
            )
            if body:
                self.emit("message", role="summary", text=body)
        elif t in ("ai-title", "info", "session/title"):
            self.meta["title"] = o.get("aiTitle") or o.get("title") or self.meta["title"]
        elif t == "file-history-snapshot":
            tracked = (o.get("snapshot") or {}).get("trackedFileBackups") or {}
            self.meta["files_tracked"].update(tracked)
            self.emit("file-snapshot", files=list(tracked))
        elif t in ("function_call", "custom_tool_call", "tool/call"):
            self.call(o)
        elif t in ("web_search_call", "image_generation_call"):
            self.call(dict(name=t, id=o.get("id"), arguments=o.get("action")))
            if o.get("result"):
                self.result(
                    {"callId": o.get("id")},
                    [{"type": "image", "source": {"type": "base64", "data": o["result"]}}],
                )
        elif t in ("function_call_result", "function_call_output", "custom_tool_call_output"):
            self.result(o, o.get("output"))
        elif t == "tool/result":
            self.result(m, m.get("content"))
        elif t == "context-usage":
            self.usage(o.get("usageByCategory") or {}, o.get("contextTokens"), "上下文")
        elif t == "token_count":
            info = o.get("info") or {}
            self.usage(
                info.get("last_token_usage") or info.get("total_token_usage") or {},
                scope="最近请求" if info.get("last_token_usage") else "会话累计",
            )
        elif t == "token_usage_record":
            self.meta["last_usage"] = o.get("thread_token_usage") or o.get("usage")
        elif t == "acp-terminal-state":
            self.changes(pd.get("turnFileChanges"), o.get("stopReason"))
        elif t == "patch_apply_end" and o.get("success"):
            self.changes(
                [
                    dict(path=p, operation=(v or {}).get("type"))
                    for p, v in (o.get("changes") or {}).items()
                ]
            )
        elif t in ("turn/end", "task_complete", "turn_aborted"):
            self.changes([], t)
        elif t in ("user/message", "assistant/message", "message", "user", "assistant", "tool") or m.get(
            "role"
        ):
            self.message(m, o)
            if m is not o and o.get("usage"):
                self.usage(o["usage"], scope="请求用量")

    def finish(self, row):
        roles = {e.get("role") for e in self.events}
        missing = [e for e in self.fallback if e["role"] not in roles]
        if missing:
            self.events.extend(missing)
            self.events.sort(key=lambda e: e["ts"] or 0)
        if not any(e["kind"] in ("message", "tool_call", "tool_result") for e in self.events):
            raise ValueError("没有可读事件")
        if self.meta["counts"]["malformed"]:
            self.meta["warnings"].append("存在未能解析的记录，详见 counts.malformed")
        times = [e["ts"] for e in self.events if e["ts"]]
        self.meta.update(
            first_ts=min(times, default=epoch(row.get("started"))),
            last_ts=max(times, default=epoch(row.get("ended"))),
        )
        if not self.meta["usage_series"] and self.meta.get("last_usage"):
            self.usage(self.meta["last_usage"], scope="会话累计")
        if self.meta["level"] == "native" and not any(
            e.get("role") in ("user", "assistant") for e in self.events
        ):
            self.meta["warnings"].append("仅解析到工具事件，未识别对话正文")
        return self.events, self.meta, self.raw


IMAGE_TYPES = ("image", "input_image", "output_image", "image_url", "file", "image_blob_ref")


def read(row, db, indexed_only=False, strict=False):
    src, key = row["source"], row["sid"].split("|", 1)[-1]
    path = Path(row.get("src_file") or "")
    reason = "按参数选择索引" if indexed_only else "原生文件不可用或格式未适配"
    if (
        not indexed_only
        and src in KNOWN
        and path.is_file()
        and path.suffix.lower() in (".db", ".sqlite", ".sqlite3", ".jsonl", ".zstd")
    ):
        try:
            level = {"antigravity": "chunks", "trae-cn": "summary"}.get(src, "native")
            data = Session(row, level)
            if src == "doubao" and key not in path.parts:
                raise ValueError("会话目录不匹配")
            seq = database_records(path, src, key) if src in DATABASE else lines(path)
            for obj in seq:
                data.ingest(obj)
            return data.finish(row)
        except (
            sqlite3.Error,
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            ImportError,
            EOFError,
            RuntimeError,
        ) as exc:
            if strict:
                raise
            if data.parent_ids or (isinstance(exc, ValueError) and "ID 不符" in str(exc)):
                raise
            reason = "原生解析失败 (" + type(exc).__name__ + ")"
    if strict:
        raise ValueError(reason)
    if not db.is_file():
        raise ValueError(reason + "，没有可用索引")
    data = Session(row, "summary" if src == "trae-cn" else "indexed")
    data.meta["warnings"].append(reason + "，使用 AgentFind 索引，可能缺少工具细节、用量及附件")
    with closing(conn(db)) as c:
        for r in c.execute(
            "select role,ts,seq,body from msg_fts where sid=? order by seq", (row["sid"],)
        ):
            if r["role"] not in ("user", "assistant", "tool", "summary"):
                continue
            data.ts = epoch(r["ts"])
            data.meta["lines"] += 1
            data.meta["counts"][r["role"]] += 1
            data.emit("message", role=r["role"], text=r["body"] or "", seq=r["seq"])
    return data.finish(row)
