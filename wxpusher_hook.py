#!/usr/bin/env python3
"""Personal WxPusher notifications for Codex and Claude Code. Python 3.9+."""
import argparse
import base64
import contextlib
from datetime import datetime
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import warnings

VERSION = "1.2.0"
HOME = Path.home()
ROOT = HOME / ".wxpusher-agent-notify-hook"
LEGACY = HOME / ".config/wxpusher-agent-notify-hook"
CONFIG = ROOT / "config.json"
SECRET = ROOT / "spt"
PROGRAM = ROOT / "wxpusher_hook.py"
CLI = HOME / ".local/bin/wxpusher-hook"
CODEX = Path(os.environ.get("CODEX_HOME") or HOME / ".codex").expanduser().absolute()
CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude").expanduser().absolute()
TARGETS = {"codex": CODEX / "hooks.json", "claude": CLAUDE / "settings.json"}
LABELS = {"codex": "Codex", "claude": "Claude Code"}
PROMPTS = {"permission_prompt": "等待授权", "elicitation_dialog": "等待回答",
           "elicitation_url_dialog": "等待处理", "agent_needs_input": "等待输入"}
EVENTS = {"codex": ["Stop"], "claude": ["Stop", "Notification", "StopFailure"]}
MODES = ["status", "preview", "full"]
DEFAULT = dict(mode="full", enabled=True, stop=True, waiting=True, failure=True)
API = "https://wxpusher.zjiecode.com/api/send/message/simple-push"
APP_URL = "https://wxpusher.zjiecode.com/download/"
SPT_URL = "https://wxpusher.zjiecode.com/api/qrcode/RwjGLMOPTYp35zSYQr0HxbCPrV9eU0wKVBXU1D5VVtya0cQXEJWPjqBdW3gKLifS.jpg"
# Offline QR matrices, including the quiet zone. The second is the official WeChat scan target.
# https://wxpusher.zjiecode.com/download/
APP_QR = (37,
    "AAAAAAAAAAAAAAAAAAAAAAAAAAH9DEfwCCOOoIBddiV0Aukdi6AXTsxdAIKKKggH9VVfwAAIIgABRhUy"
    "UARN2fGAXSTrdAGFrp0ABX/VQQAA7dsYAXHI7EAHC2QAAY+qFBAEX5mzgHmfneQApK7SAB9k0foAAPfY"
    "6Af1jFRAIJsuJgF0Gz+QC6Mc3oBdU6BMAgnupwAf2ZeRAAAAAAAAAAAAAAAAAAAAAAAAAA=="
)

# http://weixin.qq.com/q/02IlXdUxIQcYj10000M077
SPT_QR = (41,
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAfy3O38AghkqoIBdWc+XQC6+TUugF1NxNdAIKqMiCAf1VVX8AAPq"
    "dAABfEzlfAABDvNmgBn3pQWABHtaI8AUd1PhgA3AFl84BzXeZqgAVlwb2AEfS8W9APAxnzcAN2mWRYA4"
    "G2ejwA35RqGQDMoY/wgF99GiOAJCYvlcAT2Y4/MAAKrZigB/NeXVgCCnXGKAF1cR35ALrxIdiAXVD1GA"
    "AghEkmgB/aoHOgAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
)


class Problem(Exception):
    """Only use with messages safe to show on the terminal."""


def read_json(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise Problem(f"无法解析 JSON，请检查 {path}。")
    if not isinstance(data, dict):
        raise Problem(f"配置应为 JSON 对象，请检查 {path}。")
    return data


def settings(root=None):
    path = (root or ROOT) / CONFIG.name
    cfg = {**DEFAULT, **read_json(path)}
    if cfg["mode"] not in MODES or any(type(cfg[k]) is not bool for k in DEFAULT if k != "mode"):
        raise Problem(f"配置值无效，请检查 {path}。")
    return cfg


def token(root=None):
    value = os.getenv("WXPUSHER_SPT", "").strip()
    if not value:
        path = Path(os.getenv("WXPUSHER_SPT_FILE") or (root or ROOT) / SECRET.name).expanduser()
        if path.exists():
            value = path.read_text(encoding="utf-8").strip()
    return value


def validate(value):
    if not re.fullmatch(r"SPT_[A-Za-z0-9_-]{1,128}", value):
        raise Problem("请输入以 SPT_ 开头的完整极简推送凭证。")


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def atomic(path, data, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def apply(changes):
    """Snapshot before writing. Only agent settings get persistent backups."""
    original = {}
    for path in changes:
        if path.is_symlink():
            raise Problem(f"不覆盖符号链接，请先检查 {path}。")
        original[path] = ((path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
                          if path.exists() else (None, None))
    done = []
    backup = ROOT / "backups" / str(time.time_ns())
    try:
        for path, (data, mode) in changes.items():
            old, perm = original[path]
            if old == data and (mode is None or mode == perm):
                continue
            if old is not None and path in TARGETS.values():
                atomic(backup / path.name, old)
            if data is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, data, mode or perm or 0o600)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            old, perm = original[path]
            if old is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, old, perm)
        raise
    if backup.exists():
        print("原配置已备份至", backup)


def clean(text):
    if not isinstance(text, str):
        return ""
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
                  "[隐藏私钥]", text, flags=re.S)
    text = re.sub(r"(?i)\b(?:SPT_|AT_|sk-|ghp_|github_pat_)[\w-]+", "〔已隐藏〕", text)
    text = re.sub(r"""(?i)\b(?:password|passwd|token|appToken|api[_-]?key|access[_-]?token|secret|authorization)["']?\s*[:=]\s*[^\n]+""",
                  "[已隐藏]", text)
    return re.sub(r"(?i)\bBearer\s+\S+", "Bearer ***", text)


def title(tool, event):
    for key in ("session_title", "session_name", "thread_name"):
        if event.get(key):
            return clean(event[key])
    sid = event.get("session_id")
    if not sid:
        return ""
    if tool == "codex":
        for path in sorted(CODEX.glob("state_*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True,
                                                       timeout=0.05)) as db:
                    fields = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
                    col = "COALESCE(NULLIF(name,''),title)" if "name" in fields else "title"
                    row = db.execute(f"SELECT {col} FROM threads WHERE id=?", (sid,)).fetchone()
                    if row and row[0]:
                        return clean(row[0])
            except sqlite3.Error:
                continue
        path = CODEX / "session_index.jsonl"
    else:
        path = Path(event.get("transcript_path") or "").expanduser().resolve()
        if not path.is_relative_to((CLAUDE / "projects").resolve()) or path.suffix != ".jsonl":
            return ""
    if not path.is_file():
        return ""
    custom = generated = ""
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - 1024 * 1024))
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            if tool == "codex" and row.get("id") == sid:
                custom = row.get("thread_name") or custom
            elif tool == "claude" and row.get("sessionId") in (None, sid):
                if row.get("type") == "custom-title":
                    custom = row.get("customTitle")
                if row.get("type") == "ai-title":
                    generated = row.get("aiTitle")
    return clean(custom or generated)


def classify(tool, event, cfg):
    name = event.get("hook_event_name")
    if not cfg["enabled"] or event.get("agent_id") or name not in EVENTS[tool]:
        return None
    if name == "Stop" and cfg["stop"]:
        return "已回复"
    if name == "Notification" and cfg["waiting"]:
        return PROMPTS.get(event.get("notification_type"))
    if name == "StopFailure" and cfg["failure"]:
        return "响应失败"
    return None


def clip(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


# Keep Markdown intact. Flexmark autolinks can include adjacent Chinese punctuation.
_LIST = re.compile(r"(?:[-+*]|[0-9]{1,9}\.)[ \t]+")
_INLINE = re.compile(
    r"(?P<code>(?P<ticks>`+)[^`\n]+(?P=ticks))"
    r"|(?P<auto><https?://[^<>\s]+>)"
    r"|\]\(https?://[^<>\s]*\)"
    r"|(?P<local>!?\[(?P<label>[^\]\n]*)\]\((?:file:/+|sandbox:/|/Users/|/home/|/private/|/tmp/|[A-Z]:[\\/])[^)\n]*\))"
    r"|(?P<url>(?<![<(])https?://[^\s<>`|，。！？；：、）】》”’]+)(?=[，。！？；：、）】》”’])"
    r"|(?P<tag><)",
    re.I,
)


def inline_text(text):
    """Display metadata literally, including project names containing Markdown."""
    fence = "`" * (1 + max((len(r) for r in re.findall(r"`+", text)), default=0))
    return f"{fence} {text} {fence}" if "`" in text else f"`{text}`"


def format_inline(match):
    if match["local"]:
        # Absolute paths refer to the developer's computer, not the phone.
        return inline_text(match["label"] or "本地文件")
    if match["url"]:
        url = match["url"].rstrip("*")
        return "<" + url + ">" + match["url"][len(url):]
    if match["tag"]:
        return "&lt;"
    return match[0]


def markdown_reply(text, limit):
    text = clean(text).replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        return ""
    truncated = len(text) > limit
    body = text[:limit]
    if truncated:
        # Avoid turning a partial link into a different, clickable URL.
        partial = re.search(r"!?\[[^\]\n]*\]\([^\n)]*$|<?https?://[^\s<>]*$", body, re.I)
        if partial and not text[limit].isspace() and not body.endswith(")"):
            body = body[:partial.start()]
    lines = []
    fence = ""
    for line in body.split("\n"):
        delimiter = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if delimiter and delimiter[1].startswith(fence) and not line[delimiter.end():].strip():
                fence = ""
        elif delimiter:
            fence = delimiter[1]
        elif not line.startswith(("    ", "\t")):
            # WxPusher's Markdown parser needs a blank line before a list or table.
            if lines and lines[-1].strip() and not lines[-1][0].isspace():
                if ((_LIST.match(line) and not _LIST.match(lines[-1]))
                        or (line.startswith("|") and not lines[-1].startswith("|"))):
                    lines.append("")
            line = _INLINE.sub(format_inline, line)
        lines.append(line)
    if fence:
        lines.append(fence)
    if truncated:
        lines.extend(["", "> 回复已截断，请回到原会话查看全文。"])
    return "\n".join(lines).strip("\n")


def render(tool, event, state, mode):
    name = event.get("hook_event_name")
    label = LABELS.get(tool, "WxPusher")
    icon = {"Stop": "✅", "StopFailure": "❌", "Test": "📲"}.get(name, "🔔")
    project = clip(" ".join(clean(Path(event.get("cwd") or "").name).split()), 72)
    heading = reply = ""
    if mode != "status" and name != "Test":
        with contextlib.suppress(OSError, ValueError, sqlite3.Error):
            heading = " ".join(title(tool, event).split())
        if name == "Stop":
            reply = markdown_reply(event.get("last_assistant_message"), 500 if mode == "preview" else 10000)

    # WxPusher displays the plain-text summary and timestamp above the Markdown body.
    subject = heading or project
    summary = f"{icon} {label} {state}" + (f" · {subject}" if subject else "")
    # The API counts UTF-16 units, including two units for most emoji.
    encoded = summary.encode("utf-16-le")
    if len(encoded) > 200:
        summary = encoded[:198].decode("utf-16-le", "ignore") + "…"
    parts = []
    if project and heading and project != heading:
        parts.append("项目 · " + inline_text(project))
    if reply:
        parts.append(reply)
    elif name == "Test":
        parts.append("**推送已连接**\n\n试着让 Codex 或 Claude Code 回复一句话，"
                     "然后在手机上查看通知。\n\n[查看 WxPusher 使用说明](https://wxpusher.zjiecode.com/docs/)")
    elif name == "Stop":
        parts.append(f"请打开 {label} 会话查看回复。")
    elif name == "StopFailure":
        parts.append("请回到原会话查看错误详情，再决定是否重试。")
    elif event.get("notification_type") == "permission_prompt":
        parts.append("请回到原会话，查看并处理授权请求。")
    else:
        parts.append("请回到原会话回答问题或完成操作。")
    return dict(content="\n\n".join(parts), summary=summary, contentType=3)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(value, message):
    validate(value)
    if os.getenv("WXPUSHER_DRY_RUN") == "1":
        return "模拟发送，未联网"
    request = urllib.request.Request(API, data=encode(dict(message, spt=value)),
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=3) as response:
            result = json.loads(response.read(65536))
    except (OSError, ValueError):
        raise Problem("请求失败，请检查网络、HTTPS 证书和 WxPusher 服务。")
    if not isinstance(result, dict) or result.get("code") != 1000 or result.get("success") is False:
        raise Problem("WxPusher 拒绝请求，请检查 SPT 或发送限制。")
    rows = result.get("data")
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict) or rows[0].get("code") != 1000:
        raise Problem("收件人未被接受，请检查 SPT、订阅和发送额度。")
    return "WxPusher 已接受推送，请检查手机通知。"


def dispatch(tool, event):
    cfg = settings()
    state = classify(tool, event, cfg)
    if not state:
        return
    message = render(tool, event, state, cfg["mode"])
    now = time.time()
    turn = event.get("turn_id")
    identity = [tool, state, event.get("session_id"), event.get("cwd"), turn,
                event.get("last_assistant_message") if not turn else None]
    digest = hashlib.sha256(encode(identity)).hexdigest()
    ttl = 600 if turn and event["hook_event_name"] == "Stop" else 5
    with contextlib.closing(sqlite3.connect(ROOT / "recent.db", timeout=0.3)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS recent (id TEXT PRIMARY KEY, expire REAL)")
        with db:
            db.execute("DELETE FROM recent WHERE expire <= ?", (now,))
            if not db.execute("INSERT OR IGNORE INTO recent VALUES (?,?)", (digest, now + ttl)).rowcount:
                return
        try:
            result = send(token(), message)
        except Exception:
            with db:
                db.execute("DELETE FROM recent WHERE id=?", (digest,))
            raise
    record(tool, result)


def record(tool, result):
    atomic(ROOT / f"last-{tool}.json", encode({"time": datetime.now().isoformat(timespec="seconds"),
                                               "status": result}))


def hook(tool):
    # A notification must never block the model, print decisions or leak a traceback.
    signal.signal(signal.SIGALRM, lambda *_: sys.exit(0))
    signal.alarm(5)
    try:
        event = json.load(sys.stdin)
        if isinstance(event, dict):
            dispatch(tool, event)
    except Exception as error:
        with contextlib.suppress(Exception):
            record(tool, str(error) if isinstance(error, Problem) else "通知失败，请运行 doctor")
    finally:
        signal.alarm(0)
        if tool == "codex":
            print("{}")


def command(tool):
    return shlex.join([sys.executable, "-I", str(PROGRAM), "hook", tool])


def owned(item, tool):
    if not isinstance(item, dict) or item.get("type") != "command":
        return False
    try:
        args = shlex.split(item.get("command") or "")
    except ValueError:
        return False
    return (len(args) == 5 and args[1] == "-I" and args[3:] == ["hook", tool]
            and args[2] in (str(PROGRAM), str(LEGACY / PROGRAM.name)))


def merged(tool, install):
    path = TARGETS[tool]
    data = read_json(path)
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise Problem(f"hooks 配置异常，无法合并 {path}")
    had_hooks = bool(hooks)
    for event in EVENTS[tool]:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise Problem(f"无法合并 {path} 中的 {event}")
        kept = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                raise Problem(f"无法识别 {path} 中的 {event} 规则")
            others = [h for h in group["hooks"] if not owned(h, tool)]
            if others or not group["hooks"]:
                kept.append(dict(group, hooks=others))
        if install:
            item = {"type": "command", "command": command(tool), "timeout": 7}
            group = {"hooks": [item]}
            if event == "Notification":
                group["matcher"] = "|".join(PROMPTS)
            kept.append(group)
        if kept:
            hooks[event] = kept
        elif groups:
            del hooks[event]
    if hooks:
        data["hooks"] = hooks
    elif had_hooks:
        data.pop("hooks", None)
    return data


def agent_changes(tools, install):
    changes = {}
    for tool in tools:
        path = TARGETS[tool]
        obj = merged(tool, install)
        if obj != read_json(path):
            changes[path] = (encode(obj), None)
    return changes


def show_qr(matrix):
    side, payload = matrix
    if shutil.get_terminal_size().columns <= side or not sys.stdout.isatty():
        return
    bits = format(int.from_bytes(base64.b64decode(payload), "big"), f"0{side * side}b")
    bits += "0" * side
    for start in range(0, side * side, 2 * side):
        pairs = zip(bits[start:start + side], bits[start + side:start + 2 * side])
        print("\033[30;107m" + "".join(" ▄▀█"[int(a + b, 2)] for a, b in pairs) + "\033[0m")


def prompt(text, default=""):
    return input(f"{text} [{default}] ").strip() or default


def choose_tools():
    found = [k for k in TARGETS if shutil.which(k) or TARGETS[k].parent.is_dir()]
    print("检测到", "、".join(LABELS[k] for k in found) or "未发现客户端，可提前配置")
    choices = {"1": "codex", "2": "claude", "3": "both"}
    default = {"codex": "1", "claude": "2"}[found[0]] if len(found) == 1 else "3"
    while True:
        answer = prompt("安装到 1 Codex / 2 Claude Code / 3 两者", default)
        if answer in choices:
            return choices[answer]


def choose_mode(mode):
    print("通知内容将发往 WxPusher。仅状态包含工具名、时间和项目目录名。")
    print("预览和完整模式还会读取会话标题，回复可能包含敏感信息，自动过滤无法保证安全。")
    while True:
        answer = prompt("1 仅状态 / 2 标题与前 500 字 / 3 标题与最多 10000 字", str(MODES.index(mode) + 1))
        if answer in ("1", "2", "3"):
            return MODES[int(answer) - 1]


def test_push(value):
    print(send(value, render("", {"hook_event_name": "Test"}, "推送测试", "status")))


def configure_secret(interactive, skip_test, root=None):
    value = token(root)
    external = bool(os.getenv("WXPUSHER_SPT") or os.getenv("WXPUSHER_SPT_FILE"))
    if external:
        print("使用环境变量指定的凭证。请确保启动客户端时也有相同环境变量。")
    elif interactive:
        print("下载并登录 WxPusher App，允许系统通知。已有 App 可跳过。", APP_URL)
        show_qr(APP_QR)
        if not value or prompt("沿用本地 SPT？Y/n", "Y").lower() == "n":
            print("从 App 个人页复制 SPT，或使用微信扫码获取。", SPT_URL)
            show_qr(SPT_QR)
            value = ""
    while True:
        if not value and interactive and not external:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                value = getpass.getpass("输入 SPT（不回显） ").strip()
        try:
            validate(value)
            if not skip_test:
                test_push(value)
            break
        except Problem as error:
            if external or not interactive:
                raise
            print(error)
            value = ""
    if interactive and not skip_test and os.getenv("WXPUSHER_DRY_RUN") != "1":
        if prompt("手机收到测试消息了吗？y/N", "N").lower() not in ("y", "yes", "是"):
            raise Problem("请检查 App 登录账号及系统通知权限，重新安装或运行 test。")
    return {} if external else {SECRET: ((value + "\n").encode(), 0o600)}


def launcher():
    return ("#!/bin/sh\n# wxpusher-agent-notify-hook\nexec " +
            shlex.join([sys.executable, "-I", str(PROGRAM)]) + ' "$@"\n').encode()


def check_cli():
    if CLI.exists() and not CLI.read_bytes().startswith(b"#!/bin/sh\n# wxpusher-agent-notify-hook\n"):
        raise Problem(f"已有同名程序，未覆盖 {CLI}")


def remove_legacy_link():
    link = LEGACY / PROGRAM.name
    if not LEGACY.is_symlink() and link.is_symlink() and link.readlink() == PROGRAM:
        link.unlink()
        with contextlib.suppress(OSError):
            LEGACY.rmdir()  # Leave unrelated files untouched.


def install(args):
    check_cli()
    choice = args.tools or ("both" if args.yes else choose_tools())
    tools = list(TARGETS) if choice == "both" else [choice]
    migrate = not ROOT.exists() and not LEGACY.is_symlink() and (LEGACY / PROGRAM.name).is_file()
    if migrate:
        # Repoint every previously registered client, including those omitted on reinstall.
        for tool in TARGETS:
            if tool not in tools and merged(tool, False) != read_json(TARGETS[tool]):
                tools.append(tool)
    changes = agent_changes(tools, True)
    current = LEGACY if migrate else ROOT
    cfg = settings(current)
    if args.mode:
        cfg["mode"] = args.mode
    if cfg["mode"] == "full":
        print("完整模式会推送会话标题和本轮回复（最多 10000 字）。可用 wxpusher-hook config --mode preview 改为预览。")
    changes.update(configure_secret(not args.yes, args.skip_test, current))
    changes[PROGRAM] = (Path(__file__).read_bytes(), 0o600)
    changes[CLI] = (launcher(), 0o700)
    changes[CONFIG] = (encode(cfg), 0o600)
    if migrate:
        LEGACY.rename(ROOT)
    try:
        if migrate:
            # Active clients can keep the command captured at session start.
            LEGACY.mkdir(mode=0o700)
            (LEGACY / PROGRAM.name).symlink_to(PROGRAM)
        apply(changes)
    except BaseException:
        if migrate:
            remove_legacy_link()
            ROOT.rename(LEGACY)
        raise
    print("已安装", "、".join(LABELS[k] for k in tools), "·", VERSION)
    print("重启客户端，发送一次简单提问，确认手机收到本轮通知。")
    if "codex" in tools:
        print("Codex 请用 /hooks 审核并信任本工具的 Stop 命令。")
    print("检查配置", shlex.quote(str(CLI)), "doctor")


def uninstall(purge):
    check_cli()
    changes = agent_changes(TARGETS, False)
    for path in (CLI, PROGRAM, CONFIG, ROOT / "recent.db", ROOT / "last-codex.json", ROOT / "last-claude.json"):
        changes[path] = (None, None)
    if purge:
        changes[SECRET] = (None, None)
    apply(changes)
    remove_legacy_link()
    print("已移除本工具的 Hook。保留配置备份。" + ("" if purge else "保留本地 SPT。"))


def status(doctor):
    cfg = settings()
    print(VERSION, "已开启" if cfg["enabled"] else "已暂停", cfg["mode"])
    for key, label in (("stop", "本轮完成"), ("waiting", "等待处理"), ("failure", "响应失败")):
        print(label, "开" if cfg[key] else "关")
    errors = []
    try:
        validate(token())
        print("SPT 已配置")
    except Problem:
        errors.append("SPT 缺失或格式无效")
    if SECRET.exists() and SECRET.stat().st_mode & 0o077:
        errors.append("请将 SPT 文件权限改为 600")
    if not PROGRAM.is_file() or not CLI.is_file():
        errors.append("缺少运行文件")
    installed = 0
    for tool, path in TARGETS.items():
        hooks = read_json(path).get("hooks", {})
        counts = [sum(owned(h, tool) for g in hooks.get(event, []) for h in g["hooks"])
                  for event in EVENTS[tool]]
        ok = all(n == 1 for n in counts)
        if ok:
            installed += 1
        elif any(counts):
            errors.append(f"{tool} 注册不完整或重复，请重新安装")
        print(LABELS[tool], "已注册" if ok else "未完整注册", path)
        if ok and doctor:
            if merged(tool, True) != read_json(path):
                print("请核对命令与当前解释器路径或重新安装")
            if tool == "codex":
                print("通过 /hooks 确认信任状态。注册成功不等于已信任。")
        last = read_json(ROOT / f"last-{tool}.json")
        if last:
            print("最近事件", last.get("time"), last.get("status"))
    if not installed:
        errors.append("未找到已注册的客户端")
    for error in errors:
        print(error)
    if doctor and errors:
        raise SystemExit(1)


def update(source):
    if source:
        path = Path(source).resolve() / "wxpusher_hook.py"
        data = path.read_bytes()
        expected = (path.parent / "SHA256SUMS").read_text().partition(" ")[0]
    else:
        base = "https://raw.githubusercontent.com/wxpusher/wxpusher-agent-notify-hook/main/"
        try:
            with urllib.request.urlopen(base + "SHA256SUMS", timeout=10) as response:
                expected = response.read(512).decode().split()[0]
            with urllib.request.urlopen(base + "wxpusher_hook.py", timeout=10) as response:
                data = response.read(1024 * 1024)
        except (OSError, IndexError, ValueError):
            raise Problem("无法获取更新。请检查网络，或在最新源码目录执行 wxpusher-hook update --source .")
    if not expected or hashlib.sha256(data).hexdigest() != expected:
        raise Problem("更新校验失败。")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "wxpusher_hook.py"
        script.write_bytes(data)
        tools = [t for t in TARGETS if merged(t, False) != read_json(TARGETS[t])]
        if not tools:
            raise Problem("未找到已安装的 Hook，请先安装。")
        selected = tools[0] if len(tools) == 1 else "both"
        sys.exit(subprocess.call([sys.executable, "-I", str(script), "install",
                                  "--yes", "--skip-test", "--tools", selected]))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "doctor", "enable", "disable", "version", "test"):
        sub.add_parser(name)
    sub.add_parser("update").add_argument("--source", help="本地可信仓库目录")
    entry = sub.add_parser("hook")
    entry.add_argument("tool", choices=TARGETS)
    setup = sub.add_parser("install")
    setup.add_argument("--tools", choices=["codex", "claude", "both"])
    setup.add_argument("--yes", action="store_true", help="非交互安装，使用已配置的 SPT")
    setup.add_argument("--skip-test", action="store_true", help="跳过测试消息")
    configure = sub.add_parser("config")
    for key in ("stop", "waiting", "failure"):
        configure.add_argument("--" + key, choices=["on", "off"])
    for cmd in (setup, configure):
        cmd.add_argument("--mode", choices=MODES)
    sub.add_parser("uninstall").add_argument("--purge", action="store_true", help="同时删除本地 SPT")
    args = parser.parse_args()
    if args.action == "hook":
        return hook(args.tool)
    if args.action == "version":
        print(VERSION)
        return
    if args.action == "install":
        install(args)
    elif args.action == "update":
        update(args.source)
    elif args.action == "uninstall":
        uninstall(args.purge)
    elif args.action == "test":
        test_push(token())
    elif args.action in ("status", "doctor"):
        status(args.action == "doctor")
    else:
        cfg = settings()
        changes = {}
        if args.action == "config":
            flags = {k: getattr(args, k) == "on" for k in ("stop", "waiting", "failure")
                     if getattr(args, k)}
            cfg.update(flags)
            if args.mode:
                cfg["mode"] = args.mode
            elif not flags:
                cfg["mode"] = choose_mode(cfg["mode"])
                changes.update(configure_secret(True, False))
        else:
            cfg["enabled"] = args.action == "enable"
        changes[CONFIG] = (encode(cfg), 0o600)
        apply(changes)
        print("配置已更新。")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("已取消。")
    except Problem as exc:
        sys.exit(str(exc))
    except (OSError, ValueError, getpass.GetPassWarning) as exc:
        sys.exit(f"操作失败 ({type(exc).__name__})，请检查终端、文件权限和配置。")
