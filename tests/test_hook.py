import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import wxpusher_hook as app

SOURCE = Path(app.__file__).parent
FAKE = "SPT_" + "test" * 7
STOP = dict(hook_event_name="Stop", cwd="/private/测试项目", session_id="session",
            last_assistant_message="完成 <img src=x>\n" + FAKE, session_title="任务标题")


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hook ' 中文 ")
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name)
        root = h / ".wxpusher-agent-notify-hook"
        root.mkdir(parents=True)
        self.targets = {"codex": h / ".codex/hooks.json", "claude": h / ".claude/settings.json"}
        for mock in (patch.multiple(app, ROOT=root, SECRET=root / "spt", PROGRAM=root / "wxpusher_hook.py",
                                    LEGACY=h / ".config/wxpusher-agent-notify-hook",
                                    CONFIG=root / "config.json", CLI=h / ".local/bin/wxpusher-hook",
                                    TARGETS=self.targets, CODEX=h / ".codex", CLAUDE=h / ".claude"),
                     patch.dict(os.environ, {"HOME": str(h), "WXPUSHER_SPT": FAKE, "PATH": os.environ["PATH"]},
                                clear=True),
                     patch("urllib.request.build_opener")):
            self.addCleanup(mock.stop)
            self.network = mock.start()

    def run_cli(self, *args, stdin="", **env):
        return subprocess.run(args, text=True, input=stdin, capture_output=True, timeout=15,
                              env={**os.environ, "PYTHON": sys.executable, "WXPUSHER_DRY_RUN": "1", **env})

    def install(self, *args, **env):
        r = self.run_cli("bash", SOURCE / "install.sh", "--yes", *args, **env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_markdown_modes(self):
        for mode in app.MODES:
            msg = app.render("codex", STOP, "已回复", mode)
            self.assertEqual(msg["contentType"], 3)
            text = json.dumps(msg, ensure_ascii=False)
            self.assertIn("测试项目", text)
            for word in (FAKE, "/private", "<img", "session"):
                self.assertNotIn(word, text)
            self.assertEqual(mode != "status", "任务标题" in text)
            self.assertEqual(mode != "status", "&lt;img" in text)

    def test_long_and_missing(self):
        for mode in app.MODES:
            for text in (None, "", '"😀' * 40000, "&" * 70000):
                msg = app.render("claude", dict(STOP, last_assistant_message=text, session_title="a"*300),
                                 "已回复", mode)
                self.assertLessEqual(len(msg["summary"]), 100)
                self.assertLessEqual(len(msg["content"].encode()), 65535)
                self.assertNotIn("<div", msg["content"])
                self.assertTrue(msg["content"].strip())

    def test_redaction(self):
        text = FAKE + '\n"password":"bad"\napi_key=bad\nBearer bad\n-----BEGIN PRIVATE KEY-----bad'
        self.assertNotIn("bad", app.clean(text))
        self.assertNotIn(FAKE, app.clean(text))

    def test_events(self):
        for tool in app.TARGETS:
            self.assertTrue(app.classify(tool, STOP, app.DEFAULT))
            self.assertFalse(app.classify(tool, dict(STOP, agent_id="sub"), app.DEFAULT))
            for name in ("TaskCompleted", "SubagentStop", "PermissionRequest", "Interrupt", "SessionEnd"):
                self.assertIsNone(app.classify(tool, {"hook_event_name": name}, app.DEFAULT))
        for key in app.PROMPTS:
            event = dict(hook_event_name="Notification", notification_type=key, message="sensitive")
            state = app.classify("claude", event, app.DEFAULT)
            self.assertTrue(state)
            self.assertNotIn("sensitive", str(app.render("claude", event, state, "full")))
            self.assertIsNone(app.classify("codex", event, app.DEFAULT))
        self.assertTrue(app.classify("claude", {"hook_event_name": "StopFailure"}, app.DEFAULT))
        self.assertFalse(app.classify("claude", {"hook_event_name": "Notification",
                                                 "notification_type": "idle_prompt"}, app.DEFAULT))

    def test_titles(self):
        app.CODEX.mkdir()
        app.CLAUDE.joinpath("projects").mkdir(parents=True)
        e = {"session_id": "s"}
        (app.CODEX / "session_index.jsonl").write_text('invalid\n{"id":"s","thread_name":"index"}')
        self.assertEqual(app.title("codex", e), "index")
        with contextlib.closing(sqlite3.connect(app.CODEX / "state_1.sqlite")) as db:
            db.execute("CREATE TABLE threads(id,name,title)")
            db.execute("INSERT INTO threads VALUES ('s','display','prompt')")
            db.commit()
        self.assertEqual(app.title("codex", e), "display")
        path = app.CLAUDE / "projects/transcript.jsonl"
        path.write_text('{"type":"custom-title","customTitle":"abc"}\n{"type":"ai-title","aiTitle":"def"}')
        self.assertEqual(app.title("claude", dict(e, transcript_path=str(path))), "abc")
        self.assertFalse(app.title("claude", dict(e, transcript_path=str(app.CODEX / "session_index.jsonl"))))

    def test_response_contract(self):
        call = self.network.return_value.open
        response = call.return_value.__enter__.return_value
        for result in ({"code": 1001}, {"code": 1000}, {"code": 1000, "data": [{"code": 1001}]},
                       {"code": 1000, "success": False, "data": [{"code": 1000}]}):
            response.read.return_value = app.encode(dict(result, msg=FAKE))
            with self.assertRaises(app.Problem) as error:
                app.test_push(FAKE)
            self.assertNotIn(FAKE, str(error.exception))
        response.read.return_value = b'{"code":1000,"data":[{"code":1000}]}'
        with contextlib.redirect_stdout(io.StringIO()):
            app.test_push(FAKE)
        req = call.call_args.args[0]
        self.assertEqual(req.full_url, app.API)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(json.loads(req.data)["spt"], FAKE)
        self.assertEqual(json.loads(req.data)["contentType"], 3)

    def test_dedup_and_retry(self):
        with patch.object(app, "send", return_value="ok") as send:
            send.side_effect = app.Problem("failed")
            with self.assertRaises(app.Problem):
                app.dispatch("codex", STOP)
            send.side_effect = None
            for tool in app.TARGETS:
                app.dispatch(tool, STOP)
                app.dispatch(tool, STOP)
            app.dispatch("codex", dict(STOP, turn_id="next"))
            self.assertEqual(send.call_count, 4)
            self.assertNotIn(FAKE.encode(), (app.ROOT / "recent.db").read_bytes())

    def test_failure_is_nonblocking(self):
        self.network.return_value.open.side_effect = TimeoutError(FAKE)
        with patch("sys.stdin", io.StringIO(json.dumps(STOP))), contextlib.redirect_stdout(io.StringIO()) as out:
            app.hook("codex")
        self.assertEqual(json.loads(out.getvalue()), {})
        self.assertNotIn(FAKE, (app.ROOT / "last-codex.json").read_text())

    def test_full_lifecycle(self):
        existing = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo keep"}]}]},
                    "other": [123]}
        for path in self.targets.values():
            app.atomic(path, app.encode(existing))
        self.install("--mode", "preview")
        self.install()
        self.assertEqual(app.settings()["mode"], "preview")
        self.assertTrue(any((app.ROOT / "backups").glob("*/*.json")))
        self.assertEqual(self.run_cli(app.CLI, "doctor").returncode, 0)
        self.assertEqual(self.run_cli(app.CLI, "update", "--source", SOURCE).returncode, 0)
        for tool, path in self.targets.items():
            obj = app.read_json(path)
            self.assertEqual(len(obj["hooks"]["Stop"]), 2)
            cmd = obj["hooks"]["Stop"][1]["hooks"][0]["command"]
            for raw in ("invalid", "null", json.dumps(STOP)):
                r = self.run_cli("sh", "-c", cmd, stdin=raw)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip(), "{}" if tool == "codex" else "")
            self.assertIn("模拟发送", (app.ROOT / f"last-{tool}.json").read_text())
        self.run_cli(app.CLI, "disable")
        self.assertFalse(app.settings()["enabled"])
        self.run_cli(app.CLI, "enable")
        self.assertTrue(app.settings()["enabled"])
        self.assertEqual(self.run_cli(app.CLI, "uninstall").returncode, 0)
        for path in self.targets.values():
            self.assertEqual(app.read_json(path), existing)
        self.assertFalse(app.CLI.exists())

    def test_bad_config(self):
        path = self.targets["claude"]
        app.atomic(path, b"bad config")
        r = self.run_cli("bash", SOURCE / "install.sh", "--yes")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.targets["codex"].exists())
        self.assertEqual(path.read_bytes(), b"bad config")

    def test_rollback(self):
        a, b = self.home / "a", self.home / "b"
        a.write_bytes(b"before")
        real = app.atomic

        def fail(path, *args):
            if path == b:
                raise OSError()
            real(path, *args)

        with patch.object(app, "atomic", side_effect=fail), self.assertRaises(OSError):
            app.apply({a: (b"after", None), b: (b"new", None)})
        self.assertEqual(a.read_bytes(), b"before")

    def test_private_file(self):
        os.environ.pop("WXPUSHER_SPT")
        with patch("getpass.getpass", return_value=FAKE), contextlib.redirect_stdout(io.StringIO()):
            app.apply(app.configure_secret(True, True))
        self.assertEqual(app.SECRET.stat().st_mode & 0o777, 0o600)
        self.install("--tools", "codex")
        self.assertFalse(self.targets["claude"].exists())
        self.assertNotIn(FAKE, self.targets["codex"].read_text())
        self.run_cli(app.CLI, "uninstall", "--purge")
        self.assertFalse(app.SECRET.exists())

    def test_custom_directories(self):
        self.install(CODEX_HOME=str(self.home / "c"), CLAUDE_CONFIG_DIR=str(self.home / "a"))
        self.assertTrue((self.home / "c/hooks.json").exists())
        self.assertTrue((self.home / "a/settings.json").exists())

    def test_no_network(self):
        with patch.dict(os.environ, WXPUSHER_DRY_RUN="1"):
            app.dispatch("codex", STOP)
        self.network.assert_not_called()

    def test_flags(self):
        self.install()
        r = self.run_cli(app.CLI, "config", "--stop", "off", "--failure", "off", "--mode", "full")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(app.settings()["stop"])
        self.assertTrue(app.settings()["waiting"])
        self.assertFalse(app.settings()["failure"])
        self.assertEqual(app.settings()["mode"], "full")

    def test_confirmation_required(self):
        with patch("builtins.input", return_value=""), patch("wxpusher_hook.test_push"):
            with self.assertRaises(app.Problem):
                app.configure_secret(True, False)
        self.assertFalse(app.SECRET.exists())

    def test_pipe_install(self):
        binary = self.home / "bin"
        binary.mkdir()
        curl = binary / "curl"
        curl.write_text('#!/bin/sh\ncp "$HOOK_SOURCE" "$4"\n')
        curl.chmod(0o700)
        env = {"PATH": str(binary) + ":" + os.environ["PATH"], "HOOK_SOURCE": str(SOURCE / "wxpusher_hook.py")}
        r = self.run_cli("bash", "-s", "--", "--yes", stdin=(SOURCE / "install.sh").read_text(), **env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(app.CLI.exists())
        env["HOOK_SOURCE"] = str(SOURCE / "README.md")
        r = self.run_cli("bash", "-s", "--", "--yes", stdin=(SOURCE / "install.sh").read_text(), **env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("校验失败", r.stderr)

    def test_default_install(self):
        result = self.run_cli(sys.executable, "-I", SOURCE / "wxpusher_hook.py", "install", "--tools", "both")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(app.read_json(app.CONFIG)["mode"], "full")
        self.assertFalse(app.LEGACY.exists())
        self.assertEqual(app.APP_URL, "https://wxpusher.zjiecode.com/download/")
        for name in ("README.md", "README_EN.md"):
            self.assertIn(app.APP_URL, (SOURCE / name).read_text())

    def prepare_legacy(self):
        self.install("--mode", "preview")
        app.atomic(app.SECRET, FAKE.encode())
        app.atomic(app.ROOT / "backups/original", b"saved")
        app.LEGACY.parent.mkdir(exist_ok=True)
        app.ROOT.rename(app.LEGACY)
        for path in [*self.targets.values(), app.CLI]:
            path.write_text(path.read_text().replace(app.ROOT.name, ".config/wxpusher-agent-notify-hook"))
        os.environ.pop("WXPUSHER_SPT")

    def test_migrate(self):
        self.prepare_legacy()
        self.install("--tools", "claude")
        self.assertEqual(app.settings()["mode"], "preview")
        self.assertEqual(app.token(), FAKE)
        self.assertEqual((app.ROOT / "backups/original").read_bytes(), b"saved")
        self.assertEqual(list(app.LEGACY.iterdir()), [app.LEGACY / app.PROGRAM.name])
        for path in self.targets.values():
            self.assertNotIn(str(app.LEGACY), path.read_text())
            self.assertEqual(len(app.read_json(path)["hooks"]["Stop"]), 1)
        self.assertEqual(self.run_cli(app.CLI, "doctor").returncode, 0)

    def test_active_sessions_after_migration(self):
        self.prepare_legacy()
        commands = {tool: app.read_json(path)["hooks"]["Stop"][0]["hooks"][0]["command"]
                    for tool, path in self.targets.items()}
        self.install()
        self.install()
        for tool, cmd in commands.items():
            r = self.run_cli("sh", "-c", cmd, stdin=json.dumps(STOP))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "{}" if tool == "codex" else "")
            self.assertIn("模拟发送", (app.ROOT / f"last-{tool}.json").read_text())
        self.assertEqual(self.run_cli(app.CLI, "uninstall").returncode, 0)
        self.assertFalse(app.LEGACY.exists())

    def test_migration_rollback(self):
        self.prepare_legacy()
        previous = self.targets["codex"].read_bytes()
        with patch.object(app, "apply", side_effect=OSError), self.assertRaises(OSError):
            app.install(type("Args", (), dict(tools="both", mode=None, yes=True, skip_test=True)))
        self.assertEqual(self.targets["codex"].read_bytes(), previous)
        self.assertTrue((app.LEGACY / "spt").is_file())
        self.assertFalse(app.ROOT.exists())

    def test_markdown_delivery(self):
        body = ("### 修复说明\n\n**结果**\n- [查看提交](https://example.org/a_(b)?p=1&x=2#files)\n"
                "- [下载](https://wxpusher.zjiecode.com/download/)\n\n"
                "参考 https://example.org/guide。\n\n"
                "表格\n|项目|结果|\n|---|---|\n|A|通过|\n\n"
                "```html\n<a href=\"https://example.org\">示例</a>\n```")
        for tool in app.TARGETS:
            with patch.object(app, "send", return_value="ok") as send:
                app.dispatch(tool, dict(STOP, last_assistant_message=body))
                msg = send.call_args.args[1]
                self.assertEqual(msg["contentType"], 3)
                self.assertIn("已回复 · 任务标题", msg["summary"])
                self.assertNotIn("任务标题", msg["content"])
                self.assertIn("项目 · `测试项目`", msg["content"])
                expected = (body.replace("**结果**\n", "**结果**\n\n")
                            .replace("表格\n", "表格\n\n")
                            .replace("https://example.org/guide。", "<https://example.org/guide>。"))
                self.assertTrue(msg["content"].endswith(expected), msg["content"])

    def test_markdown_preserves_code_and_urls(self):
        for text in ["[例子](https://example.org/)。", "<https://example.org/a?b=2&c=3>",
                     "`<strong>`", "`https://example.org/。`", "    <a href='foo'>",
                     "~~~python\nprint('<x>')\n~~~", "- x\n  - y\n- z", "> 引用\n\n正文"]:
            self.assertEqual(app.markdown_reply(text, 500), text)
        self.assertEqual(app.markdown_reply("步骤\n1. a\n2. b", 500), "步骤\n\n1. a\n2. b")

    def test_truncated_reply(self):
        code = app.markdown_reply("```py\n" + "x"*900 + "\n```", 500)
        self.assertIn("\n```\n\n> 回复已截断", code)
        self.assertNotIn("https://", app.markdown_reply("结果 [链接](https://example.com/long)", 21))
        self.assertNotIn("回复已截断", app.markdown_reply("x" * 500, 500))
        msg = app.render("codex", dict(STOP, session_title="🎉" * 100), "已回复", "full")
        self.assertLessEqual(len(msg["summary"].encode("utf-16-le")), 200)

    def test_local_file_references(self):
        body = "[文件](/Users/name/project/README.md) 和 [提交](https://example.org/commit)"
        self.assertEqual(app.markdown_reply(body, 500), "`文件` 和 [提交](https://example.org/commit)")

    def test_notifications_and_test_are_markdown(self):
        for name in ["StopFailure", "Notification", "Test"]:
            event = dict(STOP, hook_event_name=name, notification_type="permission_prompt")
            msg = app.render("claude", event, "等待授权", "full")
            self.assertEqual(msg["contentType"], 3)
            self.assertNotIn("img", msg["content"])
            self.assertNotIn(FAKE, msg["content"])
            if name == "Test":
                self.assertIn("](https://wxpusher.zjiecode.com/docs/)", msg["content"])
