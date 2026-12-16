"""Synthetic archives only. No access to actual session or memory databases."""

import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_conversation as app
import session_sources as src

PNG = b"\x89PNG\r\n\x1a\nfixture"
DATA = base64.b64encode(PNG).decode()
LINK = "data:image/png;base64," + DATA
SECRET = "sk-proj-" + "A" * 24


def jsonl(p, items):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x) + "\n" for x in items), encoding="utf-8")
    return p


def rollout(key):
    return [
        {"type": "session_meta", "payload": {"id": key, "base_instructions": "PRIVATE"}},
        {"type": "event_msg", "payload": {"type": "user_message", "message": "Example"}},
        {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "Example"},
                    {"type": "input_image", "image_url": LINK},
                ],
            },
        },
        {
            "type": "response_item",
            "payload": {"type": "message", "role": "developer", "content": "PRIVATE"},
        },
        {"type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "PRIVATE"}},
        {
            "type": "response_item",
            "payload": {
                "type": "function_call",
                "call_id": "1",
                "name": "Run",
                "arguments": json.dumps({"cmd": "echo hello", "password": "SENSITIVE"}),
            },
        },
        {
            "type": "response_item",
            "payload": {
                "type": "function_call_output",
                "call_id": "1",
                "output": "test-run\nCookie: x=SENSITIVE; y=SENSITIVE\n" + SECRET,
            },
        },
        {
            "type": "event_msg",
            "payload": {"type": "token_count", "info": {"last_token_usage": {"total_tokens": 80}}},
        },
        {
            "type": "event_msg",
            "payload": {
                "type": "patch_apply_end",
                "success": True,
                "changes": {"test.txt": {"type": "add"}},
            },
        },
        {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": '<details onclick="BAD()"><script>BAD()</script>'}
                ],
            },
        },
    ]


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = h = Path(self.tmp.name)
        self.db = h / "index.sqlite"
        self.output = h / "exports"
        for obj in [
            patch.multiple(
                app,
                HOME=h,
                WB=h / ".workbuddy",
                WB_DB=h / "missing",
                AGENTFIND_DB=self.db,
                AGENTHUB_DB=h / "memory.sqlite",
                AGENTHUB_SOURCES=h / "cfg",
            ),
            patch.dict(
                os.environ, {"CODEX_HOME": str(h / ".codex"), "CODEX_THREAD_ID": "abc"}, clear=True
            ),
        ]:
            obj.start()
            self.addCleanup(obj.stop)
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript(
                """
            create table session(sid primary key,source,title,src_file,project,project_name,started,day,n_msg);
            create table msg_fts(sid,seq,ts,role,body);
            """
            )

    def add(self, s, key, path, day="2026-01-01"):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute(
                "insert into session values (?,?,?,?,?,?,?,?,?)",
                (s + "|" + key, s, "demo " + SECRET, str(path), "project", "project", day, day, 1),
            )
            c.execute(
                "insert into msg_fts values (?,1,100,'user',?)", (s + "|" + key, "fallback " + SECRET)
            )
            c.commit()

    def cli(self, *args, code=0):
        out = io.StringIO()
        with patch.object(
            sys, "argv", ["export", "--out", str(self.output), "--cwd", str(self.home), *args]
        ), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(app.main(), code, out.getvalue())
        return out.getvalue()

    def check(self, d):
        self.assertNotIn(SECRET, d.name)
        for p in d.rglob("*"):
            if not p.is_file() or p.suffix == ".png":
                continue
            body = p.read_text(encoding="utf-8")
            for bad in [SECRET, "PRIVATE", "SENSITIVE", "WRONG_SESSION", DATA]:
                self.assertNotIn(bad, body, p.name)
            if p.suffix == ".json":
                json.loads(body)
            if p.suffix == ".jsonl":
                for line in body.splitlines():
                    json.loads(line)
        m = json.loads((d / "manifest.json").read_text(encoding="utf8"))
        for entry in m["files"]:
            b = (d / entry["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(b).hexdigest(), entry["sha256"])
        return m

    def test_folder_and_weekly_review(self):
        from datetime import datetime, timedelta
        import review_exports as review

        state = self.home / "review"
        (state / "state").mkdir(parents=True)
        (state / "output").mkdir()
        self.add("codex", "abc", jsonl(self.home / "abc.jsonl", rollout("abc")))
        with patch.object(review, "project", return_value=state):
            self.cli("current")
            self.assertFalse((state / "state" / "exports.sqlite").exists())
            for w in ("first", "second"):
                with patch.object(
                    sys, "argv", ["export", "current", "--cwd", str(self.home / w)]
                ), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(app.main(), 0)
            a, b = [
                next((self.home / w / "output" / "conversation-export").iterdir())
                for w in ("first", "second")
            ]
            self.assertFalse(list(self.home.rglob("*.zip")))
            dates = [datetime.fromisoformat(self.check(d)["exported_at"]) for d in (a, b)]
            cutoff = min(dates) + timedelta(days=30)
            later = max(dates) + timedelta(days=31)
            self.assertEqual(review.report(cutoff), 0)
            self.assertEqual(review.report(later), 2)
            (a / ".keep").touch()
            self.assertEqual(review.report(later), 1)
            (b / "work-log.md").write_text("edited", encoding="utf8")
            self.assertEqual(review.report(later), 0)
            self.assertTrue((a / "conversation.md").exists())
            self.assertEqual((b / "work-log.md").read_text(encoding="utf8"), "edited")

    def test_current_codex(self):
        p = jsonl(self.home / "rollout-abc.jsonl", rollout("abc"))
        self.add("codex", "abc", p)
        original = p.read_bytes()
        self.cli("current", "--inspect", "--strict")
        self.assertFalse(self.output.exists())
        self.cli("current", "--zip", "--strict", "--max-tool-chars", "3")
        d = next(x for x in self.output.iterdir() if x.is_dir())
        m = self.check(d)
        self.assertEqual(m["level"], "native")
        self.assertEqual(m["stats"]["turns"], 1)
        self.assertEqual(m["stats"]["tool_results"], 1)
        self.assertEqual(m["stats"]["files_changed"], 1)
        self.assertEqual(m["stats"]["attachments_saved"], 1)
        self.assertIn("test-run", (d / "conversation.jsonl").read_text(encoding="utf8"))
        self.assertNotIn("<script>BAD", (d / "index.html").read_text(encoding="utf8"))
        self.assertFalse((d / "memory").exists())
        with zipfile.ZipFile(str(d) + ".zip") as z:
            self.assertIsNone(z.testzip())
        self.cli("--sid", "codex|abc", "--no-attachments")
        d2 = next(x for x in self.output.iterdir() if x.is_dir() and x != d)
        self.check(d2)
        self.assertFalse((d2 / "attachments").exists())
        self.assertEqual(original, p.read_bytes())

    def test_local_without_index(self):
        self.db.unlink()
        jsonl(
            self.home / ".codex/sessions/2026/01/01/rollout-2026-01-01T10-00-00-abc.jsonl",
            rollout("abc"),
        )
        self.cli("--no-raw", "--no-html")
        d = next(self.output.iterdir())
        self.assertFalse((d / "raw").exists())
        self.assertFalse((d / "index.html").exists())
        self.check(d)

    def test_sources_and_batch(self):
        for s in sorted(src.FLAT | src.NESTED | {"doubao", "astudio"}):
            if s in src.FLAT:
                items = [
                    dict(type="message", role="user", sessionId="same", content="hello"),
                    dict(type="message", role="user", sessionId="other", content="WRONG_SESSION"),
                    dict(
                        type="function_call", callId="1", name="Write", arguments=dict(token="SENSITIVE")
                    ),
                    dict(type="function_call_result", callId="1", output=dict(text="ok")),
                ]
            elif s == "astudio":
                items = rollout("same")
            elif s == "doubao":
                items = [
                    dict(role="user", content="hello"),
                    dict(
                        role="assistant",
                        tool_calls=[dict(id="1", function=dict(name="Read", arguments="{}"))],
                    ),
                    dict(role="tool", tool_call_id="1", content="ok"),
                ]
            else:
                items = [
                    dict(type="user", message=dict(content="hello")),
                    dict(
                        type="assistant",
                        message=dict(
                            content=[
                                dict(type="thinking", thinking="PRIVATE"),
                                dict(type="tool_use", id="1", name="Read", input={"file_path": "a"}),
                            ]
                        ),
                    ),
                    dict(
                        type="user",
                        message=dict(content=[dict(type="tool_result", tool_use_id="1", content="ok")]),
                    ),
                ]
            p = jsonl(self.home / s / "same" / "same.jsonl", items)
            self.add(s, "same", p)
        self.cli("--sid", "same", code=2)
        self.cli("--batch", "--project", "project", "--strict")
        self.assertEqual(len(list(self.output.iterdir())), 10)
        for d in self.output.iterdir():
            stats = self.check(d)["stats"]
            self.assertEqual((stats["turns"], stats["tool_calls"], stats["tool_results"]), (1, 1, 1))

    def test_summary_and_fallback(self):
        p = jsonl(
            self.home / "trae.jsonl",
            [dict(message_id="x", intent="study"), dict(message_id="y", intent="WRONG_SESSION")],
        )
        self.add("trae-cn", "trae:x", p)
        self.add("codex", "abc", "missing.jsonl", "2026-12-02")
        self.cli("current", "--strict", code=1)
        self.cli("--batch", "--until", "2026-02-01", "--limit", "1")
        d = next(self.output.iterdir())
        self.assertEqual(self.check(d)["level"], "summary")
        self.cli("current")
        d = next(x for x in self.output.iterdir() if x != d)
        self.assertEqual(self.check(d)["level"], "indexed")
        self.assertTrue((d / "work-log.md").exists())
        self.assertFalse((d / "raw").exists())

    def test_sqlite_sessions(self):
        path = self.home / "data.db"
        with contextlib.closing(sqlite3.connect(path)) as c:
            c.executescript(
                """
            create table session(id,title,directory);
            create table message(id,session_id,time_created,data);
            create table part(id,message_id,session_id,time_created,data);
            insert into session values('a','demo','proj');
            insert into message values('m','a',10,'{"role":"user"}');
            insert into part values(1,'m','a',10,'{"type":"text","text":"hello"}');
            insert into part values(2,'m','b',10,'{"type":"text","text":"WRONG_SESSION"}');
            create table messages(session_id,seq,role,active,visible,created_at_ms,payload_json);
            insert into messages values('a',1,'assistant',1,1,10,'{"content":{"stages":[{"type":"generate","content":"hello"}]}}');
            insert into messages values('a',2,'user',1,0,20,'{"content":"WRONG_SESSION"}');
            create table conversations_fts(conversation_id,chunk_index,user_body,agent_body);
            insert into conversations_fts values('a',1,'hello','answer');
            insert into conversations_fts values('b',1,'WRONG_SESSION','');
            """
            )
        for s in src.DATABASE:
            self.add(s, "a", path)
        self.cli("--batch", "--project", "project", "--strict")
        for d in self.output.iterdir():
            self.check(d)
            self.assertIn("hello", (d / "conversation.md").read_text(encoding="utf8"))

    def test_fork(self):
        child = rollout("child")
        child[0]["payload"]["forked_from_id"] = "old"
        items = [
            child[0],
            rollout("old")[0],
            dict(
                type="response_item", payload=dict(type="message", role="user", content="WRONG_SESSION")
            ),
            dict(type="event_msg", payload=dict(type="thread_settings_applied", thread_id="child")),
            *child[1:],
        ]
        self.add("codex", "child", jsonl(self.home / "fork.jsonl", items))
        self.cli("--sid", "codex|child", "--strict")
        m = self.check(next(self.output.iterdir()))
        self.assertEqual(m["stats"]["turns"], 1)

    def test_memory_and_no_attachments(self):
        p = jsonl(self.home / "abc.jsonl", rollout("abc"))
        self.add("codex", "abc", p)
        with contextlib.closing(sqlite3.connect(app.AGENTHUB_DB)) as c:
            c.executescript(
                """
            create table notes(id,ts,day,agent,kind,topic,tags,content,src,sig,scope,project,mkey,pinned,superseded);
            insert into notes(id,project,content,scope) values(1,'project','allowed','project'),(2,'other','WRONG_SESSION','project');
            create table dispatches(id,ts,product,cwd,prompt,exit_code,dur,role);
            insert into dispatches(prompt) values('WRONG_SESSION');
            """
            )
        self.cli("current", "--memory-scope", "project")
        d = next(self.output.iterdir())
        self.check(d)
        self.assertIn("allowed", (d / "memory/shared-memory.md").read_text(encoding="utf8"))
        self.cli("current", "--no-attachments", "--no-redact")
        d2 = next(x for x in self.output.iterdir() if x != d)
        raw = (d2 / "raw/session.jsonl").read_text(encoding="utf8")
        self.assertIn(SECRET, raw)
        self.assertNotIn(DATA, raw)

    def test_local_images(self):
        digest = hashlib.sha256(PNG).hexdigest()
        dsh = self.home / ".dsh/attachments/v1/objects" / digest[:2] / digest
        zcode = self.home / ".zcode/cli/artifacts/ses_demo/prompt-tool-result-abc.txt"
        wb = self.home / ".workbuddy/blobs/aa/demo.png"
        for file in (dsh, zcode, wb):
            file.parent.mkdir(parents=True)
            file.write_bytes(PNG if file != zcode else LINK.encode())
        self.output.mkdir()
        for s, item in [
            ("dsh", dict(attachment_id="sha256:" + digest)),
            ("zcode", dict(artifact="zcode-artifact://ses_demo/tool-result-abc")),
            (".workbuddy", dict(blob_path=str(wb))),
        ]:
            app.save_image(item, self.output, s, "ses_demo")
            self.assertEqual((self.output / item["rel"]).read_bytes(), PNG)
        outside = self.home / "outside.png"
        outside.write_bytes(PNG)
        item = dict(blob_path=str(outside))
        app.save_image(item, self.output, ".workbuddy", "other")
        self.assertNotIn("rel", item)

    def test_workbuddy_current_and_all_memory(self):
        p = jsonl(self.home / "w.jsonl", [dict(type="message", role="user", content="hello")])
        self.add(".workbuddy", "w", p)
        (self.home / "AGENTS.md").write_text("token=SENSITIVE", encoding="utf8")
        with patch.dict(
            os.environ, {"WORKBUDDY_SESSION_ID": "w", "CODEBUDDY_SESSION_ID": "w"}, clear=True
        ):
            self.cli("current", "--strict", "--memory-scope", "all")
        d = next(self.output.iterdir())
        self.assertEqual(self.check(d)["source"], ".workbuddy")
        self.assertTrue((d / "memory/user-memory/AGENTS.md").is_file())

    def test_dsh(self):
        try:
            from compression import zstd
        except ImportError:
            self.skipTest("requires Python 3.14")
        path = self.home / "a.jsonl.zstd"
        items = [
            dict(type="session", id="a"),
            dict(type="user/message", data=dict(role="user", content="hello")),
            dict(type="tool/call", data=dict(name="Read", callId="x", arguments={})),
            dict(type="tool/result", data=dict(message=dict(toolCallId="x", content="ok"))),
        ]
        path.write_bytes(zstd.compress("\n".join(map(json.dumps, items)).encode()))
        self.add("dsh", "a", path)
        self.cli("--sid", "dsh|a", "--strict")
        self.assertEqual(self.check(next(self.output.iterdir()))["stats"]["tool_calls"], 1)


if __name__ == "__main__":
    unittest.main()
